# CLAUDE.md — SwimTR

SwimTR is a safety system for open-water swim events: swimmers tap an NFC wristband
on a staff phone when they enter and leave the water, and the organizer sees live who
is still in the water. Read these before doing any work:

- [SwimTR-Specification.md](SwimTR-Specification.md) — what the system must do (requirement IDs like `REQ-TAG-03`)
- [SwimTR-Plan.md](SwimTR-Plan.md) — phases, current status, and what comes next
- [README.md](README.md) — short overview for newcomers

If the code and the spec disagree, stop and raise it on the Deck card rather than
silently picking one. Update the spec in the same change when a requirement changes.

## Managing work

Nextcloud Deck is the source of truth: board **SwimTR**, id **18**.
Stacks: Backlog (60), Doing (61), Faults (62), Done (63).
Labels: Finished, To review, Action needed, Later.

When starting work:

1. Take the top suitable card from **Faults**; if none, the top suitable card from **Backlog**.
2. Move it to **Doing**.
3. Add a brief implementation note to the card (approach, files expected to change).

When implementation is complete:

1. Comment on the card: files changed, tests run (with result), follow-up concerns.
2. Move it to **Done**. Add **To review** if Jim needs to check something, **Action needed** if he must do something (e.g. test on the phone).
3. Raise new cards in Backlog for follow-ups rather than widening the current card.

Card sizing: Jim works in short evening sessions, so each card must be achievable in
**one hour or less**. If a card is bigger, split it into new Backlog cards before starting.
Reference requirement IDs from the spec in card titles or descriptions where they apply.

## Architecture (decided)

| Part | Technology | Notes |
|---|---|---|
| Tagging device | **Native Android app**, Kotlin | NFC via `NfcAdapter` reader mode. Not Web NFC (decided 2026-12-11). |
| Offline store on device | Room (SQLite) + WorkManager | Scans are saved locally first, then synced. The app must work with no signal. |
| Backend | **Python 3.12, Django 5.2 LTS** | Django admin for super-user tasks. |
| Device API | Django REST Framework | JSON over HTTPS, device authenticates with an event token. |
| Organizer UI | Django templates + HTMX | Server-rendered; no SPA framework. Must work on a tablet. |
| Database | PostgreSQL 16 | SQLite is acceptable only in tests. |
| Email | Django email over SMTP | Provider set in `.env` (decided 2026-12-15, provider still open: spec Q10). Console backend in development. |
| Deployment | Docker Compose | One `compose.yaml` runs web + db locally and in production. |

Do not introduce new frameworks, languages or hosted services without a Deck card that
records the decision.

## Repository layout

```text
SwimTR/
├── CLAUDE.md
├── README.md                  # overview
├── SwimTR-Specification.md    # requirements
├── SwimTR-Plan.md             # phases and status
├── compose.yaml               # local stack: web (Django) + db (Postgres)
├── .env.example               # copy to .env (never committed)
├── backend/                   # Django project — run instructions in backend/README.md
├── android/                   # production Android app — build instructions in android/README.md
├── docker/android/            # Android build toolchain image (JDK + SDK), used by make android-*
├── android-nfc-poc/           # Phase 0 native NFC proof of concept (keep, do not extend)
└── poc/                       # Abandoned Web NFC prototype (reference only)
```

## Conventions

- **Times:** store and transmit UTC, ISO 8601. Each tag event carries both the device
  timestamp and the server-received timestamp.
- **Tag events are append-only.** Never update or delete a `TagEvent`, `Review`, `EntryActiveChange`, `BandChange` or `NotSafeAtClose`;
  corrections are new records. This is a safety audit trail, enforced by the models and by database
  triggers (`tagging/migrations/0002_append_only_triggers.py`,
  `events/migrations/0008_entryactivechange_append_only.py`,
  `registry/migrations/0013_bandchange_append_only.py`,
  `events/migrations/0012_notsafeatclose_append_only.py`) — don't remove them.
- **Safety bias:** when the state of a swimmer is uncertain, show them as *in the water /
  needs review*, never as safe.
- **Tag UIDs:** store as a normalised string — upper-case hex, no separators, up to 20 characters (tags have 4-, 7- or 10-byte IDs). Normalise on every input path (app, CSV, manual entry).
- **Idempotent sync:** every scan gets a UUID generated on the device so a re-sent scan
  is not stored twice.
- Python: Black + Ruff, type hints on new code. Kotlin: Android Studio default style.
- Secrets come from environment variables (`.env`, never committed).
- Personal data (emergency contacts, birth month/year) must not appear in logs or
  test fixtures — use obviously fake data.

## Testing

Commands (from the repo root; they run inside the web container against Postgres):

```bash
make test               # pytest
make test ARGS="-k req_sta -x"   # pass options to pytest
make lint               # ruff + black --check
make format             # fix style in place
make check              # lint + test — must pass before a card goes to Done
make build              # rebuild the image after changing requirements
make android-check      # Android lint + unit tests (Docker) — must pass before an app card goes to Done
make android-build      # Android debug APK
```

- Backend: pytest + pytest-django. Tests live in an app's `tests/` folder (or `backend/tests/` for project-wide tests). Every requirement with an ID should have at least one
  test that names it, e.g. `test_req_tag_05_tag_out_without_tag_in_is_anomaly`.
- The swimmer status rules (spec §8) must be covered by unit tests before any UI uses them.
- Android: JUnit for logic (state, sync queue). NFC behaviour is checked manually on a
  real phone — record the phone model and result on the Deck card.
- Run `make check` before moving a card to Done, and report the command and result.

## Git

- Work on a branch per card for code changes; small doc fixes can go straight to `main`.
- Commit or push only when Jim asks.
- Don't commit build output, IDE caches or `local.properties` (see `.gitignore`).

## Documentation

- Keep docs current and merge-friendly: short sections, one sentence per line where practical.
- Docs use standard markdown links so they read correctly in GitHub, VS Code and Obsidian.
- When a phase finishes or a decision is made, update the status in `SwimTR-Plan.md`.
