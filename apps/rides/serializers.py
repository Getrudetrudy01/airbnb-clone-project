from django.conf import settings
from django.utils.dateparse import parse_datetime
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.bookings.models import Booking
from apps.users.serializers import PublicUserSerializer

from . import services
from .models import Ride, Vehicle


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField()
    latitude = serializers.DecimalField(max_digits=9, decimal_places=6)
    longitude = serializers.DecimalField(max_digits=9, decimal_places=6)


class VehicleSerializer(serializers.ModelSerializer):
    class Meta:
        model = Vehicle
        fields = ["make", "model", "colour", "plate", "seats"]
        read_only_fields = fields


class DriverSerializer(PublicUserSerializer):
    """The driver's first name and car: what a guest needs to find them at pickup."""

    vehicle = VehicleSerializer(read_only=True)

    class Meta(PublicUserSerializer.Meta):
        fields = ["id", "name", "vehicle"]
        read_only_fields = fields


@extend_schema_field({"type": "string", "format": "date-time", "example": "2026-12-07T14:30:00+03:00"})
class LocalDateTimeField(serializers.Field):
    """A pickup time. In: an ISO date-time, read as the stay's local time when it has no offset.
    Out: the time with the stay's UTC offset, e.g. "2026-12-07T14:30:00+03:00"."""

    def to_internal_value(self, data):
        value = parse_datetime(str(data)) if data else None
        if value is None:
            raise serializers.ValidationError("Enter a date and time, e.g. 2026-12-07T14:30.")
        # With source="*", the parsed value is merged into the validated data under this key.
        return {"pickup_at": value}

    def to_representation(self, ride):
        return ride.pickup_at.astimezone(ride.local_tz).isoformat()


class RideStaySerializer(serializers.Serializer):
    booking = serializers.IntegerField(source="pk")
    property = serializers.IntegerField(source="property.pk")
    title = serializers.CharField(source="property.title")
    check_in = serializers.DateField()
    check_out = serializers.DateField()


class RideSerializer(serializers.ModelSerializer):
    # Write-only inputs.
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all(), write_only=True)
    place = PlaceSerializer(write_only=True, help_text="The other end of the ride, from /api/places/.")

    # Read-only outputs.
    stay = RideStaySerializer(source="booking", read_only=True)
    pickup = PlaceSerializer(read_only=True)
    dropoff = PlaceSerializer(read_only=True)
    pickup_at = LocalDateTimeField(source="*")
    timezone = serializers.CharField(source="booking.property.timezone", read_only=True)
    guest = PublicUserSerializer(read_only=True)
    driver = DriverSerializer(read_only=True)
    status = serializers.SerializerMethodField()
    cancel_reason = serializers.SerializerMethodField()
    cancel_deadline = serializers.DateTimeField(read_only=True)
    currency = serializers.SerializerMethodField()
    paid = serializers.SerializerMethodField()

    class Meta:
        model = Ride
        fields = [
            "id",
            "booking",
            "place",
            "stay",
            "direction",
            "pickup",
            "dropoff",
            "pickup_at",
            "timezone",
            "passengers",
            "notes",
            "distance_km",
            "duration_minutes",
            "fare",
            "currency",
            "paid",
            "status",
            "cancel_reason",
            "cancel_deadline",
            "guest",
            "driver",
            "created_at",
        ]
        read_only_fields = ["id", "distance_km", "duration_minutes", "fare", "created_at"]

    @extend_schema_field(serializers.ChoiceField(choices=Ride.Status.choices))
    def get_status(self, ride):
        """Unpaid or unaccepted rides past their deadlines show as cancelled even before clean-up runs."""
        return ride.effective_status

    @extend_schema_field(serializers.ChoiceField(choices=Ride.CancelReason.choices, allow_blank=True))
    def get_cancel_reason(self, ride):
        return ride.effective_cancel_reason

    def get_currency(self, ride) -> str:
        return settings.PAYMENTS_CURRENCY

    def get_paid(self, ride) -> bool:
        payment = getattr(ride, "payment", None)
        return payment is not None and payment.status == payment.Status.COMPLETED

    def validate_passengers(self, value):
        if value < 1:
            raise serializers.ValidationError("At least one passenger is required.")
        return value

    def create(self, validated_data):
        place = validated_data["place"]
        return services.create_ride(
            user=self.context["request"].user,
            booking_id=validated_data["booking"].pk,
            direction=validated_data["direction"],
            place_label=place["label"],
            latitude=place["latitude"],
            longitude=place["longitude"],
            pickup_at=validated_data["pickup_at"],
            passengers=validated_data.get("passengers", 1),
            notes=validated_data.get("notes", ""),
        )


class QuoteRequestSerializer(serializers.Serializer):
    booking = serializers.PrimaryKeyRelatedField(queryset=Booking.objects.all())
    place = PlaceSerializer()


class QuoteSerializer(serializers.Serializer):
    distance_km = serializers.DecimalField(max_digits=6, decimal_places=1)
    duration_minutes = serializers.IntegerField()
    fare = serializers.DecimalField(max_digits=10, decimal_places=2)
    currency = serializers.CharField()


class PlaceSearchSerializer(serializers.Serializer):
    q = serializers.CharField(min_length=3, max_length=200)
    near_latitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
    near_longitude = serializers.DecimalField(max_digits=9, decimal_places=6, required=False)
