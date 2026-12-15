"""Password reset by email and organizer emails (P4-01f): REQ-ROL-08.
All details are obviously fake."""

import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail
from django.urls import reverse

from notifications.models import SentEmail
from registry.invites import create_invite

pytestmark = pytest.mark.django_db

PASSWORD = "Ocean-Swim-2026!"
NEW_PASSWORD = "Harbour-Mile-2027!"


@pytest.fixture
def ann(make_organizer, group_a):
    return make_organizer("ann", group_a)


def _reset_link(body):
    return re.search(r"http://testserver(/password-reset/[^/]+/[^/]+/)", body).group(1)


# --- Reset flow ---------------------------------------------------------------


def test_login_page_links_to_password_reset(client):
    text = client.get(reverse("login")).content.decode()

    assert reverse("password_reset") in text


def test_req_rol_08_reset_by_emailed_link(client, ann):
    response = client.post(reverse("password_reset"), {"email": "ANN@example.com"})

    assert response.url == reverse("password_reset_done")
    [email] = mail.outbox
    assert email.to == ["ann@example.com"]
    assert email.subject == "Reset your SwimTR password"
    assert "Your username is ann." in email.body
    assert "asked to reset the password for your SwimTR account" in email.body

    # Django swaps the token for a session-held one, then shows the form.
    form_page = client.get(_reset_link(email.body), follow=True)
    assert form_page.context["validlink"]
    done = client.post(
        form_page.redirect_chain[-1][0],
        {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )
    assert done.url == reverse("password_reset_complete")
    assert client.login(username="ann", password=NEW_PASSWORD)


def test_req_rol_08_reset_link_works_once(client, ann):
    client.post(reverse("password_reset"), {"email": "ann@example.com"})
    link = _reset_link(mail.outbox[0].body)
    form_page = client.get(link, follow=True)
    client.post(
        form_page.redirect_chain[-1][0],
        {"new_password1": NEW_PASSWORD, "new_password2": NEW_PASSWORD},
    )

    again = client.get(link, follow=True)

    assert not again.context["validlink"]
    assert "This link has expired" in again.content.decode()


def test_req_rol_08_unknown_address_looks_the_same_and_sends_nothing(client, ann):
    known = client.post(reverse("password_reset"), {"email": "ann@example.com"}, follow=True)
    unknown = client.post(reverse("password_reset"), {"email": "nobody@example.com"}, follow=True)

    assert known.redirect_chain == unknown.redirect_chain
    assert known.content == unknown.content
    assert len(mail.outbox) == 1


def test_req_rol_08_failed_send_still_looks_the_same(client, ann, monkeypatch):
    def broken_send(self, fail_silently=False):
        raise OSError("mail server down")

    monkeypatch.setattr("django.core.mail.EmailMessage.send", broken_send)

    response = client.post(reverse("password_reset"), {"email": "ann@example.com"})

    assert response.status_code == 302
    assert response.url == reverse("password_reset_done")


def test_req_eml_05_reset_appears_in_sent_mail_list(client, ann):
    client.post(reverse("password_reset"), {"email": "ann@example.com"})

    record = SentEmail.objects.get()
    assert record.kind == "password_reset"
    assert record.recipients == "ann@example.com"


# --- Every organizer has an email (REQ-ROL-08) --------------------------------


def _signup(client, raw, **overrides):
    data = {
        "username": "new_org",
        "email": "new.org@example.com",
        "first_name": "Test",
        "last_name": "Organizer",
        "password1": PASSWORD,
        "password2": PASSWORD,
    }
    data.update(overrides)
    return client.post(reverse("organizer:invite", args=[raw]), data)


def test_req_rol_08_signup_email_prefilled_from_invite(client, group_a, ann):
    _, raw = create_invite(group_a, ann, email="invited.person@example.com")

    form = client.get(reverse("organizer:invite", args=[raw])).context["form"]

    assert form.initial["email"] == "invited.person@example.com"


def test_req_rol_08_signup_needs_an_email(client, group_a, ann):
    _, raw = create_invite(group_a, ann)

    response = _signup(client, raw, email="")

    assert response.context["form"].errors["email"]
    assert not get_user_model().objects.filter(username="new_org").exists()


def test_req_rol_08_signup_saves_email(client, group_a, ann):
    _, raw = create_invite(group_a, ann)

    _signup(client, raw)

    assert get_user_model().objects.get(username="new_org").email == "new.org@example.com"


def test_signup_refuses_an_email_another_account_uses(client, group_a, ann):
    _, raw = create_invite(group_a, ann)

    response = _signup(client, raw, email="Ann@Example.com")

    assert "Another SwimTR account uses this email" in response.content.decode()
    assert not get_user_model().objects.filter(username="new_org").exists()


def test_req_rol_08_logged_in_user_without_email_adds_one_to_join(client, group_a, group_b, ann):
    old = get_user_model().objects.create_user("old_account", password="x-test-pass-1")
    group_b.organizers.add(old)
    _, raw = create_invite(group_a, ann, email="old.account@example.com")
    client.force_login(old)
    url = reverse("organizer:invite", args=[raw])

    page = client.get(url)
    assert page.context["form"].initial["email"] == "old.account@example.com"

    refused = client.post(url, {"email": ""})
    assert refused.context["form"].errors["email"]
    assert not group_a.organizers.filter(pk=old.pk).exists()

    client.post(url, {"email": "old.account@example.com"})
    old.refresh_from_db()
    assert old.email == "old.account@example.com"
    assert group_a.organizers.filter(pk=old.pk).exists()


def test_logged_in_user_with_email_joins_without_a_form(
    client, group_a, group_b, make_organizer, ann
):
    other = make_organizer("other", group_b)
    _, raw = create_invite(group_a, ann)
    client.force_login(other)

    assert client.get(reverse("organizer:invite", args=[raw])).context["form"] is None
    client.post(reverse("organizer:invite", args=[raw]))

    assert group_a.organizers.filter(pk=other.pk).exists()
