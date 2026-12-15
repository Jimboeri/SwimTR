"""Check the mail settings: python manage.py send_test_email you@example.com"""

from django.core.management.base import BaseCommand, CommandError

from notifications.email import send_email


class Command(BaseCommand):
    help = "Send a test email through SwimTR's mail settings (REQ-EML-01)."

    def add_arguments(self, parser):
        parser.add_argument("address")

    def handle(self, *args, address: str, **options):
        sent = send_email(
            "test",
            address,
            "test_message",
            {"name": address},
            reason="someone ran the SwimTR mail test.",
        )
        if not sent:
            raise CommandError("Sending failed. Check the EMAIL_* settings in .env.")
        self.stdout.write(self.style.SUCCESS("Test email sent."))
