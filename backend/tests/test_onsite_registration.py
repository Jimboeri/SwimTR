"""On-site registration (P4-07): REQ-REG-04, REQ-REG-13, REQ-REG-17, REQ-SEC-02.
All personal data is obviously fake."""

import datetime

import pytest
from django.urls import reverse

from events.entries import EntryChangeRefused, add_swimmers
from events.models import Event, EventEntry
from events.onsite import register_on_site
from events.pool_bands import hand_out_pool_band
from registry.models import GroupMembership, Swimmer, Wristband

pytestmark = pytest.mark.django_db

Status = Wristband.Status

NEW = {
    "first_name": "Riley",
    "last_name": "Testperson",
    "email": "riley@example.invalid",
    "emergency_contact_name": "Test Contact",
    "emergency_contact_phone": "000 000 0456",
    "notes": "Test note",
}


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def event(group_a):
    return Event.objects.create(group=group_a, name="Test Swim", date=datetime.date(2027, 1, 9))


@pytest.fixture
def pool(group_a):
    return Wristband.objects.create(
        issuing_group=group_a, tag_uid="04A1B2C3", label="P12", kind=Wristband.Kind.POOL
    )


@pytest.fixture
def url(event):
    return reverse("organizer:event_register", args=[event.pk])


def _details():
    return {k: v for k, v in NEW.items() if k != "notes"} | {
        "birth_month": None,
        "birth_year": None,
        "only_my_groups": False,
    }


# --- Service ---------------------------------------------------------------------


def test_req_reg_04_new_swimmer_joins_group_is_entered_and_gets_band(org, event, pool, group_a):
    entry, band = register_on_site(
        org, event, details=_details(), notes="Test note", band_code="P12"
    )
    assert band == pool
    assert entry.event == event and entry.pool_band == pool
    membership = GroupMembership.objects.get(swimmer=entry.swimmer, group=group_a)
    assert membership.notes == "Test note"


def test_req_reg_04_refused_band_saves_nothing(org, event, pool, make_swimmer, join, group_a):
    holder = make_swimmer("Alex", "Testperson")
    join(holder, group_a)
    hand_out_pool_band(org, add_swimmers(org, event, [holder])[0], "P12")
    with pytest.raises(EntryChangeRefused):
        register_on_site(org, event, details=_details(), band_code="P12")
    assert not Swimmer.objects.filter(email="riley@example.invalid").exists()


def test_band_is_optional(org, event):
    entry, band = register_on_site(org, event, details=_details())
    assert band is None and entry.pool_band is None


def test_existing_swimmer_from_another_group(org, event, pool, make_swimmer, join, group_b):
    swimmer = make_swimmer("Sam", "Testperson")
    join(swimmer, group_b)
    entry, _ = register_on_site(org, event, swimmer=swimmer, band_id=pool.pk)
    assert entry.swimmer == swimmer and entry.pool_band == pool
    assert swimmer.memberships.filter(group=event.group).exists()


def test_already_entered_swimmer_just_gets_the_band(org, event, pool, make_swimmer, join, group_a):
    swimmer = make_swimmer("Sam", "Testperson")
    join(swimmer, group_a)
    entry = add_swimmers(org, event, [swimmer])[0]
    again, band = register_on_site(org, event, swimmer=swimmer, band_code="04A1B2C3")
    assert again == entry and band == pool
    assert EventEntry.objects.filter(event=event, swimmer=swimmer).count() == 1


def test_closed_event_refuses(org, event):
    Event.objects.filter(pk=event.pk).update(state=Event.State.CLOSED)
    event.refresh_from_db()
    with pytest.raises(EntryChangeRefused):
        register_on_site(org, event, details=_details())


# --- Page ------------------------------------------------------------------------


def test_req_reg_04_one_screen_registers_and_returns_to_empty_form(client, org, url, pool, event):
    client.force_login(org)
    response = client.post(url, NEW | {"band_id": pool.pk, "band": ""}, follow=True)
    text = response.content.decode()
    assert "Riley Testperson registered for Test Swim with pool band P12." in text
    assert response.redirect_chain[-1][0] == url
    entry = EventEntry.objects.get(event=event, swimmer__email="riley@example.invalid")
    assert entry.pool_band == pool


def test_req_reg_13_matches_shown_on_same_screen(client, org, url, make_swimmer, join, group_b):
    same = make_swimmer("Riley", "Testperson", email="other@example.invalid")
    join(same, group_b)
    client.force_login(org)
    response = client.post(url, NEW | {"band": "P12"})
    text = response.content.decode()
    assert response.status_code == 200
    assert "Is this someone already on SwimTR?" in text
    assert "other@example.invalid" not in text  # limited summary only (REQ-REG-11)
    assert 'name="band" value="P12"' in text  # the band survives the match check
    assert not Swimmer.objects.filter(email="riley@example.invalid").exists()


def test_use_matched_swimmer(client, org, url, pool, event, make_swimmer, join, group_b):
    same = make_swimmer("Riley", "Testperson", email="other@example.invalid")
    join(same, group_b)
    client.force_login(org)
    client.post(url, NEW | {"swimmer_id": same.pk, "band": "P12"})
    entry = EventEntry.objects.get(event=event, swimmer=same)
    assert entry.pool_band == pool
    assert not Swimmer.objects.filter(email="riley@example.invalid").exists()


def test_none_of_these_creates_new(client, org, url, event, make_swimmer, join, group_b):
    same = make_swimmer("Riley", "Testperson", email="other@example.invalid")
    join(same, group_b)
    client.force_login(org)
    client.post(url, NEW | {"confirm_new": "1"})
    assert EventEntry.objects.filter(event=event, swimmer__email="riley@example.invalid").exists()


def test_refused_band_keeps_the_form(client, org, url):
    client.force_login(org)
    response = client.post(url, NEW | {"band": "NOPE"})
    text = response.content.decode()
    assert "Nothing was saved." in text
    assert 'value="Riley"' in text and 'value="NOPE"' in text
    assert not Swimmer.objects.filter(email="riley@example.invalid").exists()


def test_req_reg_17_only_my_groups_swimmer_cannot_be_picked(
    client, org, url, make_swimmer, join, group_b
):
    hidden = make_swimmer("Riley", "Testperson", only_my_groups=True)
    join(hidden, group_b)
    client.force_login(org)
    assert client.post(url, NEW | {"swimmer_id": hidden.pk}).status_code == 404


def test_req_sec_02_other_groups_event_is_404(client, make_organizer, group_b, url):
    client.force_login(make_organizer("org_b", group_b))
    assert client.get(url).status_code == 404
