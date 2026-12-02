from rest_framework import serializers

from .models import Payment


class PaymentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Payment
        fields = ["id", "booking", "ride", "amount", "currency", "payment_method", "status", "created_at", "updated_at"]
        read_only_fields = fields


class CheckoutSerializer(serializers.Serializer):
    """Pay for a booking or for a ride: send exactly one of the two."""

    booking = serializers.IntegerField(required=False)
    ride = serializers.IntegerField(required=False)

    def validate(self, attrs):
        if ("booking" in attrs) == ("ride" in attrs):
            raise serializers.ValidationError("Send either a booking or a ride.")
        return attrs
