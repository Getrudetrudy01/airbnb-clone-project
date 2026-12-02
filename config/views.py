import hmac
import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpResponse, HttpResponseNotFound
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.response import Response
from rest_framework.views import APIView

logger = logging.getLogger(__name__)


class HealthView(APIView):
    """Liveness/readiness probe for the hosting platform. Checks the database connection."""

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = []

    @extend_schema(exclude=True)
    def get(self, request):
        try:
            connection.ensure_connection()
        except DatabaseError:
            logger.exception("Health check: database unavailable")
            return Response({"status": "error", "database": "unavailable"}, status=503)
        return Response({"status": "ok"})


class LiveView(APIView):
    """Liveness probe that doesn't touch the database.

    For the hosting platform's continuous health checks and uptime pingers, so they keep
    the web service awake without also keeping a scale-to-zero database (e.g. Neon) awake.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = []

    @extend_schema(exclude=True)
    def get(self, request):
        return Response({"status": "ok"})


class ScheduledTasksView(APIView):
    """Run the scheduled housekeeping (see apps/tasks.py), for hosts without cron.

    Call it every 10 minutes from an external scheduler such as cron-job.org, with
    `Authorization: Bearer <CRON_SECRET>`. Answers 404 when CRON_SECRET isn't set.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]
    throttle_classes = []

    @extend_schema(exclude=True)
    def post(self, request):
        from apps.tasks import run_scheduled_tasks

        secret = settings.CRON_SECRET
        if not secret:
            return Response({"detail": "Not found."}, status=404)
        given = request.headers.get("Authorization", "").removeprefix("Bearer ")
        if not hmac.compare_digest(given.encode(), secret.encode()):
            return Response({"detail": "Invalid secret."}, status=403)
        return Response(run_scheduled_tasks())


def spa(request):
    """Serve the React app's index.html for any page route (/trips, /stays/3, ...).

    React Router takes over in the browser. Assets under /assets/ are served by WhiteNoise.
    """
    index = settings.FRONTEND_DIST / "index.html"
    if not index.is_file():
        return HttpResponseNotFound(
            "The frontend hasn't been built. Run `npm run build` in frontend/, "
            "or use the Vite dev server at http://localhost:3000.",
            content_type="text/plain",
        )
    response = HttpResponse(index.read_bytes(), content_type="text/html; charset=utf-8")
    # Always revalidate, so a new deploy's asset links are picked up immediately.
    response["Cache-Control"] = "no-cache"
    return response
