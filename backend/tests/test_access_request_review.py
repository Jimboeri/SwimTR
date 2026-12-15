"""Approving and declining access requests in admin (REQ-ROL-05, REQ-EML-03,
REQ-PRV-08). All details are obviously fake."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from registry.access_requests import (
    RequestAlreadyDecided,
    approve_access_request,
    decline_access_request,
)
from registry.invites import find_invite
from registry.models import AccessRequest, OrganizerInvite, SwimGroup

pytestmark = pytest.mark.django_db

REQUESTER = "new.organizer@example.com"


@pytest.fixture
def root():
    return get_user_model().objects.create_superuser("root", password="x-test-pass-1")


@pytest.fixture
def admin_client(client, root):
    client.force_login(root)
    return client


def _request(**overrides):
    data = {
        "name": "Test Organizer",
        "email": REQUESTER,
        "group_name": "Test Harbour Swimmers",
        "group_kind": AccessRequest.GroupKind.NEW,
        "message": "Weekly swims.",
    }
    data.update(overrides)
    return AccessRequest.objects.create(**data)


def _review_url(req):
    return reverse("admin:registry_accessrequest_review", args=[req.pk])


def _invite_link(body):
    return next(line.strip() for line in body.splitlines() if "/invite/" in line)


# --- Review page --------------------------------------------------------------


def test_review_page_prefills_new_group_name(admin_client):
    req = _request()

    response = admin_client.get(_review_url(req))

    assert response.status_code == 200
    form = response.context["approve_form"]
    assert form.initial["new_group_name"] == "Test Harbour Swimmers"
    assert "existing_group" not in form.initial


def test_review_page_preselects_matching_existing_group(admin_client):
    group = SwimGroup.objects.create(name="Test Harbour Swimmers")
    req = _request(group_name="test harbour swimmers ", group_kind="existing")

    form = admin_client.get(_review_url(req)).context["approve_form"]

    assert form.initial["existing_group"] == group


def test_review_page_is_for_superusers_only(client):
    staff = get_user_model().objects.create_user("staff", password="x-test-pass-1", is_staff=True)
    client.force_login(staff)

    assert client.get(_review_url(_request())).status_code == 403


def test_request_list_links_to_review(admin_client):
    req = _request()

    text = admin_client.get(reverse("admin:registry_accessrequest_changelist")).content.decode()

    assert _review_url(req) in text


# --- Approve ------------------------------------------------------------------


def test_req_rol_05_approve_with_new_group_creates_group_and_emails_invite(admin_client, root):
    req = _request()

    response = admin_client.post(
        _review_url(req), {"action": "approve", "new_group_name": "Test Harbour Swimmers"}
    )

    assert response.status_code == 302
    req.refresh_from_db()
    group = SwimGroup.objects.get(name="Test Harbour Swimmers")
    assert req.status == AccessRequest.Status.APPROVED
    assert req.decided_by == root
    assert req.decided_at is not None
    assert req.group == group
    assert req.invite.group == group
    assert req.invite.email == REQUESTER
    assert req.invite.created_by == root

    [email] = mail.outbox
    assert email.to == [REQUESTER]
    assert email.subject == "Your invite to Test Harbour Swimmers on SwimTR"
    assert "Getting started" in email.body
    link = _invite_link(email.body)
    assert link.startswith("http://testserver/invite/")
    assert find_invite(link.rstrip("/").rsplit("/", 1)[1]) == req.invite


def test_req_rol_05_emailed_invite_link_works(admin_client, client):
    req = _request()
    admin_client.post(_review_url(req), {"action": "approve", "new_group_name": "Test Group"})
    path = _invite_link(mail.outbox[0].body).removeprefix("http://testserver")
    admin_client.logout()

    assert client.get(path).status_code == 200


def test_req_rol_05_approve_with_existing_group(admin_client):
    group = SwimGroup.objects.create(name="Test Existing Club")
    req = _request(group_kind="existing")

    admin_client.post(_review_url(req), {"action": "approve", "existing_group": group.pk})

    req.refresh_from_db()
    assert req.group == group
    assert SwimGroup.objects.count() == 1
    assert mail.outbox[0].subject == "Your invite to Test Existing Club on SwimTR"


@pytest.mark.parametrize(
    "data",
    [
        {"action": "approve"},
        {"action": "approve", "new_group_name": "   "},
        {"action": "approve", "new_group_name": "Both", "existing_group": "EXISTING"},
        {"action": "approve", "new_group_name": "test existing club"},
    ],
    ids=["neither", "blank", "both", "duplicate-name"],
)
def test_approve_needs_exactly_one_valid_group_choice(admin_client, data):
    group = SwimGroup.objects.create(name="Test Existing Club")
    if data.get("existing_group") == "EXISTING":
        data = {**data, "existing_group": group.pk}
    req = _request()

    response = admin_client.post(_review_url(req), data)

    assert response.status_code == 200
    assert not response.context["approve_form"].is_valid()
    req.refresh_from_db()
    assert req.is_pending
    assert SwimGroup.objects.count() == 1
    assert not OrganizerInvite.objects.exists()
    assert mail.outbox == []


def test_req_eml_03_failed_invite_email_shows_link_once(admin_client, monkeypatch):
    monkeypatch.setattr("registry.admin.email_invite", lambda *args, **kwargs: False)
    req = _request()

    response = admin_client.post(
        _review_url(req), {"action": "approve", "new_group_name": "Test Group"}, follow=True
    )

    req.refresh_from_db()
    assert req.status == AccessRequest.Status.APPROVED
    [message] = [str(m) for m in response.context["messages"]]
    assert "could not be sent" in message
    token = message.split("/invite/")[1].split("/")[0]
    assert find_invite(token) == req.invite


# --- Decline ------------------------------------------------------------------


def test_req_rol_05_decline_with_reason_is_emailed(admin_client, root, settings):
    settings.SWIMTR_ADMIN_EMAIL = "swimtr.admin@example.com"
    req = _request()

    admin_client.post(
        _review_url(req), {"action": "decline", "reason": "Please ask your club secretary."}
    )

    req.refresh_from_db()
    assert req.status == AccessRequest.Status.DECLINED
    assert req.decided_by == root
    assert req.decision_note == "Please ask your club secretary."
    assert req.invite is None
    [email] = mail.outbox
    assert email.to == [REQUESTER]
    assert email.reply_to == ["swimtr.admin@example.com"]
    assert "Please ask your club secretary." in email.body
    assert not SwimGroup.objects.exists()


def test_req_rol_05_decline_without_reason(admin_client):
    req = _request()

    admin_client.post(_review_url(req), {"action": "decline", "reason": ""})

    req.refresh_from_db()
    assert req.status == AccessRequest.Status.DECLINED
    assert "aren't able to set up access" in mail.outbox[0].body


def test_req_eml_03_failed_decline_email_says_so(admin_client, monkeypatch):
    monkeypatch.setattr("registry.admin.email_decline", lambda *args, **kwargs: False)
    req = _request()

    response = admin_client.post(_review_url(req), {"action": "decline"}, follow=True)

    [message] = [str(m) for m in response.context["messages"]]
    assert "could not be sent" in message
    assert REQUESTER in message


# --- Decided once -------------------------------------------------------------


def test_request_can_only_be_decided_once(root):
    req = _request()
    decline_access_request(req, root)

    with pytest.raises(RequestAlreadyDecided, match="already declined by root"):
        approve_access_request(req, root, new_group_name="Test Group")
    assert not SwimGroup.objects.exists()


def test_second_decision_in_admin_is_refused(admin_client):
    req = _request()
    admin_client.post(_review_url(req), {"action": "decline"})

    response = admin_client.post(
        _review_url(req), {"action": "approve", "new_group_name": "Test Group"}, follow=True
    )

    assert "already declined" in str(list(response.context["messages"])[-1])
    assert not SwimGroup.objects.exists()
    assert len(mail.outbox) == 1


# --- Retention (REQ-PRV-08) ---------------------------------------------------


def test_req_prv_08_purge_deletes_decided_requests_after_90_days(root):
    now = timezone.now()
    old_declined = _request(status="declined", decided_at=now - timedelta(days=91))
    old_approved = _request(status="approved", decided_at=now - timedelta(days=91))
    recent = _request(status="declined", decided_at=now - timedelta(days=89))
    pending = _request(created_at=now - timedelta(days=400))

    call_command("purge_access_requests")

    remaining = set(AccessRequest.objects.values_list("pk", flat=True))
    assert remaining == {recent.pk, pending.pk}
    assert old_declined.pk not in remaining and old_approved.pk not in remaining
