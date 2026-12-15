"""Group organizers page (P4-01b): REQ-ROL-06/07, REQ-EML-03, REQ-SEC-02.
All details are obviously fake."""

import re
import threading

import pytest
from django.core import mail
from django.db import connection
from django.urls import reverse

from registry.invites import cancel_invite, create_invite, find_invite
from registry.models import OrganizerInvite, OrganizerRemoval
from registry.organizers import OrganizerChangeRefused, remove_organizer

pytestmark = pytest.mark.django_db

INVITEE = "co.organizer@example.com"


@pytest.fixture
def ann(make_organizer, group_a):
    user = make_organizer("ann", group_a)
    user.first_name, user.last_name = "Ann", "Test"
    user.save()
    return user


@pytest.fixture
def bob(make_organizer, group_a):
    return make_organizer("bob", group_a)


def _url(name, *args):
    return reverse(f"organizer:{name}", args=args)


# --- The page -----------------------------------------------------------------


def test_group_page_lists_organizers_and_pending_invites(client, group_a, ann, bob):
    pending, _ = create_invite(group_a, ann, email=INVITEE)
    cancelled, _ = create_invite(group_a, ann, email="cancelled.person@example.com")
    cancel_invite(cancelled, ann)
    client.force_login(ann)

    response = client.get(_url("group", group_a.pk))

    text = response.content.decode()
    assert "Ann Test (you)" in text
    assert "bob" in text
    assert list(response.context["invites"]) == [pending]
    assert "cancelled.person@example.com" not in text
    assert "Leave group" in text


# --- Invite (REQ-ROL-06) ------------------------------------------------------


def test_req_rol_06_invite_by_email(client, group_a, ann):
    client.force_login(ann)

    response = client.post(_url("group_invite", group_a.pk), {"email": INVITEE}, follow=True)

    invite = OrganizerInvite.objects.get()
    assert (invite.group, invite.created_by, invite.email) == (group_a, ann, INVITEE)
    [email] = mail.outbox
    assert email.to == [INVITEE]
    assert "Ann Test invited you to help organize" in email.body
    assert "Invite emailed to" in response.content.decode()
    assert "/invite/" not in response.content.decode()  # the link isn't shown


def test_req_rol_06_invite_link_to_copy(client, group_a, ann):
    client.force_login(ann)

    response = client.post(_url("group_invite", group_a.pk), {"email": ""})

    assert response.status_code == 200
    assert mail.outbox == []
    link = response.context["new_link"]
    raw = re.search(r"/invite/([^/]+)/$", link).group(1)
    assert find_invite(raw) == OrganizerInvite.objects.get()
    assert link in response.content.decode()
    # Shown once only: the page doesn't show it again.
    assert link not in client.get(_url("group", group_a.pk)).content.decode()


def test_req_eml_03_failed_invite_email_shows_link(client, group_a, ann, monkeypatch):
    monkeypatch.setattr("registry.organizers.send_invite_email", lambda *a, **k: False)
    client.force_login(ann)

    response = client.post(_url("group_invite", group_a.pk), {"email": INVITEE})

    text = response.content.decode()
    assert "could not be sent" in text
    assert response.context["new_link"] in text


def test_invite_rejects_bad_email(client, group_a, ann):
    client.force_login(ann)

    response = client.post(_url("group_invite", group_a.pk), {"email": "nope"})

    assert response.context["invite_form"].errors["email"]
    assert not OrganizerInvite.objects.exists()


def test_req_rol_06_cancel_invite(client, group_a, ann, bob):
    invite, raw = create_invite(group_a, ann, email=INVITEE)
    client.force_login(bob)  # any organizer of the group can cancel

    client.post(_url("group_invite_cancel", group_a.pk, invite.pk))

    invite.refresh_from_db()
    assert invite.status == "cancelled"
    assert invite.cancelled_by == bob


# --- Remove and leave (REQ-ROL-07) --------------------------------------------


def test_req_rol_07_remove_another_organizer_is_recorded(client, group_a, ann, bob):
    client.force_login(ann)

    response = client.post(_url("group_remove_organizer", group_a.pk, bob.pk), follow=True)

    assert not group_a.organizers.filter(pk=bob.pk).exists()
    removal = OrganizerRemoval.objects.get()
    assert (removal.group, removal.user, removal.removed_by) == (group_a, bob, ann)
    assert not removal.is_leave
    assert "bob is no longer an organizer" in response.content.decode()


def test_req_rol_07_leave_group(client, group_a, ann, bob):
    client.force_login(bob)

    response = client.post(_url("group_remove_organizer", group_a.pk, bob.pk))

    assert response.url == _url("home")
    assert not group_a.organizers.filter(pk=bob.pk).exists()
    assert OrganizerRemoval.objects.get().is_leave
    # Bob can no longer reach the group.
    assert client.get(_url("group", group_a.pk)).status_code == 404


def test_req_rol_07_last_organizer_cannot_leave(client, group_a, ann):
    client.force_login(ann)

    response = client.post(_url("group_remove_organizer", group_a.pk, ann.pk), follow=True)

    assert group_a.organizers.filter(pk=ann.pk).exists()
    assert not OrganizerRemoval.objects.exists()
    assert "You are the only organizer" in response.content.decode()


def test_req_rol_07_last_organizer_cannot_be_removed_by_super_user(group_a, ann, django_user_model):
    root = django_user_model.objects.create_superuser("root", password="x-test-pass-1")

    with pytest.raises(OrganizerChangeRefused, match="ann is the only organizer"):
        remove_organizer(group_a, ann, root)


def test_removing_someone_who_is_not_an_organizer_is_refused(group_a, group_b, ann, make_organizer):
    other = make_organizer("other", group_b)

    with pytest.raises(OrganizerChangeRefused, match="not an organizer"):
        remove_organizer(group_a, other, ann)


@pytest.mark.django_db(transaction=True)
def test_req_rol_07_two_organizers_removing_each_other_leaves_one(group_a, ann, bob):
    if connection.vendor != "postgresql":
        pytest.skip("row locks need PostgreSQL")
    results = []

    def remove(user, by):
        try:
            remove_organizer(group_a, user, by)
            results.append("removed")
        except OrganizerChangeRefused:
            results.append("refused")
        finally:
            connection.close()

    threads = [
        threading.Thread(target=remove, args=(bob, ann)),
        threading.Thread(target=remove, args=(ann, bob)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(results) == ["refused", "removed"]
    assert group_a.organizers.count() == 1


# --- Other groups are not reachable (REQ-SEC-02) ------------------------------


def test_req_sec_02_other_groups_actions_are_not_found(client, group_a, group_b, make_organizer):
    outsider = make_organizer("outsider", group_b)
    insider = make_organizer("insider", group_a)
    make_organizer("insider2", group_a)
    invite, _ = create_invite(group_a, insider)
    client.force_login(outsider)

    assert client.post(_url("group_invite", group_a.pk), {"email": INVITEE}).status_code == 404
    assert client.post(_url("group_invite_cancel", group_a.pk, invite.pk)).status_code == 404
    remove = _url("group_remove_organizer", group_a.pk, insider.pk)
    assert client.post(remove).status_code == 404
    assert group_a.organizers.count() == 2
    assert OrganizerInvite.objects.count() == 1


def test_cannot_cancel_another_groups_invite_through_own_group(
    client, group_a, group_b, make_organizer
):
    mine = make_organizer("mine", group_a)
    theirs = make_organizer("theirs", group_b)
    invite, _ = create_invite(group_b, theirs)
    client.force_login(mine)

    response = client.post(_url("group_invite_cancel", group_a.pk, invite.pk))

    assert response.status_code == 404
    invite.refresh_from_db()
    assert invite.status == "pending"


def test_actions_need_post(client, group_a, ann):
    client.force_login(ann)

    assert client.get(_url("group_invite", group_a.pk)).status_code == 405
    assert client.get(_url("group_remove_organizer", group_a.pk, ann.pk)).status_code == 405
