"""Email foundation (spec §3.2). Addresses are obviously fake."""

import logging
import smtplib

import pytest
from django.core import mail
from django.core.management import CommandError, call_command

from notifications.email import render_email, send_email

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


def test_req_eml_01_sends_through_configured_backend(settings):
    settings.DEFAULT_FROM_EMAIL = "SwimTR <noreply@example.com>"

    assert _send() is True

    assert len(mail.outbox) == 1
    message = mail.outbox[0]
    assert message.to == [ADDRESS]
    assert message.from_email == "SwimTR <noreply@example.com>"


def test_req_eml_02_plain_text_with_reason_footer():
    _send()

    message = mail.outbox[0]
    assert message.subject == "Test message from SwimTR"
    assert message.content_subtype == "plain"
    assert message.body.startswith("Hello Test Organizer,")
    assert "You are getting this email because you asked for a test." in message.body


def test_req_eml_02_plain_text_is_not_html_escaped():
    subject, body = render_email("test_message", {"name": "O'Brien & <Co>"}, reason="it is a test.")

    assert "Hello O'Brien & <Co>," in body
    assert "&amp;" not in body


def test_reply_to_is_optional():
    _send(reply_to="helper@example.com")

    assert mail.outbox[0].reply_to == ["helper@example.com"]


def test_req_eml_03_failure_returns_false_instead_of_raising(monkeypatch):
    def broken_send(self, fail_silently=False):
        raise smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"no such user")})

    monkeypatch.setattr("django.core.mail.EmailMessage.send", broken_send)

    assert _send() is False


def test_req_eml_03_no_recipient_is_not_sent():
    assert _send(to="  ") is False
    assert mail.outbox == []


def test_req_eml_04_logs_kind_and_outcome_without_address(caplog):
    caplog.set_level(logging.INFO, logger="swimtr.email")

    _send(kind="access_request")

    assert "email sent: kind=access_request" in caplog.text
    assert ADDRESS not in caplog.text
    assert "Test Organizer" not in caplog.text


def test_req_eml_04_failure_log_has_no_address(monkeypatch, caplog):
    def broken_send(self, fail_silently=False):
        raise smtplib.SMTPRecipientsRefused({ADDRESS: (550, b"no such user")})

    monkeypatch.setattr("django.core.mail.EmailMessage.send", broken_send)
    caplog.set_level(logging.INFO, logger="swimtr.email")

    _send(kind="invite")

    assert "email failed: kind=invite error=SMTPRecipientsRefused" in caplog.text
    assert ADDRESS not in caplog.text


def test_send_test_email_command():
    call_command("send_test_email", ADDRESS)

    assert mail.outbox[0].to == [ADDRESS]


def test_send_test_email_command_reports_failure(monkeypatch):
    monkeypatch.setattr(
        "notifications.management.commands.send_test_email.send_email",
        lambda *args, **kwargs: False,
    )

    with pytest.raises(CommandError):
        call_command("send_test_email", ADDRESS)
