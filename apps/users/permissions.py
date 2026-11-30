from rest_framework import permissions

from .demo import DEMO_READ_ONLY_MESSAGE


class DemoReadOnly(permissions.BasePermission):
    """Shared demo accounts can look around but not change content everyone else sees."""

    message = DEMO_READ_ONLY_MESSAGE

    def has_permission(self, request, view):
        if request.method in permissions.SAFE_METHODS:
            return True
        return not (request.user.is_authenticated and request.user.is_demo)
