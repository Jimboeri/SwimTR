"""Band page: allocate a personal band, change kind and status (P4-06d):
REQ-WRB-01/02/08/12, REQ-SEC-02. All personal data is obviously fake."""

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from registry import bands
from registry.models import Wristband

pytestmark = pytest.mark.django_db

Kind = Wristband.Kind
Status = Wristband.Status


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


@pytest.fixture
def swimmer(make_swimmer, join, group_a):
    s = make_swimmer("Alex", "Testperson")
    join(s, group_a)
    return s


@pytest.fixture
def make_band(group_a):
    def _make(kind=Kind.PERSONAL, label="B1", uid="04A23B1C", **kwargs):
        return Wristband.objects.create(
            issuing_group=group_a, tag_uid=uid, label=label, kind=kind, **kwargs
        )

    return _make


def _url(name, band):
    return reverse(f"organizer:{name}", args=[band.issuing_group_id, band.pk])


def _change(client, band, **data):
    return client.post(_url("band_change", band), data, follow=True)


def test_req_wrb_02_allocate_personal_band(client, org, swimmer, make_band):
    band = make_band()
    client.force_login(org)

    response = _change(client, band, action="allocate", swimmer=swimmer.pk)

    band.refresh_from_db()
    assert (band.status, band.allocated_swimmer) == (Status.ALLOCATED, swimmer)
    assert band.identifies_swimmer
    assert "allocated to Alex Testperson" in response.content.decode()


def test_reallocate_and_take_back(client, org, swimmer, make_swimmer, join, group_a, make_band):
    other = make_swimmer("Bea", "Second", phone="000 000 0456")
    join(other, group_a)
    band = make_band(status=Status.ALLOCATED, allocated_swimmer=swimmer)
    client.force_login(org)

    _change(client, band, action="allocate", swimmer=other.pk)
    band.refresh_from_db()
    assert band.allocated_swimmer == other

    _change(client, band, action="unallocate")
    band.refresh_from_db()
    assert (band.status, band.allocated_swimmer) == (Status.AVAILABLE, None)


def test_pool_band_cannot_be_allocated(client, org, swimmer, make_band):
    band = make_band(kind=Kind.POOL)
    client.force_login(org)

    response = _change(client, band, action="allocate", swimmer=swimmer.pk)

    assert "Only a personal band can be allocated." in response.content.decode()
    band.refresh_from_db()
    assert band.allocated_swimmer is None


def test_allocate_only_to_the_groups_swimmers(client, org, make_swimmer, join, group_b, make_band):
    outsider = make_swimmer("Dana", "Outside")
    join(outsider, group_b)
    band = make_band()
    client.force_login(org)

    response = client.post(
        _url("band_change", band), {"action": "allocate", "swimmer": outsider.pk}
    )

    assert response.status_code == 404
    with pytest.raises(bands.BandChangeRefused):
        bands.allocate(org, band, outsider)
    band.refresh_from_db()
    assert band.allocated_swimmer is None


def test_req_wrb_01_change_kind_while_available(client, org, make_band):
    band = make_band()
    client.force_login(org)

    _change(client, band, action="kind", kind="pool")

    band.refresh_from_db()
    assert band.kind == Kind.POOL


def test_kind_cannot_change_while_allocated(client, org, swimmer, make_band):
    band = make_band(status=Status.ALLOCATED, allocated_swimmer=swimmer)
    client.force_login(org)

    response = _change(client, band, action="kind", kind="pool")

    assert "can only change while it is available" in response.content.decode()
    band.refresh_from_db()
    assert band.kind == Kind.PERSONAL


def test_req_wrb_08_lost_band_no_longer_identifies_swimmer(client, org, swimmer, make_band):
    band = make_band(status=Status.ALLOCATED, allocated_swimmer=swimmer)
    client.force_login(org)

    _change(client, band, action="status", status="lost")

    band.refresh_from_db()
    assert band.status == Status.LOST
    assert band.allocated_swimmer == swimmer  # kept for the record
    assert not band.identifies_swimmer


def test_lost_band_found_again_is_available(client, org, swimmer, make_band):
    band = make_band(status=Status.LOST, allocated_swimmer=swimmer)
    client.force_login(org)

    _change(client, band, action="status", status="available")

    band.refresh_from_db()
    assert (band.status, band.allocated_swimmer) == (Status.AVAILABLE, None)


def test_retire_and_lost_band_cannot_be_allocated(client, org, swimmer, make_band):
    band = make_band()
    client.force_login(org)
    _change(client, band, action="status", status="retired")

    response = _change(client, band, action="allocate", swimmer=swimmer.pk)

    assert "Mark it available first." in response.content.decode()
    band.refresh_from_db()
    assert (band.status, band.allocated_swimmer) == (Status.RETIRED, None)


def test_handed_out_band_is_managed_from_its_event(client, org, make_band):
    band = make_band(kind=Kind.POOL, status=Status.HANDED_OUT)
    client.force_login(org)

    page = client.get(_url("band", band)).content.decode()
    response = _change(client, band, action="status", status="lost")

    assert "handed out in an event" in page
    assert "Collect it first." in response.content.decode()
    band.refresh_from_db()
    assert band.status == Status.HANDED_OUT


def test_band_list_links_to_band_page(client, org, group_a, make_band):
    band = make_band()
    client.force_login(org)

    response = client.get(reverse("organizer:group_bands", args=[group_a.pk]))

    assert _url("band", band) in response.content.decode()


def test_req_wrb_12_only_issuing_group_changes_a_band(
    client, make_organizer, group_b, swimmer, join, make_band
):
    """Group B's organizer can't change group A's band, even for a shared swimmer."""
    join(swimmer, group_b)
    band = make_band(status=Status.ALLOCATED, allocated_swimmer=swimmer)
    org_b = make_organizer("org_b", group_b)
    client.force_login(org_b)

    assert client.get(_url("band", band)).status_code == 404
    response = client.post(_url("band_change", band), {"action": "status", "status": "retired"})
    assert response.status_code == 404
    with pytest.raises(PermissionDenied):
        bands.set_status(org_b, band, Status.RETIRED)
    band.refresh_from_db()
    assert band.status == Status.ALLOCATED
