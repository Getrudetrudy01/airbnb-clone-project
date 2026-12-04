from django.conf import settings
from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import generics, permissions, serializers, status
from rest_framework.exceptions import AuthenticationFailed, NotFound
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.settings import api_settings as jwt_settings
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .demo import DEMO_LOGINS
from .permissions import DemoReadOnly
from .serializers import RegisterSerializer, UserSerializer

User = get_user_model()


class RegisterView(generics.CreateAPIView):
    """Create a new guest or host account."""

    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]
    authentication_classes = []
    throttle_scope = "auth"


REFRESH_COOKIE = "keyhouse_refresh"
# Browsers send the cookie only to the token endpoints, never with other API calls.
REFRESH_COOKIE_PATH = "/api/auth/"

AccessTokenResponse = inline_serializer("AccessToken", {"access": serializers.CharField()})


def set_refresh_cookie(response, refresh):
    response.set_cookie(
        REFRESH_COOKIE,
        str(refresh),
        max_age=int(jwt_settings.REFRESH_TOKEN_LIFETIME.total_seconds()),
        path=REFRESH_COOKIE_PATH,
        secure=settings.REFRESH_COOKIE_SECURE,
        httponly=True,  # Scripts on the page can't read it.
        samesite="Strict",  # Other sites can't make the browser send it.
    )


def clear_refresh_cookie(response):
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_COOKIE_PATH, samesite="Strict")


class RefreshCookieMixin:
    """Moves the refresh token out of a successful response's body and into the cookie."""

    def finalize_response(self, request, response, *args, **kwargs):
        if response.status_code == 200 and isinstance(response.data, dict) and "refresh" in response.data:
            set_refresh_cookie(response, response.data.pop("refresh"))
        return super().finalize_response(request, response, *args, **kwargs)


class LoginView(RefreshCookieMixin, TokenObtainPairView):
    """Exchange email + password for an access token. The refresh token is set as a cookie."""

    throttle_scope = "auth"

    @extend_schema(responses={200: AccessTokenResponse})
    def post(self, request, *args, **kwargs):
        return super().post(request, *args, **kwargs)


class RefreshView(RefreshCookieMixin, TokenRefreshView):
    """Get a new access token using the refresh cookie. The cookie is replaced with a new one.

    The refresh token is read only from the cookie, never the body, so it never passes
    through the page's scripts.
    """

    @extend_schema(request=None, responses={200: AccessTokenResponse})
    def post(self, request, *args, **kwargs):
        token = request.COOKIES.get(REFRESH_COOKIE)
        if token:
            serializer = self.get_serializer(data={"refresh": token})
            try:
                serializer.is_valid(raise_exception=True)
                return Response(serializer.validated_data)
            except (TokenError, AuthenticationFailed):
                pass  # Expired, revoked, or the account was deactivated.
        response = Response({"detail": "You're not logged in."}, status=status.HTTP_401_UNAUTHORIZED)
        clear_refresh_cookie(response)
        return response


class LogoutView(APIView):
    """Revoke the refresh cookie's token and remove the cookie."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(request=None, responses={204: None})
    def post(self, request):
        token = request.COOKIES.get(REFRESH_COOKIE)
        if token:
            try:
                RefreshToken(token).blacklist()
            except TokenError:
                pass  # Already expired or revoked.
        response = Response(status=status.HTTP_204_NO_CONTENT)
        clear_refresh_cookie(response)
        return response


class MeView(generics.RetrieveUpdateAPIView):
    """View or update the logged-in user's profile."""

    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated, DemoReadOnly]
    http_method_names = ["get", "patch", "head", "options"]

    def get_object(self):
        return self.request.user


class DemoLoginSerializer(serializers.Serializer):
    role = serializers.ChoiceField(choices=list(DEMO_LOGINS))


def _demo_available():
    return settings.DEMO_LOGIN_ENABLED and User.objects.filter(email__in=DEMO_LOGINS.values()).exists()


class DemoLoginView(RefreshCookieMixin, APIView):
    """One-click login as a shared demo account, for portfolio visitors.

    GET says whether demo login is available (demo data seeded and the feature enabled);
    POST {"role": "guest" | "host" | "driver"} logs in as that account, like LoginView.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    serializer_class = DemoLoginSerializer
    throttle_scope = "auth"

    def get_throttles(self):
        # Only logging in is rate-limited; the availability check runs on every page load.
        return super().get_throttles() if self.request.method == "POST" else []

    def get(self, request):
        return Response({"available": _demo_available()})

    @extend_schema(responses={200: AccessTokenResponse})
    def post(self, request):
        serializer = DemoLoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        if not _demo_available():
            raise NotFound("Demo accounts aren't set up on this site.")
        user = User.objects.filter(email=DEMO_LOGINS[serializer.validated_data["role"]], is_active=True).first()
        if user is None:
            raise NotFound("That demo account isn't set up on this site.")
        refresh = RefreshToken.for_user(user)
        return Response({"refresh": str(refresh), "access": str(refresh.access_token)})
