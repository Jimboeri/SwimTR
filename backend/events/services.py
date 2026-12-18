"""Event lifecycle transitions (spec §6.2).

Draft → Open → Running → Closed, plus Start phase while Running (multi-leg).
Every transition locks the event row and records who did it (REQ-ROL-04).
"""

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone

from .models import Event, Phase

State = Event.State

ALLOWED = {
    State.DRAFT: {State.OPEN},
    State.OPEN: {State.RUNNING},
    State.RUNNING: {State.CLOSED},
    State.CLOSED: set(),
}


class InvalidTransition(ValidationError):
    pass


def _lock(event: Event) -> Event:
    return Event.objects.select_for_update().get(pk=event.pk)


def _check(event: Event, target: str) -> None:
    if target not in ALLOWED[State(event.state)]:
        raise InvalidTransition(
            f"Can't go from {event.get_state_display()} to {State(target).label}.",
            code="invalid_transition",
        )


@transaction.atomic
def open_event(event: Event, user) -> Event:
    """Draft → Open: devices can pair (REQ-EVT-05). One live event per group (REQ-EVT-07)."""
    event = _lock(event)
    _check(event, State.OPEN)
    event.state = State.OPEN
    event.opened_at = timezone.now()
    event.opened_by = user
    try:
        with transaction.atomic():
            event.save()
    except IntegrityError as exc:
        raise InvalidTransition(
            "This group already has an Open or Running event.", code="group_has_live_event"
        ) from exc
    return event


@transaction.atomic
def start_event(event: Event, user, device=None) -> Event:
    """Open → Running (REQ-EVT-06). A multi-leg event starts phase 1.
    A mass start event puts every active entry in the water (REQ-STA-08).
    From a phone, user is None and device records who did it (REQ-ROL-04).
    """
    event = _lock(event)
    _check(event, State.RUNNING)
    now = timezone.now()
    event.state = State.RUNNING
    event.started_at = now
    event.started_by = user
    event.started_by_device = device
    event.save()
    if event.is_multi_leg:
        Phase.objects.create(
            event=event, number=1, started_at=now, started_by=user, started_by_device=device
        )
    if event.mode == Event.Mode.SINGLE_AUTO:
        from tagging.status import recalculate_event  # tagging depends on events

        recalculate_event(event)
    return event


@transaction.atomic
def start_next_phase(event: Event, user, device=None, expected_phase: int | None = None) -> Phase:
    """Start the next phase of a running multi-leg event (REQ-EVT-06).

    expected_phase: the phase the caller believes is current. If another phone has
    already moved on (or this is a retry), nothing happens, so a phase never advances
    twice by accident.
    """
    event = _lock(event)
    if not event.is_multi_leg:
        raise InvalidTransition("Only multi-leg events have phases.", code="not_multi_leg")
    if event.state != State.RUNNING:
        raise InvalidTransition("The event must be Running.", code="not_running")
    now = timezone.now()
    current = event.current_phase
    current_number = current.number if current else 0
    if expected_phase is not None and expected_phase != current_number:
        raise InvalidTransition(
            f"Phase {current_number} is already current.", code="phase_moved_on"
        )
    if current is not None and current.ended_at is None:
        current.ended_at = now
        current.save(update_fields=["ended_at"])
    number = current_number + 1
    return Phase.objects.create(
        event=event, number=number, started_at=now, started_by=user, started_by_device=device
    )


@transaction.atomic
def close_event(event: Event, user, *, not_safe_reason: str = "", phones_reason: str = "") -> Event:
    """Running → Closed: the bare transition, without the safety check.

    Organizers and the admin close through tagging.closing.close, which runs the close
    safety check (REQ-EVT-08 to 10) under the same lock and passes its reasons here.
    """
    event = _lock(event)
    _check(event, State.CLOSED)
    now = timezone.now()
    current = event.current_phase
    if current is not None and current.ended_at is None:
        current.ended_at = now
        current.save(update_fields=["ended_at"])
    event.state = State.CLOSED
    event.closed_at = now
    event.closed_by = user
    event.close_not_safe_reason = not_safe_reason
    event.close_phones_reason = phones_reason
    event.save()
    return event
