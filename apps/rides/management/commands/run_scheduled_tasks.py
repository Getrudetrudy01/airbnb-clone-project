from django.core.management.base import BaseCommand

from apps.tasks import run_scheduled_tasks


class Command(BaseCommand):
    help = "Release unpaid bookings and rides, and refund rides no driver accepted. Run every 10 minutes or so."

    def handle(self, *args, **options):
        result = run_scheduled_tasks()
        self.stdout.write(
            f"Cancelled {result['unpaid_bookings']} unpaid booking(s) and {result['lapsed_rides']} lapsed ride(s)."
        )
