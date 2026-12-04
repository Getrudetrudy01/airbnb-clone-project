from django.utils import timezone
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken


def delete_expired_refresh_tokens():
    """Forget refresh tokens past their expiry, and with them their revocations.

    Every login and refresh records a token, so the table grows; expired ones are useless.
    """
    _, deleted = OutstandingToken.objects.filter(expires_at__lte=timezone.now()).delete()
    return deleted.get(OutstandingToken._meta.label, 0)  # Not counting the revocations deleted with them.
