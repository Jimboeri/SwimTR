"""Create and set up events (P4-04): spec §6.1/§6.2, REQ-EVT-04/06/07, REQ-SEC-02."""

import datetime

import pytest
from django.urls import reverse

from events.models import Event

pytestmark = pytest.mark.django_db

State = Event.State


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def make_event(group_a, org):
    def _make(name="Test Swim", state=State.DRAFT, mode=Event.Mode.SINGLE_TAG_IN, group=None):
        return Event.objects.create(
            group=group or group_a,
            name=name,
            date=datetime.date(2027, 1, 9),
            mode=mode,
            state=state,
            created_by=org,
        )

    return _make


def _url(name, obj):
    return reverse(f"organizer:{name}", args=[obj.pk])


def _form(**overrides):
    data = {
        "name": "Test Harbour Swim",
        "date": "2027-01-09",
        "site": "Test Beach",
        "mode": Event.Mode.SINGLE_TAG_IN,
    }
    data.update(overrides)
    return data


# --- Create -----------------------------------------------------------------------


def test_create_event_as_draft(client, org, group_a):
    client.force_login(org)

    response = client.post(_url("event_add", group_a), _form(mode=Event.Mode.MULTI_LEG))

    event = Event.objects.get()
    assert response.url == _url("event", event)
    assert (event.group, event.name, event.date) == (
        group_a,
        "Test Harbour Swim",
        datetime.date(2027, 1, 9),
    )
    assert (event.site, event.mode, event.state) == ("Test Beach", "multi_leg", State.DRAFT)
    assert event.created_by == org


def test_site_starts_as_the_groups_usual_site(client, org, group_a):
    group_a.default_site = "Test Bay"
    group_a.save()
    client.force_login(org)

    response = client.get(_url("event_add", group_a))

    assert response.context["form"].initial["site"] == "Test Bay"


def test_form_says_location_and_lists_every_mode_without_a_blank(client, org, group_a):
    client.force_login(org)

    response = client.get(_url("event_add", group_a))

    form = response.context["form"]
    assert form["site"].label == "Location"
    assert [value for value, _ in form.fields["mode"].choices] == list(Event.Mode.values)
    assert form["mode"].initial == Event.Mode.SINGLE_TAG_IN
    assert "---------" not in response.content.decode()


@pytest.mark.parametrize("field", ["name", "date", "mode"])
def test_create_requires_name_date_and_mode(client, org, group_a, field):
    client.force_login(org)

    response = client.post(_url("event_add", group_a), _form(**{field: ""}))

    assert response.status_code == 200
    assert response.context["form"].errors[field]
    assert not Event.objects.exists()


def test_group_page_links_to_new_event(client, org, group_a):
    client.force_login(org)

    response = client.get(reverse("organizer:group", args=[group_a.pk]))

    assert _url("event_add", group_a) in response.content.decode()


# --- Edit only in Draft (REQ-EVT-04) ----------------------------------------------


def test_edit_draft_event(client, org, make_event):
    event = make_event()
    client.force_login(org)

    response = client.post(
        _url("event_edit", event), _form(name="Renamed Swim", mode=Event.Mode.SINGLE_AUTO)
    )

    assert response.url == _url("event", event)
    event.refresh_from_db()
    assert (event.name, event.mode) == ("Renamed Swim", "single_auto")


@pytest.mark.parametrize("state", [State.OPEN, State.RUNNING, State.CLOSED])
def test_req_evt_04_edit_only_in_draft(client, org, make_event, state):
    event = make_event(state=state)
    client.force_login(org)

    page = client.get(_url("event_edit", event), follow=True)
    client.post(_url("event_edit", event), _form(name="Renamed Swim"))

    assert "Only a draft event can be edited." in page.content.decode()
    event.refresh_from_db()
    assert event.name == "Test Swim"


def test_edit_button_only_on_draft(client, org, make_event):
    draft = make_event()
    opened = make_event(name="Open Swim", state=State.OPEN)
    client.force_login(org)

    assert _url("event_edit", draft) in client.get(_url("event", draft)).content.decode()
    assert _url("event_edit", opened) not in client.get(_url("event", opened)).content.decode()


# --- Open / Start (REQ-EVT-06/07) -------------------------------------------------


def test_open_then_start(client, org, make_event):
    event = make_event()
    client.force_login(org)

    client.post(_url("event_open", event))
    event.refresh_from_db()
    assert (event.state, event.opened_by) == (State.OPEN, org)

    client.post(_url("event_start", event))
    event.refresh_from_db()
    assert (event.state, event.started_by) == (State.RUNNING, org)


def test_req_evt_07_second_live_event_shows_message(client, org, make_event):
    make_event(name="Live Swim", state=State.OPEN)
    draft = make_event()
    client.force_login(org)

    response = client.post(_url("event_open", draft), follow=True)

    assert "This group already has an Open or Running event." in response.content.decode()
    draft.refresh_from_db()
    assert draft.state == State.DRAFT


def test_invalid_transition_shows_message(client, org, make_event):
    event = make_event()
    client.force_login(org)

    response = client.post(_url("event_start", event), follow=True)

    assert "Can&#x27;t go from Draft to Running." in response.content.decode()
    event.refresh_from_db()
    assert event.state == State.DRAFT


def test_transitions_need_post(client, org, make_event):
    event = make_event()
    client.force_login(org)

    assert client.get(_url("event_open", event)).status_code == 405
    event.refresh_from_db()
    assert event.state == State.DRAFT


# --- Phases (REQ-EVT-03/06) -----------------------------------------------------------


def test_req_evt_06_multi_leg_start_next_phase(client, org, make_event):
    event = make_event(mode=Event.Mode.MULTI_LEG, state=State.OPEN)
    client.force_login(org)
    client.post(_url("event_start", event))
    assert event.current_phase.number == 1

    page = client.get(_url("event", event))
    assert "Start phase 2" in page.content.decode()

    client.post(_url("event_next_phase", event), {"expected_phase": "1"})
    assert event.current_phase.number == 2


def test_req_evt_06_stale_next_phase_does_not_skip(client, org, make_event):
    """A double press sends the same expected phase twice: only one phase starts."""
    event = make_event(mode=Event.Mode.MULTI_LEG, state=State.OPEN)
    client.force_login(org)
    client.post(_url("event_start", event))

    client.post(_url("event_next_phase", event), {"expected_phase": "1"})
    response = client.post(_url("event_next_phase", event), {"expected_phase": "1"}, follow=True)

    assert event.current_phase.number == 2
    assert "Phase 2 is already current." in response.content.decode()


def test_single_leg_has_no_phase_button(client, org, make_event):
    event = make_event(state=State.RUNNING)
    client.force_login(org)

    page = client.get(_url("event", event))

    assert _url("event_next_phase", event) not in page.content.decode()


# --- Scoping (REQ-SEC-02) -------------------------------------------------------------


def test_req_sec_02_other_groups_events_not_reachable(
    client, make_organizer, group_a, group_b, make_event
):
    event = make_event()
    outsider = make_organizer("org_b", group_b)
    client.force_login(outsider)

    assert client.get(_url("event_add", group_a)).status_code == 404
    assert client.post(_url("event_add", group_a), _form()).status_code == 404
    assert client.get(_url("event_edit", event)).status_code == 404
    for name in ("event_open", "event_start", "event_next_phase"):
        assert client.post(_url(name, event)).status_code == 404
    event.refresh_from_db()
    assert event.state == State.DRAFT
    assert Event.objects.count() == 1
