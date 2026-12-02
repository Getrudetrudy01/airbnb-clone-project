"""Shared demo accounts, created by `manage.py seed_demo` for portfolio and review sites."""

DEMO_DOMAIN = "demo.keyhouse.test"
DEMO_PASSWORD = "Keyhouse-demo-2026"

# The accounts the "Try the demo" buttons log in as.
DEMO_LOGINS = {
    "guest": f"guest@{DEMO_DOMAIN}",
    "host": f"amara@{DEMO_DOMAIN}",
    "driver": f"driver@{DEMO_DOMAIN}",
}

DEMO_READ_ONLY_MESSAGE = (
    "The demo accounts are shared, so editing listings, photos, reviews and profiles is turned off. "
    "Create your own account to try it."
)

DEMO_LISTINGS_ONLY_MESSAGE = (
    "Demo accounts can only book the demo listings. Create your own account to book this place."
)


def is_demo_email(email):
    return email.lower().endswith(f"@{DEMO_DOMAIN}")


def demo_email_q(field="email"):
    """Filter matching demo accounts, e.g. demo_email_q("guest__email") on bookings."""
    from django.db.models import Q

    return Q(**{f"{field}__iendswith": f"@{DEMO_DOMAIN}"})
