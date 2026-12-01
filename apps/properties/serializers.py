from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.users.serializers import PublicUserSerializer

from .models import Property, PropertyImage
from .photos import photo_urls

MAX_IMAGE_SIZE = 5 * 1024 * 1024


class PhotoCreditSerializer(serializers.Serializer):
    author = serializers.CharField()
    license = serializers.CharField()
    license_url = serializers.URLField()
    source_url = serializers.URLField()


class PropertyImageSerializer(serializers.ModelSerializer):
    # Uploads must include a file, even though demo photos (static_path) have none.
    # In responses this is the full-size URL, for uploaded and demo photos alike.
    image = serializers.ImageField()
    thumbnail = serializers.SerializerMethodField()
    credit = serializers.SerializerMethodField()

    class Meta:
        model = PropertyImage
        fields = ["id", "image", "thumbnail", "caption", "credit", "created_at"]
        read_only_fields = ["id", "created_at"]

    def validate_image(self, image):
        if image.size > MAX_IMAGE_SIZE:
            raise serializers.ValidationError(f"Images must be {MAX_IMAGE_SIZE // (1024 * 1024)} MB or smaller.")
        return image

    def _urls(self, obj):
        return photo_urls(obj, self.context.get("request"))

    def to_representation(self, instance):
        data = super().to_representation(instance)
        data["image"] = self._urls(instance)["image"]
        return data

    def get_thumbnail(self, obj) -> str | None:
        """A smaller copy for listing cards (the same file for uploaded photos)."""
        return self._urls(obj)["thumbnail"]

    @extend_schema_field(PhotoCreditSerializer(allow_null=True))
    def get_credit(self, obj):
        """Author and licence, for openly licensed demo photos that require attribution."""
        return self._urls(obj)["credit"]


class PropertySerializer(serializers.ModelSerializer):
    host = PublicUserSerializer(read_only=True)
    images = PropertyImageSerializer(many=True, read_only=True)
    # Filled in by the view's queryset annotation; absent right after create/update.
    average_rating = serializers.SerializerMethodField()
    review_count = serializers.SerializerMethodField()

    class Meta:
        model = Property
        fields = [
            "id",
            "host",
            "title",
            "description",
            "address",
            "city",
            "country",
            "price_per_night",
            "max_guests",
            "images",
            "average_rating",
            "review_count",
            "created_at",
            "updated_at",
        ]
        read_only_fields = ["id", "host", "images", "created_at", "updated_at"]

    def get_average_rating(self, obj) -> float | None:
        value = getattr(obj, "average_rating", None)
        return round(value, 2) if value is not None else None

    def get_review_count(self, obj) -> int:
        return getattr(obj, "review_count", 0)
