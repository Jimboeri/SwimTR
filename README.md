# SwimTR

SwimTR is a safety system for open-water swim events. It tells the organizer, at any moment, **who is still in the water and who has safely got out**.

## How it works

1. Each swimmer wears a waterproof NFC wristband.
2. Event staff pair an Android phone to the event by scanning the event's QR code in the SwimTR app.
3. Swimmers tap their wristband on the phone when they go in (tag-in) and when they come out (tag-out). The app works without mobile signal and syncs when it can.
4. The organizer watches a live dashboard on a laptop or tablet. It leads with the number of swimmers **not confirmed safe**.
5. Anything odd — a tag-out with no tag-in, a double tag-out, an unknown band — is flagged for review, never hidden.
6. The organizer can only close the event once everyone is confirmed safe or explicitly accounted for, and a summary report is produced.

Swimmers don't need an app or an account.

## Who uses it

| Role | What they do |
|---|---|
| Super user | Sets up swim groups and their organizers |
| Organizer | Registers swimmers and wristbands, runs events, resolves anomalies, closes events |
| Event staff | Use a paired phone to tag swimmers in and out |
| Swimmer | Wears a wristband and taps it |

Events can be single-leg (with or without required tag-in) or multi-leg, where the live view still shows simply *in the water* or *out*.

## Project documents

- [SwimTR-Specification.md](SwimTR-Specification.md) — requirements
- [SwimTR-Plan.md](SwimTR-Plan.md) — delivery phases and current status
- [CLAUDE.md](CLAUDE.md) — how work is done in this repo, tech stack and conventions

## Repository

| Folder | Contents |
|---|---|
| `android-nfc-poc/` | Native Android NFC proof of concept (Phase 0) — see its README |
| `poc/` | Earlier Web NFC browser prototype, kept for reference only |
| `backend/` | Django backend — see [backend/README.md](backend/README.md) to run it |
| `android/` | Production Android app (from Phase 3) |

## Technology

Native Android app (Kotlin) for tagging; Python/Django backend with PostgreSQL; organizer web UI with Django templates and HTMX; deployed with Docker Compose.
