"""Organizer invites (P4-01a): REQ-ROL-05/06, REQ-SEC-01."""

import datetime
import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse
from django.utils import timezone

from registry.invites import (
    InviteNotUsable,
    accept_invite,
    cancel_invite,
    create_invite,
    find_invite,
)
from registry.models import OrganizerInvite

pytestmark = pytest.mark.django_db

PASSWORD = "Ocean-Swim-2026!"


@pytest.fixture
def admin_user():
    return get_user_model().objects.create_superuser("admin", password="x-test-pass-1")


def invite_url(raw):
    return reverse("organizer:invite", args=[raw])


def signup(client, raw, username="new_org", email=None):
    return client.post(
        invite_url(raw),
        {
            "username": username,
            "email": email or f"{username}@example.com",
            "first_name": "Test",
            "last_name": "Organizer",
            "password1": PASSWORD,
            "password2": PASSWORD,
        },
    )


# --- Services ---------------------------------------------------------------------


def test_invite_token_is_stored_only_as_a_hash(group_a, admin_user):
    invite, raw = create_invite(group_a, admin_user)
    assert raw not in invite.token_hash
    assert invite.status == "pending"
    lifetime = invite.expires_at - invite.created_at
    assert abs(lifetime - datetime.timedelta(days=7)) < datetime.timedelta(seconds=1)


def test_invite_works_once(group_a, admin_user, make_organizer):
    invite, _ = create_invite(group_a, admin_user)
    first, second = make_organizer("first"), make_organizer("second")

    accept_invite(invite, first)
    with pytest.raises(InviteNotUsable):
        accept_invite(invite, second)

    assert set(group_a.organizers.all()) == {first}


def test_expired_and_cancelled_invites_cannot_be_used(group_a, admin_user, make_organizer):
    expired, _ = create_invite(group_a, admin_user)
    OrganizerInvite.objects.filter(pk=expired.pk).update(
        expires_at=timezone.now() - datetime.timedelta(seconds=1)
    )
    cancelled, _ = create_invite(group_a, admin_user)
    cancel_invite(cancelled, admin_user)

    for invite in (expired, cancelled):
        with pytest.raises(InviteNotUsable):
            accept_invite(invite, make_organizer(f"user{invite.pk}"))
    assert not group_a.organizers.exists()


# --- Accept page: new account -----------------------------------------------------


def test_req_rol_05_newcomer_creates_account_and_joins(client, group_a, admin_user):
    invite, raw = create_invite(group_a, admin_user)

    page = client.get(invite_url(raw))
    assert page.status_code == 200
    assert b"Join Test Group A" in page.content

    response = signup(client, raw)

    assert response.status_code == 302
    assert response["Location"] == reverse("organizer:group", args=[group_a.id])
    user = get_user_model().objects.get(username="new_org")
    assert user in group_a.organizers.all()
    assert not user.is_staff and not user.is_superuser
    invite.refresh_from_db()
    assert (invite.status, invite.accepted_by) == ("accepted", user)
    # Logged in straight away.
    assert client.get(reverse("organizer:home")).context["user"] == user


def test_req_sec_01_weak_password_is_refused(client, group_a, admin_user):
    _, raw = create_invite(group_a, admin_user)
    response = client.post(
        invite_url(raw),
        {"username": "new_org", "password1": "123", "password2": "123"},
    )
    assert response.status_code == 200
    assert not get_user_model().objects.filter(username="new_org").exists()
    assert not group_a.organizers.exists()


def test_taken_username_is_refused(client, group_a, admin_user, make_organizer):
    make_organizer("new_org")
    _, raw = create_invite(group_a, admin_user)
    response = signup(client, raw)
    assert response.status_code == 200
    assert not group_a.organizers.exists()


# --- Accept page: existing account ------------------------------------------------


def test_req_rol_06_existing_user_joins_another_group(client, group_a, group_b, make_organizer):
    org = make_organizer("org_a", group_a)
    inviter = make_organizer("org_b", group_b)
    invite, raw = create_invite(group_b, inviter)
    client.force_login(org)

    page = client.get(invite_url(raw))
    assert b"You are logged in as" in page.content
    response = client.post(invite_url(raw))

    assert response.status_code == 302
    assert set(org.swim_groups.all()) == {group_a, group_b}
    invite.refresh_from_db()
    assert invite.accepted_by == org


def test_not_logged_in_existing_user_gets_a_login_link_back(client, group_a, admin_user):
    _, raw = create_invite(group_a, admin_user)
    page = client.get(invite_url(raw)).content.decode()
    assert f'{reverse("login")}?next={invite_url(raw)}' in page


def test_already_an_organizer_is_told_so(client, group_a, make_organizer, admin_user):
    org = make_organizer("org_a", group_a)
    _, raw = create_invite(group_a, admin_user)
    client.force_login(org)
    response = client.post(invite_url(raw), follow=True)
    assert b"already an organizer" in response.content


# --- Unusable links ---------------------------------------------------------------


def test_unknown_link_is_not_found(client):
    response = client.get(invite_url("made-up-token"))
    assert response.status_code == 404
    assert b"can&#x27;t be used" in response.content or b"can't be used" in response.content


def test_used_link_says_so_and_creates_nothing(client, group_a, admin_user):
    _, raw = create_invite(group_a, admin_user)
    signup(client, raw)
    client.logout()

    response = signup(client, raw, username="second")

    assert response.status_code == 410
    assert b"accepted" in response.content
    assert not get_user_model().objects.filter(username="second").exists()


# --- Admin (REQ-ROL-05) -----------------------------------------------------------


def test_req_rol_05_super_user_creates_invite_in_admin_and_sees_link_once(
    client, group_a, admin_user
):
    client.force_login(admin_user)
    response = client.post(
        reverse("admin:registry_organizerinvite_add"), {"group": group_a.pk}, follow=True
    )

    assert response.status_code == 200
    [message] = [str(m) for m in response.context["messages"]]
    link = re.search(r"http://testserver(/invite/[^/]+/)", message).group(1)
    invite = OrganizerInvite.objects.get()
    assert (invite.group, invite.created_by) == (group_a, admin_user)

    client.logout()
    assert client.get(link).status_code == 200  # the link works


def test_admin_cancel_action(client, group_a, admin_user):
    invite, raw = create_invite(group_a, admin_user)
    client.force_login(admin_user)
    client.post(
        reverse("admin:registry_organizerinvite_changelist"),
        {"action": "cancel_invites", "_selected_action": [invite.pk]},
    )
    invite.refresh_from_db()
    assert invite.status == "cancelled"


# --- Emailed direct invites (P4-01h, REQ-ROL-05, REQ-EML-03) ------------------------

INVITEE = "invited.organizer@example.com"


def _add_invite(client, admin_user, **data):
    client.force_login(admin_user)
    return client.post(reverse("admin:registry_organizerinvite_add"), data, follow=True)


def test_req_rol_05_direct_invite_is_emailed(client, group_a, admin_user):
    response = _add_invite(client, admin_user, group=group_a.pk, email=INVITEE, name="Test Invitee")

    invite = OrganizerInvite.objects.get()
    assert invite.email == INVITEE
    [email] = mail.outbox
    assert email.to == [INVITEE]
    assert email.subject == f"Your invite to {group_a.name} on SwimTR"
    assert email.body.startswith("Hello Test Invitee,")
    assert "a SwimTR administrator invited you to help organize" in email.body
    link = re.search(r"http://testserver(/invite/[^/]+/)", email.body).group(1)
    [message] = [str(m) for m in response.context["messages"]]
    assert message == f"Invite to {group_a.name} emailed to {INVITEE}."
    assert "/invite/" not in message  # the link is not shown when the email went

    client.logout()
    assert client.get(link).status_code == 200


def test_direct_invite_without_name_greets_plainly(client, group_a, admin_user):
    _add_invite(client, admin_user, group=group_a.pk, email=INVITEE)

    assert mail.outbox[0].body.startswith("Hello,")


def test_direct_invite_without_email_shows_link_and_sends_nothing(client, group_a, admin_user):
    response = _add_invite(client, admin_user, group=group_a.pk)

    assert mail.outbox == []
    [message] = [str(m) for m in response.context["messages"]]
    assert message.startswith(f"Invite link for {group_a.name}")
    assert OrganizerInvite.objects.get().email == ""


def test_req_eml_03_failed_direct_invite_email_shows_link(client, group_a, admin_user, monkeypatch):
    monkeypatch.setattr("registry.admin.send_invite_email", lambda *args, **kwargs: False)

    response = _add_invite(client, admin_user, group=group_a.pk, email=INVITEE)

    [message] = [str(m) for m in response.context["messages"]]
    assert message.startswith(f"The email to {INVITEE} could not be sent.")
    raw = re.search(r"/invite/([^/]+)/", message).group(1)
    assert find_invite(raw) == OrganizerInvite.objects.get()


def test_direct_invite_rejects_bad_email(client, group_a, admin_user):
    response = _add_invite(client, admin_user, group=group_a.pk, email="not-an-email")

    assert response.context["adminform"].form.errors["email"]
    assert not OrganizerInvite.objects.exists()
