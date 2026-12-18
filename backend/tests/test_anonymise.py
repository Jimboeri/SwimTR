"""Anonymise a swimmer (P4-17): REQ-PRV-04, REQ-PRV-03. All data is obviously fake."""

import datetime

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from events.models import Event, EventEntry
from registry.anonymise import AnonymiseRefused, anonymise
from registry.models import BandChange, GroupMembership, Swimmer, SwimmerChange, Wristband
from registry.services import update_swimmer_details
from registry.visibility import possible_matches, search_swimmers

pytestmark = pytest.mark.django_db

PERSONAL = (
    "Annabel",
    "Fakeperson",
    "annabel.fake@example.com",
    "Test Contact",
    "000 000 0789",
)


@pytest.fixture
def admin_user(db):
    return get_user_model().objects.create_superuser(
        "super", email="super@example.com", password="x-test-pass-1"
    )


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def swimmer(make_swimmer, group_a, group_b, join, org):
    s = make_swimmer(
        "Annabel",
        "Fakeperson",
        email="annabel.fake@example.com",
        phone="000 000 0789",
        birth_month=3,
        birth_year=1990,
    )
    join(s, group_a, notes="Group A note about Annabel")
    join(s, group_b, notes="Group B note")
    update_swimmer_details(org, s, first_name="Annabelle")
    update_swimmer_details(org, s, first_name="Annabel")
    return s


def _closed_event_with_entry(group, swimmer):
    event = Event.objects.create(
        group=group, name="Closed swim", date=datetime.date(2026, 3, 1), state=Event.State.CLOSED
    )
    return EventEntry.objects.create(event=event, swimmer=swimmer)


def _all_text(swimmer) -> str:
    """Every stored value that could hold the swimmer's personal details."""
    s = Swimmer.objects.get(pk=swimmer.pk)
    values = [getattr(s, f.attname) for f in Swimmer._meta.concrete_fields]
    values += list(GroupMembership.objects.filter(swimmer=s).values_list("notes", flat=True))
    for change in SwimmerChange.objects.filter(swimmer=s):
        values += [change.old_value, change.new_value]
    return " ".join(str(v) for v in values)


def test_req_prv_04_no_personal_data_remains(admin_user, swimmer):
    assert "Annabel" in _all_text(swimmer)
    anonymise(admin_user, swimmer)
    text = _all_text(swimmer)
    for value in [*PERSONAL, "Annabelle", "1990", "Group A note", "Group B note"]:
        assert value not in text
    s = Swimmer.objects.get(pk=swimmer.pk)
    assert s.full_name == f"Anonymised swimmer {s.pk}"
    assert s.birth_month is None and s.birth_year is None
    assert s.is_anonymised and s.anonymised_by == admin_user
    # The history rows stay (who changed which field, when), without the values.
    assert SwimmerChange.objects.filter(swimmer=s).count() == 2


def test_req_prv_03_event_records_kept(admin_user, swimmer, group_a, client, org):
    entry = _closed_event_with_entry(group_a, swimmer)
    anonymise(admin_user, swimmer)
    entry.refresh_from_db()
    assert entry.swimmer_id == swimmer.pk
    client.force_login(org)
    response = client.get(reverse("organizer:event_summary", args=[entry.event_id]))
    assert response.status_code == 200
    html = response.content.decode()
    assert "Anonymised" in html
    assert "Annabel" not in html


def test_req_prv_04_refused_while_entered_in_open_event(admin_user, swimmer, group_a):
    event = Event.objects.create(
        group=group_a,
        name="Running swim",
        date=datetime.date(2026, 3, 1),
        state=Event.State.RUNNING,
    )
    EventEntry.objects.create(event=event, swimmer=swimmer)
    with pytest.raises(AnonymiseRefused, match="Running swim"):
        anonymise(admin_user, swimmer)
    assert Swimmer.objects.get(pk=swimmer.pk).first_name == "Annabel"


def test_req_prv_04_super_user_only(org, swimmer):
    with pytest.raises(PermissionDenied):
        anonymise(org, swimmer)
    assert not Swimmer.objects.get(pk=swimmer.pk).is_anonymised


def test_req_prv_04_personal_band_taken_back(admin_user, swimmer, group_a):
    band = Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04A1B2C3",
        label="P1",
        kind=Wristband.Kind.PERSONAL,
        status=Wristband.Status.ALLOCATED,
        allocated_swimmer=swimmer,
    )
    anonymise(admin_user, swimmer)
    band.refresh_from_db()
    assert band.allocated_swimmer is None
    assert band.status == Wristband.Status.AVAILABLE
    assert BandChange.objects.filter(band=band, old_swimmer=swimmer).exists()


def test_req_prv_04_not_found_or_edited_afterwards(admin_user, swimmer, org, client, group_a):
    anonymise(admin_user, swimmer)
    assert search_swimmers(org, "Anonymised") == []
    assert possible_matches(admin_user, "Anonymised", f"swimmer {swimmer.pk}", "") == []
    with pytest.raises(PermissionDenied):
        update_swimmer_details(org, swimmer, first_name="Again")
    client.force_login(org)
    listing = client.get(reverse("organizer:group_swimmers", args=[group_a.pk]))
    assert list(listing.context["memberships"]) == []
    edit = client.get(reverse("organizer:swimmer_edit", args=[group_a.pk, swimmer.pk]))
    assert edit.status_code == 302


def test_req_prv_04_admin_confirm_page(admin_user, swimmer, client):
    client.force_login(admin_user)
    url = reverse("admin:registry_swimmer_anonymise", args=[swimmer.pk])
    page = client.get(url)
    assert page.status_code == 200
    assert "can't be undone" in page.content.decode()
    assert not Swimmer.objects.get(pk=swimmer.pk).is_anonymised  # GET changes nothing
    response = client.post(url)
    assert response.status_code == 302
    assert Swimmer.objects.get(pk=swimmer.pk).is_anonymised


def test_req_prv_04_admin_view_refused_to_organizers(org, swimmer, client):
    org.is_staff = True
    org.save()
    client.force_login(org)
    url = reverse("admin:registry_swimmer_anonymise", args=[swimmer.pk])
    assert client.post(url).status_code in (302, 403)
    assert not Swimmer.objects.get(pk=swimmer.pk).is_anonymised
