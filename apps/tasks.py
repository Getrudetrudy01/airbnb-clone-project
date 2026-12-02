"""Housekeeping that should run every few minutes, from cron or the /api/tasks/run/ endpoint."""


def run_scheduled_tasks():
    from apps.bookings.services import expire_unpaid_bookings
    from apps.rides.services import release_lapsed_rides

    return {"unpaid_bookings": expire_unpaid_bookings(), "lapsed_rides": release_lapsed_rides()}
