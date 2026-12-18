"""CSV import with preview (P4-03): REQ-REG-02, REQ-REG-13, REQ-SEC-02.
All data is obviously fake."""

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from registry import csv_import
from registry.models import GroupMembership, Swimmer

pytestmark = pytest.mark.django_db

HEADER = "first_name,last_name,email,emergency_contact_name,emergency_contact_phone\n"


def _row(first, last, email=None, contact="Test Contact", phone="000 000 0123"):
    email = f"{first}.{last}@example.com".lower() if email is None else email
    return f"{first},{last},{email},{contact},{phone}\n"


@pytest.fixture
def org(make_organizer, group_a):
    return make_organizer("org_a", group_a)


def _url(group):
    return reverse("organizer:swimmer_import", args=[group.pk])


def _upload(client, group, text: str, name="swimmers.csv"):
    file = SimpleUploadedFile(name, text.encode("utf-8"), content_type="text/csv")
    return client.post(_url(group), {"file": file})


def _confirm(client, group, text: str, **decisions):
    data = {"confirm": "1", "csv": text}
    data.update({f"row_{line.removeprefix('line')}": d for line, d in decisions.items()})
    return client.post(_url(group), data)


# --- Parsing and checks ------------------------------------------------------------


def test_req_reg_02_missing_email_column_rejects_file():
    text = "first_name,last_name,emergency_contact_name,emergency_contact_phone\nA,B,C,1\n"
    preview = csv_import.parse(text)
    assert preview.file_errors == ["Missing column: Email."]
    assert preview.rows == []


def test_req_reg_02_missing_email_value_is_row_error():
    text = HEADER + _row("Ann", "Test", email="") + _row("Ben", "Test")
    rows = csv_import.parse(text).rows
    assert [r.status for r in rows] == ["error", "new"]
    assert "Email is missing." in rows[0].errors


def test_req_reg_02_row_errors_reported():
    text = (
        "First name,Surname,Email,Emergency contact,Emergency phone,Birth month,Birth year\n"
        "Ann,Test,not-an-email,Test Contact,000,3,1990\n"
        "Ben,Test,ben@example.com,Test Contact,000,13,1990\n"
        "Cat,Test,cat@example.com,Test Contact,000,4,\n"
        "Dan,Test,dan@example.com,Test Contact,000,May,1990\n"
        ",,,,,,\n"
        "Eve,Test,eve@example.com,Test Contact,000,4,1991\n"
    )
    rows = csv_import.parse(text).rows
    assert [r.line for r in rows] == [2, 3, 4, 5, 7]  # blank row skipped
    assert [r.status for r in rows] == ["error", "error", "error", "error", "new"]
    assert any(e.startswith("Email:") for e in rows[0].errors)
    assert any(e.startswith("Birth month:") for e in rows[1].errors)
    assert "Birth month needs the birth year too." in rows[2].errors
    assert "Birth month must be a number." in rows[3].errors
    assert rows[4].details["birth_month"] == 4


def test_req_reg_02_duplicates_within_file():
    text = HEADER + _row("Ann", "Test") + _row("ann", "TEST", email="ANN.test@example.com")
    text += _row("Ann", "Test", email="other@example.com")  # same name, other email: kept
    rows = csv_import.parse(text).rows
    assert [r.status for r in rows] == ["new", "duplicate", "new"]
    assert rows[1].duplicate_of == 2


def test_semicolon_file_and_ignored_columns():
    text = "first_name;last_name;email;emergency_contact_name;emergency_contact_phone;shoe\n"
    text += "Ann;Test;ann@example.com;Test Contact;000;42\n"
    preview = csv_import.parse(text)
    assert preview.ignored_columns == ["shoe"]
    assert preview.rows[0].status == "new"


def test_excel_encoding_decoded():
    assert csv_import.decode("Zoë".encode("cp1252")) == "Zoë"
    assert csv_import.decode("\ufeffZoë".encode()) == "Zoë"


# --- Preview page ------------------------------------------------------------------


def test_req_reg_02_preview_saves_nothing(client, org, group_a):
    client.force_login(org)
    response = _upload(client, group_a, HEADER + _row("Ann", "Test") + _row("Ben", "Test", ""))
    assert response.status_code == 200
    assert response.context["preview"].new == 1
    assert response.context["preview"].errors == 1
    assert "Email is missing." in response.content.decode()
    assert not Swimmer.objects.exists()


def test_req_reg_02_upload_without_email_column_shows_error(client, org, group_a):
    client.force_login(org)
    response = _upload(client, group_a, "first_name,last_name\nAnn,Test\n")
    assert response.status_code == 200
    assert "Missing columns: Email" in response.context["upload_error"]


def test_req_reg_13_preview_shows_limited_matches(
    client, org, group_a, make_swimmer, group_b, join
):
    other = make_swimmer("Ann", "Test", email="ann.other@example.com", phone="000 000 0456")
    join(other, group_b)
    client.force_login(org)
    response = _upload(client, group_a, HEADER + _row("Ann", "Test"))
    row = response.context["rows"][0]["row"]
    assert row.status == "match"
    assert [m.swimmer_id for m in row.matches] == [other.pk]
    assert row.default == ""  # name only: the organizer must choose
    html = response.content.decode()
    assert "phone ends 456" in html
    assert "ann.other@example.com" not in html  # stored email not revealed (REQ-REG-11)


def test_req_reg_13_exact_match_defaults(org, group_a, group_b, make_swimmer, join):
    in_group = make_swimmer("Ann", "Test")
    join(in_group, group_a)
    elsewhere = make_swimmer("Ben", "Test")
    join(elsewhere, group_b)
    rows = csv_import.preview(org, group_a, HEADER + _row("Ann", "Test") + _row("Ben", "Test")).rows
    assert rows[0].default == "skip"  # already in this group
    assert rows[1].default == f"use:{elsewhere.pk}"


# --- Save ---------------------------------------------------------------------------


def test_req_reg_02_confirm_creates_valid_rows(client, org, group_a):
    text = "first_name,last_name,email,emergency_contact_name,emergency_contact_phone,notes\n"
    text += "Ann,Test,ann.test@example.com,Test Contact,000,Fast\n"
    text += "Ben,Test,,Test Contact,000,\n"
    text += "Ann,Test,ann.test@example.com,Test Contact,000,\n"
    client.force_login(org)
    response = _confirm(client, group_a, text)
    assert response.status_code == 302
    ann = Swimmer.objects.get()
    assert ann.full_name == "Ann Test"
    membership = GroupMembership.objects.get(swimmer=ann, group=group_a)
    assert membership.notes == "Fast"
    assert membership.added_by == org


def test_req_reg_13_confirm_follows_decisions(client, org, group_a, group_b, make_swimmer, join):
    ann = make_swimmer("Ann", "Test", email="ann.other@example.com")
    join(ann, group_b)
    ben = make_swimmer("Ben", "Test", email="ben.other@example.com")
    join(ben, group_b)
    cat = make_swimmer("Cat", "Test", email="cat.other@example.com")
    join(cat, group_b)
    text = HEADER + _row("Ann", "Test") + _row("Ben", "Test") + _row("Cat", "Test")
    client.force_login(org)
    response = _confirm(client, group_a, text, line2=f"use:{ann.pk}", line3="new", line4="skip")
    assert response.status_code == 302
    assert set(group_a.swimmers.values_list("first_name", flat=True)) == {"Ann", "Ben"}
    assert ann in group_a.swimmers.all()
    assert Swimmer.objects.filter(first_name="Ben").count() == 2
    assert cat not in group_a.swimmers.all()


def test_req_reg_13_undecided_match_saves_nothing(client, org, group_a, make_swimmer):
    make_swimmer("Ann", "Test", email="ann.other@example.com")
    text = HEADER + _row("Ann", "Test") + _row("Ben", "Test")
    client.force_login(org)
    response = _confirm(client, group_a, text)
    assert response.status_code == 200
    assert "Choose what to do with the possible matches on line 2." in response.content.decode()
    assert not group_a.swimmers.exists()


def test_req_reg_13_cannot_use_swimmer_that_is_not_a_match(client, org, group_a, make_swimmer):
    make_swimmer("Ann", "Test", email="ann.other@example.com")
    stranger = make_swimmer("Zed", "Test")
    client.force_login(org)
    response = _confirm(client, group_a, HEADER + _row("Ann", "Test"), line2=f"use:{stranger.pk}")
    assert response.status_code == 200
    assert not group_a.swimmers.exists()


def test_req_sec_02_other_groups_cannot_import(client, make_organizer, group_a, group_b):
    outsider = make_organizer("org_b", group_b)
    client.force_login(outsider)
    assert client.get(_url(group_a)).status_code == 404
    assert _confirm(client, group_a, HEADER + _row("Ann", "Test")).status_code == 404
    assert not Swimmer.objects.exists()


def test_template_download(client, org, group_a):
    client.force_login(org)
    response = client.get(reverse("organizer:swimmer_import_template", args=[group_a.pk]))
    assert response.status_code == 200
    assert response.content.decode("utf-8-sig").startswith("first_name,last_name,email,")
