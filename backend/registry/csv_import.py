"""Bulk import of swimmers from CSV, with a preview (REQ-REG-02, REQ-REG-13).

The preview is built from the file text alone, so the confirm step re-posts the same
text with the organizer's choices and everything is parsed and checked again before
saving. Nothing is kept between the two steps.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass, field

from django.core.exceptions import ValidationError
from django.db import transaction

from .models import GroupMembership, SwimGroup, Swimmer
from .services import add_existing_swimmer, register_swimmer
from .visibility import SwimmerSummary, possible_matches

MAX_BYTES = 1_000_000
MAX_ROWS = 500

REQUIRED = (
    "first_name",
    "last_name",
    "email",
    "emergency_contact_name",
    "emergency_contact_phone",
)
OPTIONAL = ("birth_month", "birth_year", "notes")
COLUMNS = REQUIRED + OPTIONAL

LABELS = {
    "first_name": "First name",
    "last_name": "Last name",
    "email": "Email",
    "emergency_contact_name": "Emergency contact name",
    "emergency_contact_phone": "Emergency contact phone",
    "birth_month": "Birth month",
    "birth_year": "Birth year",
    "notes": "Notes",
}

# Other header spellings, after normalising (lower case, spaces and hyphens as _).
ALIASES = {
    "firstname": "first_name",
    "given_name": "first_name",
    "forename": "first_name",
    "lastname": "last_name",
    "surname": "last_name",
    "family_name": "last_name",
    "email_address": "email",
    "e_mail": "email",
    "emergency_contact": "emergency_contact_name",
    "emergency_name": "emergency_contact_name",
    "emergency_phone": "emergency_contact_phone",
    "emergency_contact_number": "emergency_contact_phone",
}

SKIP = "skip"
NEW = "new"
USE = "use:"  # followed by the swimmer id


class ImportRefused(ValidationError):
    """The import can't be saved as asked; nothing was saved."""


@dataclass
class ImportRow:
    line: int  # line in the file, the header being line 1
    values: dict[str, str]
    details: dict | None = None  # cleaned swimmer details, when the row is valid
    notes: str = ""
    errors: list[str] = field(default_factory=list)
    duplicate_of: int | None = None
    matches: list[SwimmerSummary] = field(default_factory=list)
    exact_ids: set[int] = field(default_factory=set)  # same name and email
    member_ids: set[int] = field(default_factory=set)  # already in this group

    @property
    def name(self) -> str:
        return f"{self.values.get('first_name', '')} {self.values.get('last_name', '')}".strip()

    @property
    def status(self) -> str:
        if self.errors:
            return "error"
        if self.duplicate_of:
            return "duplicate"
        if self.matches:
            return "match"
        return "new"

    @property
    def choices(self) -> list[str]:
        """Valid decisions for this row."""
        if self.status != "match":
            return []
        return [f"{USE}{m.swimmer_id}" for m in self.matches] + [NEW, SKIP]

    @property
    def default(self) -> str:
        """Pre-selected decision: an exact match (same name and email) is taken to be
        the same person; any other match needs the organizer to choose."""
        if self.status == "match":
            for m in self.matches:
                if m.swimmer_id in self.exact_ids:
                    return SKIP if m.swimmer_id in self.member_ids else f"{USE}{m.swimmer_id}"
            return ""
        return NEW if self.status == "new" else SKIP


@dataclass
class Preview:
    rows: list[ImportRow] = field(default_factory=list)
    file_errors: list[str] = field(default_factory=list)
    ignored_columns: list[str] = field(default_factory=list)

    def count(self, status: str) -> int:
        return sum(1 for row in self.rows if row.status == status)

    @property
    def errors(self) -> int:
        return self.count("error")

    @property
    def duplicates(self) -> int:
        return self.count("duplicate")

    @property
    def matched(self) -> int:
        return self.count("match")

    @property
    def new(self) -> int:
        return self.count("new")


@dataclass
class ImportResult:
    created: int = 0
    added: int = 0  # existing swimmers newly added to the group
    unchanged: int = 0  # existing swimmers already in the group
    skipped: int = 0


def decode(data: bytes) -> str:
    """File bytes as text: UTF-8 (with or without BOM), else Windows-1252 as saved by
    older Excel."""
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _normalise_header(header: str) -> str:
    key = header.strip().lower().replace("-", "_").replace(" ", "_")
    while "__" in key:
        key = key.replace("__", "_")
    return ALIASES.get(key, key)


def _reader(text: str):
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return csv.reader(io.StringIO(text), dialect)


def _int(value: str, label: str, errors: list[str]) -> int | None:
    if not value:
        return None
    try:
        return int(value)
    except ValueError:
        errors.append(f"{label} must be a number.")
        return None


def _clean(row: ImportRow) -> None:
    values, errors = row.values, row.errors
    for name in REQUIRED:
        if not values.get(name):
            errors.append(f"{LABELS[name]} is missing.")
    month = _int(values.get("birth_month", ""), "Birth month", errors)
    year = _int(values.get("birth_year", ""), "Birth year", errors)
    if month is not None and not values.get("birth_year"):
        errors.append("Birth month needs the birth year too.")
    if errors:
        return
    details = {name: values[name] for name in REQUIRED}
    details.update(birth_month=month, birth_year=year, only_my_groups=False)
    try:
        Swimmer(**details).full_clean()
    except ValidationError as error:
        for name, messages in error.message_dict.items():
            label = LABELS.get(name, "")
            errors.extend(f"{label}: {m}" if label else m for m in messages)
        return
    row.details = details
    row.notes = values.get("notes", "")


def parse(text: str) -> Preview:
    """Rows of the file, each checked on its own and against earlier rows. Matches to
    existing swimmers are added by `preview`."""
    preview = Preview()
    if len(text.encode()) > MAX_BYTES:
        preview.file_errors.append("The file is too big: the limit is 1 MB.")
        return preview
    reader = _reader(text)
    try:
        headers = next(reader)
    except StopIteration:
        preview.file_errors.append("The file is empty.")
        return preview
    except csv.Error as error:
        preview.file_errors.append(f"The file can't be read as CSV: {error}.")
        return preview
    columns = [_normalise_header(h) for h in headers]
    preview.ignored_columns = [
        h.strip() for h, c in zip(headers, columns, strict=True) if c not in COLUMNS
    ]
    missing = [LABELS[name] for name in REQUIRED if name not in columns]
    if missing:
        preview.file_errors.append(
            "Missing column" + ("s" if len(missing) > 1 else "") + ": " + ", ".join(missing) + "."
        )
        return preview

    seen: dict[tuple[str, str, str], int] = {}
    try:
        for cells in reader:
            if not any(cell.strip() for cell in cells):
                continue
            if len(preview.rows) >= MAX_ROWS:
                preview.file_errors.append(
                    f"The file has more than {MAX_ROWS} swimmers: split it into smaller files."
                )
                preview.rows = []
                return preview
            values = {}
            for column, cell in zip(columns, cells, strict=False):  # short rows: missing values
                if column in COLUMNS and column not in values:
                    values[column] = cell.strip()
            row = ImportRow(line=reader.line_num, values=values)
            _clean(row)
            if not row.errors:
                key = (
                    values["first_name"].casefold(),
                    values["last_name"].casefold(),
                    values["email"].casefold(),
                )
                row.duplicate_of = seen.get(key)
                seen.setdefault(key, row.line)
            preview.rows.append(row)
    except csv.Error as error:
        preview.file_errors.append(f"The file can't be read as CSV: {error}.")
        preview.rows = []
    return preview


def preview(user, group: SwimGroup, text: str) -> Preview:
    """Parse and check the file and find possible matches to existing swimmers
    (REQ-REG-13). Matches show only the limited details of REQ-REG-11."""
    result = parse(text)
    for row in result.rows:
        if row.status != "new":
            continue
        d = row.details
        row.matches = possible_matches(user, d["first_name"], d["last_name"], d["email"])
        if not row.matches:
            continue
        ids = [m.swimmer_id for m in row.matches]
        row.exact_ids = set(
            Swimmer.objects.filter(
                pk__in=ids,
                first_name__iexact=d["first_name"],
                last_name__iexact=d["last_name"],
                email__iexact=d["email"],
            ).values_list("pk", flat=True)
        )
        row.member_ids = set(
            GroupMembership.objects.filter(group=group, swimmer_id__in=ids).values_list(
                "swimmer_id", flat=True
            )
        )
    return result


@transaction.atomic
def apply(user, group: SwimGroup, text: str, decisions: dict[int, str]) -> ImportResult:
    """Save the import: valid new rows are created, matched rows follow the
    organizer's decision, rows with errors and duplicates are skipped. All or
    nothing: raises ImportRefused (nothing saved) if a matched row has no valid
    decision or the file can't be read."""
    checked = preview(user, group, text)
    if checked.file_errors:
        raise ImportRefused(checked.file_errors)
    undecided = [
        row.line
        for row in checked.rows
        if row.status == "match" and decisions.get(row.line) not in row.choices
    ]
    if undecided:
        lines = ", ".join(str(line) for line in undecided)
        raise ImportRefused(f"Choose what to do with the possible matches on line {lines}.")

    result = ImportResult()
    for row in checked.rows:
        decision = NEW if row.status == "new" else decisions.get(row.line, SKIP)
        if row.status in ("error", "duplicate") or decision == SKIP:
            result.skipped += 1
        elif decision == NEW:
            register_swimmer(user, group, notes=row.notes, **row.details)
            result.created += 1
        else:
            swimmer = Swimmer.objects.get(pk=int(decision.removeprefix(USE)))
            _, created = add_existing_swimmer(user, group, swimmer, notes=row.notes)
            if created:
                result.added += 1
            else:
                result.unchanged += 1
    return result


def template_csv() -> str:
    """An empty file with the expected headers, for organizers to fill in."""
    out = io.StringIO()
    csv.writer(out).writerow(COLUMNS)
    return out.getvalue()
