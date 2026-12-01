"""URLs for listing photos, whether uploaded by a host or shipped with the app."""

from django.templatetags.static import static

from .demo_photos import DEMO_PHOTO_CREDITS


def _card_variant(static_path):
    """properties/demo/kyoto-1.jpg -> properties/demo/kyoto-1.card.jpg (a smaller copy for cards)."""
    stem, dot, ext = static_path.rpartition(".")
    return f"{stem}.card.{ext}" if dot else static_path


def _absolute(request, url):
    return request.build_absolute_uri(url) if request else url


def photo_urls(photo, request=None):
    """The full-size URL, a smaller one for listing cards, and the credit for a demo photo."""
    if photo.static_path:
        return {
            "image": _absolute(request, static(photo.static_path)),
            "thumbnail": _absolute(request, static(_card_variant(photo.static_path))),
            "credit": DEMO_PHOTO_CREDITS.get(photo.static_path),
        }
    url = _absolute(request, photo.image.url) if photo.image else None
    return {"image": url, "thumbnail": url, "credit": None}
