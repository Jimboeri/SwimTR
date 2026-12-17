"""Personal bands across groups (P4-06c): REQ-WRB-10/11/12.
All personal data is obviously fake."""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from registry import bands
from registry.models import BandChange, Wristband

pytestmark = pytest.mark.django_db

Status = Wristband.Status


@pytest.fixture
def setup(make_swimmer, join, make_organizer, group_a, group_b):
    """Alex swims with groups A and B. Group A issued band A1 to Alex."""
    alex = make_swimmer("Alex", "Testperson")
    join(alex, group_a)
    join(alex, group_b)
    band = Wristband.objects.create(
        issuing_group=group_a,
        tag_uid="04A23B1C",
        label="A1",
        kind=Wristband.Kind.PERSONAL,
        status=Status.ALLOCATED,
        allocated_swimmer=alex,
    )
    return {
        "alex": alex,
        "band": band,
        "org_a": make_organizer("org_a", group_a),
        "org_b": make_organizer("org_b", group_b),
    }


def _lost_url(group, swimmer, band):
    return reverse("organizer:swimmer_band_lost", args=[group.pk, swimmer.pk, band.pk])


def test_req_wrb_12_issuing_group_can_mark_lost(client, setup, group_a):
    client.force_login(setup["org_a"])

    client.post(_lost_url(group_a, setup["alex"], setup["band"]))

    setup["band"].refresh_from_db()
    assert setup["band"].status == Status.LOST


def test_req_wrb_12_another_group_of_the_swimmer_can_mark_lost(client, setup, group_b):
    client.force_login(setup["org_b"])

    response = client.post(_lost_url(group_b, setup["alex"], setup["band"]), follow=True)

    band = setup["band"]
    band.refresh_from_db()
    assert band.status == Status.LOST
    assert "Band A1 (Test Group A) marked lost." in response.content.decode()
    [change] = BandChange.objects.filter(band=band)
    assert (change.old_value, change.new_value, change.changed_by) == (
        "allocated",
        "lost",
        setup["org_b"],
    )


def test_req_wrb_12_another_group_cannot_reallocate_change_kind_or_retire(
    setup, make_swimmer, join, group_a
):
    other = make_swimmer("Bea", "Second", phone="000 000 0456")
    join(other, group_a)
    band, org_b = setup["band"], setup["org_b"]

    with pytest.raises(PermissionDenied):
        bands.allocate(org_b, band, other)
    with pytest.raises(PermissionDenied):
        bands.unallocate(org_b, band)
    with pytest.raises(PermissionDenied):
        bands.set_kind(org_b, band, "pool")
    with pytest.raises(PermissionDenied):
        bands.set_status(org_b, band, Status.RETIRED)
    band.refresh_from_db()
    assert (band.status, band.allocated_swimmer) == (Status.ALLOCATED, setup["alex"])


def test_unrelated_group_cannot_mark_lost(client, setup, make_organizer, group_b):
    """Group C isn't one of Alex's groups."""
    from registry.models import SwimGroup

    group_c = SwimGroup.objects.create(name="Test Group C")
    org_c = make_organizer("org_c", group_c)
    client.force_login(org_c)

    with pytest.raises(PermissionDenied):
        bands.mark_lost(org_c, setup["band"])
    response = client.post(_lost_url(group_c, setup["alex"], setup["band"]))
    assert response.status_code == 404
    response = client.post(_lost_url(group_b, setup["alex"], setup["band"]))
    assert response.status_code == 404
    setup["band"].refresh_from_db()
    assert setup["band"].status == Status.ALLOCATED


def test_only_allocated_bands_are_marked_lost_this_way(client, setup, group_b):
    band = setup["band"]
    bands.set_status(setup["org_a"], band, Status.RETIRED)
    client.force_login(setup["org_b"])

    response = client.post(_lost_url(group_b, setup["alex"], band), follow=True)

    assert "not allocated" in response.content.decode()
    band.refresh_from_db()
    assert band.status == Status.RETIRED


def test_req_wrb_11_swimmer_page_shows_label_and_issuing_group_with_mark_lost(
    client, setup, group_b
):
    client.force_login(setup["org_b"])

    page = client.get(reverse("organizer:swimmer", args=[group_b.pk, setup["alex"].pk]))

    text = page.content.decode()
    assert "A1" in text and "Test Group A" in text
    assert _lost_url(group_b, setup["alex"], setup["band"]) in text
    # Group B can't open group A's band page.
    assert reverse("organizer:band", args=[group_b.pk, setup["band"].pk]) not in text


def test_req_wrb_10_issuing_a_new_band_lists_existing_ones_and_never_blocks(
    client, setup, group_b, make_organizer
):
    """Group B issues Alex a second band: it is allocated, and its page lists band A1
    from group A with a Mark lost button."""
    org_b = setup["org_b"]
    new = Wristband.objects.create(
        issuing_group=group_b, tag_uid="04FFEE11", label="B7", kind=Wristband.Kind.PERSONAL
    )
    client.force_login(org_b)

    client.post(
        reverse("organizer:band_change", args=[group_b.pk, new.pk]),
        {"action": "allocate", "swimmer": setup["alex"].pk},
    )
    page = client.get(reverse("organizer:band", args=[group_b.pk, new.pk]))

    new.refresh_from_db()
    assert (new.status, new.allocated_swimmer) == (Status.ALLOCATED, setup["alex"])
    assert [b.label for b in page.context["other_bands"]] == ["A1"]
    text = page.content.decode()
    assert "Test Group A" in text
    assert _lost_url(group_b, setup["alex"], setup["band"]) in text

    response = client.post(_lost_url(group_b, setup["alex"], setup["band"]), {"back_band": new.pk})

    assert response.url == reverse("organizer:band", args=[group_b.pk, new.pk])
    setup["band"].refresh_from_db()
    assert setup["band"].status == Status.LOST
