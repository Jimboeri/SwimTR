import pytest
from django.core.exceptions import ValidationError

from registry.tag_uid import normalise_tag_uid


@pytest.mark.parametrize(
    "raw",
    [
        "04:a2:3b:1c:5d:6e:80",
        "04-A2-3B-1C-5D-6E-80",
        "04 a2 3b 1c 5d 6e 80",
        "04a23b1c5d6e80",
        "  04A23B1C5D6E80\n",
        "0x04A23B1C5D6E80",
    ],
)
def test_common_formats_normalise_to_same_value(raw):
    assert normalise_tag_uid(raw) == "04A23B1C5D6E80"


@pytest.mark.parametrize("raw", ["DEADBEEF", "04A23B1C5D6E80", "04A23B1C5D6E80A1B2C3"])
def test_4_7_and_10_byte_uids_are_accepted(raw):
    assert normalise_tag_uid(raw) == raw


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        ("", "not_hex"),
        ("04:G2:3B:1C", "not_hex"),
        ("ABC", "odd_length"),
        ("A1B2C3", "bad_length"),  # 3 bytes
        ("00" * 11, "bad_length"),  # 11 bytes
    ],
)
def test_invalid_uids_are_rejected(raw, code):
    with pytest.raises(ValidationError) as excinfo:
        normalise_tag_uid(raw)
    assert excinfo.value.code == code
