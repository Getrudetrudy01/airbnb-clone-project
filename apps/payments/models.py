from django.db import models
from django.db.models import Q


class Payment(models.Model):
    """A payment for a booking or a ride. Card details never touch our server; Stripe holds them."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        COMPLETED = "completed", "Completed"
        FAILED = "failed", "Failed"
        REFUNDED = "refunded", "Refunded"

    # Exactly one of these is set.
    booking = models.OneToOneField(
        "bookings.Booking", on_delete=models.CASCADE, related_name="payment", null=True, blank=True
    )
    ride = models.OneToOneField("rides.Ride", on_delete=models.CASCADE, related_name="payment", null=True, blank=True)
    amount = models.DecimalField(max_digits=10, decimal_places=2)
    currency = models.CharField(max_length=3)
    payment_method = models.CharField(max_length=30, default="card")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING, db_index=True)
    stripe_checkout_session_id = models.CharField(max_length=255, unique=True, null=True, blank=True)
    stripe_payment_intent_id = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(booking__isnull=False, ride__isnull=True) | Q(booking__isnull=True, ride__isnull=False),
                name="payment_for_booking_or_ride",
            ),
        ]

    def __str__(self):
        target = f"booking #{self.booking_id}" if self.booking_id else f"ride #{self.ride_id}"
        return f"{self.amount} {self.currency.upper()} for {target} ({self.status})"
