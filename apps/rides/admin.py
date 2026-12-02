from django.contrib import admin

from .models import Ride, Vehicle


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ["driver", "make", "model", "colour", "plate", "seats", "is_active"]
    list_filter = ["is_active"]
    search_fields = ["driver__email", "plate"]
    raw_id_fields = ["driver"]


@admin.register(Ride)
class RideAdmin(admin.ModelAdmin):
    list_display = ["id", "booking", "guest", "direction", "pickup_at", "status", "driver", "fare"]
    # A date filter rather than date_hierarchy: on MySQL, date_hierarchy over a date-time
    # needs the server's time zone tables, which most installs don't load.
    list_filter = ["status", "direction", "pickup_at"]
    search_fields = ["guest__email", "driver__email", "place_label"]
    raw_id_fields = ["booking", "guest", "driver"]
    # Rides change through the app (payments, accepts, cancellations with refunds),
    # so the admin shows them rather than editing them.
    readonly_fields = [f.name for f in Ride._meta.fields]

    def has_add_permission(self, request):
        return False
