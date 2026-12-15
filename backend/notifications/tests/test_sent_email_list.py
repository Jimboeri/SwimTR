"""Sent mail list in admin (REQ-EML-05). Addresses are obviously fake."""

import smtplib
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from notifications.email import send_email
from notifications.models import SentEmail

pytestmark = pytest.mark.django_db

ADDRESS = "new.organizer@example.com"


def _send(**kwargs):
    args = {
        "kind": "test",
        "to": ADDRESS,
        "template": "test_message",
        "context": {"name": "Test Organizer"},
        "reason": "you asked for a test.",
    }
    args.update(kwargs)
    return send_email(**args)


@pytest.fixture
def superuser():
    return get_user_model().objects.create_superuser("root", password="x-test-pass-1")


def test_req_eml_05_sent_email_is_recorded_without_body(superuser):
    _send(kind="invite", to=[ADDRESS, "second.person@example.com"], sent_by=superuser)

    record = SentEmail.objects.get()
    assert record.kind == "invite"
    assert record.recipients == f"{ADDRESS}, second.person@example.com"
    assert record.subject == "Test message from SwimTR"
    assert record.status == SentEmail.Status.SENT
    assert record.error == ""
    assert record.sent_by == superuser
    stored = [str(getattr(record, f.attname)) for f in SentEmail._meta.concrete_fields]
    assert not any("If you can read it" in value for value in stored)


def test_req_eml_05_failed_email_is_recorded_with_error_type(monkeypatch):
    def broken_send(self, fail_silently=False):
        raise smtplib.SMTPServerDisconnected("connection lost")

    monkeypatch.setattr("django.core.mail.EmailMessage.send", broken_send)

    _send()

    record = SentEmail.objects.get()
    assert record.status == SentEmail.Status.FAILED
    assert record.error == "SMTPServerDisconnected"
    assert record.sent_by is None


def test_req_eml_05_anonymous_sender_is_not_recorded_as_user():
    from django.contrib.auth.models import AnonymousUser

    _send(sent_by=AnonymousUser())

    assert SentEmail.objects.get().sent_by is None


def test_req_eml_05_superuser_sees_list_view_only(client, superuser):
    _send()
    client.force_login(superuser)

    listing = client.get(reverse("admin:notifications_sentemail_changelist"))
    assert listing.status_code == 200
    assert ADDRESS in listing.content.decode()

    assert client.get(reverse("admin:notifications_sentemail_add")).status_code == 403
    record = SentEmail.objects.get()
    delete_url = reverse("admin:notifications_sentemail_delete", args=[record.pk])
    assert client.get(delete_url).status_code == 403


def test_req_eml_05_staff_who_are_not_superusers_cannot_see_it(client):
    staff = get_user_model().objects.create_user("staff", password="x-test-pass-1", is_staff=True)
    _send()
    client.force_login(staff)

    response = client.get(reverse("admin:notifications_sentemail_changelist"))

    assert response.status_code == 403


def test_req_eml_05_purge_removes_records_older_than_12_months():
    now = timezone.now()
    old = SentEmail.objects.create(
        kind="test",
        recipients=ADDRESS,
        subject="old",
        status="sent",
        created_at=now - timedelta(days=366),
    )
    recent = SentEmail.objects.create(
        kind="test",
        recipients=ADDRESS,
        subject="recent",
        status="sent",
        created_at=now - timedelta(days=300),
    )

    call_command("purge_sent_emails")

    remaining = set(SentEmail.objects.values_list("pk", flat=True))
    assert recent.pk in remaining
    assert old.pk not in remaining
