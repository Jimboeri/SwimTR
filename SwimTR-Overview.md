# SwimTR Overview

## Purpose

SwimTR is a swim event reporting and safety tracking system for open-water swim groups. It helps organizers and safety staff confirm that swimmers are safely out of the water and quickly identify anyone still in the water or missing.

The system is designed for real-world swim events where the event organizer needs a reliable operational view without requiring swimmers to use a mobile app or login.

## Core idea

Each swimmer is assigned a waterproof NFC tag or wristband. When the swimmer starts or ends a swim, a staff member uses an Android phone to scan the tag using the event QR code. The system records whether the swimmer is in the water or out of the water.

The organizer can then see:
- who has tagged in,
- who has tagged out,
- who is still active,
- who is not expected to be swimming,
- who needs follow-up because of an anomaly.

## Users

### Super user
The super user manages the overall platform and controls access to swim groups.

Responsibilities:
- create and manage swim groups,
- assign organizers,
- set system access and permissions,
- manage high-level platform administration.

### Swim group
A swim group is a collection of swimmers, organizers, and events operating under one organization or club.

### Organizer
The organizer is responsible for preparing and running an event.

Responsibilities:
- create the event,
- build the swimmer list,
- import swimmers or register them on-site,
- choose whether a single-leg swim requires tag-in or uses automatic active status,
- monitor live results,
- review event outcome and summary.

### Event staff
Event staff use a phone at the swim exit or event control point to support the tag-in and tag-out process.

### Swimmer
The swimmer does not operate the system directly. Their interaction is limited to wearing a tag and tapping it when they start or finish the swim.

## Operational model

The system supports multiple swim groups and multiple event locations, but each group is expected to run one event at a time.

### Single-leg swims
A single-leg swim can work in two ways:
- tag-in required mode, where each swimmer must tag in before starting, or
- auto-register-all mode, where all registered swimmers are treated as active at event start.

### Multi-leg swims
A multi-leg swim is treated as a single event with multiple swim phases. The system does not need to identify exactly which leg the swimmer is on in real time; the operational requirement is to know whether the swimmer is in the water or out of the water.

## Key features

- multiple swim groups under one admin model
- organizer-controlled event setup
- quick swimmer registration using CSV upload or on-site entry
- QR-code access from any compatible Android phone
- simple tag-in / tag-out process
- live status tracking during the event
- anomaly handling for duplicate or missing tag events
- event summary report after completion
- indefinite historical record retention

## Hardware assumptions

- waterproof NFC wristbands or tags,
- Android phone compatible with browser-based NFC reading,
- QR code access for event devices,
- optional support for reusable or returned wristbands depending on group rules.

## Design principles

1. Keep the swimmer-facing experience minimal.
2. Keep operational controls simple for event staff.
3. Prefer clear live status over complex reporting during the event.
4. Record anomalies rather than silently hiding them.
5. Validate NFC compatibility with a proof-of-concept before building the MVP.

## Scope of this document

This is the high-level description of the system. It captures the purpose, users, model, and operational approach.

The detailed technical and product requirements will be documented in the specification document. The project delivery approach and phased plan will be documented in the plan document.
