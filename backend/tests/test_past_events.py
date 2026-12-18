"""Past events list (P4-16): REQ-RPT-03, REQ-SEC-02. All data is obviously fake."""

import datetime

import pytest
from django.urls import reverse

from events.models import Event

pytestmark = pytest.mark.django_db

State = Event.State


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def _event(group, name, date, state=State.CLOSED):
    return Event.objects.create(group=group, name=name, date=date, state=state)


def _url(group, **params):
    url = reverse("organizer:group_past_events", args=[group.pk])
    return url + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")


def _names(response):
    return [e.name for e in response.context["page"]]


def test_req_rpt_03_closed_events_newest_first(client, org, group_a):
    _event(group_a, "Older swim", datetime.date(2026, 3, 1))
    _event(group_a, "Newer swim", datetime.date(2027, 1, 9))
    _event(group_a, "Running swim", datetime.date(2027, 2, 1), state=State.RUNNING)
    _event(group_a, "Draft swim", datetime.date(2027, 3, 1), state=State.DRAFT)
    client.force_login(org)
    response = client.get(_url(group_a))
    assert _names(response) == ["Newer swim", "Older swim"]
    assert response.context["years"] == [2027, 2026]
    html = response.content.decode()
    newer = Event.objects.get(name="Newer swim")
    assert reverse("organizer:event_summary", args=[newer.pk]) in html
    assert reverse("organizer:event_summary_csv", args=[newer.pk]) in html


def test_req_rpt_03_filter_by_year(client, org, group_a):
    _event(group_a, "Older swim", datetime.date(2026, 3, 1))
    _event(group_a, "Newer swim", datetime.date(2027, 1, 9))
    client.force_login(org)
    assert _names(client.get(_url(group_a, year=2026))) == ["Older swim"]
    assert _names(client.get(_url(group_a, year="nonsense"))) == ["Newer swim", "Older swim"]


def test_req_rpt_03_paged(client, org, group_a, monkeypatch):
    from organizer import views

    monkeypatch.setattr(views, "PAST_PER_PAGE", 2)
    for day in range(1, 4):
        _event(group_a, f"Swim {day}", datetime.date(2027, 1, day))
    client.force_login(org)
    assert _names(client.get(_url(group_a))) == ["Swim 3", "Swim 2"]
    assert _names(client.get(_url(group_a, page=2))) == ["Swim 1"]


def test_req_sec_02_only_my_groups_events(client, org, group_a, group_b, make_organizer):
    _event(group_b, "Other group swim", datetime.date(2027, 1, 9))
    client.force_login(org)
    assert _names(client.get(_url(group_a))) == []
    assert client.get(_url(group_b)).status_code == 404


def test_group_page_links_to_past_events_and_limits_closed(client, org, group_a):
    for day in range(1, 8):
        _event(group_a, f"Closed {day}", datetime.date(2026, 1, day))
    _event(group_a, "Next swim", datetime.date(2027, 1, 9), state=State.DRAFT)
    client.force_login(org)
    response = client.get(reverse("organizer:group", args=[group_a.pk]))
    names = [e.name for e in response.context["events"]]
    assert names == ["Next swim", "Closed 7", "Closed 6", "Closed 5", "Closed 4", "Closed 3"]
    html = response.content.decode()
    assert "Past events (7)" in html and _url(group_a) in html
