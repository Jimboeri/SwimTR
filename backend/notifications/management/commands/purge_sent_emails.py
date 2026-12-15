"""Delete sent-email records older than 12 months (REQ-EML-05). Run daily."""

from django.core.management.base import BaseCommand

from notifications.models import SentEmail


class Command(BaseCommand):
    help = "Delete sent-email records past their 12-month retention (REQ-EML-05)."

    def handle(self, *args, **options):
        deleted, _ = SentEmail.objects.expired().delete()
        self.stdout.write(f"Deleted {deleted} sent-email record(s).")
