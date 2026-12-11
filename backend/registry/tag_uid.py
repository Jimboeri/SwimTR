"""Normalising NFC tag UIDs (see CLAUDE.md Conventions).

Phones, CSV files and people write the same tag UID in different ways
("04:a2:3b:...", "04-A2-3B", "04a23b..."). SwimTR stores one form only:
upper-case hex, no separators, 4 to 10 bytes (8 to 20 hex characters).
"""

import re

from django.core.exceptions import ValidationError

MIN_BYTES = 4
MAX_BYTES = 10
MAX_LENGTH = MAX_BYTES * 2

_SEPARATORS = re.compile(r"[\s:\-.]")
_HEX = re.compile(r"^[0-9A-F]+$")


def normalise_tag_uid(raw: str) -> str:
    """Return the canonical form of a tag UID, or raise ValidationError."""
    value = _SEPARATORS.sub("", str(raw)).upper()
    if value.startswith("0X"):
        value = value[2:]
    if not value or not _HEX.match(value):
        raise ValidationError("Tag UID must be hexadecimal, e.g. 04:A2:3B:1C.", code="not_hex")
    if len(value) % 2:
        raise ValidationError("Tag UID must have a whole number of bytes.", code="odd_length")
    if not MIN_BYTES * 2 <= len(value) <= MAX_LENGTH:
        raise ValidationError(
            f"Tag UID must be {MIN_BYTES} to {MAX_BYTES} bytes long.", code="bad_length"
        )
    return value


def validate_tag_uid(value: str) -> None:
    """Model field validator: the value must already be in canonical form."""
    if normalise_tag_uid(value) != value:
        raise ValidationError("Tag UID is not normalised.", code="not_normalised")
