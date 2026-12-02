from django.conf import settings
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from drf_spectacular.utils import extend_schema
from rest_framework import mixins, permissions, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException
from rest_framework.response import Response
from rest_framework.views import APIView

from . import geocoding, services
from .models import Ride
from .serializers import (
    PlaceSearchSerializer,
    PlaceSerializer,
    QuoteRequestSerializer,
    QuoteSerializer,
    RideSerializer,
)


class IsDriver(permissions.BasePermission):
    message = "Only Keyhouse drivers can do this."

    def has_permission(self, request, view):
        return request.user.is_authenticated and request.user.is_driver


class AddressSearchUnavailable(APIException):
    status_code = 503
    default_detail = "Address search isn't available right now."


class RideViewSet(mixins.CreateModelMixin, mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    """Rides to and from a stay.

    Guests book rides for their confirmed stays and pay for them through
    /api/payments/checkout/ with `{"ride": id}`. Drivers see paid rides waiting for a
    driver at /api/rides/open/, accept them, and mark them completed.
    """

    serializer_class = RideSerializer
    permission_classes = [permissions.IsAuthenticated]
    filter_backends = [DjangoFilterBackend]
    filterset_fields = ["booking", "status"]

    def _rides(self):
        return Ride.objects.select_related("booking__property", "guest", "driver__vehicle", "payment")

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # API schema generation has no real user.
            return Ride.objects.none()
        return self._rides().involving(self.request.user)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        """Cancel your ride, up to RIDE_CANCEL_CUTOFF_HOURS before pickup. Paid rides are refunded in full."""
        ride = services.cancel_ride(ride_id=self.get_object().pk, user=request.user)
        return Response(self.get_serializer(self._rides().get(pk=ride.pk)).data)

    @action(detail=False, methods=["get"], permission_classes=[IsDriver], filter_backends=[])
    def open(self, request):
        """Paid rides waiting for a driver, soonest first."""
        rides = self._rides().open_for(request.user).order_by("pickup_at")
        page = self.paginate_queryset(rides)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)

    @action(detail=True, methods=["post"], permission_classes=[IsDriver])
    def accept(self, request, pk=None):
        """Take a waiting ride. Fails if another driver got there first or you're busy then."""
        # Any ride id: the service says "already taken" rather than a bare 404.
        ride = get_object_or_404(Ride, pk=pk)
        services.accept_ride(ride_id=ride.pk, driver=request.user)
        return Response(self.get_serializer(self._rides().get(pk=ride.pk)).data)

    @action(detail=True, methods=["post"], permission_classes=[IsDriver])
    def complete(self, request, pk=None):
        """Mark one of your rides as done, once it has started."""
        ride = services.complete_ride(ride_id=self.get_object().pk, driver=request.user)
        return Response(self.get_serializer(self._rides().get(pk=ride.pk)).data)

    @extend_schema(request=QuoteRequestSerializer, responses=QuoteSerializer)
    @action(detail=False, methods=["post"], serializer_class=QuoteRequestSerializer)
    def quote(self, request):
        """The fare, distance and journey time for a ride between a stay and a place."""
        serializer = QuoteRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        place = serializer.validated_data["place"]
        result = services.quote_for(
            booking=serializer.validated_data["booking"],
            user=request.user,
            latitude=place["latitude"],
            longitude=place["longitude"],
        )
        data = {**vars(result), "currency": settings.PAYMENTS_CURRENCY}
        return Response(QuoteSerializer(data).data)


class PlaceSearchView(APIView):
    """Find an address or landmark ("JKIA Terminal 1A", "Lisbon airport") for a ride.

    Search when the guest submits, not on every keystroke: OpenStreetMap's free service
    doesn't allow search-as-you-type. Pass the stay's coordinates as near_latitude and
    near_longitude to prefer nearby results.
    """

    permission_classes = [permissions.IsAuthenticated]
    throttle_scope = "geocode"

    @extend_schema(parameters=[PlaceSearchSerializer], responses=PlaceSerializer(many=True))
    def get(self, request):
        params = PlaceSearchSerializer(data=request.query_params)
        params.is_valid(raise_exception=True)
        data = params.validated_data
        near = (
            (data["near_latitude"], data["near_longitude"])
            if "near_latitude" in data and "near_longitude" in data
            else None
        )
        try:
            places = geocoding.search(data["q"], near=near)
        except geocoding.GeocodingUnavailable as exc:
            raise AddressSearchUnavailable(str(exc)) from exc
        return Response(PlaceSerializer(places, many=True).data, status=status.HTTP_200_OK)
