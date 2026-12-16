"""Wristband register: band list and add bands (P4-06): REQ-WRB-01/11, REQ-SEC-02."""

import pytest
from django.urls import reverse

from registry.models import Wristband

pytestmark = pytest.mark.django_db


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def _url(name, group, **query):
    url = reverse(f"organizer:{name}", args=[group.pk])
    if query:
        url += "?" + "&".join(f"{k}={v}" for k, v in query.items())
    return url


def _band(group, uid, label, kind=Wristband.Kind.POOL):
    return Wristband.objects.create(issuing_group=group, tag_uid=uid, label=label, kind=kind)


def test_req_wrb_01_add_band_with_normalised_uid(client, org, group_a):
    client.force_login(org)

    response = client.post(
        _url("band_add", group_a),
        {"tag_uid": "04:a2:3b:1c:5d:6e:80", "label": " P12 ", "kind": "pool"},
    )

    band = Wristband.objects.get()
    assert (band.tag_uid, band.label, band.kind, band.status) == (
        "04A23B1C5D6E80",
        "P12",
        "pool",
        "available",
    )
    assert band.issuing_group == group_a
    # Ready for the next band, keeping the kind.
    assert response.url == _url("band_add", group_a, kind="pool")


def test_next_band_form_keeps_the_kind(client, org, group_a):
    client.force_login(org)

    response = client.get(_url("band_add", group_a, kind="personal"))

    assert response.context["form"]["kind"].initial == "personal"


def test_uid_field_comes_first_and_enter_moves_to_label(client, org, group_a):
    client.force_login(org)

    response = client.get(_url("band_add", group_a))

    form = response.context["form"]
    assert list(form.fields) == ["tag_uid", "label", "kind"]
    html = response.content.decode()
    assert 'id="id_tag_uid"' in html and "autofocus" in html
    assert 'document.getElementById("id_label").focus()' in html


def test_duplicate_uid_in_own_group_is_refused(client, org, group_a):
    _band(group_a, "04A23B1C", "P1")
    client.force_login(org)

    response = client.post(
        _url("band_add", group_a), {"tag_uid": "04-a2-3b-1c", "label": "P2", "kind": "pool"}
    )

    assert response.status_code == 200
    assert "This band is already registered as P1." in response.content.decode()
    assert Wristband.objects.count() == 1


def test_req_wrb_11_duplicate_uid_of_another_group_shows_no_details(client, org, group_a, group_b):
    _band(group_b, "04A23B1C", "Secret-B7")
    client.force_login(org)

    response = client.post(
        _url("band_add", group_a), {"tag_uid": "04A23B1C", "label": "P2", "kind": "pool"}
    )

    text = response.content.decode()
    assert "already registered by another group" in text
    assert "Secret-B7" not in text and "Test Group B" not in text
    assert Wristband.objects.count() == 1


def test_label_must_be_unique_in_the_group(client, org, group_a, group_b):
    _band(group_a, "04A23B1C", "P1")
    _band(group_b, "04A23B1D", "P2")  # another group's label doesn't clash
    client.force_login(org)

    clash = client.post(
        _url("band_add", group_a), {"tag_uid": "04A23B1E", "label": "p1", "kind": "pool"}
    )
    ok = client.post(
        _url("band_add", group_a), {"tag_uid": "04A23B1F", "label": "P2", "kind": "pool"}
    )

    assert "Your group already has a band labelled p1." in clash.content.decode()
    assert ok.status_code == 302


@pytest.mark.parametrize("field", ["tag_uid", "label"])
def test_uid_and_label_are_required(client, org, group_a, field):
    client.force_login(org)
    data = {"tag_uid": "04A23B1C", "label": "P1", "kind": "pool", field: ""}

    response = client.post(_url("band_add", group_a), data)

    assert response.context["form"].errors[field]
    assert not Wristband.objects.exists()


def test_bad_uid_is_explained(client, org, group_a):
    client.force_login(org)

    response = client.post(
        _url("band_add", group_a), {"tag_uid": "hello", "label": "P1", "kind": "pool"}
    )

    assert "Tag UID must be hexadecimal" in response.content.decode()


def test_list_shows_the_groups_bands_only(client, org, group_a, group_b):
    _band(group_a, "04A23B1C", "P1")
    _band(group_b, "04A23B1D", "B1")
    client.force_login(org)

    response = client.get(_url("group_bands", group_a))

    assert [b.label for b in response.context["bands"]] == ["P1"]
    assert response.context["total"] == 1


def test_list_filter_by_label_or_uid(client, org, group_a):
    _band(group_a, "04A23B1C", "P1")
    _band(group_a, "04FFEE11", "P2")
    client.force_login(org)

    by_label = client.get(_url("group_bands", group_a, q="p2"))
    by_uid = client.get(_url("group_bands", group_a, q="a2:3b"))

    assert [b.label for b in by_label.context["bands"]] == ["P2"]
    assert [b.label for b in by_uid.context["bands"]] == ["P1"]


def test_group_page_links_to_bands(client, org, group_a):
    client.force_login(org)

    response = client.get(reverse("organizer:group", args=[group_a.pk]))

    assert _url("group_bands", group_a) in response.content.decode()


def test_req_sec_02_other_groups_bands_not_reachable(client, make_organizer, group_a, group_b):
    client.force_login(make_organizer("org_b", group_b))

    assert client.get(_url("group_bands", group_a)).status_code == 404
    assert client.get(_url("band_add", group_a)).status_code == 404
    response = client.post(
        _url("band_add", group_a), {"tag_uid": "04A23B1C", "label": "P1", "kind": "pool"}
    )
    assert response.status_code == 404
    assert not Wristband.objects.exists()
