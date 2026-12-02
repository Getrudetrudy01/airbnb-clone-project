from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Property(models.Model):
    host = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="properties")
    title = models.CharField(max_length=200)
    description = models.TextField()
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=100, db_index=True)
    country = models.CharField(max_length=100, db_index=True)
    price_per_night = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(1)])
    max_guests = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1)])
    # Where the place is, for rides. Looked up from the address when it's saved (see
    # apps/rides/geocoding.py); empty if the lookup found nothing.
    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    # The place's IANA time zone, e.g. "Africa/Nairobi". Ride pickup times are local to it.
    timezone = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "properties"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=models.Q(price_per_night__gt=0), name="property_price_positive"),
            models.CheckConstraint(condition=models.Q(max_guests__gte=1), name="property_max_guests_min_1"),
        ]

    def __str__(self):
        return self.title

    @property
    def has_location(self):
        return self.latitude is not None and self.longitude is not None

    @property
    def rides_available(self):
        """Rides need to know where the place is and what time it is there."""
        return self.has_location and bool(self.timezone)


class PropertyImage(models.Model):
    property = models.ForeignKey(Property, on_delete=models.CASCADE, related_name="images")
    # A photo a host uploaded...
    image = models.ImageField(upload_to="properties/%Y/%m/", blank=True)
    # ...or one of the demo photos that ship with the app as static files (see demo_photos.py),
    # e.g. "properties/demo/kyoto-1.jpg". Free hosting wipes uploaded files on every restart;
    # static files are part of the build, so the demo listings never lose their photos.
    static_path = models.CharField(max_length=200, blank=True)
    caption = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["created_at", "id"]
        constraints = [
            models.CheckConstraint(
                condition=(
                    (models.Q(image="") & ~models.Q(static_path="")) | (~models.Q(image="") & models.Q(static_path=""))
                ),
                name="property_image_has_one_source",
            ),
        ]

    def __str__(self):
        return f"Image for {self.property}"
