import logging

import stripe
from django.conf import settings
from django.db.models import Q
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import permissions, serializers, status, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.bookings.models import Booking

from . import services
from .models import Payment
from .serializers import CheckoutSerializer, PaymentSerializer

logger = logging.getLogger(__name__)


class PaymentViewSet(viewsets.ReadOnlyModelViewSet):
    """Payments for bookings the user made as a guest or received as a host, and for the user's rides."""

    serializer_class = PaymentSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # API schema generation has no real user.
            return Payment.objects.none()
        bookings = Booking.objects.visible_to(self.request.user)
        return Payment.objects.filter(Q(booking__in=bookings) | Q(ride__guest=self.request.user))


class CheckoutView(APIView):
    """Start paying for a booking or a ride. Redirect the guest to the returned checkout_url."""

    permission_classes = [permissions.IsAuthenticated]
    serializer_class = CheckoutSerializer

    @extend_schema(
        request=CheckoutSerializer,
        responses={201: inline_serializer("CheckoutResponse", {"checkout_url": serializers.URLField()})},
    )
    def post(self, request):
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        data = serializer.validated_data
        url = services.start_checkout(user=request.user, booking_id=data.get("booking"), ride_id=data.get("ride"))
        return Response({"checkout_url": url}, status=status.HTTP_201_CREATED)


class StripeWebhookView(APIView):
    """Receives events from Stripe. Authenticated by the Stripe-Signature header, not a user."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = []  # Stripe may send bursts of events; the signature check protects this endpoint.

    @extend_schema(exclude=True)
    def post(self, request):
        if not settings.STRIPE_WEBHOOK_SECRET:
            raise services.PaymentsNotConfigured()
        try:
            event = stripe.Webhook.construct_event(
                request.body,
                request.META.get("HTTP_STRIPE_SIGNATURE"),
                settings.STRIPE_WEBHOOK_SECRET,
            )
        except (ValueError, stripe.SignatureVerificationError):
            logger.warning("Rejected Stripe webhook with invalid payload or signature")
            return Response({"detail": "Invalid signature."}, status=status.HTTP_400_BAD_REQUEST)

        # StripeObject isn't a dict (no .get); work with plain data from here on.
        services.handle_event(event.to_dict())
        return Response({"received": True})
