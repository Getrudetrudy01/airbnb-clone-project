import builtins
from datetime import timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone


class Vehicle(models.Model):
    """A Keyhouse driver's car. Each driver has one; staff add it in the admin."""

    driver = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="vehicle")
    make = models.CharField(max_length=50)
    model = models.CharField(max_length=50)
    colour = models.CharField(max_length=30)
    plate = models.CharField(max_length=20)
    seats = models.PositiveSmallIntegerField(
        default=4, help_text="Passenger seats.", validators=[MinValueValidator(1), MaxValueValidator(8)]
    )
    # Switch off to stop a driver taking new rides without deleting anything.
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(seats__gte=1), name="vehicle_seats_min_1")]

    def __str__(self):
        return f"{self.colour} {self.make} {self.model} ({self.plate})"

    def clean(self):
        if self.driver_id and not self.driver.is_driver:
            raise ValidationError({"driver": "Only users with the driver role can have a vehicle."})


def ride_payment_cutoff(now=None):
    """Unpaid rides created before this moment have run out of time to pay."""
    return (now or timezone.now()) - timedelta(minutes=settings.RIDE_PAYMENT_WINDOW_MINUTES)


def ride_assign_cutoff(now=None):
    """Paid rides picking up before this moment can no longer be given to a driver."""
    return (now or timezone.now()) + timedelta(hours=settings.RIDE_ASSIGN_DEADLINE_HOURS)


class RideQuerySet(models.QuerySet):
    def involving(self, user):
        """Rides the user booked as a guest or is driving."""
        return self.filter(Q(guest=user) | Q(driver=user))

    def open_for(self, driver):
        """Paid rides still waiting for a driver, that this driver may take.

        The shared demo driver only sees demo guests' rides, and real drivers never see them,
        so the public demo can't touch a real guest's ride.
        """
        from apps.users.demo import demo_email_q

        if not driver.is_driver:
            return self.none()
        rides = self.filter(status=Ride.Status.REQUESTED, driver__isnull=True, pickup_at__gt=ride_assign_cutoff())
        demo_guests = demo_email_q("guest__email")
        return rides.filter(demo_guests) if driver.is_demo else rides.exclude(demo_guests)


class Ride(models.Model):
    """A scheduled ride between a guest's stay and somewhere else, such as the airport."""

    class Direction(models.TextChoices):
        TO_STAY = "to_stay", "To the stay"
        FROM_STAY = "from_stay", "From the stay"

    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        REQUESTED = "requested", "Finding a driver"
        ACCEPTED = "accepted", "Driver assigned"
        COMPLETED = "completed", "Completed"
        CANCELLED = "cancelled", "Cancelled"

    class CancelReason(models.TextChoices):
        GUEST = "guest", "Cancelled by the guest"
        UNPAID = "unpaid", "Not paid in time"
        NO_DRIVER = "no_driver", "No driver was available"
        STAY_CANCELLED = "stay_cancelled", "The stay was cancelled"

    booking = models.ForeignKey("bookings.Booking", on_delete=models.CASCADE, related_name="rides")
    # The booking's guest, stored for simple filtering.
    guest = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="rides")
    # RESTRICT: a driver with rides can't be deleted on their own, but deleting the guest
    # (and so the ride) in the same operation still works.
    driver = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.RESTRICT, null=True, blank=True, related_name="drives"
    )
    direction = models.CharField(max_length=10, choices=Direction.choices)
    # The end of the ride that isn't the stay: an airport, a station, a restaurant.
    place_label = models.CharField(max_length=255)
    place_latitude = models.DecimalField(max_digits=9, decimal_places=6)
    place_longitude = models.DecimalField(max_digits=9, decimal_places=6)
    pickup_at = models.DateTimeField(db_index=True)
    passengers = models.PositiveSmallIntegerField(default=1)
    notes = models.CharField(max_length=300, blank=True, help_text="Flight number, luggage, where to meet.")
    # Stored rather than recomputed, so later fare changes don't alter booked rides.
    distance_km = models.DecimalField(max_digits=6, decimal_places=1)
    duration_minutes = models.PositiveSmallIntegerField()
    fare = models.DecimalField(max_digits=10, decimal_places=2)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    cancel_reason = models.CharField(max_length=20, choices=CancelReason.choices, blank=True)
    accepted_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = RideQuerySet.as_manager()

    class Meta:
        ordering = ["pickup_at"]
        constraints = [
            models.CheckConstraint(condition=Q(passengers__gte=1), name="ride_passengers_min_1"),
            models.CheckConstraint(condition=Q(fare__gt=0), name="ride_fare_positive"),
            models.CheckConstraint(
                condition=~Q(status__in=["accepted", "completed"]) | Q(driver__isnull=False),
                name="ride_assigned_has_driver",
            ),
        ]

    def __str__(self):
        return f"Ride #{self.pk} {self.get_direction_display().lower()} {self.booking.property} at {self.pickup_at}"

    # --- Where it goes --------------------------------------------------------

    def _stay_end(self):
        listing = self.booking.property
        return {
            "label": f"{listing.address}, {listing.city}",
            "latitude": listing.latitude,
            "longitude": listing.longitude,
        }

    def _place_end(self):
        return {"label": self.place_label, "latitude": self.place_latitude, "longitude": self.place_longitude}

    @builtins.property
    def pickup(self):
        return self._place_end() if self.direction == self.Direction.TO_STAY else self._stay_end()

    @builtins.property
    def dropoff(self):
        return self._stay_end() if self.direction == self.Direction.TO_STAY else self._place_end()

    @builtins.property
    def local_tz(self):
        """The stay's time zone, which pickup times are shown in."""
        return ZoneInfo(self.booking.property.timezone or "UTC")

    @builtins.property
    def ends_at(self):
        return self.pickup_at + timedelta(minutes=self.duration_minutes)

    # --- State ------------------------------------------------------------------

    @builtins.property
    def effective_status(self):
        """The status people should see, whether or not the scheduled clean-up has run yet."""
        return self.Status.CANCELLED if self.lapsed_reason else self.status

    @builtins.property
    def effective_cancel_reason(self):
        return self.lapsed_reason or self.cancel_reason

    @builtins.property
    def lapsed_reason(self):
        return self.lapsed_reason_at()

    def lapsed_reason_at(self, now=None):
        """Why a ride has quietly stopped happening, if it has: unpaid in time, or no driver took it."""
        if self.status == self.Status.PENDING and self.created_at < ride_payment_cutoff(now):
            return self.CancelReason.UNPAID
        if self.status in (self.Status.PENDING, self.Status.REQUESTED) and self.pickup_at <= ride_assign_cutoff(now):
            return self.CancelReason.NO_DRIVER
        return ""

    @builtins.property
    def cancel_deadline(self):
        return self.pickup_at - timedelta(hours=settings.RIDE_CANCEL_CUTOFF_HOURS)
