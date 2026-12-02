from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import PlaceSearchView, RideViewSet

app_name = "rides"

router = SimpleRouter()
router.register("rides", RideViewSet, basename="ride")

urlpatterns = [
    path("places/", PlaceSearchView.as_view(), name="place-search"),
    *router.urls,
]
