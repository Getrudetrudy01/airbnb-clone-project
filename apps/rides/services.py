"""Booking, accepting and cancelling rides.

A ride's life: PENDING (awaiting payment) → REQUESTED (paid, finding a driver) →
ACCEPTED (a driver took it) → COMPLETED. It can be CANCELLED by the guest, when its stay
is cancelled, when it isn't paid in time, or when no driver accepts it in time; paid rides
are refunded in full whenever Keyhouse or the guest (within the cut-off) cancels.
"""

from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied, ValidationError

from apps.bookings.models import Booking
from apps.payments import services as payment_services
from apps.payments.models import Payment

from . import pricing
from .models import Ride, Vehicle, ride_assign_cutoff, ride_payment_cutoff

# A short break between a driver's rides, for traffic and finding the next guest.
DRIVER_BUFFER = timedelta(minutes=15)
MAX_ACTIVE_RIDES_PER_BOOKING = 10

ACTIVE_STATUSES = (Ride.Status.PENDING, Ride.Status.REQUESTED, Ride.Status.ACCEPTED)


def _ride_ready_booking(booking, user):
    """Check the booking can have rides; raise a validation error saying why not."""
    if booking.guest_id != user.id:
        raise PermissionDenied("You can only book rides for your own stays.")
    if booking.effective_status != Booking.Status.CONFIRMED:
        raise ValidationError({"booking": "Rides can be booked once your stay is confirmed."})
    if booking.check_out < timezone.localdate():
        raise ValidationError({"booking": "This stay has ended."})
    if not booking.property.rides_available:
        raise ValidationError({"booking": "Rides aren't available for this place yet."})


def quote_for(*, booking, user, latitude, longitude):
    _ride_ready_booking(booking, user)
    listing = booking.property
    result = pricing.quote(listing.latitude, listing.longitude, latitude, longitude)
    if result.distance_km > settings.RIDE_MAX_DISTANCE_KM:
        limit = settings.RIDE_MAX_DISTANCE_KM
        raise ValidationError({"place": f"Rides can go up to {limit} km. This trip is about {result.distance_km} km."})
    return result


@transaction.atomic
def create_ride(*, user, booking_id, direction, place_label, latitude, longitude, pickup_at, passengers, notes=""):
    """Book a ride for a confirmed stay. It's unpaid until the guest pays at checkout.

    `pickup_at` may be naive, in which case it's the stay's local time.
    """
    # Lock the booking so rides can't be added while it's being cancelled.
    booking = Booking.objects.select_for_update().select_related("property").get(pk=booking_id)
    _ride_ready_booking(booking, user)

    zone = Ride(booking=booking).local_tz
    if timezone.is_naive(pickup_at):
        pickup_at = timezone.make_aware(pickup_at, zone)
    local_date = pickup_at.astimezone(zone).date()

    if pickup_at < timezone.now() + timedelta(hours=settings.RIDE_MIN_NOTICE_HOURS):
        raise ValidationError({"pickup_at": f"Book rides at least {settings.RIDE_MIN_NOTICE_HOURS} hours ahead."})
    if not booking.check_in <= local_date <= booking.check_out:
        raise ValidationError(
            {"pickup_at": f"Pick a time during your stay, {booking.check_in:%d %b} to {booking.check_out:%d %b}."}
        )
    if passengers > booking.guests:
        raise ValidationError({"passengers": f"Your stay is for {booking.guests} guests."})
    if passengers > settings.RIDE_MAX_PASSENGERS:
        raise ValidationError({"passengers": f"Rides take at most {settings.RIDE_MAX_PASSENGERS} passengers."})
    active = [r for r in booking.rides.filter(status__in=ACTIVE_STATUSES) if r.effective_status in ACTIVE_STATUSES]
    if len(active) >= MAX_ACTIVE_RIDES_PER_BOOKING:
        raise ValidationError({"booking": f"A stay can have at most {MAX_ACTIVE_RIDES_PER_BOOKING} upcoming rides."})

    result = quote_for(booking=booking, user=user, latitude=latitude, longitude=longitude)
    return Ride.objects.create(
        booking=booking,
        guest=user,
        direction=direction,
        place_label=place_label,
        place_latitude=latitude,
        place_longitude=longitude,
        pickup_at=pickup_at,
        passengers=passengers,
        notes=notes,
        distance_km=result.distance_km,
        duration_minutes=result.duration_minutes,
        fare=result.fare,
    )


def _refund_if_paid(ride):
    payment = Payment.objects.select_for_update().filter(ride=ride).first()
    if payment and payment.status == Payment.Status.COMPLETED:
        # If the refund fails, the caller's transaction rolls back and the ride stays as it was.
        payment_services.refund(payment)
    elif payment and payment.status == Payment.Status.PENDING:
        payment.status = Payment.Status.FAILED
        payment.save(update_fields=["status", "updated_at"])


def _cancel(ride, reason):
    ride.status, ride.cancel_reason = Ride.Status.CANCELLED, reason
    ride.save(update_fields=["status", "cancel_reason", "updated_at"])
    _refund_if_paid(ride)


@transaction.atomic
def cancel_ride(*, ride_id, user):
    ride = Ride.objects.select_for_update().get(pk=ride_id)
    if ride.guest_id != user.id:
        raise PermissionDenied("Only the guest who booked this ride can cancel it.")
    if ride.effective_status in (Ride.Status.CANCELLED, Ride.Status.COMPLETED):
        raise ValidationError({"status": f"This ride is already {ride.effective_status}."})
    if timezone.now() > ride.cancel_deadline:
        raise ValidationError(
            {"status": f"Rides can be cancelled up to {settings.RIDE_CANCEL_CUTOFF_HOURS} hours before pickup."}
        )
    _cancel(ride, Ride.CancelReason.GUEST)
    return ride


def cancel_rides_for_booking(booking):
    """Cancel and refund a stay's upcoming rides. Call inside the booking's cancel transaction."""
    for ride in Ride.objects.select_for_update().filter(booking=booking, status__in=ACTIVE_STATUSES):
        _cancel(ride, Ride.CancelReason.STAY_CANCELLED)


@transaction.atomic
def accept_ride(*, ride_id, driver):
    """Give a waiting ride to a driver, if they're free.

    Two locks make this safe under load: the driver's vehicle row, so one driver's accepts
    are checked one at a time (no double-booked driver), and the ride row, so two drivers
    can't both take the same ride.
    """
    if not driver.is_driver:
        raise PermissionDenied("Only drivers can accept rides.")
    vehicle = Vehicle.objects.select_for_update().filter(driver=driver, is_active=True).first()
    if vehicle is None:
        raise ValidationError({"vehicle": "You need an active vehicle to accept rides. Ask Keyhouse staff to add it."})
    ride = Ride.objects.select_for_update().get(pk=ride_id)
    if not Ride.objects.open_for(driver).filter(pk=ride.pk).exists():
        raise ValidationError({"status": "This ride has already been taken, or it's too close to pickup."})
    if ride.passengers > vehicle.seats:
        raise ValidationError({"passengers": f"This ride needs {ride.passengers} seats; your car has {vehicle.seats}."})

    start, end = ride.pickup_at - DRIVER_BUFFER, ride.ends_at + DRIVER_BUFFER
    nearby = Ride.objects.filter(
        driver=driver,
        status=Ride.Status.ACCEPTED,
        pickup_at__lt=end,
        pickup_at__gt=start - timedelta(hours=24),  # No ride lasts a day; keeps the scan small.
    )
    if any(other.ends_at > start for other in nearby):
        raise ValidationError({"pickup_at": "You already have a ride at that time."})

    ride.driver, ride.status, ride.accepted_at = driver, Ride.Status.ACCEPTED, timezone.now()
    ride.save(update_fields=["driver", "status", "accepted_at", "updated_at"])
    return ride


@transaction.atomic
def complete_ride(*, ride_id, driver):
    ride = Ride.objects.select_for_update().get(pk=ride_id)
    if ride.driver_id != driver.id:
        raise PermissionDenied("Only the ride's driver can complete it.")
    if ride.status != Ride.Status.ACCEPTED:
        raise ValidationError({"status": f"Only an accepted ride can be completed; this one is {ride.status}."})
    if timezone.now() < ride.pickup_at:
        raise ValidationError({"status": "This ride hasn't started yet."})
    ride.status, ride.completed_at = Ride.Status.COMPLETED, timezone.now()
    ride.save(update_fields=["status", "completed_at", "updated_at"])
    return ride


def release_lapsed_rides(*, now=None):
    """Cancel rides that weren't paid in time, and refund paid ones no driver accepted in time.

    Lapsed rides already show as cancelled and can't be accepted (see Ride.lapsed_reason);
    this records it and, more importantly, returns the money. Returns how many were cancelled.
    """
    now = now or timezone.now()
    unpaid = Q(status=Ride.Status.PENDING, created_at__lt=ride_payment_cutoff(now))
    no_driver = Q(status__in=(Ride.Status.PENDING, Ride.Status.REQUESTED), pickup_at__lte=ride_assign_cutoff(now))
    lapsed_ids = list(Ride.objects.filter(unpaid | no_driver).values_list("pk", flat=True))
    cancelled = 0
    for ride_id in lapsed_ids:
        # One transaction per ride, re-checked under lock: a payment or accept landing
        # mid-run is never undone, and one failed refund doesn't block the rest.
        try:
            with transaction.atomic():
                ride = Ride.objects.select_for_update().get(pk=ride_id)
                reason = ride.lapsed_reason_at(now)
                if not reason:
                    continue
                _cancel(ride, reason)
                cancelled += 1
        except payment_services.PaymentProviderError:
            continue  # Logged by refund(); the next run tries again.
    return cancelled
