# SwimTR Specification

## 1. Product overview

SwimTR is a swim event reporting and safety tracking system for open-water swim groups. It is designed to give organizers and safety staff confidence that all swimmers have safely exited the water and to identify swimmers who have not yet tagged out.

The system supports multiple swim groups operating at different sites. Each swim group is managed by a super user and one or more organizers. Each swim event is created by an organizer and tracks the swimmers assigned to that event.

The system is intended for real-world open-water event operations, with a lightweight workflow for event staff and minimal interaction required from swimmers. Swimmers are not expected to use a web app or login. Their only interaction with the system is tagging in or tagging out using an Android phone and the event QR code.

---

## 2. System roles

### 2.1 Super user
The super user controls the overall system and has authority to:
- create and manage swim groups,
- assign organizers to each swim group,
- control access to group data and settings,
- approve or manage the overall platform configuration.

### 2.2 Swim group
A swim group is an operational unit with:
- a unique identity,
- a set of organizers,
- one or more event sites,
- a list of swimmers associated with that group.

Each swim group may operate at different sites, but is not expected to run multiple events concurrently.

### 2.3 Organizer
The organizer is responsible for the event lifecycle and swimmer list for each swim event. Their responsibilities include:
- creating an event,
- choosing the event type (single leg or multi-leg),
- loading the swimmer list,
- starting or ending event phases,
- monitoring swimmers still in the water,
- reviewing final event summary.

### 2.4 Event staff / safety staff
A staff member can use a phone at the water exit to confirm swimmers are no longer in the water or to support tag-out operations. Their role is operational, not administrative.

### 2.5 Swimmer
Swimmers are not direct users of the system in the traditional sense. They are registered into the event and interact only by:
- tagging in before starting a leg,
- tagging out after finishing a leg.

---

## 3. Core concepts

### 3.1 Swimmer record
Each swimmer record contains at minimum:
- swimmer name,
- emergency contact name,
- emergency contact phone number,
- unique swimmer identifier within the group,
- optional age information: birth month and year,
- optional notes if needed by the organizer.

The system does not require full date of birth, only month and year as a nice-to-have.

### 3.2 Wristband / tag relationship
Each swimmer is associated with a waterproof NFC wristband or equivalent tag. The tag is linked to the swimmer record.

This allows the phone-based tagging device to match a swimmer to their event status when they tap their wristband.

The system should support both operational models:
- some groups collect wristbands back after the event for reuse,
- other groups allow swimmers to keep and reuse the same wristband across events.

The tag record should therefore be treated as an assignable asset that can be returned, retained, or reassigned according to group preference.

### 3.3 Event
An event is a swim occurrence under a swim group. It may be:
- a single-leg swim, or
- a multi-leg swim.

Each event has its own QR code and event-specific tagging workflow.

For the purpose of the system, a multi-leg swim is a single event with multiple swim phases. The system does not need to know which leg a swimmer is on in the live view; it only needs to know whether they are currently in the water or not, and whether they are expected to be in the water for that event.

### 3.4 Leg
A leg is a swim phase within a multi-leg event. In a multi-leg swim, swimmers may complete some phases but not others.

Examples:
- 2-leg coastal swim
- 3-leg river route
- relay-style checkpoint progression

A swimmer may skip a phase without being considered in the water for that phase. However, the primary operational state remains event-level: in-water or out-of-water.

---

## 4. Event creation and swimmer registration

### 4.1 Swimmer list sources
The organizer may populate the event swimmer list from any of the following:
- previous swims,
- spreadsheet / CSV upload,
- on-site registration during the event.

### 4.2 Organizer control
The organizer must be fully in control of the final event list. The system must not auto-load previous swimmer data into a new event without explicit organizer action.

### 4.3 Event registration model
The event should support:
- adding swimmers manually,
- importing CSV files,
- adding swimmers on the day,
- marking swimmers as active / inactive for the event,
- identifying swimmers who are expected to participate in each leg.

Registration must be quick and easy for new swimmers just before the event. The organizer may be using a tablet or laptop, so the interface should support rapid entry of a swimmer record and assignment of a wristband without unnecessary steps.

---

## 5. Swim lifecycle

## 5.1 Single-leg swims
For a single-leg swim, the organizer may choose one of two modes:

1. Tag-in required mode
   - every swimmer must tag in before starting the swim.

2. Auto-register-all mode
   - if the organizer chooses, all registered swimmers are considered swimming when the event starts.
   - in this mode, swimmers may still tag in/out as part of the workflow if desired, but the system does not require it for the event to begin.

### Single-leg status logic
- If a swimmer is registered and not tagged out, they remain marked as active / in-water until completed.
- If the organizer has selected tag-in required mode, swimmers who never tag in remain inactive unless they later tag in.
- If a swimmer tags out without first tagging in, the system must record the anomaly and retain the event data.

---

## 5.2 Multi-leg swims
Multi-leg swims are one event with multiple checkpoints. The system does not need to know which leg a swimmer is on in real time; it only needs to know whether they are in the water or not.

### Event behavior
For the event as a whole:
- a swimmer may tag in to declare they are starting the swim or one phase of the swim,
- a swimmer may tag out to declare they have finished and are out of the water,
- a swimmer may skip a phase and therefore not be expected to be in the water for that phase,
- the operational focus is whether the swimmer is currently in the water or already out.

A swimmer who does not tag in for a phase is not expected to be swimming that phase, but they may still be active for the event if they are later tagged in or otherwise marked as expected.

### Important rule for forgotten tag-ins
If a swimmer forgets to tag in and then has multiple tag out events, the system must handle this safely and clearly. This is a data anomaly and should be recorded rather than silently ignored.

Required behavior:
- store all tag-out events,
- identify the swimmer as having an anomaly,
- avoid treating the swimmer as fully-safe until the event is reviewed,
- allow the organizer or staff to resolve the discrepancy if necessary.

### Multi-leg status logic
For each swimmer, the system should track:
- not expected,
- active / in the water,
- tagged out,
- anomaly / manual review required.

The event may include multiple swim phases, but the live operational state is not “which leg”, it is “in-water or not in-water”.

### Example scenario
- Swimmer A tags in and then tags out at the end of the first phase.
- Swimmer B does not tag in for a later phase and is therefore not expected to be in the water.
- Swimmer C tags in and then tags out twice due to a device or user error.
- The system records both tag-outs and marks the swimmer for review.

---

## 6. QR-code phone access model

The tagging function should be accessible from any compatible Android phone via a QR code without requiring a login.

### 6.1 QR code requirements
- A new QR code is generated for every event.
- The QR code should not require the user to log into a user account.
- A phone that scans the QR should be able to operate as a tagging device for that event.

### 6.2 QR code actions
When a phone accesses the system using the event QR code, it should present 3 functions:
1. Start event or swim phase
2. Go into tag-in mode
3. Go into tag-out mode

These functions should be simple and easy to use by staff members in the field.

The system does not need to display a separate leg selection in the live tagging view. The event-level state is sufficient for the core workflow.

### 6.3 Compatible phone operation
Any compatible phone can act as a tagging device. The system is not restricted to a single dedicated device.

The interface should be intentionally simple.

---

## 7. Tagging workflow

### 7.0 Time tracking requirement
The system must record the total time each swimmer is in the water for each leg or event. The exact display format is flexible and does not need to be a prominent UI feature in the first version.

The key requirement is that swim duration is captured as data, even if the organizer chooses not to show it prominently.

### 7.1 Start event or swim phase
The staff user selects “Start event or swim phase” to open the event or begin the active swim phase.

For:
- a single-leg event, this starts the event,
- a multi-leg event, this starts the swim phase in progress.

### 7.2 Tag in mode
When the phone is in tag-in mode and a swimmer taps their wristband, the system records:
- event ID,
- swim phase ID if present,
- swimmer ID,
- timestamp,
- event status change.

### 7.3 Tag out mode
When the phone is in tag-out mode and a swimmer taps their wristband, the system records:
- event ID,
- swim phase ID if present,
- swimmer ID,
- timestamp,
- event completion or swim completion.

### 7.4 Duplicate and anomaly logic
The system should handle:
- repeated tag-in events,
- repeated tag-out events,
- tag out without prior tag in,
- tag in after tag out within the same leg,
- inconsistent historical records.

In all such cases, the system should record the event and flag the swimmer for review instead of silently overwriting earlier data.

---

## 8. Monitoring and completion view

The organizer should be able to see at any time which swimmers:
- are still in the water,
- have tagged out,
- are not expected to be swimming for the current leg,
- have anomalies,
- have not yet tagged in for a required leg.

This monitoring must be simple enough to operate in a live event context.

### Required minimum status summary
- total registered
- total tagged in
- total tagged out
- still active
- not expected for current leg
- anomalies

---

## 9. Manual override and staff review

Manual override is a nice-to-have, but the interface should remain simple.

The system should support a straightforward review flow, but not a complex admin workflow during a live event.

If the system detects duplicate or conflicting tag events, it should:
- record the issue,
- highlight the swimmer as needing review,
- allow the organizer or staff to resolve the status at a later point.

---

## 10. Data retention and reporting

### 10.1 Event summary report
Each event should produce an event summary showing:
- event name,
- date and time,
- group,
- organizer,
- list of registered swimmers,
- swimmers who tagged in,
- swimmers who tagged out,
- swimmers still active or missing,
- leg-by-leg breakdown for multi-leg events,
- anomalies.

### 10.2 Record retention
Records are kept indefinitely.

### 10.3 No compliance requirements yet
There are no current compliance or regulatory reporting requirements beyond the event summary and historic records.

---

## 11. Functional requirements summary

1. The super user manages multiple swim groups.
2. Each group has one or more organizers.
3. Organizers create and manage swim events.
4. Swimmers can be added from previous events, CSV import, or on-site registration.
5. Swimmers interact with the system only through tagging.
6. Any compatible Android phone can operate as a tagging device when given the event QR code.
7. The QR code should provide start, tag-in, and tag-out functions.
8. A new QR code is created for each event.
9. Single-leg events may require tag-in or assume all registered swimmers are active.
10. Multi-leg events are one event with multiple swim phases.
11. The system does not need to show which leg a swimmer is on in real time; it only needs to know whether they are in the water or out of the water.
12. Swimmers may skip a phase and therefore not be expected to be in the water for that phase.
13. A swimmer who forgets to tag in and then tags out may create a valid anomaly case.
14. The system records all tag events and flags anomalies.
15. The organizer can monitor event status live.
16. Event summary reporting is required.
17. The system stores swimmer records with name and emergency contact details.
18. Age can be stored as birth month and year as a nice-to-have.

---

## 12. Proposed MVP scope

The initial MVP should include:
- super user and group management,
- organizer-managed events,
- swimmer list creation and import,
- single-leg and multi-leg event support,
- QR-based Android tagging device,
- start / tag-in / tag-out actions,
- live event status view,
- anomaly logging for duplicate or missing tag events,
- event summary report.

The following are intentionally out of scope for MVP:
- complex manual override workflows,
- individual swimmer mobile apps,
- SMS or email alerts,
- role-based advanced permissions beyond the super user and organizer model,
- automated compliance reporting.

---

## 13. PoC-first delivery plan

The project should proceed in phases, with hardware validation first.

### Phase 0: Proof of concept (required before MVP)
Goal: confirm that the NFC wristbands work correctly with an Android web page and that the browser can read the tag ID reliably.

Scope:
- minimal Android-friendly web page,
- NFC reading via browser support on a compatible Android device,
- test that the tag UID can be captured,
- confirm a simple tag-in/tag-out interaction works with the actual bands,
- verify whether browser-based NFC access is stable enough for live event use.

Success criteria:
- the page can detect a wristband tap,
- the tag ID is captured successfully,
- the page can display the swimmer or tag association,
- the tag read is reliable enough to proceed to an MVP.

If this PoC fails, the hardware or browser approach must be revised before the MVP is designed.

### Phase 1: Requirements and acceptance criteria
After PoC confirmation, document the functional requirements and acceptance criteria for the full system.

This should include:
- user roles and permissions,
- event creation and swimmer registration,
- QR-code access workflow,
- tag-in and tag-out logic,
- anomaly handling,
- event summary reporting,
- security and operational expectations.

### Phase 2: Django data model and core workflow
Once the requirements are agreed, define the system data model and event state flow.

This should include:
- SwimGroup,
- Organizer,
- Event,
- Swimmer,
- Wristband,
- TagEvent,
- EventStatus and anomaly tracking,
- event summary generation.

### Phase 3: MVP build
The MVP will focus only on the validated use case:
- group admin + organizer workflow,
- QR-based Android tagging,
- event start / tag-in / tag-out flow,
- live status dashboard,
- event summary export/report,
- anomaly handling for duplicate or missing tag events.

This path keeps the first implementation grounded in the real NFC proof-of-concept instead of building a wider product before the device compatibility is proven.

---

## 14. Open decisions for review

The following items are still suitable for review before implementation begins:
- whether tag-in is mandatory for all single-leg events or optional by organizer choice,
- whether a multi-leg event should store swim phases as a lightweight event record or as separate sub-entities,
- how the system should display and resolve anomalies in the UI,
- how much retention and audit detail is desirable beyond the current event summary requirement.

The key confirmed operational decision is that a multi-leg swim is a single event, and the key live status is whether the swimmer is in the water or not.

---

## 15. PoC specification and plan

### 15.1 Objective
The PoC exists to confirm that the NFC wristbands can be read from a web page running on a compatible Android phone, and that the result can be used to support a tag-in/tag-out workflow.

The PoC is a technical validation step and is not the full product.

### 15.2 PoC scope
The PoC should validate the following:
- a compatible Android phone can access a browser-based page,
- the browser can use NFC reading capabilities,
- the wristband tag ID can be read from the band,
- the application can display the tag ID and associate it with a test swimmer,
- tag-in and tag-out actions can be triggered using the captured tag ID,
- the same workflow is usable for event staff in a real-world setting.

### 15.3 PoC functional requirements
1. A simple web page is served locally or on a development server.
2. The page includes a button to start an NFC read session.
3. When the user taps an NFC wristband, the browser reads the tag ID.
4. The tag ID is displayed on the page.
5. The page records whether the action was tag-in or tag-out.
6. The page shows a simple confirmation message: “Tagged in” or “Tagged out”.
7. The page can handle multiple reads without crashing.
8. The page can identify whether the band is valid or unknown.

### 15.4 PoC test cases
The PoC should include the following tests:

1. Device readiness
   - open the page on a compatible Android device,
   - confirm browser NFC support is available,
   - confirm the page loads correctly.

2. Read success test
   - place wristband near the device,
   - confirm the tag ID is read,
   - confirm the page displays the ID.

3. Tag-in flow
   - select tag-in mode,
   - read a valid band,
   - confirm the page records a tag-in event.

4. Tag-out flow
   - select tag-out mode,
   - read the same band,
   - confirm the page records a tag-out event.

5. Duplicate read test
   - read the same band twice,
   - confirm the system either ignores or flags the duplicate based on the PoC rules.

6. Unknown band test
   - read a unregistered tag,
   - confirm the system reports the tag as unknown and does not break.

7. Browser stability test
   - repeat multiple reads in sequence,
   - confirm the page continues to work.

### 15.5 Pass / fail criteria
The PoC passes when all of the following are true:
- the actual wristbands work with the browser on the Android device,
- the tag ID is read consistently,
- tag-in and tag-out can be demonstrated live,
- the flow is reliable enough to support the MVP design.

The PoC fails if:
- NFC cannot be read in-browser on the target device,
- the tag ID is inconsistent or missing,
- the browser or device cannot support the required interaction reliably.

### 15.6 PoC implementation plan
1. Create a minimal Android-friendly web page.
2. Use browser NFC APIs where supported.
3. Connect the page to a development backend for test record capture.
4. Register a few sample swimmers and test bands.
5. Run a live tag test on the Android device.
6. Record success/failure outcomes and technical observations.
7. Decide whether to proceed to the MVP based on the recorded results.

### 15.7 Next deliverable after PoC
Once the PoC confirms the device compatibility, the project should proceed to:
- requirements sign-off,
- data model design,
- event state workflow,
- MVP build.

---

## 16. Next implementation step

The next step is to complete the PoC spec and then build the minimal Android NFC proof-of-concept page to validate the hardware in practice.

This will anchor the later Django data model and Android phone workflow while keeping the core logic aligned with the “in-water or out-of-water” requirement.
