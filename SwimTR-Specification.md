# SwimTR Specification

## 1. Purpose

SwimTR is a live event safety and reporting system for open-water swim groups. The system enables organizers to manage swim events, assign swimmers, confirm swimmers are in or out of the water, and identify any anomalies or missing swimmers.

The primary operational goal is simple: ensure the organizer knows who is still in the water and who has safely exited.

## 2. Scope

### In scope
- multi-group administration
- organizer-managed swim events
- swimmer registration from CSV, previous swims, or manual entry
- single-leg and multi-leg event support
- QR-code access from Android devices
- tag-in and tag-out event capture
- live status dashboard for organizers
- anomaly recording for missing or duplicate tags
- event summary reporting
- indefinite historical record retention

### Out of scope for initial version
- swimmer mobile app
- direct swimmer login or account management
- SMS/email notifications
- advanced approval workflows beyond group and organizer roles
- complex compliance reporting beyond event summaries

## 3. User roles

### 3.1 Super user
The super user has platform-level control and manages swim groups.

Responsibilities:
- create and manage swim groups
- assign organizers to each group
- define group-level settings
- manage high-level platform administration

### 3.2 Organizer
The organizer is responsible for the swim event lifecycle and swimmer list.

Responsibilities:
- create an event
- add swimmers from CSV, prior events, or manual entry
- configure event type and attendance rules
- start the event or phase
- monitor live status
- review events and anomalies
- produce or review the final summary

### 3.3 Event staff
Event staff operate the phone-based tagging workflow during the event.

Responsibilities:
- scan the event QR code
- switch the phone between start / tag-in / tag-out modes
- support swimmers at entry or exit points
- assist with anomaly review if needed

### 3.4 Swimmer
The swimmer is not a system user in the normal sense.

Responsibilities:
- wear the assigned tag or wristband
- tag in when required
- tag out when finishing

## 4. System model

### 4.1 Swim group
A swim group represents an organization or club with:
- one or more organizers
- a swimmer roster
- one or more events
- event data and historical results

### 4.2 Event
An event is a single swim occurrence under a swim group.

It can be:
- a single-leg swim, or
- a multi-leg swim treated as one event with multiple swim phases.

The system does not need to show the exact leg in the live operational dashboard; the key status is whether a swimmer is in the water or out of the water.

### 4.3 Swim phase
A swim phase is a sub-section within a multi-leg event. It allows the organizer to represent multi-leg swims without forcing a complex real-time leg-tracking system.

The system may record a phase if needed, but the operational view is still event-level: active or completed.

### 4.4 Swimmer
A swimmer record contains at minimum:
- swimmer name
- emergency contact name
- emergency contact phone number
- group-specific swimmer ID
- optional age information (birth month and year)
- optional notes

## 5. Registration and swimmer management

### 5.1 Registration sources
The organizer may load swimmers from:
- previous swim events
- spreadsheet / CSV upload
- manual entry on the day of the event

### 5.2 Registration behavior
The organizer remains in control of the final swimmer list.

The system must support:
- manual add
- bulk CSV upload
- on-site registration just before the event
- assigning or reassigning a wristband to a swimmer
- marking swimmers as active or inactive for the event

### 5.3 Wristbands
The system must support both of these operational styles:
- groups collect wristbands back after the event for reuse
- groups allow swimmers to keep and reuse the same wristband

The tag record is treated as an assignable asset and can be reassigned to another swimmer when required.

## 6. Event modes

### 6.1 Single-leg swim
For a single-leg swim, the organizer may choose one of two modes:

1. Tag-in required mode
   - all swimmers must tag in before starting

2. Auto-register-all mode
   - all registered swimmers are treated as active when the event starts
   - tag-in is optional and not required to begin the event

### 6.2 Multi-leg swim
A multi-leg swim is one event with multiple swim phases.

The critical operational rule is that the system tracks whether a swimmer is:
- active / in the water,
- tagged out,
- not expected,
- or in anomaly review.

It does not need to show a detailed “which leg are they on?” status for the live event view.

## 7. Tagging workflow

### 7.1 Event QR code
A new QR code is generated for each event.

Any compatible Android phone can act as a tagging device after scanning the QR code.

The QR code should not require a full user login.

### 7.2 Phone actions
After scanning the QR code, the device offers three actions:
1. Start event or swim phase
2. Tag in
3. Tag out

The interface should remain extremely simple and should be suitable for a field environment.

### 7.3 Tag-in
When the phone is in tag-in mode and the swimmer taps their wristband:
- capture the event ID
- capture the swimmer ID from the tag association
- record timestamp
- set the swimmer to active / in-water

### 7.4 Tag-out
When the phone is in tag-out mode and the swimmer taps their wristband:
- capture the event ID
- capture the swimmer ID from the tag association
- record timestamp
- set the swimmer to out-of-water / completed

### 7.5 Duplicate and anomaly logic
The system must handle:
- repeated tag-ins
- repeated tag-outs
- tag-out without prior tag-in
- tag-in after tag-out
- inconsistent historical reads

Behavior:
- record the event
- flag the swimmer for anomaly review
- do not silently overwrite relevant history

## 8. Live status and monitoring

The organizer must be able to see the current event status at any time.

Minimum status information:
- total registered
- total tagged in
- total tagged out
- still active
- not expected at this stage
- anomaly count

The organizer should be able to see which swimmers:
- are still in the water,
- have safely tagged out,
- are not expected to be active,
- have missing or inconsistent tag records.

## 9. Event states

The system should track event and swimmer states using simple, auditable lifecycle rules.

### 9.1 Event states
- created
- started
- active
- paused or review
- closed

### 9.2 Swimmer states
- not expected
- expected / active
- tagged in
- tagged out
- anomaly / review

### 9.3 Event close
When an event is closed, the system should generate a final summary and lock the event from further tag changes unless an explicit correction flow is supported.

## 10. Time tracking

The system must record the total time a swimmer is in the water for the event or relevant swim phase.

Requirements:
- record start and end timestamps for each swimmer where possible
- compute total swim duration from tag events
- store duration as data even if the UI does not prominently display it

The exact display formatting is flexible for the first version, but the underlying time must be captured.

## 11. Reporting

### 11.1 Event summary
Each event must produce a summary including:
- event name
- event date and time
- group and organizer
- total registered swimmers
- swimmers who tagged in
- swimmers who tagged out
- swimmers still active or missing
- anomaly list
- optional phase summary for multi-leg events

### 11.2 Historical records
All event records are retained indefinitely.

## 12. Data retention and audit

Requirements:
- maintain a record of all tag events
- retain swimmer histories for future review
- preserve anomalies and corrections in an auditable log
- allow event summary review after close

## 13. Non-functional requirements

### 13.1 Reliability
The system must be dependable in a field setting with minimal user intervention.

### 13.2 Simplicity
The interface should be intentionally simple during event operations.

### 13.3 Portability
The tagging workflow should work across compatible Android devices without requiring specific app registration or organization account login.

### 13.4 Security
- access is controlled by super user and organizer roles
- QR-code based event access should be limited to the active event
- no swimmer login is required

## 14. Acceptance criteria

### 14.1 Functional acceptance
- a super user can manage multiple groups
- an organizer can create an event and add swimmers
- a swimmer can be registered manually or by CSV upload
- a QR code can be scanned from an Android phone
- the phone can start the event
- the phone can switch to tag-in mode and record a tag event
- the phone can switch to tag-out mode and record a tag event
- an event dashboard shows which swimmers are active or complete
- duplicate or missing tag events are flagged for review

### 14.2 PoC readiness acceptance
The MVP can proceed only after the NFC proof-of-concept confirms:
- the actual wristbands can be read on the target Android device,
- the tag ID is captured consistently,
- the web page can record and display the tag ID,
- the tag read is robust enough to support a live event workflow.

## 15. Open points for review

The following items remain open for final confirmation:
- whether tag-in is mandatory for all single-leg events or optional by organizer choice
- whether phase-level detail should be stored in a lightweight form even if the live UI is event-level only
- how much anomaly detail should be exposed in the organizer dashboard
- whether the event summary should include only event totals or also phase-level breakdowns

## 16. Summary

SwimTR is a lean operational system focused on event safety and live swimmer status tracking. The system is designed around minimal swimmer interaction, QR-based Android event access, and clear organizer visibility into who is in the water and who is safely out.

The next phase is the proof-of-concept validation of NFC wristband reading on Android, followed by the MVP implementation once the hardware and browser workflow are confirmed.
