# SwimTR Plan

Status: Phase 0 paused (hardware away) · Phase 2 done · Phase 3 app built, exit test passed · Phase 4 built · Last updated: 2026-12-22

How SwimTR gets from proof of concept to a first live event.
Requirements are in [SwimTR-Specification.md](SwimTR-Specification.md); day-to-day work is tracked on the Deck board **SwimTR** (id 18).

## Approach

- **Hardware first.** Prove the wristbands work on real phones, at the water, before building the system.
- **Safety logic before UI.** The swimmer status rules (spec §8) are built and tested before any screen uses them.
- **Small cards.** Every card below is sized for one evening session (≤ 1 hour). Bigger items get split before starting.
- **Each phase has exit criteria.** Don't start the next phase's cards until the current phase exits, unless they're marked *can start early*.

## Status summary

| Phase | Goal | Status |
|---|---|---|
| 0 | NFC proof of concept | In progress — tags read on a real phone |
| 1 | Field test and spec sign-off | Not started |
| 2 | Backend foundation and status engine | **Done** 2026-12-13 — 231 tests passing |
| 3 | Android tagging app | **Built** 2026-12-20 — exit test passed (P3-12: 20 offline scans arrived once, OnePlus 13); toolchain upgraded (P3-05c) |
| 4 | Organizer web app | **Built** 2026-12-19 — all P4 cards done (P4-01 to P4-18); two browser checks open (P4-10a, P4-16) |
| 5 | Rehearsal and deployment (MVP acceptance) | Not started — cards raised 2026-12-21 |
| 6 | First live event and review | Not started |
| 7 | Look and feel, branding | Not started |
| 8 | Organizer and sysadmin documentation | Not started |

## Decisions log

| Date | Decision |
|---|---|
| 2026-12-11 | Tagging uses a **native Android app**, not Web NFC. The Web NFC prototype in `poc/` is kept for reference only. |
| 2026-12-11 | Backend: Django 5.2 LTS + PostgreSQL + Docker Compose; organizer UI with Django templates + HTMX; device API with Django REST Framework. |
| 2026-12-11 | A swim group can have several organizers with equal access; they can work the same event at once (spec §3.1). |
| 2026-12-11 | Swimmers are one shared register across all groups, searchable when registering; other groups' swimmers show limited details only (spec §5.1). |
| 2026-12-11 | Wristbands are personal (kept by one swimmer) or loan (handed out and collected), set per band rather than per group; the app gets a Collect bands mode (spec §5.3). |
| 2026-12-11 | A swimmer can have several personal bands; all of them identify the swimmer at any group's event. Each band stays associated with the issuing group (REQ-WRB-10–12, REQ-REG-06). |
| 2026-12-11 | Backend work (all of Phase 2, P3-01 to P3-04) may run ahead of Phases 0–1 while the PoC phone and bands are unavailable. |
| 2026-12-11 | Docs consolidated: one spec, one plan; `SwimTR.md` retired, overview moved to `README.md`. |
| 2026-12-12 | A scan synced after a review that it predates re-flags the entry if it would have changed status or raised a flag, rather than being silently overridden by the review (REQ-REV-05). A late scan that agrees with the review (same resulting status, no new flag) does not re-flag. |
| 2026-12-12 | Every swimmer has a required email, used only to contact them about events they took part in (first use: unreturned loan bands). Visible like emergency contacts; SwimTR doesn't send email itself in the MVP (REQ-REG-01, REQ-WRB-13, REQ-PRV-07, Q9). |
| 2026-12-12 | Open questions Q2, Q3, Q6 and Q7 resolved as proposed; Q7 became REQ-REG-17 ("only my groups"). Q8 moves to the organizer walkthrough (P1-03). |
| 2026-12-13 | An inactive (did-not-start) entry that is not confirmed safe stays in the counts and the not-confirmed-safe list (REQ-REG-08, safety bias). |
| 2026-12-15 | Phase 4 (organizer web app) may start early, before Phases 0–1 exit, while the hardware is still unavailable. Phone-dependent checks are done once the hardware is back. |
| 2026-12-15 | Organizers join by invite link, not public sign-up: a super user creates the group and invites its first organizer; organizers invite co-organizers. No email is sent (REQ-ROL-05 to 08). A public welcome page explains the process and how to contact the administrator, whose details are set in `.env` (REQ-ROL-09). |
| 2026-12-15 | SwimTR sends email (Django's built-in email over SMTP; provider set in `.env`, chosen before deployment, Q10). First uses: access requests notify the administrator, approved requests and co-organizer invites are emailed, password reset by email (REQ-EML-01 to 04, REQ-ROL-05/06/08/10). Replaces "SwimTR sends no email". |
| 2026-12-15 | Q8 answered yes; Q10: Jim provides the mail account (Google or Migadu). Super users get a sent mail list in admin, without email bodies, kept 12 months (REQ-EML-05). |
| 2026-12-16 | A swimmer's change history shows the username of whoever made each change, even an organizer from another group (REQ-REG-14). |
| 2026-12-16 | The optional group swimmer ID is removed: organizers know swimmers by name. The SwimTR swimmer ID stays as the internal key (P4-02c). |
| 2026-12-16 | Event mode "auto-start" is renamed **mass start**: the swim starts when staff press Start on the phone app or an organizer clicks Start on the event page (REQ-EVT-02). Status "Not expected" is shown as **Waiting to start** (§8). Labels only; stored values unchanged. |
| 2026-12-16 | Every change of an entry to "did not start" or back is recorded (who, when) and never edited; a swimmer shown in the water needs a written reason (REQ-REG-08, P4-05a). |
| 2026-12-16 | Organizers can mark a swimmer in the water as out by hand from the event Swimmers page, with a reason; this is a Review (REQ-REV-03, P4-12a), reused by the review screen (P4-12). |
| 2026-12-18 | HTMX 2.0.11 is vendored into the organizer static files (no CDN), checked against its npm integrity hash; provenance in `organizer/static/organizer/vendor/README.md` (P4-10). The status engine also reports when a swimmer went into the water; it is cached on the entry like the status. |
| 2026-12-18 | The review screen refuses a review when the swimmer has a new scan or review since the page was opened (REQ-REV-06, P4-12). |
| 2026-12-18 | Closing records each swimmer acknowledged as not confirmed safe (status at close) and the written reasons; a phone that hasn't synced for 2 minutes also needs acknowledging. The admin close uses the same check (REQ-EVT-09/10, P4-13). |
| 2026-12-18 | In-water intervals are derived from the scans and reviews by the status engine when needed, not stored; totals with a review-set time are marked approximate (REQ-TIM-01/02, P4-14). |
| 2026-12-18 | The event summary is built from the history whenever viewed (provisional until close), not stored; the status engine keeps every flag raised so resolved anomalies appear with their review. CSV without contact details, formulas escaped (REQ-EVT-12, REQ-RPT-01/02, P4-15). |
| 2026-12-19 | CSV import goes into a group, not straight into an event. The preview keeps nothing on the server: confirming re-posts the file and it is checked again. Same name + email pre-selects the existing swimmer; other matches need a choice (REQ-REG-02/13, P4-03). |
| 2026-12-19 | Android builds run in a Docker toolchain image through make, not Android Studio (P3-00). The app's ID is `nz.co.swimscape.swimtr`; it uses Views with view binding rather than Compose, minSdk 26, targetSdk 34 (P3-05). |
| 2026-12-19 | The app calls the server with **OkHttp** 4.12; JSON with Android's built-in org.json. Tests use OkHttp MockWebServer. Retrofit not used: only about 4 endpoints (P3-06a). |
| 2026-12-19 | The app scans the event QR with the **Google code scanner** (Play services, ML Kit; no camera permission) and also opens from `swimtr://pair` links in the camera app. The device token is encrypted with an Android Keystore AES key; EncryptedSharedPreferences is deprecated so not used (P3-06b). |
| 2026-12-19 | The app's Room database uses Room 2.6 with KSP; Room 2.7 waits for compileSdk 35 (P3-05b). DAO tests run with Robolectric on the JVM (P3-07). |
| 2026-12-19 | A tag-in with the personal band of an event group member who isn't entered adds them to the event, marked as added by tag-in; tag-out and collect don't. Phones download all the group's members and their personal bands (P4-19, P4-20, P3-02a, P3-07b). The tagging screen changes mode on a long press only (P3-08). |
| 2026-12-20 | Scans that can no longer be sent are listed on the phone and shared as plain text (band IDs, no names) through the share sheet; the organizer fixes statuses by review. No server path for late scans. Staff may clear them after sharing, asked twice (P3-09d, REQ-OFF-02). |
| 2026-12-20 | Collecting a band counts as out of the water, like a tag-out, for loan and personal bands; a swimmer already Out is unchanged and not flagged. Replaces "collecting never changes status" (P2-07c, REQ-WRB-06, §8.2). |
| 2026-12-20 | The app targets and compiles against SDK 36, drawn edge to edge. The Android toolchain image moves to JDK 21 (Robolectric needs it for SDK 36) and Room 2.8 runs on KSP2. Kotlin, KSP and AGP 9 upgrades, compileSdk 37 and OkHttp 5 wait for P3-05c (P3-05b). |
| 2026-12-21 | The app compiles against and targets SDK 37 (Android 17) with AGP 9.5's built-in Kotlin (Kotlin 2.5, KSP 2.3, Gradle 9.9), core-ktx 1.20 and OkHttp 5. Tests keep the `okhttp3.mockwebserver` API rather than moving to mockwebserver3 (P3-05c). |
| 2026-12-22 | "Pool band" is renamed **loan band** everywhere (screens, emails, app, API, code and database), because "pool" could be read as a band for pool swimming. Band history recorded before the rename keeps the stored value "pool" (append-only) and is shown as "Loan" (P4-21a–c, REQ-WRB-01). |
| 2026-12-20 | The phone syncs in the background with chained WorkManager jobs: each sync books the next one a minute later (Android won't repeat a job more often than every 15 minutes). No foreground service or notification; with the screen off for a long time Android may delay syncs, and the dashboard's quiet-phone warning shows it (P3-10b, REQ-OFF-03/06). |
| 2026-12-20 | A scan's phase is worked out on the server from its corrected device time; the phase number the phone sends is ignored, so a phone offline when a phase starts can't file scans under the old phase (card 894, REQ-TAG-03). |
| 2026-12-17 | Event QR codes are made server-side with **segno** (pure Python, no dependencies, SVG output). The QR holds `swimtr://pair?v=1&server=…&event=…&secret=…`, so the app can later open from the phone camera (REQ-DEV-02, P4-08). |
| 2026-12-17 | Two phases added at Jim's request: Phase 7 look and feel / branding, Phase 8 organizer and sysadmin documentation. |
| 2026-12-17 | Organizers add bands by tapping them on a USB NFC reader that types the tag UID into the band form (keyboard emulation), or by typing it. No app mode or import for registering bands, to keep it simple (REQ-WRB-01). Reader to be bought and tested (P1-06). |

---

## Phase 0 — NFC proof of concept

**Goal:** confirm that the chosen wristbands can be read reliably by a native Android app.

Done so far: `android-nfc-poc` builds and runs on a physical NFC phone; several tags were read and their IDs displayed.

**Cards**

- P0-01 Record the tested phone model, Android version, wristband model and tag type in `android-nfc-poc/README.md` (spec Q4).
- P0-02 Read test: tap each test band 20 times; record read success rate and time to read.
- P0-03 Switch the PoC to `NfcAdapter` reader mode (no system NFC popups) and add a beep/vibrate on read.
- P0-04 Wet test: repeat P0-02 with wet bands and wet hands.

**Exit criteria**

- ≥ 98% successful reads across P0-02 and P0-04.
- Tag UID is the same on every read of the same band.
- Phone, band and tag type recorded.

## Phase 1 — Field test and spec sign-off

**Goal:** check the approach works at the water's edge, and agree the spec with at least one organizer.

**Cards**

- P1-01 Beach test: run the PoC at a swim spot for 20 minutes with 5+ bands; note glare, reading distance, and how fast a queue of swimmers can tap out.
- P1-02 Measure how often accidental double-taps happen; set the duplicate-read window (spec Q1).
- P1-03 Walk an organizer (e.g. from Swimscape) through spec §5–§10 (incl. shared swimmer register and wristbands); ask Q9 (should SwimTR send band-return emails, or is their own email app good enough?); record their feedback as Deck cards.
- P1-04 Resolve the open questions in spec §16 that affect the MVP (Q2, Q3, Q6, Q7, Q8); update the spec. Done 2026-12-12; Q8 answered by Jim 2026-12-15.
- P1-05 Order a test batch of the chosen wristbands (enough for a rehearsal, ~30).
- P1-06 Buy and test a USB NFC reader for adding bands: same UID as the phone, and whether it presses Enter after the UID (REQ-WRB-01).

**Exit criteria**

- Field test passed or issues captured as cards.
- Spec status changed from *draft* to *agreed*.

## Phase 2 — Backend foundation and status engine

**Goal:** a Django backend with the data model and a fully tested status engine. *All Phase 2 cards can start early, in parallel with Phases 0 and 1 — none need the phone or bands.*

**Status: done 2026-12-13.** All cards below are complete and merged to `main`; `make check` passes (231 tests).
Built ahead of Phases 0–1 while the PoC phone and bands are away (decision 2026-12-11).

**Cards**

- P2-01 Create `backend/` Django 5.2 project with `compose.yaml` (web + Postgres), `.env.example`, and a README run section.
- P2-02 Add pytest, pytest-django, Ruff and Black; one passing smoke test; a `make test` (or script) to run them in the container.
- P2-03 Models: SwimGroup, organizer membership (many-to-many, REQ-ROL-01), shared Swimmer + GroupMembership, Wristband (spec §4).
- P2-03a Swimmer change history (REQ-REG-14) and the cross-group visibility rule (REQ-REG-11/16, REQ-PRV-02), with tests.
- P2-03b Swimmer email: required field, shared detail with change history, hidden from other groups' search, matched in the duplicate check (REQ-REG-01/11/13/14, REQ-PRV-01/02); tests.
- P2-03c "Only my groups" flag: swimmer hidden from other groups' search and match check (REQ-REG-17); tests.
- P2-04 Models: Event, Phase, EventEntry; event states with allowed transitions (spec §6.2).
- P2-05 Models: Device, TagEvent (append-only, unique scan UUID), Review.
- P2-06 Status engine: pure function that recalculates an entry's status and review flag from its TagEvents and Reviews (spec §8). Tests for REQ-STA-01 to 05.
- P2-07 Status engine part 2: auto-start, skipped phases, collect flag, duplicate-read window (REQ-STA-08, 09, 11, REQ-WRB-06). Tests for each.
- P2-07a Status engine: clock-offset correction (REQ-OFF-05) and scans synced after a review (REQ-REV-05).
- P2-07b Late scans that agree with the review don't re-flag (REQ-REV-05).
- P2-08 Confirmed-safe calculation and event counts (spec §8.3, REQ-MON-01), with tests.
- P2-09 Django admin for super users: groups, organizers, swimmers, wristbands.
- P2-09a Admin actions for open, start, start next phase and close event, calling events.services (helps test the device API before the organizer UI).
- P2-10 Group-scoped permissions for organizers (REQ-ROL-02, REQ-SEC-02), with tests including an organizer in two groups.

**Exit criteria**

- ✅ `docker compose up` gives a working admin.
- ✅ All REQ-STA requirements have passing tests (REQ-STA-01 to 11, each named in at least one test).

**Carried into later phases**

- The full close safety check with acknowledgement (REQ-EVT-08 to 10) is P4-13; until then admin Close refuses while anyone is not confirmed safe.
- The scan upload endpoint (P3-03) must store the clock offset on each TagEvent and recalculate affected entries.
- Organizer views (Phase 4) must fetch through the `*_for_user` scopes and check `can_manage_*` before changes (P2-10).
- Q9 still needs an organizer's view (P1-03). Q8 answered by Jim (2026-12-15).

## Phase 3 — Android tagging app

**Goal:** the production tagging app in `android/`, working offline and syncing to the backend.

**Status: built 2026-12-20.** Exit test passed (P3-12): on a OnePlus 13 (Android 17), 20 scans tagged in airplane mode all arrived exactly once after reconnecting. Tested with one phone; a two-phone check is left for the Phase 5 rehearsal. Scans that can't be sent are handed over (P3-09d) and the toolchain is current (P3-05c).

**Cards — backend API** *(can start early — no hardware needed)*

- P3-01 Pairing endpoint: exchange QR pairing secret for a device token (REQ-DEV-02, REQ-SEC-03/04).
- P3-02 Roster endpoint for a paired device (REQ-OFF-01), excluding emergency contacts; tests.
- P3-03 Scan upload endpoint: batch upload, idempotent on scan UUID, records the clock offset on the Device and on each TagEvent (`clock_offset_ms`), then recalculates affected entries (REQ-OFF-04/05); tests.
- P3-03a Collect scans return loan bands (REQ-TAG-06, REQ-WRB-05): a matched collect scan marks the entry's loan band collected and available; scans of a loan band made before it was collected still resolve to that entry, even when they sync later; tests.
- P3-04 Start event / start phase endpoint (REQ-EVT-06); tests.
- P3-02a Roster endpoint also lists the event group's members who aren't entered, with their personal bands (REQ-OFF-01).

**Cards — app**

- P3-00 Android build toolchain on the dev laptop, so app builds and unit tests can run from the command line like `make check`.
- P3-05 New `android/` project (Kotlin, min API 26): builds, one unit test, placeholder screen, `make android-check`.
- P3-05b Target and compile SDK 36, edge to edge, library updates that work with Kotlin 2.0; toolchain image on JDK 21.
- P3-05c Toolchain upgrade: Kotlin 2.x, KSP, AGP 9, compileSdk 37, then core-ktx 1.20 and OkHttp 5.
- P3-05a Reader-mode NFC from the PoC, tag UID normalised (upper-case hex, no separators), beep/vibrate on read (REQ-TAG-02).
- P3-06a Pairing: parse the QR link `swimtr://pair?v=1&server=…&event=…&secret=…` and call the pairing endpoint; unit tests (REQ-DEV-02, P4-08).
- P3-06b QR scan screen and secure storage of the device token (REQ-SEC-03/04).
- P3-07 Room database: roster and pending-scan tables, with DAO tests.
- P3-07a Roster download into Room from the roster endpoint (REQ-OFF-01).
- P3-07b App roster stores group members not yet entered, so a tag-in with their personal band works offline (after P3-02a).
- P3-08 Tagging screen: mode switch with clear colour/text, large buttons (REQ-TAG-01).
- P3-09a Scan logic: look up the roster, build the scan (UUID, device time), result text; unit tests (REQ-TAG-02/03/04).
- P3-09b Wire NFC to the scan logic: save locally first, show name + result, sound/vibrate.
- P3-09c Unpair with unsent scans: warn, keep them, and sync only the paired event's scans (REQ-OFF-02/03; found in P3-07).
- P3-09d Hand over scans that can't be sent (unpaired, revoked or closed) so the organizer sees them (REQ-OFF-02; found in P3-09c).
- P3-10a Scan upload client: send pending scans, mark them sent, idempotent on scan UUID; unit tests (REQ-OFF-02/04).
- P3-10b WorkManager sync: upload and roster refresh when online, unsent count on screen, `waiting` with each upload and an empty upload at least once a minute while Running (REQ-OFF-03/06, REQ-MON-05, P4-11).
- P3-10c Scans reach the server within 10 seconds of a tap: a one-shot sync booked about 5 seconds after a tap (REQ-OFF-03).
- P3-11 Start event / phase with confirmation (REQ-TAG-05). Needs a connection (not queued offline); sends `expected_phase` and, on 409, shows the current state from the reply instead of retrying.
- P3-11a Collect bands mode (REQ-TAG-06, REQ-WRB-05/06).
- P2-07c Collecting a band counts as out of the water (REQ-WRB-06, §8.2; decided in P3-11a).
- P3-12 Airplane-mode test: tag 20 scans offline, reconnect, check all arrive once.

**Exit criteria**

- Two phones paired to one event can tag offline and sync without losing or duplicating scans.

## Phase 4 — Organizer web app

**Goal:** everything an organizer needs to set up, run and close an event. *Can start early (decision 2026-12-15): no card needs the phone or bands; the device API is in place for end-to-end checks later.*

Working order on Deck: P4-01, 01a, 01c, 01g, 01d, 01e, 01h, 01b, 01f, 02, 02b, 04, 05, 02a, 06, 06c, 06a, 07, 08, 09, 10, 11, 12, 13, 06b, 14, 15, 16, 03, 17, 18.

**Cards**

- P4-01 Organizer login, group-scoped navigation, and a public welcome page with the access process and administrator contact (REQ-SEC-01/02, REQ-ROL-09).
- P4-01a Organizer invites: invite model, one-time accept page (new account or existing login), super user creates a group's first invite in admin (REQ-ROL-05/06).
- P4-01c Email foundation: SMTP settings from `.env` (console in dev), a send helper with plain-text templates, fallback when sending fails, logs without addresses (REQ-EML-01 to 04).
- P4-01g Sent mail list in admin for super users, without bodies, kept 12 months (REQ-EML-05).
- P4-01d Access request form linked from the welcome page: stored request, spam check, email to the administrator, confirmation to the requester (REQ-ROL-10, REQ-PRV-08).
- P4-01e Approve or decline access requests in admin: create a group or pick an existing one, invite emailed with a getting-started guide; decided requests purged after 90 days (REQ-ROL-05, REQ-PRV-08).
- P4-01h Email direct invites from admin (REQ-ROL-05).
- P4-01b Group organizers page: invite co-organizers by email or copy link, cancel invites, remove an organizer or leave, keeping at least one (REQ-ROL-06/07).
- P4-01f Password reset by email; organizer email captured when accepting an invite (REQ-ROL-08).
- P4-02 Swimmer list and add swimmer (name, email, emergency contact required; "only my groups" tick), with the match check before creating (REQ-REG-01/13/17).
- P4-02b Swimmer page: view and edit shared details with history, this group's ID and notes (REQ-REG-14/17).
- P4-02a Search all swimmers and add to an event, with limited results for other groups' swimmers (REQ-REG-10/11/12).
- P4-03 CSV import with preview, error report (incl. missing email) and matches to existing swimmers (REQ-REG-02/13).
- P4-04 Create event: mode, site, phases (spec §6.1).
- P4-05 Add swimmers to an event, incl. copy from a previous event (REQ-REG-03, 08). Recalculate the entry's status on add and on active/inactive change, so a late arrival in a running mass start event is shown in the water (REQ-STA-08, REQ-REG-09).
- P4-06 Wristband register: add bands as personal or loan, allocate personal bands, band status (REQ-WRB-01/02/08).
- P4-06c Personal bands across groups: list existing bands when issuing, issuing group shown, who can reallocate / mark lost (REQ-WRB-10/11/12), with tests.
- P4-06a Assign bands for an event: all personal bands resolve to the swimmer automatically, loan band by one scan at hand-out (REQ-REG-05/06/07, REQ-WRB-03/04).
- P4-06b Uncollected loan bands: dashboard list with swimmer email, pre-filled email link and copy-all, tick off collected or lost, warning at close (REQ-WRB-05/07/09/13).
- P4-07 Quick on-site registration screen, incl. email (REQ-REG-04).
- P4-08 Event QR code page, printable; regenerate pairing secret (REQ-DEV-01, REQ-SEC-05).
- P4-09 Live dashboard: counts with not-confirmed-safe first (REQ-MON-01).
- P4-10 Live dashboard: swimmer list and HTMX auto-refresh (REQ-MON-02/03/04).
- P4-11 Device panel: last sync, unsent warning, revoke (REQ-MON-05, REQ-DEV-03/04).
- P4-12 Review screen: flagged entries, resolve with reason, manual status (spec §9).
- P4-13 Close event with safety check and acknowledgement (REQ-EVT-08 to 11).
- P4-14 Time intervals and totals (REQ-TIM-01/02).
- P4-15 Event summary page, print view and CSV export (REQ-RPT-01/02).
- P4-16 Past events list (REQ-RPT-03).
- P4-17 Anonymise swimmer, super user only (REQ-PRV-04).
- P4-18 Merge duplicate swimmers, super user only (REQ-REG-15).
- P4-19 Tag-in with a personal band adds a group member who isn't entered to the event (new REQ, spec + server; decided 2026-12-19).
- P4-20 Show "added by tag-in" on the event swimmers page and dashboard.
- P4-21a–c Rename "pool band" to "loan band": words people read, then code and database, then the phone API and app.

**Exit criteria**

- An event can be set up, run and closed using only the web app and paired phones.

## Phase 5 — Rehearsal and deployment

**Goal:** pass the MVP acceptance criteria (spec §15) on production-like hosting.

**Cards**

- P5-00 Move the backend to Python 3.14, the newest Python that Django 5.2 LTS supports.
- P5-01 Choose hosting (spec Q5) and record the decision.
- P5-02a Production Django settings and web server: DEBUG off, security settings, static files, `check --deploy` clean.
- P5-02b Production compose file: HTTPS reverse proxy, secrets from environment.
- P5-02c Deploy to the production host and smoke test.
- P5-02d Signed release build of the app (release builds need https, REQ-DEV-02).
- P5-03a Daily database backup, kept off the host (REQ-NFR-06).
- P5-03b Tested restore from backup (REQ-NFR-06).
- P5-03c Schedule the daily data purges (REQ-EML-05, REQ-PRV-08).
- P5-04 Write the swimmer privacy notice (REQ-PRV-06/07): shared register, email use, "only my groups".
- P5-05 Load test: 300 swimmers, 5 devices of simulated scans (REQ-NFR-03).
- P5-06 One-page staff guide for the app (REQ-NFR-04).
- P5-07a Prepare the rehearsal: script per acceptance criterion, fake swimmer CSV, band list.
- P5-07 Rehearsal event, part 1: setup and single-leg run (acceptance 1–5).
- P5-08 Rehearsal event, part 2: multi-leg, anomalies, close, summary (acceptance 4, 6–8).
- P5-09 Fix list from rehearsal → Faults cards; sign-off.

**Exit criteria**

- All spec §15 acceptance criteria passed.

## Phase 6 — First live event

**Goal:** use SwimTR at a real event, with a paper backup list running alongside it.

**Cards**

- P6-01 Pre-event checklist (phones charged, app paired, bands assigned, paper backup printed).
- P6-02 Run the event; note every problem.
- P6-03 Post-event review: compare SwimTR summary to the paper list; raise Faults and Backlog cards.

**Exit criteria**

- SwimTR's summary matches the paper list, or every difference is explained.

## Phase 7 — Look and feel, branding

**Goal:** SwimTR looks consistent and recognisable, and stays clear on a tablet in bright sunlight.
Uses the existing Django templates and CSS: no new front-end framework without a Deck card recording the decision.

**Cards (draft, to be split to one hour or less)**

- P7-01 Decide the brand: name styling, logo, colours and fonts. Jim's decision; record it in the decisions log.
- P7-02 Style guide page: colours, type, buttons, tables, messages, status badges (*In the water*, *needs review*, *Out*).
- P7-03 Apply the brand to the base template, header, login and welcome pages.
- P7-04 Apply it to the organizer pages (groups, swimmers, bands, events).
- P7-05 Apply it to the live dashboard and print views; check the safety counts stay the most prominent thing on screen.
- P7-06 Tablet and outdoor check: touch targets, contrast (WCAG AA), readable in sunlight.
- P7-07 Android app: launcher icon, colours and splash screen to match.

**Exit criteria**

- Every organizer page and the app use the agreed brand.
- Contrast and tablet checks recorded on the Deck cards.

## Phase 8 — Organizer and sysadmin documentation

**Goal:** a new organizer can run an event, and an administrator can install, run and recover SwimTR, from the docs alone.
The one-page staff guide for the phone app is P5-06.

**Cards (draft, to be split to one hour or less)**

- P8-01 Organizer guide: getting access, setting up a group, adding swimmers and bands.
- P8-02 Organizer guide: setting up and running an event, including mass start and multi-leg.
- P8-03 Organizer guide: reviews, closing an event, uncollected bands, summaries and exports.
- P8-04 Organizer quick reference card for event day (printable).
- P8-05 Sysadmin guide: install with Docker Compose, `.env` settings, email, HTTPS.
- P8-06 Sysadmin guide: super-user tasks (groups, access requests, merging and anonymising swimmers).
- P8-07 Sysadmin guide: backups and restore, upgrades and migrations, scheduled purges, logs.
- P8-08 Walk an organizer and an administrator through the guides; raise fixes as cards.

**Exit criteria**

- Someone who hasn't used SwimTR sets up and runs a practice event, and restores a backup, using only the docs.

## Later (not in MVP)

Ideas to revisit after Phase 6: iPhone tagging, SMS/email alerts to organizers, swimmer self-registration, per-leg live view, integration with Swimscape bookings.
