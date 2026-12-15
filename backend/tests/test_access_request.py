"""Access request form (REQ-ROL-10, REQ-EML-03). All details are obviously fake."""

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from notifications.models import SentEmail
from registry.access_requests import administrator_addresses
from registry.models import AccessRequest

pytestmark = pytest.mark.django_db

ADMIN = "swimtr.admin@example.com"
REQUESTER = "new.organizer@example.com"
URL = reverse("organizer:request_access")


@pytest.fixture(autouse=True)
def _admin_contact(settings):
    settings.SWIMTR_ADMIN_NAME = "Test Admin"
    settings.SWIMTR_ADMIN_EMAIL = ADMIN


def _form(**overrides):
    data = {
        "name": "Test Organizer",
        "email": REQUESTER,
        "phone": "000 000 0123",
        "group_name": "Test Harbour Swimmers",
        "group_kind": "new",
        "message": "Weekly harbour swims & a summer series.",
        "website": "",
    }
    data.update(overrides)
    return data


def _by_kind(kind):
    return [
        m
        for m, record in zip(mail.outbox, SentEmail.objects.order_by("pk"), strict=True)
        if record.kind == kind
    ]


def test_req_rol_10_form_is_public_and_linked_from_welcome_page(client):
    assert client.get(URL).status_code == 200
    assert URL in client.get(reverse("organizer:home")).content.decode()


def test_req_rol_10_submit_stores_request_and_redirects(client):
    response = client.post(URL, _form())

    assert response.status_code == 302
    assert response.url == reverse("organizer:request_sent")
    request = AccessRequest.objects.get()
    assert request.name == "Test Organizer"
    assert request.email == REQUESTER
    assert request.group_kind == AccessRequest.GroupKind.NEW
    assert request.status == AccessRequest.Status.PENDING


def test_req_rol_10_administrator_is_emailed_details_and_review_link(client):
    client.post(URL, _form())

    request = AccessRequest.objects.get()
    [email] = _by_kind("access_request")
    assert email.to == [ADMIN]
    assert email.reply_to == [REQUESTER]
    assert email.subject == "Access request: Test Organizer for Test Harbour Swimmers"
    assert REQUESTER in email.body
    assert "Weekly harbour swims & a summer series." in email.body
    review = reverse("admin:registry_accessrequest_review", args=[request.pk])
    assert f"http://testserver{review}" in email.body


def test_req_rol_10_requester_gets_confirmation_saying_what_happens_next(client):
    client.post(URL, _form())

    [email] = _by_kind("access_request_received")
    assert email.to == [REQUESTER]
    assert "Hello Test Organizer," in email.body
    assert "Test Admin, the SwimTR administrator," in email.body
    assert "invite link" in email.body
    assert "asked for organizer access" in email.body


def test_req_rol_10_existing_group_confirmation_mentions_its_organizers(client):
    client.post(URL, _form(group_kind="existing"))

    [email] = _by_kind("access_request_received")
    assert "check with the group's organizers" in email.body


def test_req_rol_10_thank_you_page(client):
    response = client.post(URL, _form(), follow=True)

    text = response.content.decode()
    assert "Request sent" in text
    assert "emailed you a confirmation" in text


def test_req_rol_10_honeypot_stores_and_sends_nothing(client):
    response = client.post(URL, _form(website="http://spam.example.com"))

    assert response.status_code == 302
    assert response.url == reverse("organizer:request_sent")
    assert not AccessRequest.objects.exists()
    assert mail.outbox == []


@pytest.mark.parametrize(
    "field, value",
    [
        ("name", ""),
        ("email", "not-an-email"),
        ("group_name", ""),
        ("group_kind", "maybe"),
        ("message", ""),
        ("message", "x" * 2001),
    ],
)
def test_req_rol_10_invalid_form_shows_errors_and_sends_nothing(client, field, value):
    response = client.post(URL, _form(**{field: value}))

    assert response.status_code == 200
    assert response.context["form"].errors[field]
    assert not AccessRequest.objects.exists()
    assert mail.outbox == []


def test_req_rol_10_phone_is_optional(client):
    client.post(URL, _form(phone=""))

    assert AccessRequest.objects.get().phone == ""


def test_req_eml_03_failed_confirmation_keeps_request_and_says_so(client, monkeypatch):
    def fail_for_requester(kind, *args, **kwargs):
        return kind != "access_request_received"

    monkeypatch.setattr("registry.access_requests.send_email", fail_for_requester)

    response = client.post(URL, _form(), follow=True)

    assert AccessRequest.objects.count() == 1
    text = response.content.decode()
    assert "couldn't send you a confirmation email" in text
    # The notice shows once only.
    assert "couldn" not in client.get(reverse("organizer:request_sent")).content.decode()


def test_administrator_falls_back_to_superusers_without_admin_setting(settings):
    settings.SWIMTR_ADMIN_EMAIL = ""
    users = get_user_model().objects
    users.create_superuser("root1", email="root.one@example.com", password="x-test-pass-1")
    users.create_superuser("root2", email="", password="x-test-pass-1")
    users.create_user("plain", email="plain.user@example.com", password="x-test-pass-1")

    assert administrator_addresses() == ["root.one@example.com"]


def test_req_prv_08_requests_visible_to_superusers_only(client):
    client.post(URL, _form())
    request = AccessRequest.objects.get()
    change = reverse("admin:registry_accessrequest_change", args=[request.pk])
    users = get_user_model().objects

    client.force_login(users.create_user("staff", password="x-test-pass-1", is_staff=True))
    assert client.get(change).status_code == 403

    client.force_login(users.create_superuser("root", password="x-test-pass-1"))
    assert client.get(change).status_code == 200
    assert (
        "Test Harbour Swimmers"
        in client.get(reverse("admin:registry_accessrequest_changelist")).content.decode()
    )
