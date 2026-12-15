"""Delete access requests 90 days after they were approved or declined (REQ-PRV-08)."""

from django.core.management.base import BaseCommand

from registry.models import AccessRequest


class Command(BaseCommand):
    help = "Delete access requests decided more than 90 days ago (REQ-PRV-08)."

    def handle(self, *args, **options):
        deleted, _ = AccessRequest.objects.expired().delete()
        self.stdout.write(f"Deleted {deleted} access request(s).")
