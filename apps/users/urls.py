from django.urls import path

from .views import DemoLoginView, LoginView, LogoutView, MeView, RefreshView, RegisterView

app_name = "users"

urlpatterns = [
    path("auth/register/", RegisterView.as_view(), name="register"),
    path("auth/login/", LoginView.as_view(), name="login"),
    path("auth/refresh/", RefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", LogoutView.as_view(), name="logout"),
    path("auth/demo/", DemoLoginView.as_view(), name="demo-login"),
    path("users/me/", MeView.as_view(), name="me"),
]
