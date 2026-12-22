"""Django admin for super users (P2-09)."""

import datetime
import uuid

import pytest
from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from events.models import Event, EventEntry
from events.services import open_event, start_event
from registry.models import GroupMembership, SwimGroup, Swimmer, SwimmerChange, Wristband
from tagging.models import Device, Review, TagEvent

pytestmark = pytest.mark.django_db

T0 = datetime.datetime(2026, 1, 10, 9, 0, tzinfo=datetime.UTC)


@pytest.fixture
def superuser():
    return get_user_model().objects.create_superuser("admin", password="x-test-pass-1")


@pytest.fixture
def client(client, superuser):
    client.force_login(superuser)
    return client


def url(model, action, *args):
    meta = model._meta
    return reverse(f"admin:{meta.app_label}_{meta.model_name}_{action}", args=args)


def inline_management(prefix, total=0, initial=0):
    return {
        f"{prefix}-TOTAL_FORMS": str(total),
        f"{prefix}-INITIAL_FORMS": str(initial),
        f"{prefix}-MIN_NUM_FORMS": "0",
        f"{prefix}-MAX_NUM_FORMS": "1000",
    }


SWIMMER_FORM = {
    "first_name": "Alex",
    "last_name": "Example",
    "email": "alex.example@example.com",
    "emergency_contact_name": "Test Contact",
    "emergency_contact_phone": "000 000 0123",
    "birth_month": "",
    "birth_year": "",
    **inline_management("memberships"),
    **inline_management("changes"),
}


# --- Registration ------------------------------------------------------------------


def test_every_model_has_an_admin_page(client):
    for model in (
        SwimGroup,
        Swimmer,
        Wristband,
        SwimmerChange,
        Event,
        EventEntry,
        Device,
        TagEvent,
        Review,
    ):
        assert admin.site.is_registered(model), model
        assert client.get(url(model, "changelist")).status_code == 200, model


def test_django_permission_groups_are_hidden():
    assert not admin.site.is_registered(Group)


# --- Done when: group, two organizers, swimmers and bands --------------------------


def test_super_user_sets_up_a_group_with_swimmers_and_bands(client, make_organizer):
    org1 = make_organizer("org1")
    org2 = make_organizer("org2")

    response = client.post(
        url(SwimGroup, "add"),
        {
            "name": "Test Group",
            "default_site": "Test Beach",
            "duplicate_window_seconds": "30",
            "organizers": [org1.pk, org2.pk],
        },
    )
    assert response.status_code == 302, response.content
    group = SwimGroup.objects.get(name="Test Group")
    assert set(group.organizers.all()) == {org1, org2}

    data = {
        **SWIMMER_FORM,
        **inline_management("memberships", total=1),
        "memberships-0-group": group.pk,
        "memberships-0-notes": "",
    }
    response = client.post(url(Swimmer, "add"), data)
    assert response.status_code == 302, response.content
    swimmer = Swimmer.objects.get(last_name="Example")
    membership = GroupMembership.objects.get(swimmer=swimmer, group=group)
    assert membership.added_by.username == "admin"

    response = client.post(
        url(Wristband, "add"),
        {
            "issuing_group": group.pk,
            "tag_uid": "de:ad:be:ef",
            "label": "17",
            "kind": "personal",
            "allocated_swimmer": swimmer.pk,
            "status": "allocated",
        },
    )
    assert response.status_code == 302, response.content
    band = Wristband.objects.get(label="17")
    assert band.tag_uid == "DEADBEEF"  # normalised on every input path


def test_swimmer_without_email_is_rejected(client):
    response = client.post(url(Swimmer, "add"), {**SWIMMER_FORM, "email": ""})
    assert response.status_code == 200  # form redisplayed with an error
    assert not Swimmer.objects.exists()


# --- Swimmer history and protection (REQ-REG-14) -----------------------------------


def test_req_reg_14_admin_edit_is_recorded(client, make_swimmer, superuser):
    swimmer = make_swimmer("Alex", "Example", email="alex.example@example.com")

    response = client.post(
        url(Swimmer, "change", swimmer.pk),
        {**SWIMMER_FORM, "email": "alex.new@example.com"},
    )

    assert response.status_code == 302, response.content
    swimmer.refresh_from_db()
    assert swimmer.email == "alex.new@example.com"
    change = SwimmerChange.objects.get(swimmer=swimmer)
    assert (change.field, change.new_value, change.changed_by) == (
        "email",
        "alex.new@example.com",
        superuser,
    )


def test_unchanged_save_records_nothing(client, make_swimmer):
    swimmer = make_swimmer("Alex", "Example", email="alex.example@example.com")
    client.post(url(Swimmer, "change", swimmer.pk), SWIMMER_FORM)
    assert not SwimmerChange.objects.exists()


def test_swimmers_cannot_be_deleted_in_admin(client, make_swimmer):
    swimmer = make_swimmer()
    assert client.get(url(Swimmer, "delete", swimmer.pk)).status_code == 403


# --- Audit trail is view only -----------------------------------------------------


@pytest.fixture
def running(group_a, make_swimmer, superuser):
    event = Event.objects.create(
        group=group_a, name="Test", date=T0.date(), mode=Event.Mode.SINGLE_TAG_IN
    )
    event = start_event(open_event(event, superuser), superuser)
    entry = EventEntry.objects.create(event=event, swimmer=make_swimmer())
    _, token_hash = Device.new_token()
    device = Device.objects.create(event=event, label="Exit 1", token_hash=token_hash)
    tag = TagEvent.objects.create(
        scan_uuid=uuid.uuid4(),
        device=device,
        event=event,
        tag_uid="DEADBEEF",
        entry=entry,
        action="in",
        outcome="matched",
        device_time=T0,
    )
    review = Review.objects.create(
        entry=entry,
        reviewer=superuser,
        previous_status="in_water",
        previous_needs_review=False,
        new_status="out",
        reason="Checked on the beach",
    )
    return event, entry, device, tag, review


def test_tag_events_and_reviews_are_view_only(client, running):
    _, _, _, tag, review = running
    for model, obj in ((TagEvent, tag), (Review, review)):
        assert client.get(url(model, "change", obj.pk)).status_code == 200  # can view
        assert client.get(url(model, "add")).status_code == 403
        assert client.get(url(model, "delete", obj.pk)).status_code == 403
        response = client.post(url(model, "change", obj.pk), {})
        assert response.status_code == 403


def test_devices_cannot_be_added_in_admin(client):
    assert client.get(url(Device, "add")).status_code == 403


def test_event_state_is_read_only(client, running):
    event = running[0]
    response = client.post(
        url(Event, "change", event.pk),
        {
            "name": "Renamed",
            "date": "2026-01-10",
            "site": "",
            "state": "draft",  # ignored: read-only
            **inline_management("phases"),
        },
    )
    assert response.status_code == 302, response.content
    event.refresh_from_db()
    assert (event.name, event.state) == ("Renamed", Event.State.RUNNING)


def test_entry_status_is_recalculated_on_save(client, running):
    event, entry, *_ = running
    response = client.post(
        url(EventEntry, "change", entry.pk),
        {
            "event": event.pk,
            "swimmer": entry.swimmer.pk,
            "loan_band": "",
            "band_collected_at_0": "",
            "band_collected_at_1": "",
            "band_collected_by": "",
            "active": "on",
            "status": "in_water",  # ignored: read-only
        },
    )
    assert response.status_code == 302, response.content
    entry.refresh_from_db()
    # Tag-in then a review setting Out: the engine's answer, not the form's.
    assert (entry.status, entry.needs_review) == ("out", False)


def test_wristband_form_reports_bad_tag_uid(client, group_a):
    response = client.post(
        url(Wristband, "add"),
        {"issuing_group": group_a.pk, "tag_uid": "not-hex", "kind": "loan", "status": "available"},
    )
    assert response.status_code == 200
    assert b"hexadecimal" in response.content
    assert not Wristband.objects.exists()


# --- Event actions (P2-09a) -------------------------------------------------------


def act(client, action, *events):
    return client.post(
        url(Event, "changelist"),
        {"action": action, "_selected_action": [e.pk for e in events]},
        follow=True,
    )


def page_messages(response):
    return [str(m) for m in response.context["messages"]]


@pytest.fixture
def draft(group_a):
    return Event.objects.create(
        group=group_a, name="Test", date=T0.date(), mode=Event.Mode.MULTI_LEG
    )


def test_admin_opens_and_starts_an_event(client, draft, superuser):
    act(client, "open_events", draft)
    response = act(client, "start_events", draft)

    draft.refresh_from_db()
    assert draft.state == Event.State.RUNNING
    assert draft.started_by == superuser
    assert draft.current_phase.number == 1
    assert page_messages(response) == ["Test (2026-01-10): started."]


def test_admin_starts_next_phase(client, draft):
    act(client, "open_events", draft)
    act(client, "start_events", draft)
    act(client, "start_next_phase", draft)

    draft.refresh_from_db()
    assert draft.current_phase.number == 2


def test_admin_invalid_transition_is_reported_not_raised(client, draft):
    response = act(client, "start_events", draft)  # Draft can't start

    assert response.status_code == 200
    draft.refresh_from_db()
    assert draft.state == Event.State.DRAFT
    [message] = page_messages(response)
    assert message.startswith("Test (2026-01-10): not started.")


def test_admin_close_refused_while_someone_is_not_confirmed_safe(client, running):
    event, entry, *_ = running
    entry.refresh_from_db()
    EventEntry.objects.filter(pk=entry.pk).update(status="in_water")

    response = act(client, "close_events", event)

    event.refresh_from_db()
    assert event.state == Event.State.RUNNING
    assert "1 swimmer(s) not confirmed safe" in page_messages(response)[0]


def test_admin_closes_when_everyone_is_confirmed_safe(client, running, superuser):
    event, entry, *_ = running
    EventEntry.objects.filter(pk=entry.pk).update(status="out", needs_review=False)
    Device.objects.filter(event=event).update(last_sync_at=timezone.now(), unsent_scans=0)

    act(client, "close_events", event)

    event.refresh_from_db()
    assert (event.state, event.closed_by) == (Event.State.CLOSED, superuser)


def test_req_evt_10_admin_close_refused_while_a_phone_has_not_synced(client, running):
    event, entry, *_ = running
    EventEntry.objects.filter(pk=entry.pk).update(status="out", needs_review=False)

    response = act(client, "close_events", event)

    event.refresh_from_db()
    assert event.state == Event.State.RUNNING
    assert "phone(s) may hold unsent scans" in page_messages(response)[0]
