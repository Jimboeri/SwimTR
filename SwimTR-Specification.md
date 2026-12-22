# SwimTR Specification

Status: draft for review · Last updated: 2026-12-15

This is the single source of requirements for SwimTR.
Delivery phases and status are in [SwimTR-Plan.md](SwimTR-Plan.md).
Requirement IDs (`REQ-AREA-nn`) are stable: don't renumber them; mark removed ones as *withdrawn*.

## 1. Purpose

SwimTR is a live safety and reporting system for open-water swim events.
Its one essential job: **the organizer always knows who is still in the water and who has safely got out.**

Design principles:

1. The swimmer does almost nothing: they wear a wristband and tap it.
2. Event staff need minimal training: one app, a handful of large buttons.
3. Clear live status matters more than reporting during the event.
4. Anomalies are recorded and shown, never silently hidden or overwritten.
5. When in doubt, a swimmer is treated as **not confirmed safe**.
6. The system must keep working on a beach with poor or no mobile signal.

## 2. Scope

### 2.1 In scope (MVP)

- Several swim groups under one super user
- Organizer-managed events, single-leg and multi-leg
- One swimmer register shared by all groups, searchable when registering for an event
- Swimmer registration by CSV, from previous events, or manual entry on the day
- Wristband assignment and reassignment
- Native Android tagging app, paired to an event by QR code
- Tag-in / tag-out capture, working offline
- Live organizer dashboard
- Anomaly flagging and review
- Event close with safety check, and an event summary report
- Long-term record retention

### 2.2 Out of scope for the MVP

- Swimmer-facing app or swimmer login
- iPhone tagging app
- SMS / email / push alerts
- Live GPS tracking
- Permissions beyond super user and organizer
- Compliance reporting beyond the event summary

## 3. Roles

| Role | Logs in? | Uses | Can do |
|---|---|---|---|
| Super user | Yes | Web (Django admin) | Create and manage swim groups, invite each group's first organizer, platform settings |
| Organizer | Yes | Web dashboard (laptop/tablet) | Manage swimmers and wristbands, create and run events, monitor, resolve anomalies, close events, view reports |
| Event staff | No — device is paired to the event | Android app | Start event/phase, tag swimmers in and out |
| Swimmer | No | Wristband | Tap in and out |

### 3.1 Organizers and groups

- **REQ-ROL-01** A swim group has one or more organizers, and an organizer can belong to several groups.
- **REQ-ROL-02** All organizers of a group have the same access: any of them can manage the group's swimmers and wristbands, and create, run, review and close any of its events. An organizer sees only the data of their own groups.
- **REQ-ROL-03** Several organizers can use the dashboard for the same event at the same time and see the same live state. If two organizers act on the same item (e.g. resolve the same flag), the second sees that it has already been handled and by whom.
- **REQ-ROL-04** Registration changes, reviews, event start/close and close acknowledgements record which organizer did them.
- **REQ-ROL-05** There is no public sign-up. A super user reviews access requests (REQ-ROL-10) in admin and approves one by creating a new swim group or choosing an existing one; SwimTR then creates an invite and emails the requester the link with a short getting-started guide. A request can be declined with an optional reason, which is emailed. A super user can also create an invite directly: with an email address SwimTR emails the link and guide; without one, or if sending fails, the link is shown once on screen to copy.
- **REQ-ROL-06** Any organizer of a group can invite more organizers to that group by entering their email address (SwimTR emails the link) or by copying the link. An invite is for one group, works once, expires after 7 days and can be cancelled. Accepting it creates the account (username and password chosen by the invitee) or, for someone who already has an account, adds the group to it after they log in. Invites record who created and who accepted them.
- **REQ-ROL-07** Any organizer of a group can remove another organizer from it, and an organizer can leave a group. A group always keeps at least one organizer. Removals are recorded (who and when).
- **REQ-ROL-08** Forgotten passwords are reset by an emailed one-time link. Every organizer account has an email address, captured when they accept their invite.
- **REQ-ROL-09** The public welcome page explains how to get access (request access, joining a group, using an invite link, forgotten password), links to the access request form, and shows how to contact the SwimTR administrator. The contact name and email are set per installation, not in the code; without them a generic message is shown. Visitors see no group or swimmer data.
- **REQ-ROL-10** Anyone can request access with a public form: name, email, phone (optional), the swim group or club, whether it is a new group or one already on SwimTR, and a short message. A hidden-field check stops simple spam bots. SwimTR stores the request, emails the SwimTR administrator (the configured contact, or every super user if none is set) with a link to review it, and emails the requester a confirmation saying what happens next. A filled-in hidden field looks like success but stores and sends nothing.

### 3.2 Email

- **REQ-EML-01** SwimTR sends email through a mail service set per installation (SMTP settings in `.env`; Google or Migadu, Q10). In development, emails are written to the server log instead of being sent.
- **REQ-EML-02** Emails are plain text, come from a configured SwimTR address, and say why the recipient is getting them. SwimTR never emails swimmers without an organizer's action (REQ-PRV-07).
- **REQ-EML-03** If an email can't be sent, the action still completes and the person who did it is told, with the link or message shown so they can pass it on another way.
- **REQ-EML-04** Application logs record that an email of a given kind was sent or failed, never the address or content (REQ-PRV-05).
- **REQ-EML-05** Every email SwimTR tries to send is listed in admin for super users only: time, kind, recipients, subject, sent or failed (with the error type), and who triggered it. The body is not kept, because it can hold invite or password-reset links. The list is view-only and entries are deleted after 12 months.

## 4. Domain model

```mermaid
erDiagram
    SwimGroup }o--|{ Organizer : "has one or more"
    SwimGroup ||--o{ GroupMembership : has
    Swimmer ||--o{ GroupMembership : "swims with"
    SwimGroup ||--o{ Wristband : issues
    Swimmer |o--o{ Wristband : "personal band allocated to"
    SwimGroup ||--o{ Event : runs
    Event ||--o{ Phase : "has (multi-leg)"
    Event ||--o{ EventEntry : registers
    Swimmer ||--o{ EventEntry : "entered in"
    Wristband |o--o{ EventEntry : "loan band handed out for"
    Event ||--o{ Device : "paired"
    Device ||--o{ TagEvent : records
    Device |o--o{ EventEntry : "added at the waterside"
    EventEntry ||--o{ TagEvent : "about"
    EventEntry ||--o{ Review : "resolved by"
    EventEntry ||--o{ EntryActiveChange : "history"
    EventEntry ||--o| NotSafeAtClose : "acknowledged at close"
    Swimmer ||--o{ SwimmerChange : "history"
    Swimmer |o--o{ Swimmer : "merged into"
    Wristband ||--o{ BandChange : "history"
    SwimGroup ||--o{ OrganizerInvite : "invites"
    SwimGroup ||--o{ OrganizerRemoval : "history"
```

How a band identifies a swimmer at an event (§5.3):

- **Personal band:** allocated to one swimmer (Wristband → Swimmer). It identifies them at every event they are entered in, with no per-event step (REQ-REG-06).
- **Loan band:** handed out for one event, on that swimmer's entry (EventEntry → Wristband), until it is collected (REQ-WRB-03, REQ-REG-05).

When a tag is scanned, SwimTR looks up both and resolves the tag UID to one entry; the TagEvent keeps the raw tag UID and that entry (REQ-REG-07).

| Entity | Key fields | Notes |
|---|---|---|
| SwimGroup | name, default location | One club or organization |
| Organizer | user account, groups (many-to-many) | A group has one or more organizers (REQ-ROL-01) |
| Swimmer | SwimTR swimmer ID, name, email, emergency contact name + phone, birth month/year (optional), "only my groups" flag (REQ-REG-17), personal bands (none, one or several — REQ-WRB-10), anonymised at / by (REQ-PRV-04), merged into (REQ-REG-15: a merged duplicate stays as a stub with its details cleared) | **One shared record per person across all groups** (§5.1). Full date of birth is **not** collected |
| GroupMembership | swimmer, group, group notes (optional), date added | Links a swimmer to each group they swim with. Notes are visible only to that group |
| Wristband | issuing group, tag UID (unique), label printed on band (unique in the group), kind (personal / loan), allocated swimmer (personal only), status (REQ-WRB-08) | §5.3. A personal band is allocated to a swimmer here; a loan band is never allocated to a swimmer, only handed out on an EventEntry |
| Event | name, date, location, mode (single-leg tag-in required / single-leg mass start / multi-leg), state, created by, closed by, close acknowledgement reasons (not confirmed safe; phones not synced) | One QR code per event; reasons REQ-EVT-09/10 |
| Phase | number, start time, end time | Multi-leg only. Lightweight: no per-leg live tracking |
| EventEntry | event, swimmer, loan band handed out (if any), band collected (time, by whom — loan bands), band marked lost (time), active flag, current status, needs-review flag, in the water since (time), added by (organizer), added by device (REQ-TAG-07) | The swimmer *in this event*. An uncollected loan band is on one entry only, across all events (REQ-WRB-04, enforced in the database). Collecting the band or marking it lost ends the hand-out. Status, needs-review flag and in-the-water-since are a cache of the status engine; the TagEvents and Reviews are the truth. An entry made by a tag-in at the waterside has *added by device* set and no organizer (REQ-TAG-07) |
| EntryActiveChange | entry, active (yes / did not start), previous status, reason, changed by, time | Append-only (also enforced in the database), REQ-REG-08 |
| NotSafeAtClose | entry, status and needs-review at close, time | Snapshot of each swimmer acknowledged as not confirmed safe when the event closed; post-close reviews don't change it. Append-only (also enforced in the database), REQ-EVT-09, REQ-RPT-01 |
| Device | event, device label, token (stored hashed), last sync time, clock offset, unsent scans the phone last reported, revoked (time, by whom) | One per paired phone per event |
| TagEvent | scan UUID, device, tag UID, resolved entry (nullable), action (in / out / collect), device time, server time, phase, outcome | Append-only (also enforced in the database). *Outcome* is how the tag resolved on arrival: matched, unknown band, or lost/retired band. Whether a scan was a duplicate or an anomaly depends on the order of all scans, so the status engine calculates it (§8) — it is not stored |
| SwimmerChange | swimmer, field, old value, new value, changed by, time | Append-only history of shared details (REQ-REG-14). The one permitted change: anonymising blanks the old and new values (REQ-PRV-04) |
| BandChange | band, change (added / allocated / taken back / kind / status / handed out / hand-out undone / collected), old and new swimmer, old and new value, changed by, time | Append-only (also enforced in the database), REQ-WRB-12. For a loan band the swimmer is who it was handed to |
| OrganizerInvite | group, one-time token (stored hashed), email (optional), created by, expires, accepted by / at, cancelled by / at | REQ-ROL-05/06 |
| OrganizerRemoval | group, user, removed by, time | Someone stopped being an organizer (REQ-ROL-07) |
| AccessRequest | name, email, phone (optional), group name and kind, message, status | Someone asking to become an organizer (REQ-ROL-10); not linked to a group until approved |
| SentEmail | kind, recipients, subject, status, error type, sent by, time | What SwimTR emailed and whether it went; no message body is kept |
| Review | entry, reviewer, previous status and review flag, new status, reason (required), time, post-close flag | Append-only correction record (also enforced in the database) |

## 5. Swimmers, wristbands and registration

### 5.1 Shared swimmer register

Swimmers often swim with more than one group, so SwimTR keeps **one swimmer record per person** that all groups share.
A swimmer joins a group (gets a GroupMembership) the first time one of that group's organizers adds them.

- **REQ-REG-10** When registering swimmers for an event, an organizer can search **all** swimmers in SwimTR by name, not only their own group's.
- **REQ-REG-11** Search results for swimmers outside the organizer's groups show only what is needed to pick the right person: name, birth month/year (if recorded), and the last 3 digits of the emergency contact phone. Email, emergency contact details, notes, other groups and event history are not shown.
- **REQ-REG-12** Adding a swimmer from search to an event also adds them to the event's group. From then on, that group's organizers see the full record (REQ-PRV-02).
- **REQ-REG-13** Before a new swimmer is created (manually, on-site or by CSV), SwimTR shows possible existing matches (similar name, or the same email) so the organizer can pick one instead of creating a duplicate. A match on email is shown with the limited details of REQ-REG-11; the stored email is not revealed.
- **REQ-REG-14** Any organizer of a group the swimmer belongs to can update the shared details (name, email, emergency contact, birth month/year). Each change records who made it and when, and the previous value is kept.
- **REQ-REG-15** A super user can merge two swimmer records that turn out to be the same person; all memberships, entries and tag events move to the kept record.
  Entries move with their tag events, reviews and status changes; group notes are combined; personal bands are reallocated (recorded in band history); the change history moves; "only my groups" stays if either record had it.
  If both are entered in the same event, the merge page lists that first: an entry with no history in an event not yet running is removed, otherwise the merge is refused.
  The other record stays as a stub, "Merged into swimmer <ID>", with its personal details cleared, and is hidden like an anonymised swimmer.
  It is done from Django admin (select two swimmers, compare, choose which to keep) and can't be undone.
- **REQ-REG-16** Event data stays with the group that ran the event: an organizer sees a swimmer's events only for their own groups.
- **REQ-REG-17** On the swimmer's request, an organizer of one of their groups can tick **only my groups**. The swimmer then doesn't appear in other groups' search (REQ-REG-10) or match check (REQ-REG-13); groups they already belong to are unaffected.

### 5.2 Registration

- **REQ-REG-01** An organizer can add a swimmer manually with only name, email and emergency contact required (after the match check in REQ-REG-13).
- **REQ-REG-02** An organizer can bulk import swimmers into their group from CSV. Email is a required column. Import shows a preview with errors, duplicates within the file, and possible matches to existing swimmers (REQ-REG-13) before saving; nothing is saved until the organizer confirms.
  Rows with errors and later copies of a row (same name and email) are not imported.
  For each possible match the organizer chooses: use the existing swimmer, create a new one, or skip; a match with the same name and email is pre-selected.
  Saving is all or nothing.
- **REQ-REG-03** An organizer can copy swimmers from a previous event into a new one. Nothing is copied without an explicit organizer action.
- **REQ-REG-04** On-site registration (new swimmer + wristband assignment) takes no more than one screen and can be done on a tablet in under a minute. Possible matches (REQ-REG-13) appear on the same screen, the loan band is optional (the swimmer may have their own), and the registration is all or nothing: if the band is refused, nothing is saved and the form keeps what was typed.
- **REQ-REG-08** An organizer can mark an entry inactive (did not start). Inactive entries are excluded from counts and from a mass start — but an inactive entry that is not confirmed safe (e.g. tagged in anyway) is still counted and listed, so it never drops out of *not confirmed safe* (§8.3). Each change to inactive or back is recorded with who made it and when; marking an entry that is *In the water* as inactive needs a written reason. These records are never edited or deleted.
- **REQ-REG-09** Registration changes are allowed while the event is running (late arrivals); the device roster updates at the next sync. The list of entered swimmers on the event's Swimmers page refreshes itself every 10 seconds until the event closes, so organizers see each other's additions; it waits while an organizer is handing out a band in it.

### 5.3 Wristbands

Every wristband is owned by a group and is one of two kinds. A group can have both kinds.

| Kind | Who holds it | Assigned | After the swim |
|---|---|---|---|
| **Personal** | The swimmer keeps it | Once, to one swimmer; works at **every** group's events | Swimmer takes it home |
| **Loan** | The organizer keeps a stock | Handed out on the day, for one event | Collected back into the organizer's stock |

- **REQ-WRB-01** An organizer can register a band (scan it or type its tag UID, plus the label printed on it) as personal or loan, and change its kind later. A label is unique within the issuing group (ignoring case), so a band can be found by its label.
- **REQ-WRB-02** A personal band is allocated to one swimmer. It stays allocated between events and works at the events of **any** group (REQ-REG-06).
- **REQ-WRB-10** A swimmer can have any number of personal bands, issued by one or more groups. When a new one is issued, SwimTR lists the swimmer's existing bands (label and issuing group) so the organizer can mark an old one lost if it is a replacement, but it never blocks issuing another.
- **REQ-WRB-11** A band always stays associated with the group that issued it, wherever it is used. Organizers of other groups the swimmer belongs to see the band's label and issuing group.
- **REQ-WRB-12** Only the issuing group's organizers can reallocate a personal band, change its kind or retire it. Organizers of any group the swimmer belongs to can mark it lost (e.g. lost at their event). Every change to a band (added, allocated, taken back, kind, status, handed out, hand-out undone, collected) is recorded with who made it and when, and is never edited or deleted.
- **REQ-WRB-03** A loan band is assigned to a swimmer for one event only. The assignment ends when the band is collected or the event closes.
- **REQ-WRB-04** A loan band handed out but not yet collected can't be assigned in another event.
- **REQ-WRB-05** Bands collected after the swim are recorded by scanning them in the app's **Collect bands** mode (§7.2) or by ticking them off on the dashboard. A collected band goes back to *available*.
- **REQ-WRB-06** A band is only collected once the swimmer is out of the water, so a collect scan counts as a tag-out (§8.2), for loan and personal bands alike (decided 2026-12-20, P2-07c). A swimmer already *Out* is not changed or flagged: tagging out at the exit and handing the band back later is the normal flow.
- **REQ-WRB-07** The dashboard and event summary list loan bands not yet collected, with the swimmer they were given to. The organizer can later mark each one collected or lost, also after the event has closed. Ticking a band off as collected is allowed only once the swimmer is confirmed safe (§8.3): unlike a collect scan, ticking a box is no proof the swimmer is out (REQ-WRB-06), so it never changes status. Marking a band lost ends its hand-out; if it turns up, the issuing group marks it available again.
- **REQ-WRB-08** Band status is one of: *available*, *allocated* (personal), *handed out* (loan, in an event), *lost*, *retired*. A scan of a lost or retired band is treated as an unknown band (REQ-TAG-04) and shows its status to the organizer.
- **REQ-WRB-13** The uncollected loan band list (REQ-WRB-07) shows each swimmer's email, with a link that opens a pre-filled message in the organizer's own email app and a way to copy all the addresses. SwimTR does not send email itself in the MVP (Q9).
- **REQ-WRB-09** At close, uncollected loan bands are shown as a warning but don't block closing (they are an asset issue, not a safety issue).
- **REQ-REG-05** A loan band is assigned to a swimmer for an event by choosing it from a list of the group's available loan bands, or by scanning it or typing its label or tag UID. Bands must be registered to the group first (REQ-WRB-01). A tag UID can identify only one entry per event, and an entry holds at most one uncollected loan band. Handing out a loan band on the day is one scan on the registration screen. Only the event group's available loan bands can be handed out. A hand-out made by mistake can be undone until the band is first scanned in the event; after that the band must be collected (REQ-REG-07).
- **REQ-REG-06** **All** of a swimmer's personal bands (that aren't lost or retired) identify them in any event they are entered in, whichever group runs it — no per-event assignment is needed. At an event of a group they belong to, a tag-in also enters them if they weren't entered (REQ-TAG-07). A tap with any of them counts as that swimmer. The band stays owned by the group that issued it. A swimmer with a personal band needs no loan band; one can still be handed out if they forgot their own, and then both work. The event's swimmer list shows anyone not confirmed safe first (in the water, then needing review), so they can be checked and marked out by hand; then swimmers who need a loan band; then those with their own band.
- **REQ-REG-07** Reassigning a band never changes historical TagEvents: each TagEvent stores both the raw tag UID and the entry it resolved to at scan time.

## 6. Event modes and lifecycle

### 6.1 Modes

- **REQ-EVT-01 Single-leg, tag-in required.** Swimmers count as in the water only once they tag in.
- **REQ-EVT-02 Single-leg, mass start.** The swim starts when staff press **Start** on the phone app or an organizer clicks **Start** on the event page (REQ-EVT-06). Every active entry then becomes *in the water*. Tag-in is optional. Tag-out is required.
- **REQ-EVT-03 Multi-leg.** One event with several phases. Swimmers tag in for each phase they swim and tag out after it. A swimmer can skip a phase by not tagging in. The live view shows *in the water / out*, not which leg.

### 6.2 Event states

```mermaid
stateDiagram-v2
    [*] --> Draft
    Draft --> Open: organizer opens (QR available)
    Open --> Running: start event (device or dashboard)
    Running --> Running: start next phase (multi-leg)
    Running --> Closed: close (safety check passed or acknowledged)
    Closed --> [*]
```

- **REQ-EVT-04** In *Draft* the event is being set up; devices cannot pair.
- **REQ-EVT-05** In *Open* devices can pair and download the roster; tag-ins are accepted (swimmers warming up count as in the water).
- **REQ-EVT-06** *Running* begins when someone with the device or the dashboard selects **Start event**. For multi-leg events, **Start phase** increments the current phase.
- **REQ-EVT-07** A group runs at most one event in *Open* or *Running* at a time.

### 6.3 Closing an event (safety check)

- **REQ-EVT-08** Closing an event shows every entry that is **not confirmed safe** (§8.3).
- **REQ-EVT-09** Close is blocked while any entry is not confirmed safe, unless the organizer resolves each one (§9) or explicitly acknowledges them with a written reason. The acknowledgement is recorded with the organizer's name and time, together with each swimmer acknowledged and their status at that moment. The check runs again when the organizer confirms: anyone who became not confirmed safe after the close page was opened must be seen first.
- **REQ-EVT-10** Close is blocked while any paired phone that isn't revoked has unsent scans or hasn't synced for more than 2 minutes (REQ-MON-05), unless the organizer acknowledges it with a written reason. The admin close uses the same check but can't acknowledge.
- **REQ-EVT-11** After close, devices are unpaired and new scans are rejected. Corrections are still possible through reviews, marked *post-close*.
- **REQ-EVT-12** The event summary (§11) is final at close. It can be viewed from the start of the event, marked provisional until closed. It is worked out from the stored history each time it is viewed, so post-close reviews appear in it; who was not confirmed safe at close is the snapshot taken then (REQ-EVT-09).

## 7. Tagging app (native Android)

### 7.1 Pairing

- **REQ-DEV-01** Each event has its own QR code, shown on the organizer dashboard and printable.
- **REQ-DEV-02** The QR contains the server address, the event ID and a pairing secret. Scanning it with the SwimTR app pairs the phone to that event without a personal login. The QR holds the link `swimtr://pair?v=1&server=<base URL>&event=<event ID>&secret=<pairing secret>`; `v` is the format version. The QR is shown only while the event is Open or Running, and the secret is never shown as text. The app scans the QR itself, or opens from the phone's camera app. It asks for the phone's label (e.g. "Exit 1") when pairing, keeps the device token encrypted on the phone, and returns to pairing if the token is revoked or the event closes (REQ-SEC-04).
- **REQ-DEV-03** Any number of phones can be paired to an event. Each is shown on the dashboard with a label (e.g. "Exit 1") and its last sync time.
- **REQ-DEV-04** The organizer can revoke a device; its token stops working immediately.
- **REQ-DEV-05** The app supports Android 8 (API 26) or later on phones with NFC.

### 7.2 Actions

The app has four actions, large enough to use with wet hands:

1. **Start event / Start phase**
2. **Tag-in mode**
3. **Tag-out mode**
4. **Collect bands mode** — for loan bands handed back after the swim

- **REQ-TAG-01** The current mode is always shown clearly (colour + text) so staff can't confuse tag-in, tag-out and collect. Changing mode needs a long press on the mode button, so it can't happen by accident. The mode is remembered when the app is reopened.
- **REQ-TAG-06** In Collect bands mode a scan records the band as returned (REQ-WRB-05) and counts the swimmer as out of the water (REQ-WRB-06). It shows the swimmer's name large with "Collected: band 23 · out of the water" under it. A band this phone has already collected in the event shows "Already collected on this phone" (the repeat is still recorded; the server ignores it). A personal band shows "Personal band: they keep it · out of the water". It is stored as a TagEvent with action *collect* and synced like any other scan. Collect mode is available while the event is Open or Running; after close, bands are collected on the dashboard.
- **REQ-TAG-02** Every tap gives immediate feedback: swimmer name and result ("Tagged in: A. Smith") in large text, sound and vibration. The band label and tag UID are shown small underneath. Unknown bands give a different sound and "Unknown band". The app reads tags in NFC reader mode, so a tap never opens a system pop-up, and normalises the tag UID as the server does (upper-case hex, 4 to 10 bytes).
- **REQ-TAG-03** Each scan creates a TagEvent with: scan UUID, device, tag UID, action, device timestamp, phase (if any). The phase is the one running at the scan's device time corrected by the clock offset (REQ-OFF-05); a phase number sent by the phone is ignored, because a phone that was offline when a phase started would still report the old one (decided 2026-12-20).
- **REQ-TAG-04** A scan of a tag UID not assigned in this event is stored with outcome *unknown band* and shown to the organizer; it does not change any swimmer's status. The one exception is a tag-in with a group member's personal band (REQ-TAG-07).
- **REQ-TAG-07** A tag-in with the personal band of a swimmer who is a member of the event's group, but not entered in the event, enters them automatically and counts them in the water (decided 2026-12-19). The entry records the phone that added it, and organizers can see it was added by tag-in (P4-20). Only an allocated personal band counts, not a lost or retired one, and anonymised or merged swimmers are never entered. A tag-out or collect with such a band stays an *unknown band* scan for a person to check. Two phones tagging the same swimmer in create one entry.
- **REQ-TAG-05** Starting the event or a phase from the app asks for confirmation, saying what will happen. The app offers **Start event** for mass start and multi-leg events while Open, and **Start phase N** for multi-leg events while Running; a tag-in event is started from the dashboard. A start is sent straight away and only online: it is never queued or retried by itself. If the event or phase has already moved on, the app shows the server's message and the event as it now is.

### 7.3 Offline operation

- **REQ-OFF-01** The app downloads the event roster (names, swimmer IDs, every tag UID that identifies each swimmer — **not** emergency contacts) when it pairs, and refreshes it on every sync. The roster also lists the event group's members who aren't entered, with every personal band allocated to them (from any group), so a tag-in with their band works offline (REQ-TAG-07). Lost and retired bands, and anonymised or merged swimmers, are left out.
- **REQ-OFF-02** Scans are saved on the phone first, then sent to the server. Tagging works with no signal. Scans are only sent with their own event's pairing. Unpairing never deletes scans: if the paired event still has scans waiting, the app names the count, offers to send them now, and asks twice before unpairing. Scans that can no longer be sent (unpaired, revoked or event closed) stay on the phone and are shown as never sent. Staff can open the list (phone time, action, band ID, event; no names) and share it as text through the phone's share sheet, so the organizer can check those swimmers and fix their status by review. Once handed over, staff can clear them, after a second confirmation (decided 2026-12-20, P3-09d).
- **REQ-OFF-03** Unsent scans are retried automatically. The app always shows how many scans are waiting to send. When the phone has a signal, a scan reaches the server within about 10 seconds of the tap (P3-10c). While the event is Open the app backs off when the server can't be reached (1, 2, 4, 8, then every 15 minutes); a sync also runs as soon as the phone gets a network back.
- **REQ-OFF-04** The server ignores a scan whose UUID it already has (safe to resend).
- **REQ-OFF-05** The server records its receive time and the device's clock offset at each sync, and stores that offset with each scan it receives (so later syncs never reorder old scans). Status is calculated in device-time order, corrected by the offset.
- **REQ-OFF-06** The dashboard warns when a device hasn't synced for more than 2 minutes while the event is Running. So that a quiet phone isn't mistaken for a lost one, the app syncs at least once a minute while the event is Running, sending an empty batch if it has no new scans. Each sync books the next one in the background (decided 2026-12-20); with the screen off for a long time Android may run it late, which the dashboard warning shows.

## 8. Swimmer status rules

### 8.1 Status and review flag

Each entry has a **status** and a separate **needs-review flag**:

| Status | Meaning |
|---|---|
| Waiting to start | Registered, not currently expected in the water |
| In the water | Tagged in, or in the water from a mass start and not yet tagged out |
| Out | Tagged out |

The needs-review flag is set by any anomaly and cleared only by a review (§9).

### 8.2 Transition rules

A *duplicate read* is a scan for the same swimmer (by any of their bands) whose **immediately previous** scan was the same action on the same device, within 30 seconds (window configurable per group). Duplicate reads are stored but change nothing and raise no flag. Only the immediately previous scan counts, so a scan that changed anything in between is never hidden.

| Current status | Scan | New status | Review flag? | Rule |
|---|---|---|---|---|
| Waiting to start | Tag-in | In the water | — | REQ-STA-01 |
| Waiting to start | Tag-out | Out | **Yes** — tag-out without tag-in | REQ-STA-02 |
| In the water | Tag-in | In the water | **Yes** — repeated tag-in | REQ-STA-03 |
| In the water | Tag-out | Out | — | REQ-STA-04 |
| Out | Tag-out | Out | **Yes** — repeated tag-out (possible missed tag-in) | REQ-STA-05 |
| Out | Tag-in (multi-leg) | In the water | — normal next phase | REQ-STA-06 |
| Out | Tag-in (single-leg) | In the water | **Yes** — re-entry after finishing | REQ-STA-07 |
| Waiting to start | Collect | Out | **Yes** — tag-out without tag-in | REQ-WRB-06 |
| In the water | Collect | Out | — | REQ-WRB-06 |
| Out | Collect | Out (unchanged) | — the band handed back after tagging out | REQ-WRB-06 |

- **REQ-STA-08** On event start in mass start mode, all active *Waiting to start* entries become *In the water*.
- **REQ-STA-09** A swimmer who doesn't tag in for a multi-leg phase stays *Out* (they skipped it) and is shown as "not swimming this phase".
- **REQ-STA-10** When scans from several devices arrive out of order, status is recalculated from the full TagEvent history in device-time order. The status shown is always reproducible from the history.
- **REQ-STA-11** All anomalies, including the scenario "forgot to tag in, then tagged out twice", keep every scan; nothing is discarded.

### 8.3 Confirmed safe

An entry is **confirmed safe** only when its status is *Out* or *Waiting to start* **and** it has no review flag.
Everything else — *In the water*, or any flagged entry — is **not confirmed safe**.
This is the number the dashboard leads with and the number checked at close.

### 8.4 Worked example (multi-leg)

- Swimmer A tags in, then tags out at the end of phase 1 → *Out*, confirmed safe.
- Swimmer B does not tag in for phase 2 → stays *Out*, "not swimming this phase".
- Swimmer C forgets to tag in for phase 2, then is tagged out twice a minute apart on two devices → *Out* with review flag (REQ-STA-05); not confirmed safe until reviewed.

## 9. Review and correction

- **REQ-REV-01** The review screen, linked from the dashboard and the event page, lists flagged entries with the reason and the scans that caused it (action, phone, time; and when it was received, for a scan that arrived after a review).
- **REQ-REV-02** The organizer resolves a flag by choosing the correct status and entering a short reason. This creates a Review record; TagEvents are never edited.
- **REQ-REV-03** The organizer can manually set an entry's status (e.g. a swimmer who left the water by boat without tagging out). This is a Review with a reason.
- **REQ-REV-04** The review screen is a single simple list: flagged entries first, then everyone else, each with a status choice and a reason box. No multi-step workflow during a live event. Reviews already made are listed below it, newest first, with those made after close marked.
- **REQ-REV-05** A scan made before a review but received by the server after it (e.g. from a phone that was offline) is replayed in device-time order. If it would have changed the entry's status or raised a flag, the entry is flagged again (*scan arrived after review*) so the organizer can take another look — unless it agrees with the review: it leads to the status the organizer chose and raises no flag (e.g. a late tag-out after the organizer set the swimmer Out).
- **REQ-REV-06** A review is refused if the swimmer has a new scan or review since the organizer opened the page; the organizer is asked to check again. This stops a decision being made on out-of-date information.

## 10. Live dashboard

- **REQ-MON-01** The dashboard leads with **Not confirmed safe: N**, large and colour-coded (red when N is above 0, green when everyone entered is confirmed safe), then: registered, in the water, out, waiting to start, flagged (needs review), unknown-band scans, and loan bands not collected (REQ-WRB-07).
- **REQ-MON-02** It lists not-confirmed-safe swimmers first, with name, swimmer ID, wristband label, time in the water, and emergency contact (organizer only). Those in the water come before those only flagged. Everyone else follows, without emergency contacts. Time in the water counts from the tag-in, the mass start or the review that put them in the water, whichever came last.
- **REQ-MON-03** The dashboard refreshes at least every 10 seconds without a manual reload. If a refresh fails, it says plainly that the figures are out of date and from when.
- **REQ-MON-04** For multi-leg events it shows the current phase and who has not tagged in for it.
- **REQ-MON-05** It shows paired devices with last sync time and unsent-scan warnings (REQ-OFF-06). With each sync the app reports how many scans it still holds (`waiting`); any phone not syncing or with scans waiting is also listed under the headline. Revoked phones stay listed, with who revoked them.
- **REQ-MON-06** It is usable on a 10-inch tablet in sunlight: high contrast, large text.

## 11. Time tracking and reporting

- **REQ-TIM-01** Each in-water interval (tag-in → tag-out, or event/phase start → tag-out in mass start mode) has a start and end time. Intervals are worked out from the stored scans and reviews by the status engine whenever they are needed, not kept in a separate table, so they always agree with the swimmer's status. A repeated tag-in keeps the first start; a tag-out without a tag-in adds no time. An interval ended by a review ends when the organizer made the review.
- **REQ-TIM-02** Total time in the water per swimmer, and per phase for multi-leg events, is calculated from the finished intervals; an interval counts for the phase it started in. A total that includes a time set by a review is marked approximate, and a swimmer still in the water is shown as such rather than given a total. It is shown on the summary; prominent display during the event is not required.
- **REQ-RPT-01** The event summary contains: event name, date, site, group, the organizers who ran it (created, started, closed); total registered; tagged in; tagged out; not confirmed safe at close (with the acknowledgement reason, if any); anomalies and their resolutions; unknown-band scans; loan bands not collected (REQ-WRB-07); per-swimmer times; per-phase breakdown for multi-leg events.
- **REQ-RPT-02** The summary can be viewed in the browser, printed, and exported as CSV. The CSV has one row per swimmer (bands, status, tagged in/out, first in and last out, total and per-phase minutes, approximate, not confirmed safe at close) and no email, emergency contact or birth details (REQ-PRV-02). Text that a spreadsheet could run as a formula is escaped.
- **REQ-RPT-03** Past events and their summaries can be browsed by group and date: each group has a Past events page listing its closed events, newest first, filtered by year, with the number of swimmers, how many were not confirmed safe at close, and links to the summary and CSV. The group page shows events not yet closed and the five most recent closed ones.

## 12. Security and access

- **REQ-SEC-01** Super users and organizers log in with individual accounts (Django authentication). Passwords follow Django's validators.
- **REQ-SEC-02** Organizers see only the data of groups they belong to (REQ-ROL-02). The only exception is the limited swimmer search results in REQ-REG-11.
- **REQ-SEC-03** A device token allows only: download the roster of its event, upload scans, start the event/phase. It cannot read emergency contacts or other events.
- **REQ-SEC-04** Device tokens expire when the event closes and can be revoked at any time (REQ-DEV-04).
- **REQ-SEC-05** The pairing secret in the QR stops working once the event closes. The organizer can regenerate it if a QR photo is shared outside the event.
- **REQ-SEC-06** All traffic uses HTTPS.

## 13. Privacy and retention

SwimTR holds personal information (names, emails, emergency contacts, birth month/year), so it must follow the NZ Privacy Act 2020.

- **REQ-PRV-01** Only the fields in §4 are collected. Birth month/year and notes are optional. Email is required: it can be the swimmer's own or, for a junior, a parent's, and several swimmers may share one.
- **REQ-PRV-02** Email and emergency contact details are visible only to organizers of groups the swimmer belongs to, and to super users. They are never stored on tagging phones.
- **REQ-PRV-03** Event records (TagEvents, reviews, summaries) are kept indefinitely for safety audit.
- **REQ-PRV-04** A super user can anonymise a swimmer on request: personal details are removed in every group and event records keep only the swimmer ID. (Super user rather than organizer, because the record is shared across groups.)
  Name, email, emergency contact and birth month/year are replaced or cleared ("Anonymised swimmer <ID>"), group notes are cleared, the values in the change history are blanked, and personal bands go back to their issuing group.
  It is refused while the swimmer is entered in an event that is not closed, because the emergency contact may still be needed.
  Anonymised swimmers no longer appear in search, the match check, group swimmer lists or lists to enter in an event, and their details can't be edited.
  It is done from Django admin, after a confirmation page, and can't be undone. Reasons that organizers typed in event records are not changed.
- **REQ-PRV-06** The privacy notice tells swimmers that their name, email and emergency contact are held in a register shared by the groups that use SwimTR, what the email is used for (REQ-PRV-07), and that they can ask to be hidden from other groups (REQ-REG-17).
- **REQ-PRV-07** A swimmer's email is used only to contact them about events they took part in, such as returning a loan band. It is not used for marketing.
- **REQ-PRV-08** Access requests (REQ-ROL-10) hold personal details of people who aren't organizers yet. They are kept while open and deleted 90 days after being approved or declined.
- **REQ-PRV-05** Personal details are not written to application logs.

## 14. Non-functional requirements

- **REQ-NFR-01 Reliability:** no scan may be lost once the app has shown its confirmation.
- **REQ-NFR-02 Speed:** feedback on the phone within 1 second of the tap, with or without signal.
- **REQ-NFR-03 Scale:** at least 300 swimmers and 5 devices per event.
- **REQ-NFR-04 Simplicity:** a new staff member can use the app after a 2-minute briefing.
- **REQ-NFR-05 Deployment:** the backend runs with Docker Compose; one command brings up a working local environment.
- **REQ-NFR-06 Backup:** the database is backed up daily.

## 15. MVP acceptance criteria

The MVP is accepted when, in a rehearsal event with real wristbands and at least two phones:

1. A super user creates a group and assigns two organizers; both can see and run the group's event at the same time.
2. The organizer imports swimmers by CSV, adds one on-site, and assigns wristbands.
   An organizer of a second group finds one of those swimmers by search, adds them to their own event, and no duplicate record is created.
   The event uses both personal bands and loan bands handed out on the day.
3. Two phones pair by QR code.
4. A single-leg mass start event and a two-phase multi-leg event both run end to end.
5. Tagging continues with a phone in airplane mode, and scans appear on the dashboard after reconnecting.
6. Each anomaly in §8.2 is produced on purpose and appears flagged on the dashboard.
7. Close is blocked by a swimmer still in the water, and succeeds after review.
   Loan bands are collected in Collect bands mode; one deliberately uncollected band is listed at close and on the summary.
8. The summary is correct and exports to CSV.

## 16. Open questions

| #   | Question                                                                       | Proposed answer                                                                                                                          | Jim's answer                                             |
| --- | ------------------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------- |
| Q1  | Is 30 seconds the right duplicate-read window?                                 | Test in Phase 1 with real bands                                                                                                          |                                                          |
| Q4  | Which wristband model and tag type (e.g. NTAG213) is the standard?             | Record what passed the PoC; buy a test batch                                                                                             |                                                          |
| Q5  | Where will production be hosted?                                               | Decide in Phase 5                                                                                                                        |                                                          |
| Q9  | Should SwimTR send band-return emails itself?                                  | Email is now available (§3.2). Ask organizers (P1-03): send from SwimTR, or keep the pre-filled link in their own email app (REQ-WRB-13) |                                                          |

Previously open, now resolved:

- Q8 Do the search results show enough to tell two people with the same name apart? → Yes: name, birth month/year and the last 3 phone digits (Jim, 2026-12-15).
- Q10 Which mail service sends SwimTR's email? → Jim provides an SMTP account, Google or Migadu; set in `.env` at deployment (2026-12-15).
- Q2 Should event staff see emergency contacts during an incident? → No for the MVP; the organizer has them on the dashboard (agreed by Jim, 2026-12-12).
- Q3 Does indefinite retention need a stated purpose and a privacy notice? → Yes; write a short privacy notice before the first live event (REQ-PRV-06, plan P5-04).
- Q6 Do tag-ins during *Open* count as in the water? → Yes (REQ-EVT-05).
- Q7 Can a swimmer opt out of other groups' search? → Yes, "only my groups" (REQ-REG-17).
- Tag-in mandatory for single-leg? → Organizer chooses per event (REQ-EVT-01/02).
- How to store phases? → Lightweight Phase record (§4).
- Anomaly detail on the dashboard? → Flag list with reason and scans (REQ-REV-01).
- Phase breakdown in the summary? → Yes, for multi-leg events (REQ-RPT-01).
- Web NFC or native app? → Native Android (decided 2026-12-11; Web NFC is Chrome-only and untested, native PoC proven on a phone).
