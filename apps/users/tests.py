import pytest
from django.contrib.auth import get_user_model

User = get_user_model()


@pytest.mark.django_db
def test_create_user_defaults_to_guest():
    user = User.objects.create_user(email="Guest@Example.com", password="s3cret-pass")
    assert user.email == "guest@example.com"
    assert user.role == User.Role.GUEST
    assert user.check_password("s3cret-pass")
    assert not user.is_staff


@pytest.mark.django_db
def test_create_user_requires_email():
    with pytest.raises(ValueError):
        User.objects.create_user(email="", password="x")


@pytest.mark.django_db
def test_create_superuser_is_admin():
    admin = User.objects.create_superuser(email="admin@example.com", password="s3cret-pass")
    assert admin.is_staff and admin.is_superuser
    assert admin.role == User.Role.ADMIN


# --- API -------------------------------------------------------------------

REGISTER_URL = "/api/auth/register/"
LOGIN_URL = "/api/auth/login/"
REFRESH_URL = "/api/auth/refresh/"
LOGOUT_URL = "/api/auth/logout/"
REFRESH_COOKIE = "keyhouse_refresh"
ME_URL = "/api/users/me/"

STRONG_PASSWORD = "Tr1cky-Passw0rd!"


@pytest.fixture
def user():
    return User.objects.create_user(email="jane@example.com", password=STRONG_PASSWORD, first_name="Jane")


def login(client, email, password=STRONG_PASSWORD):
    return client.post(LOGIN_URL, {"email": email, "password": password}, format="json")


@pytest.mark.django_db
def test_register_creates_guest_by_default(api_client):
    response = api_client.post(REGISTER_URL, {"email": "new@example.com", "password": STRONG_PASSWORD}, format="json")
    assert response.status_code == 201
    assert response.data["role"] == "guest"
    assert "password" not in response.data
    assert User.objects.get(email="new@example.com").check_password(STRONG_PASSWORD)


@pytest.mark.django_db
def test_register_as_host(api_client):
    payload = {"email": "host@example.com", "password": STRONG_PASSWORD, "role": "host"}
    response = api_client.post(REGISTER_URL, payload, format="json")
    assert response.status_code == 201
    assert response.data["role"] == "host"


@pytest.mark.django_db
def test_register_cannot_create_admin(api_client):
    payload = {"email": "sneaky@example.com", "password": STRONG_PASSWORD, "role": "admin"}
    response = api_client.post(REGISTER_URL, payload, format="json")
    assert response.status_code == 400
    assert not User.objects.filter(email="sneaky@example.com").exists()


@pytest.mark.django_db
def test_register_rejects_weak_password(api_client):
    response = api_client.post(REGISTER_URL, {"email": "weak@example.com", "password": "123"}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_register_rejects_duplicate_email(api_client, user):
    response = api_client.post(REGISTER_URL, {"email": user.email, "password": STRONG_PASSWORD}, format="json")
    assert response.status_code == 400


@pytest.mark.django_db
def test_login_returns_access_token_and_sets_refresh_cookie(api_client, user):
    response = login(api_client, user.email)
    assert response.status_code == 200
    assert set(response.data) == {"access"}  # The refresh token never reaches the page's scripts.
    cookie = response.cookies[REFRESH_COOKIE]
    assert cookie.value
    assert cookie["httponly"] is True
    assert cookie["samesite"] == "Strict"
    assert cookie["path"] == "/api/auth/"
    assert cookie["max-age"] == 7 * 24 * 3600


@pytest.mark.django_db
def test_refresh_cookie_is_secure_outside_development(api_client, user, settings):
    settings.REFRESH_COOKIE_SECURE = True
    assert login(api_client, user.email).cookies[REFRESH_COOKIE]["secure"] is True


@pytest.mark.django_db
def test_login_wrong_password(api_client, user):
    response = login(api_client, user.email, password="wrong")
    assert response.status_code == 401


@pytest.mark.django_db
def test_refresh_uses_the_cookie_and_rotates_it(api_client, user):
    first = login(api_client, user.email).cookies[REFRESH_COOKIE].value

    response = api_client.post(REFRESH_URL)  # The test client sends the cookie it was given.

    assert response.status_code == 200
    assert set(response.data) == {"access"}
    second = response.cookies[REFRESH_COOKIE].value
    assert second != first
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    assert api_client.get(ME_URL).status_code == 200

    # The old refresh token was revoked when it was used, so a stolen copy is worthless.
    api_client.cookies[REFRESH_COOKIE] = first
    stale = api_client.post(REFRESH_URL)
    assert stale.status_code == 401
    assert stale.cookies[REFRESH_COOKIE].value == ""  # The browser is told to drop it.


@pytest.mark.django_db
def test_refresh_ignores_tokens_in_the_body(api_client, user):
    from rest_framework.test import APIClient

    refresh = login(api_client, user.email).cookies[REFRESH_COOKIE].value
    response = APIClient().post(REFRESH_URL, {"refresh": refresh}, format="json")
    assert response.status_code == 401
    assert response.data == {"detail": "You're not logged in."}


@pytest.mark.django_db
def test_refresh_rejects_deactivated_accounts(api_client, user):
    login(api_client, user.email)
    user.is_active = False
    user.save()
    assert api_client.post(REFRESH_URL).status_code == 401


@pytest.mark.django_db
def test_logout_revokes_the_refresh_token(api_client, user):
    token = login(api_client, user.email).cookies[REFRESH_COOKIE].value

    response = api_client.post(LOGOUT_URL)

    assert response.status_code == 204
    assert response.cookies[REFRESH_COOKIE].value == ""
    api_client.cookies[REFRESH_COOKIE] = token  # Even if the cookie had been copied first,
    assert api_client.post(REFRESH_URL).status_code == 401  # it no longer works.
    assert api_client.post(LOGOUT_URL).status_code == 204  # Logging out twice is harmless.


@pytest.mark.django_db
def test_expired_refresh_tokens_are_cleaned_up(api_client, user):
    from datetime import timedelta

    from django.utils import timezone
    from rest_framework_simplejwt.token_blacklist.models import OutstandingToken

    from apps.tasks import run_scheduled_tasks

    login(api_client, user.email)
    api_client.post(REFRESH_URL)  # Rotating revokes the first token: two recorded, one revoked.
    OutstandingToken.objects.filter(user=user).update(expires_at=timezone.now() - timedelta(seconds=1))
    login(api_client, user.email)  # Still valid, so kept.

    assert run_scheduled_tasks()["expired_refresh_tokens"] == 2
    assert OutstandingToken.objects.filter(user=user).count() == 1


@pytest.mark.django_db
def test_me_requires_auth(api_client):
    assert api_client.get(ME_URL).status_code == 401


@pytest.mark.django_db
def test_me_returns_profile(api_client, user):
    token = login(api_client, user.email).data["access"]
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    response = api_client.get(ME_URL)
    assert response.status_code == 200
    assert response.data["email"] == user.email


@pytest.mark.django_db
def test_me_update_ignores_read_only_fields(api_client, user):
    api_client.force_authenticate(user)
    response = api_client.patch(ME_URL, {"first_name": "Janet", "role": "admin", "email": "x@x.com"}, format="json")
    assert response.status_code == 200
    user.refresh_from_db()
    assert user.first_name == "Janet"
    assert user.role == User.Role.GUEST
    assert user.email == "jane@example.com"


@pytest.mark.django_db
def test_login_is_rate_limited(api_client, user):
    statuses = [login(api_client, user.email, password="wrong").status_code for _ in range(11)]
    assert statuses[-1] == 429


# --- Email case-insensitivity ---------------------------------------------


@pytest.mark.django_db
def test_register_lowercases_email(api_client):
    response = api_client.post(REGISTER_URL, {"email": "Mixed@Example.COM", "password": STRONG_PASSWORD}, format="json")
    assert response.status_code == 201
    assert response.data["email"] == "mixed@example.com"


@pytest.mark.django_db
def test_register_rejects_duplicate_email_in_other_case(api_client, user):
    response = api_client.post(REGISTER_URL, {"email": "JANE@example.com", "password": STRONG_PASSWORD}, format="json")
    assert response.status_code == 400
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_login_is_case_insensitive(api_client, user):
    assert login(api_client, "Jane@Example.com").status_code == 200


# --- ensure_superuser ------------------------------------------------------


@pytest.mark.django_db
def test_ensure_superuser_creates_admin_once(monkeypatch):
    from django.core.management import call_command

    monkeypatch.setenv("DJANGO_SUPERUSER_EMAIL", "Admin@Example.com")
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "first-password-123")
    call_command("ensure_superuser")
    admin = User.objects.get(email="admin@example.com")
    assert admin.is_superuser

    # Running again (every deploy) must not reset a password changed since.
    monkeypatch.setenv("DJANGO_SUPERUSER_PASSWORD", "second-password-456")
    call_command("ensure_superuser")
    admin.refresh_from_db()
    assert admin.check_password("first-password-123")
    assert User.objects.count() == 1


@pytest.mark.django_db
def test_ensure_superuser_skips_without_variables(monkeypatch):
    from django.core.management import call_command

    monkeypatch.delenv("DJANGO_SUPERUSER_EMAIL", raising=False)
    monkeypatch.delenv("DJANGO_SUPERUSER_PASSWORD", raising=False)
    call_command("ensure_superuser")
    assert not User.objects.exists()


# --- Demo login --------------------------------------------------------------

DEMO_URL = "/api/auth/demo/"


@pytest.fixture
def demo_accounts():
    from apps.users.demo import DEMO_LOGINS

    guest = User.objects.create_user(email=DEMO_LOGINS["guest"], password="x-demo-pass-1", first_name="Sam")
    host = User.objects.create_user(email=DEMO_LOGINS["host"], password="x-demo-pass-1", role=User.Role.HOST)
    return guest, host


@pytest.mark.django_db
def test_demo_unavailable_without_demo_data(api_client):
    assert api_client.get(DEMO_URL).data == {"available": False}
    assert api_client.post(DEMO_URL, {"role": "guest"}, format="json").status_code == 404


@pytest.mark.django_db
@pytest.mark.parametrize("role", ["guest", "host"])
def test_demo_login_returns_working_tokens(api_client, demo_accounts, role):
    assert api_client.get(DEMO_URL).data == {"available": True}
    response = api_client.post(DEMO_URL, {"role": role}, format="json")
    assert set(response.data) == {"access"}
    assert response.cookies[REFRESH_COOKIE]["httponly"] is True
    api_client.credentials(HTTP_AUTHORIZATION=f"Bearer {response.data['access']}")
    me = api_client.get(ME_URL).data
    assert me["is_demo"] is True
    assert me["role"] == ("host" if role == "host" else "guest")


@pytest.mark.django_db
def test_demo_login_rejects_unknown_role(api_client, demo_accounts):
    assert api_client.post(DEMO_URL, {"role": "admin"}, format="json").status_code == 400


@pytest.mark.django_db
def test_demo_login_can_be_switched_off(api_client, demo_accounts, settings):
    settings.DEMO_LOGIN_ENABLED = False
    assert api_client.get(DEMO_URL).data == {"available": False}
    assert api_client.post(DEMO_URL, {"role": "guest"}, format="json").status_code == 404


@pytest.mark.django_db
def test_demo_profile_is_read_only(api_client, demo_accounts):
    guest, _ = demo_accounts
    api_client.force_authenticate(guest)
    assert api_client.patch(ME_URL, {"first_name": "Hacked"}, format="json").status_code == 403
    guest.refresh_from_db()
    assert guest.first_name == "Sam"


@pytest.mark.django_db
def test_regular_users_are_not_demo(api_client, user):
    api_client.force_authenticate(user)
    assert api_client.get(ME_URL).data["is_demo"] is False
