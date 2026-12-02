import logging
import time
from decimal import Decimal

import stripe
from django.conf import settings
from django.db import transaction
from rest_framework.exceptions import APIException, NotFound, ValidationError

from apps.bookings.models import Booking
from apps.properties.models import Property
from apps.rides.models import Ride, ride_assign_cutoff

from .models import Payment

logger = logging.getLogger(__name__)

# Stripe requires Checkout Sessions to stay open for at least 30 minutes.
CHECKOUT_SESSION_LIFETIME_SECONDS = 31 * 60


class PaymentsNotConfigured(APIException):
    status_code = 503
    default_detail = "Payments are not configured on this server."


class PaymentProviderError(APIException):
    status_code = 502
    default_detail = "The payment provider could not process the request. Please try again."


def _api_key():
    if not settings.STRIPE_SECRET_KEY:
        raise PaymentsNotConfigured()
    return settings.STRIPE_SECRET_KEY


def _to_minor_units(amount):
    """Stripe expects amounts in the smallest currency unit (e.g. cents)."""
    return int((Decimal(amount) * 100).quantize(Decimal("1")))


def start_checkout(*, user, booking_id=None, ride_id=None):
    """Create a Stripe Checkout Session for the guest's booking or ride and return its URL."""
    if booking_id is not None:
        return _booking_checkout(booking_id=booking_id, user=user)
    return _ride_checkout(ride_id=ride_id, user=user)


@transaction.atomic
def _booking_checkout(*, booking_id, user):
    api_key = _api_key()
    try:
        booking = Booking.objects.select_for_update().select_related("property").get(pk=booking_id, guest=user)
    except Booking.DoesNotExist as exc:
        raise NotFound("Booking not found.") from exc

    if booking.status == Booking.Status.CANCELLED:
        raise ValidationError({"booking": "This booking has been cancelled."})
    if booking.is_expired:
        raise ValidationError({"booking": "This reservation expired because it wasn't paid in time."})

    return _open_checkout(
        api_key=api_key,
        user=user,
        target={"booking": booking},
        amount=booking.total_price,
        name=booking.property.title,
        description=f"{booking.nights} nights, {booking.check_in} to {booking.check_out}",
        return_path=f"/bookings/{booking.pk}?",
        already_paid={"booking": "This booking has already been paid."},
    )


@transaction.atomic
def _ride_checkout(*, ride_id, user):
    api_key = _api_key()
    try:
        ride = Ride.objects.select_for_update().select_related("booking__property").get(pk=ride_id, guest=user)
    except Ride.DoesNotExist as exc:
        raise NotFound("Ride not found.") from exc

    if ride.effective_status == Ride.Status.CANCELLED:
        raise ValidationError({"ride": RIDE_NOT_PAYABLE[ride.effective_cancel_reason or Ride.CancelReason.GUEST]})
    if ride.status != Ride.Status.PENDING:
        raise ValidationError({"ride": "This ride has already been paid."})

    pickup = ride.pickup_at.astimezone(ride.local_tz)
    direction = "to" if ride.direction == Ride.Direction.TO_STAY else "from"
    return _open_checkout(
        api_key=api_key,
        user=user,
        target={"ride": ride},
        amount=ride.fare,
        name=f"Ride {direction} {ride.booking.property.title}",
        description=f"Pickup {pickup:%d %b %Y at %H:%M} local time, about {ride.distance_km} km",
        return_path=f"/bookings/{ride.booking_id}?ride={ride.pk}&",
        already_paid={"ride": "This ride has already been paid."},
    )


RIDE_NOT_PAYABLE = {
    Ride.CancelReason.GUEST: "This ride has been cancelled.",
    Ride.CancelReason.STAY_CANCELLED: "This ride was cancelled with the stay.",
    Ride.CancelReason.UNPAID: "This ride expired because it wasn't paid in time. Book it again.",
    Ride.CancelReason.NO_DRIVER: "It's too close to pickup to arrange a driver now.",
}


def _open_checkout(*, api_key, user, target, amount, name, description, return_path, already_paid):
    """Open a checkout page for a booking or ride (`target`), replacing any earlier one."""
    ((kind, obj),) = target.items()
    payment = Payment.objects.filter(**target).first()
    if payment and payment.status in (Payment.Status.COMPLETED, Payment.Status.REFUNDED):
        raise ValidationError(already_paid)

    try:
        if payment and payment.status == Payment.Status.PENDING and payment.stripe_checkout_session_id:
            # Close the previous checkout page so the guest can't pay twice.
            _expire_session_quietly(payment.stripe_checkout_session_id, api_key)

        session = stripe.checkout.Session.create(
            api_key=api_key,
            mode="payment",
            line_items=[
                {
                    "quantity": 1,
                    "price_data": {
                        "currency": settings.PAYMENTS_CURRENCY,
                        "unit_amount": _to_minor_units(amount),
                        "product_data": {"name": name, "description": description},
                    },
                }
            ],
            client_reference_id=f"{kind}-{obj.pk}" if kind == "ride" else str(obj.pk),
            metadata={f"{kind}_id": str(obj.pk)},
            customer_email=user.email,
            success_url=f"{settings.FRONTEND_URL}{return_path}payment=success",
            cancel_url=f"{settings.FRONTEND_URL}{return_path}payment=cancelled",
            expires_at=int(time.time()) + CHECKOUT_SESSION_LIFETIME_SECONDS,
        )
    except stripe.StripeError as exc:
        logger.exception("Stripe checkout creation failed for %s %s", kind, obj.pk)
        raise PaymentProviderError() from exc

    Payment.objects.update_or_create(
        **target,
        defaults={
            "amount": amount,
            "currency": settings.PAYMENTS_CURRENCY,
            "status": Payment.Status.PENDING,
            "stripe_checkout_session_id": session.id,
            "stripe_payment_intent_id": "",
        },
    )
    return session.url


def _expire_session_quietly(session_id, api_key):
    try:
        stripe.checkout.Session.expire(session_id, api_key=api_key)
    except stripe.StripeError:
        # Already expired or completed; a completed one will still arrive via webhook.
        logger.info("Could not expire checkout session %s", session_id)


def refund(payment):
    """Refund a completed payment in full. Call inside the caller's transaction.

    The Stripe call can succeed and the caller's transaction still roll back afterwards,
    leaving the payment marked as completed. The idempotency key makes retrying safe:
    Stripe returns the original refund instead of refunding twice.
    """
    try:
        stripe.Refund.create(
            api_key=_api_key(),
            payment_intent=payment.stripe_payment_intent_id,
            idempotency_key=f"keyhouse-refund-payment-{payment.pk}",
        )
    except stripe.StripeError as exc:
        logger.exception("Stripe refund failed for payment %s", payment.pk)
        raise PaymentProviderError() from exc
    payment.status = Payment.Status.REFUNDED
    payment.save(update_fields=["status", "updated_at"])


# --- Webhooks --------------------------------------------------------------


def handle_event(event):
    """Apply a verified Stripe webhook event. Safe to call more than once per event."""
    session = event["data"]["object"]
    event_type = event["type"]

    if event_type == "checkout.session.completed" and session.get("payment_status") == "paid":
        _mark_paid(session)
    elif event_type == "checkout.session.async_payment_succeeded":
        _mark_paid(session)
    elif event_type in ("checkout.session.expired", "checkout.session.async_payment_failed"):
        _mark_failed(session)


def _payment_for_session(session):
    metadata = session.get("metadata") or {}
    if metadata.get("booking_id"):
        target = {"booking_id": metadata["booking_id"]}
    elif metadata.get("ride_id"):
        target = {"ride_id": metadata["ride_id"]}
    else:
        return None
    return Payment.objects.select_for_update().filter(**target).first()


@transaction.atomic
def _mark_paid(session):
    payment = _payment_for_session(session)
    if payment is None:
        logger.warning("Paid checkout session %s has no matching payment", session.get("id"))
        return
    if payment.status in (Payment.Status.COMPLETED, Payment.Status.REFUNDED):
        return  # Duplicate delivery.

    payment.status = Payment.Status.COMPLETED
    payment.stripe_checkout_session_id = session["id"]
    payment.stripe_payment_intent_id = session.get("payment_intent") or ""
    payment.save()

    if payment.ride_id:
        _ride_paid(payment)
        return
    booking = Booking.objects.select_for_update().select_related("property").get(pk=payment.booking_id)
    if booking.status == Booking.Status.CANCELLED:
        # The guest cancelled while the checkout page was open: give the money back.
        refund(payment)
    elif booking.status == Booking.Status.PENDING:
        if booking.is_expired and _dates_taken_by_others(booking):
            # A late webhook (e.g. Stripe retrying after an outage) for a reservation whose
            # dates were released and rebooked: refund rather than double-book.
            refund(payment)
            booking.status = Booking.Status.CANCELLED
        else:
            booking.status = Booking.Status.CONFIRMED
        booking.save(update_fields=["status", "updated_at"])


def _ride_paid(payment):
    ride = Ride.objects.select_for_update().get(pk=payment.ride_id)
    if ride.status == Ride.Status.CANCELLED:
        # Cancelled (or released as unpaid) while the checkout page was open.
        refund(payment)
    elif ride.status == Ride.Status.PENDING:
        if ride.pickup_at <= ride_assign_cutoff():
            # Paid too late for a driver to be arranged: give the money back.
            refund(payment)
            ride.status, ride.cancel_reason = Ride.Status.CANCELLED, Ride.CancelReason.NO_DRIVER
        else:
            # Even if the payment window has passed, the ride can still happen, so keep it.
            ride.status = Ride.Status.REQUESTED
        ride.save(update_fields=["status", "cancel_reason", "updated_at"])


def _dates_taken_by_others(booking):
    # Lock the listing so no new booking can land while we decide.
    Property.objects.select_for_update().get(pk=booking.property_id)
    return (
        Booking.objects.overlapping(booking.check_in, booking.check_out)
        .filter(property_id=booking.property_id)
        .exclude(pk=booking.pk)
        .exists()
    )


@transaction.atomic
def _mark_failed(session):
    payment = _payment_for_session(session)
    # Ignore events for an older session that was replaced by a newer checkout attempt.
    if payment and payment.status == Payment.Status.PENDING and payment.stripe_checkout_session_id == session["id"]:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])
