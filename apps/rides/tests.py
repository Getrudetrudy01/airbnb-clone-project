import io
import json
from datetime import datetime, time, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest import mock
from zoneinfo import ZoneInfo

import pytest
import stripe
from django.core.management import call_command
from django.db import IntegrityError
from django.utils import timezone

from apps.bookings.models import Booking
from apps.payments.models import Payment
from apps.properties.models import Property
from apps.users.demo import DEMO_LOGINS

from . import pricing
from .models import Ride, Vehicle
from .services import release_lapsed_rides

RIDES_URL = "/api/rides/"
NAIROBI = ZoneInfo("Africa/Nairobi")
# Jomo Kenyatta International Airport, about 15 km from the listing below.
JKIA = {"label": "JKIA Terminal 1A, Nairobi", "latitude": "-1.319200", "longitude": "36.927500"}


# --- Fixtures ----------------------------------------------------------------


@pytest.fixture(autouse=True)
def stripe_settings(settings):
    settings.STRIPE_SECRET_KEY = "sk_test_dummy"
    settings.STRIPE_WEBHOOK_SECRET = "whsec_dummy"
    settings.PAYMENTS_CURRENCY = "usd"
    settings.FRONTEND_URL = "http://frontend.test"
    settings.RIDE_BASE_FARE = "4.00"
    settings.RIDE_PER_KM = "1.10"
    settings.RIDE_MIN_FARE = "10.00"


@pytest.fixture
def listing(make_property):
    return make_property(latitude=Decimal("-1.294500"), longitude=Decimal("36.784000"), timezone="Africa/Nairobi")


def make_booking(guest, listing, status=Booking.Status.CONFIRMED, guests=3, start_in_days=5):
    start = timezone.localdate() + timedelta(days=start_in_days)
    return Booking.objects.create(
        guest=guest,
        property=listing,
        check_in=start,
        check_out=start + timedelta(days=4),
        guests=guests,
        total_price="400.00",
        status=status,
    )


@pytest.fixture
def booking(guest, listing):
    return make_booking(guest, listing)


@pytest.fixture
def guest_client(api_client, guest):
    api_client.force_authenticate(guest)
    return api_client


@pytest.fixture
def make_driver(make_user):
    def _make_driver(seats=6, **kwargs):
        driver = make_user(role="driver", **kwargs)
        Vehicle.objects.create(driver=driver, make="Toyota", model="Noah", colour="Silver", plate="KDM 1A", seats=seats)
        return driver

    return _make_driver


@pytest.fixture
def driver(make_driver):
    return make_driver(first_name="Joseph", last_name="Kamau")


def local(day, hour, minute=0):
    return datetime.combine(day, time(hour, minute), tzinfo=NAIROBI)


def make_ride(booking, status=Ride.Status.REQUESTED, pickup_at=None, driver=None, passengers=1, **kwargs):
    return Ride.objects.create(
        booking=booking,
        guest=booking.guest,
        driver=driver,
        direction=Ride.Direction.TO_STAY,
        place_label=JKIA["label"],
        place_latitude=Decimal(JKIA["latitude"]),
        place_longitude=Decimal(JKIA["longitude"]),
        pickup_at=pickup_at or local(booking.check_in, 10),
        passengers=passengers,
        distance_km=Decimal("19.6"),
        duration_minutes=44,
        fare=Decimal("25.56"),
        status=status,
        **kwargs,
    )


def paid(ride):
    Payment.objects.create(
        ride=ride,
        amount=ride.fare,
        currency="usd",
        status=Payment.Status.COMPLETED,
        stripe_checkout_session_id=f"cs_ride_{ride.pk}",
        stripe_payment_intent_id="pi_ride",
    )
    return ride


def ride_payload(booking, **overrides):
    payload = {
        "booking": booking.pk,
        "direction": "to_stay",
        "place": JKIA,
        "pickup_at": f"{booking.check_in}T14:30",
        "passengers": 2,
        "notes": "Flight KQ 101, two big suitcases",
    }
    return {**payload, **overrides}


@pytest.fixture
def stripe_refund():
    with mock.patch("stripe.Refund.create") as refund:
        yield refund


# --- Fares -------------------------------------------------------------------


def test_straight_line_distance():
    # Nairobi listing to JKIA: about 15 km as the crow flies.
    km = pricing.straight_line_km("-1.2945", "36.784", JKIA["latitude"], JKIA["longitude"])
    assert 15 < km < 16.5


def test_quote_adds_detour_and_per_km_rate(settings):
    result = pricing.quote("-1.2945", "36.784", JKIA["latitude"], JKIA["longitude"])
    straight = pricing.straight_line_km("-1.2945", "36.784", JKIA["latitude"], JKIA["longitude"])
    assert result.distance_km == Decimal(str(round(straight * 1.3, 1)))
    assert result.fare == (Decimal("4.00") + Decimal("1.10") * result.distance_km).quantize(Decimal("0.01"))
    assert result.duration_minutes > 30


def test_short_trips_pay_the_minimum_fare():
    result = pricing.quote("-1.2945", "36.784", "-1.2950", "36.785")
    assert result.fare == Decimal("10.00")


# --- Booking a ride ------------------------------------------------------------


@pytest.mark.django_db
def test_guest_books_a_ride_in_the_stays_local_time(guest_client, booking):
    response = guest_client.post(RIDES_URL, ride_payload(booking), format="json")

    assert response.status_code == 201, response.data
    ride = Ride.objects.get()
    # 14:30 in Nairobi (UTC+3) is 11:30 UTC.
    assert ride.pickup_at == local(booking.check_in, 14, 30)
    assert ride.pickup_at.astimezone(ZoneInfo("UTC")).hour == 11
    assert response.data["pickup_at"] == f"{booking.check_in}T14:30:00+03:00"
    assert response.data["timezone"] == "Africa/Nairobi"
    assert response.data["status"] == "pending"
    assert response.data["paid"] is False
    assert response.data["pickup"]["label"] == JKIA["label"]
    assert response.data["dropoff"]["label"] == "1 Main Street, Nairobi"
    assert response.data["driver"] is None
    assert Decimal(response.data["fare"]) == ride.fare > Decimal("10.00")
    assert ride.guest == booking.guest


@pytest.mark.django_db
def test_ride_from_the_stay_swaps_the_ends(guest_client, booking):
    response = guest_client.post(RIDES_URL, ride_payload(booking, direction="from_stay"), format="json")

    assert response.status_code == 201
    assert response.data["pickup"]["label"] == "1 Main Street, Nairobi"
    assert response.data["dropoff"]["label"] == JKIA["label"]


@pytest.mark.django_db
def test_a_pickup_time_with_an_offset_is_taken_as_given(guest_client, booking):
    response = guest_client.post(
        RIDES_URL, ride_payload(booking, pickup_at=f"{booking.check_in}T09:00:00Z"), format="json"
    )

    assert response.status_code == 201
    assert response.data["pickup_at"] == f"{booking.check_in}T12:00:00+03:00"


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"pickup_at": "{before_stay}T10:00"}, "pickup_at"),
        ({"pickup_at": "{after_stay}T10:00"}, "pickup_at"),
        ({"pickup_at": "not a time"}, "pickup_at"),
        ({"passengers": 4}, "passengers"),  # The stay is for 3 guests.
        ({"passengers": 0}, "passengers"),
        ({"direction": "sideways"}, "direction"),
        ({"place": {"label": "Mombasa", "latitude": "-4.043500", "longitude": "39.668200"}}, "place"),  # ~440 km
    ],
)
def test_invalid_rides_are_rejected(guest_client, booking, overrides, field):
    for key, value in overrides.items():
        if isinstance(value, str):
            overrides[key] = value.format(
                before_stay=booking.check_in - timedelta(days=1), after_stay=booking.check_out + timedelta(days=1)
            )
    response = guest_client.post(RIDES_URL, ride_payload(booking, **overrides), format="json")

    assert response.status_code == 400
    assert field in response.data
    assert not Ride.objects.exists()


@pytest.mark.django_db
def test_rides_need_notice(guest_client, guest, listing):
    booking = make_booking(guest, listing, start_in_days=0)
    soon = timezone.now().astimezone(NAIROBI) + timedelta(hours=2)  # within the stay, which starts today
    response = guest_client.post(
        RIDES_URL,
        ride_payload(booking, pickup_at=soon.replace(tzinfo=None).isoformat(timespec="minutes")),
        format="json",
    )

    assert response.status_code == 400
    assert "3 hours" in response.data["pickup_at"]


@pytest.mark.django_db
def test_rides_need_a_confirmed_stay(guest_client, guest, listing):
    booking = make_booking(guest, listing, status=Booking.Status.PENDING)

    response = guest_client.post(RIDES_URL, ride_payload(booking), format="json")

    assert response.status_code == 400
    assert "confirmed" in response.data["booking"]


@pytest.mark.django_db
def test_rides_need_the_place_located(guest_client, guest, make_property):
    unlocated = make_property(timezone="Africa/Nairobi")
    booking = make_booking(guest, unlocated)

    response = guest_client.post(RIDES_URL, ride_payload(booking), format="json")

    assert response.status_code == 400
    assert response.data["booking"] == "Rides aren't available for this place yet."


@pytest.mark.django_db
def test_cannot_book_a_ride_on_someone_elses_stay(api_client, booking, make_user):
    api_client.force_authenticate(make_user())

    assert api_client.post(RIDES_URL, ride_payload(booking), format="json").status_code == 403
    assert (
        api_client.post(f"{RIDES_URL}quote/", {"booking": booking.pk, "place": JKIA}, format="json").status_code == 403
    )


@pytest.mark.django_db
def test_anonymous_cannot_book_rides(api_client, booking):
    assert api_client.post(RIDES_URL, ride_payload(booking), format="json").status_code == 401


@pytest.mark.django_db
def test_quote(guest_client, booking):
    response = guest_client.post(f"{RIDES_URL}quote/", {"booking": booking.pk, "place": JKIA}, format="json")

    assert response.status_code == 200
    expected = pricing.quote("-1.2945", "36.784", JKIA["latitude"], JKIA["longitude"])
    assert Decimal(response.data["fare"]) == expected.fare
    assert response.data["duration_minutes"] == expected.duration_minutes
    assert response.data["currency"] == "usd"


@pytest.mark.django_db
def test_guests_see_only_their_rides(guest_client, booking, make_user, listing):
    mine = make_ride(booking)
    make_ride(make_booking(make_user(), listing, start_in_days=20))

    response = guest_client.get(RIDES_URL)

    assert [r["id"] for r in response.data["results"]] == [mine.pk]


# --- Paying ------------------------------------------------------------------


def send_webhook(client, session, event_type="checkout.session.completed"):
    event = stripe.Event.construct_from({"id": "evt", "type": event_type, "data": {"object": session}}, "sk")
    with mock.patch("stripe.Webhook.construct_event", return_value=event):
        return client.post(
            "/api/payments/webhook/", data=b"{}", content_type="application/json", HTTP_STRIPE_SIGNATURE="x"
        )


def paid_session(ride):
    return {
        "id": "cs_ride",
        "payment_status": "paid",
        "payment_intent": "pi_ride",
        "metadata": {"ride_id": str(ride.pk)},
    }


@pytest.mark.django_db
def test_paying_for_a_ride_sends_it_to_drivers(guest_client, booking, api_client):
    ride = make_ride(booking, status=Ride.Status.PENDING)
    session = SimpleNamespace(id="cs_ride", url="https://checkout.stripe.test/cs_ride")

    with mock.patch("stripe.checkout.Session.create", return_value=session) as create:
        response = guest_client.post("/api/payments/checkout/", {"ride": ride.pk}, format="json")

    assert response.status_code == 201
    assert response.data["checkout_url"] == session.url
    kwargs = create.call_args.kwargs
    assert kwargs["metadata"] == {"ride_id": str(ride.pk)}
    assert kwargs["line_items"][0]["price_data"]["unit_amount"] == 2556
    assert kwargs["line_items"][0]["price_data"]["product_data"]["name"] == "Ride to Cosy flat"
    assert "10:00 local time" in kwargs["line_items"][0]["price_data"]["product_data"]["description"]
    assert kwargs["success_url"] == f"http://frontend.test/bookings/{booking.pk}?ride={ride.pk}&payment=success"

    assert send_webhook(api_client, paid_session(ride)).status_code == 200
    ride.refresh_from_db()
    assert ride.status == Ride.Status.REQUESTED
    assert Payment.objects.get(ride=ride).status == Payment.Status.COMPLETED
    assert guest_client.get(f"{RIDES_URL}{ride.pk}/").data["paid"] is True


@pytest.mark.django_db
def test_checkout_needs_exactly_one_of_booking_or_ride(guest_client, booking):
    ride = make_ride(booking, status=Ride.Status.PENDING)
    for payload in ({}, {"booking": booking.pk, "ride": ride.pk}):
        assert guest_client.post("/api/payments/checkout/", payload, format="json").status_code == 400


@pytest.mark.django_db
def test_cannot_pay_for_a_lapsed_ride(guest_client, booking):
    ride = make_ride(booking, status=Ride.Status.PENDING)
    Ride.objects.filter(pk=ride.pk).update(created_at=timezone.now() - timedelta(hours=1))

    response = guest_client.post("/api/payments/checkout/", {"ride": ride.pk}, format="json")

    assert response.status_code == 400
    assert "wasn't paid in time" in response.data["ride"]


@pytest.mark.django_db
def test_payment_arriving_too_close_to_pickup_is_refunded(api_client, booking, stripe_refund):
    ride = make_ride(booking, status=Ride.Status.PENDING, pickup_at=timezone.now() + timedelta(minutes=30))
    Payment.objects.create(ride=ride, amount=ride.fare, currency="usd", stripe_checkout_session_id="cs_ride")

    send_webhook(api_client, paid_session(ride))

    ride.refresh_from_db()
    assert (ride.status, ride.cancel_reason) == (Ride.Status.CANCELLED, Ride.CancelReason.NO_DRIVER)
    assert Payment.objects.get(ride=ride).status == Payment.Status.REFUNDED
    stripe_refund.assert_called_once()


@pytest.mark.django_db
def test_payment_for_a_cancelled_ride_is_refunded(api_client, booking, stripe_refund):
    ride = make_ride(booking, status=Ride.Status.CANCELLED, cancel_reason=Ride.CancelReason.GUEST)
    Payment.objects.create(ride=ride, amount=ride.fare, currency="usd", stripe_checkout_session_id="cs_ride")

    send_webhook(api_client, paid_session(ride))

    assert Payment.objects.get(ride=ride).status == Payment.Status.REFUNDED
    stripe_refund.assert_called_once()


@pytest.mark.django_db
def test_payment_is_for_a_booking_or_a_ride_never_both(booking):
    ride = make_ride(booking)
    with pytest.raises(IntegrityError):
        Payment.objects.create(booking=booking, ride=ride, amount="1.00", currency="usd")


# --- Drivers -------------------------------------------------------------------


@pytest.mark.django_db
def test_drivers_see_paid_rides_waiting_for_a_driver(api_client, booking, driver, make_driver):
    waiting = make_ride(booking)
    make_ride(booking, status=Ride.Status.PENDING, pickup_at=local(booking.check_in, 12))  # unpaid
    make_ride(booking, status=Ride.Status.ACCEPTED, driver=make_driver(), pickup_at=local(booking.check_in, 13))
    make_ride(booking, pickup_at=timezone.now() + timedelta(minutes=30))  # too late to take
    api_client.force_authenticate(driver)

    response = api_client.get(f"{RIDES_URL}open/")

    assert response.status_code == 200
    assert [r["id"] for r in response.data["results"]] == [waiting.pk]
    assert response.data["results"][0]["notes"] == ""
    assert response.data["results"][0]["guest"]["name"]


@pytest.mark.django_db
def test_only_drivers_see_and_accept_open_rides(guest_client, booking, host, api_client):
    ride = make_ride(booking)
    assert guest_client.get(f"{RIDES_URL}open/").status_code == 403
    assert guest_client.post(f"{RIDES_URL}{ride.pk}/accept/").status_code == 403
    api_client.force_authenticate(host)
    assert api_client.get(f"{RIDES_URL}open/").status_code == 403


@pytest.mark.django_db
def test_driver_accepts_and_guest_sees_driver_and_car(api_client, guest_client, booking, driver):
    ride = make_ride(booking, passengers=2)
    api_client.force_authenticate(driver)

    response = api_client.post(f"{RIDES_URL}{ride.pk}/accept/")

    assert response.status_code == 200, response.data
    assert response.data["status"] == "accepted"
    guest_view = guest_client.get(f"{RIDES_URL}{ride.pk}/").data
    assert guest_view["driver"] == {
        "id": driver.pk,
        "name": "Joseph K.",
        "vehicle": {"make": "Toyota", "model": "Noah", "colour": "Silver", "plate": "KDM 1A", "seats": 6},
    }
    assert "email" not in json.dumps(guest_view["driver"])
    # The ride is now on the driver's own list, and gone from the open list.
    assert [r["id"] for r in api_client.get(RIDES_URL).data["results"]] == [ride.pk]
    assert api_client.get(f"{RIDES_URL}open/").data["results"] == []


@pytest.mark.django_db
def test_two_drivers_cannot_take_the_same_ride(api_client, booking, driver, make_driver):
    ride = make_ride(booking)
    api_client.force_authenticate(driver)
    assert api_client.post(f"{RIDES_URL}{ride.pk}/accept/").status_code == 200

    api_client.force_authenticate(make_driver())
    response = api_client.post(f"{RIDES_URL}{ride.pk}/accept/")

    assert response.status_code == 400
    assert "already been taken" in response.data["status"]
    ride.refresh_from_db()
    assert ride.driver == driver


@pytest.mark.django_db
@pytest.mark.parametrize(
    ("other_pickup", "clashes"),
    [
        ((10, 0), True),  # same time
        ((10, 50), True),  # during the first ride (44 minutes) plus the 15-minute break
        ((9, 20), True),  # ends (44 min) just before 10:00, without the break
        ((11, 0), False),  # 10:00 + 44 min + 15 min break = 10:59
        ((8, 45), False),  # 8:45 + 44 min = 9:29; plus break 9:44, before 10:00 minus break
    ],
)
def test_drivers_are_never_double_booked(api_client, booking, driver, other_pickup, clashes):
    make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver, pickup_at=local(booking.check_in, 10))
    other = make_ride(booking, pickup_at=local(booking.check_in, *other_pickup))
    api_client.force_authenticate(driver)

    response = api_client.post(f"{RIDES_URL}{other.pk}/accept/")

    assert response.status_code == (400 if clashes else 200), response.data


@pytest.mark.django_db
def test_driver_needs_enough_seats_and_an_active_car(api_client, booking, make_driver):
    ride = make_ride(booking, passengers=3)
    small = make_driver(seats=2)
    api_client.force_authenticate(small)
    assert "seats" in api_client.post(f"{RIDES_URL}{ride.pk}/accept/").data["passengers"]

    Vehicle.objects.filter(driver=small).update(seats=4, is_active=False)
    assert "vehicle" in api_client.post(f"{RIDES_URL}{ride.pk}/accept/").data


@pytest.mark.django_db
def test_driver_completes_a_ride_once_it_has_started(api_client, booking, driver, make_driver):
    ride = make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver)
    api_client.force_authenticate(driver)
    assert api_client.post(f"{RIDES_URL}{ride.pk}/complete/").status_code == 400  # not started

    Ride.objects.filter(pk=ride.pk).update(pickup_at=timezone.now() - timedelta(minutes=50))
    api_client.force_authenticate(make_driver())
    assert api_client.post(f"{RIDES_URL}{ride.pk}/complete/").status_code == 404  # not their ride

    api_client.force_authenticate(driver)
    response = api_client.post(f"{RIDES_URL}{ride.pk}/complete/")
    assert response.status_code == 200
    assert response.data["status"] == "completed"


# --- Demo isolation --------------------------------------------------------------


@pytest.mark.django_db
def test_demo_and_real_rides_never_mix(api_client, booking, driver, demo_guest, demo_host, make_property, make_driver):
    real_ride = make_ride(booking)
    demo_listing = make_property(
        host=demo_host, latitude=Decimal("-1.29"), longitude=Decimal("36.78"), timezone="Africa/Nairobi"
    )
    demo_ride = make_ride(make_booking(demo_guest, demo_listing), pickup_at=local(booking.check_in, 15))
    demo_driver = make_driver(email=DEMO_LOGINS["driver"])

    api_client.force_authenticate(demo_driver)
    assert [r["id"] for r in api_client.get(f"{RIDES_URL}open/").data["results"]] == [demo_ride.pk]
    assert api_client.post(f"{RIDES_URL}{real_ride.pk}/accept/").status_code == 400

    api_client.force_authenticate(driver)
    assert [r["id"] for r in api_client.get(f"{RIDES_URL}open/").data["results"]] == [real_ride.pk]
    assert api_client.post(f"{RIDES_URL}{demo_ride.pk}/accept/").status_code == 400


# --- Cancelling -------------------------------------------------------------------


@pytest.mark.django_db
def test_guest_cancels_a_paid_ride_and_is_refunded(guest_client, booking, stripe_refund):
    ride = paid(make_ride(booking))

    response = guest_client.post(f"{RIDES_URL}{ride.pk}/cancel/")

    assert response.status_code == 200
    assert (response.data["status"], response.data["cancel_reason"]) == ("cancelled", "guest")
    assert Payment.objects.get(ride=ride).status == Payment.Status.REFUNDED
    stripe_refund.assert_called_once_with(
        api_key="sk_test_dummy",
        payment_intent="pi_ride",
        idempotency_key=f"keyhouse-refund-payment-{Payment.objects.get(ride=ride).pk}",
    )


@pytest.mark.django_db
def test_no_cancelling_close_to_pickup(guest_client, booking, driver):
    ride = make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver, pickup_at=timezone.now() + timedelta(hours=1))

    response = guest_client.post(f"{RIDES_URL}{ride.pk}/cancel/")

    assert response.status_code == 400
    assert "2 hours before pickup" in response.data["status"]


@pytest.mark.django_db
def test_drivers_cannot_cancel_a_guests_ride(api_client, booking, driver):
    ride = make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver)
    api_client.force_authenticate(driver)

    assert api_client.post(f"{RIDES_URL}{ride.pk}/cancel/").status_code == 403


@pytest.mark.django_db
def test_a_failed_refund_leaves_the_ride_booked(guest_client, booking):
    ride = paid(make_ride(booking))

    with mock.patch("stripe.Refund.create", side_effect=stripe.APIConnectionError("down")):
        response = guest_client.post(f"{RIDES_URL}{ride.pk}/cancel/")

    assert response.status_code == 502
    ride.refresh_from_db()
    assert ride.status == Ride.Status.REQUESTED
    assert Payment.objects.get(ride=ride).status == Payment.Status.COMPLETED


@pytest.mark.django_db
def test_cancelling_the_stay_cancels_and_refunds_its_rides(guest_client, booking, driver, stripe_refund):
    accepted = paid(make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver))
    unpaid = make_ride(booking, status=Ride.Status.PENDING, pickup_at=local(booking.check_in, 18))
    done = make_ride(booking, status=Ride.Status.COMPLETED, driver=driver, pickup_at=local(booking.check_in, 8))

    assert guest_client.post(f"/api/bookings/{booking.pk}/cancel/").status_code == 200

    for ride in (accepted, unpaid):
        ride.refresh_from_db()
        assert (ride.status, ride.cancel_reason) == (Ride.Status.CANCELLED, Ride.CancelReason.STAY_CANCELLED)
    done.refresh_from_db()
    assert done.status == Ride.Status.COMPLETED
    assert Payment.objects.get(ride=accepted).status == Payment.Status.REFUNDED
    stripe_refund.assert_called_once()


# --- Lapsed rides -------------------------------------------------------------------


@pytest.mark.django_db
def test_lapsed_rides_show_as_cancelled_and_are_released(guest_client, booking, driver, stripe_refund):
    unpaid = make_ride(booking, status=Ride.Status.PENDING)
    Ride.objects.filter(pk=unpaid.pk).update(created_at=timezone.now() - timedelta(minutes=31))
    Payment.objects.create(ride=unpaid, amount=unpaid.fare, currency="usd", stripe_checkout_session_id="cs_unpaid")
    no_driver = paid(make_ride(booking, pickup_at=timezone.now() + timedelta(minutes=50)))
    taken = make_ride(
        booking, status=Ride.Status.ACCEPTED, driver=driver, pickup_at=timezone.now() + timedelta(minutes=50)
    )
    waiting = make_ride(booking)

    # Shown as cancelled straight away, before the clean-up has run.
    statuses = {r["id"]: (r["status"], r["cancel_reason"]) for r in guest_client.get(RIDES_URL).data["results"]}
    assert statuses[unpaid.pk] == ("cancelled", "unpaid")
    assert statuses[no_driver.pk] == ("cancelled", "no_driver")

    assert release_lapsed_rides() == 2
    assert release_lapsed_rides() == 0  # nothing left to do

    unpaid.refresh_from_db(), no_driver.refresh_from_db(), taken.refresh_from_db(), waiting.refresh_from_db()
    assert (unpaid.status, unpaid.cancel_reason) == (Ride.Status.CANCELLED, Ride.CancelReason.UNPAID)
    assert Payment.objects.get(ride=unpaid).status == Payment.Status.FAILED
    assert (no_driver.status, no_driver.cancel_reason) == (Ride.Status.CANCELLED, Ride.CancelReason.NO_DRIVER)
    assert Payment.objects.get(ride=no_driver).status == Payment.Status.REFUNDED
    assert taken.status == Ride.Status.ACCEPTED
    assert waiting.status == Ride.Status.REQUESTED
    stripe_refund.assert_called_once()


@pytest.mark.django_db
def test_a_failed_refund_is_retried_on_the_next_run(booking):
    ride = paid(make_ride(booking, pickup_at=timezone.now() + timedelta(minutes=50)))

    with mock.patch("stripe.Refund.create", side_effect=stripe.APIConnectionError("down")):
        assert release_lapsed_rides() == 0
    ride.refresh_from_db()
    assert ride.status == Ride.Status.REQUESTED

    with mock.patch("stripe.Refund.create"):
        assert release_lapsed_rides() == 1


# --- Scheduled tasks endpoint ---------------------------------------------------------


@pytest.mark.django_db
def test_scheduled_tasks_endpoint(api_client, settings, booking):
    url = "/api/tasks/run/"
    settings.CRON_SECRET = ""
    assert api_client.post(url).status_code == 404

    settings.CRON_SECRET = "s3cret-value"
    assert api_client.post(url).status_code == 403
    assert api_client.post(url, HTTP_AUTHORIZATION="Bearer wrong").status_code == 403

    lapsed = make_ride(booking, status=Ride.Status.PENDING)
    Ride.objects.filter(pk=lapsed.pk).update(created_at=timezone.now() - timedelta(hours=1))
    response = api_client.post(url, HTTP_AUTHORIZATION="Bearer s3cret-value")
    assert response.status_code == 200
    assert response.data == {"unpaid_bookings": 0, "lapsed_rides": 1, "expired_refresh_tokens": 0}


@pytest.mark.django_db
def test_scheduled_tasks_command(booking):
    out = io.StringIO()
    call_command("run_scheduled_tasks", stdout=out)
    assert "0 lapsed ride(s)" in out.getvalue()


# --- Address search and listing locations -----------------------------------------------


def nominatim_response(results):
    response = mock.MagicMock()
    response.__enter__.return_value = io.BytesIO(json.dumps(results).encode())
    return response


NOMINATIM_JKIA = [{"display_name": "JKIA Terminal 1A, Embakasi, Nairobi, Kenya", "lat": "-1.3192", "lon": "36.9275"}]


@pytest.mark.django_db
def test_place_search(guest_client, settings):
    settings.GEOCODER_URL = "https://geocoder.test/search"
    with mock.patch("urllib.request.urlopen", return_value=nominatim_response(NOMINATIM_JKIA)) as urlopen:
        response = guest_client.get("/api/places/", {"q": "JKIA", "near_latitude": "-1.29", "near_longitude": "36.78"})
        again = guest_client.get("/api/places/", {"q": "jkia ", "near_latitude": "-1.29", "near_longitude": "36.78"})

    assert response.status_code == 200
    assert response.data == [
        {"label": NOMINATIM_JKIA[0]["display_name"], "latitude": "-1.319200", "longitude": "36.927500"}
    ]
    assert again.data == response.data
    urlopen.assert_called_once()  # The repeat search came from the cache.
    request = urlopen.call_args.args[0]
    assert request.get_header("User-agent").startswith("Keyhouse/")
    assert "viewbox=35.78" in request.full_url


@pytest.mark.django_db
def test_place_search_when_unavailable(guest_client, settings):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/places/", {"q": "JKIA"}).status_code == 401
    assert guest_client.get("/api/places/", {"q": "JKIA"}).status_code == 503  # GEOCODER_URL is off in tests

    settings.GEOCODER_URL = "https://geocoder.test/search"
    with mock.patch("urllib.request.urlopen", side_effect=OSError("timed out")):
        assert guest_client.get("/api/places/", {"q": "JKIA"}).status_code == 503
    assert guest_client.get("/api/places/", {"q": "JK"}).status_code == 400  # too short


PHOTON_JKIA = {
    "features": [
        {
            "geometry": {"coordinates": [36.9275, -1.3192]},
            "properties": {"name": "JKIA", "street": "Airport South Road", "city": "Nairobi", "country": "Kenya"},
        },
        {
            "geometry": {"coordinates": [36.9276, -1.3193]},
            "properties": {"name": "JKIA", "street": "Airport South Road", "city": "Nairobi", "country": "Kenya"},
        },
        {"geometry": {"coordinates": []}, "properties": {"name": "No coordinates"}},
    ]
}


@pytest.mark.django_db
def test_place_search_falls_back_to_photon(guest_client, settings, caplog):
    import urllib.error

    settings.GEOCODER_URL = "https://geocoder.test/search"
    settings.GEOCODER_FALLBACK_URL = "https://photon.test/api/"
    refused = urllib.error.HTTPError(settings.GEOCODER_URL, 403, "Forbidden", {}, None)
    with mock.patch("urllib.request.urlopen", side_effect=[refused, nominatim_response(PHOTON_JKIA)]) as urlopen:
        response = guest_client.get("/api/places/", {"q": "JKIA", "near_latitude": "-1.29", "near_longitude": "36.78"})

    assert response.status_code == 200
    assert response.data == [
        {"label": "JKIA, Airport South Road, Nairobi, Kenya", "latitude": "-1.319200", "longitude": "36.927500"}
    ]
    photon = urlopen.call_args_list[1].args[0]
    assert photon.full_url.startswith("https://photon.test/api/?")
    assert "lat=-1.29" in photon.full_url and "lon=36.78" in photon.full_url
    assert "Nominatim failed: HTTP 403" in caplog.text

    # When both fail, search says it's unavailable.
    with mock.patch("urllib.request.urlopen", side_effect=[refused, OSError("timed out")]):
        assert guest_client.get("/api/places/", {"q": "Westlands"}).status_code == 503


@pytest.mark.django_db
def test_listings_are_located_from_their_address(api_client, host, settings):
    settings.GEOCODER_URL = "https://geocoder.test/search"
    api_client.force_authenticate(host)
    payload = {
        "title": "Flat",
        "description": "Nice",
        "address": "Argwings Kodhek Road",
        "city": "Nairobi",
        "country": "Kenya",
        "price_per_night": "80.00",
        "max_guests": 2,
        "timezone": "Africa/Nairobi",
    }
    found = [{"display_name": "Argwings Kodhek Road, Nairobi", "lat": "-1.2945", "lon": "36.784"}]
    with mock.patch("urllib.request.urlopen", return_value=nominatim_response(found)):
        response = api_client.post("/api/properties/", payload, format="json")

    assert response.status_code == 201, response.data
    assert (response.data["latitude"], response.data["longitude"]) == ("-1.294500", "36.784000")
    assert response.data["rides_available"] is True

    # Changing the address looks it up again; an address that can't be found clears the old spot.
    url = f"/api/properties/{response.data['id']}/"
    with mock.patch("urllib.request.urlopen", return_value=nominatim_response([])) as urlopen:
        assert api_client.patch(url, {"title": "Renamed"}, format="json").status_code == 200
        urlopen.assert_not_called()
        response = api_client.patch(url, {"address": "Nowhere Lane 99"}, format="json")
    assert response.data["latitude"] is None
    assert response.data["rides_available"] is False


@pytest.mark.django_db
def test_listing_time_zone_is_validated(api_client, make_property, host):
    listing = make_property()
    api_client.force_authenticate(host)

    response = api_client.patch(f"/api/properties/{listing.pk}/", {"timezone": "Mars/Olympus"}, format="json")
    assert response.status_code == 400
    response = api_client.patch(f"/api/properties/{listing.pk}/", {"timezone": "Europe/Lisbon"}, format="json")
    assert response.status_code == 200
    # Coordinates can't be set by hand.
    api_client.patch(f"/api/properties/{listing.pk}/", {"latitude": "1.0"}, format="json")
    assert Property.objects.get(pk=listing.pk).latitude is None


# --- Demo data -----------------------------------------------------------------------------


@pytest.mark.django_db
def test_seed_demo_adds_a_driver_and_locations_and_backfills_them():
    call_command("seed_demo", stdout=io.StringIO())
    driver = Vehicle.objects.get().driver
    assert driver.email == DEMO_LOGINS["driver"]
    assert driver.is_driver
    assert Property.objects.filter(latitude__isnull=True).count() == 0
    assert set(Property.objects.values_list("timezone", flat=True)) >= {"Asia/Tokyo", "Africa/Nairobi"}

    # A site seeded before rides existed: re-running fills in what's missing.
    driver.delete()
    Property.objects.update(latitude=None, longitude=None, timezone="")
    out = io.StringIO()
    call_command("seed_demo", stdout=out)
    assert "located 12 listings, added the demo driver" in out.getvalue()
    assert Vehicle.objects.count() == 1
    assert Property.objects.filter(timezone="").count() == 0


@pytest.mark.django_db
def test_demo_driver_login(api_client):
    call_command("seed_demo", stdout=io.StringIO())

    response = api_client.post("/api/auth/demo/", {"role": "driver"}, format="json")

    assert response.status_code == 200
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert api_client.get("/api/users/me/").data["role"] == "driver"
    assert api_client.get(f"{RIDES_URL}open/").status_code == 200


@pytest.mark.django_db
def test_drivers_cannot_sign_up(api_client):
    payload = {"email": "d@example.com", "password": "Tr1cky-Passw0rd!", "first_name": "D", "role": "driver"}
    assert api_client.post("/api/auth/register/", payload, format="json").status_code == 400


# --- Admin ---------------------------------------------------------------------------------


@pytest.mark.django_db
def test_only_drivers_can_have_a_vehicle(guest):
    from django.core.exceptions import ValidationError

    with pytest.raises(ValidationError):
        Vehicle(driver=guest, make="Mazda", model="Demio", colour="Red", plate="KAA 1", seats=4).full_clean()


@pytest.mark.django_db
def test_admin_pages_load(client, make_user, booking, driver):
    ride = make_ride(booking, status=Ride.Status.ACCEPTED, driver=driver)
    client.force_login(make_user(is_staff=True, is_superuser=True))
    # IDs aren't reset between tests on PostgreSQL and MySQL, so never assume one.
    for url in ("/admin/rides/ride/", "/admin/rides/vehicle/", f"/admin/rides/ride/{ride.pk}/change/"):
        assert client.get(url).status_code == 200, url
    assert client.get("/admin/rides/ride/add/").status_code == 403
