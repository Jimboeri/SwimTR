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
def start_event(event: Event, user) -> Event:
    """Open → Running (REQ-EVT-06). A multi-leg event starts phase 1.
    An auto-start event puts every active entry in the water (REQ-STA-08).
    """
    event = _lock(event)
    _check(event, State.RUNNING)
    now = timezone.now()
    event.state = State.RUNNING
    event.started_at = now
    event.started_by = user
    event.save()
    if event.is_multi_leg:
        Phase.objects.create(event=event, number=1, started_at=now, started_by=user)
    if event.mode == Event.Mode.SINGLE_AUTO:
        from tagging.status import recalculate_event  # tagging depends on events

        recalculate_event(event)
    return event


@transaction.atomic
def start_next_phase(event: Event, user) -> Phase:
    """Start the next phase of a running multi-leg event (REQ-EVT-06)."""
    event = _lock(event)
    if not event.is_multi_leg:
        raise InvalidTransition("Only multi-leg events have phases.", code="not_multi_leg")
    if event.state != State.RUNNING:
        raise InvalidTransition("The event must be Running.", code="not_running")
    now = timezone.now()
    current = event.current_phase
    if current is not None and current.ended_at is None:
        current.ended_at = now
        current.save(update_fields=["ended_at"])
    number = (current.number if current else 0) + 1
    return Phase.objects.create(event=event, number=number, started_at=now, started_by=user)


@transaction.atomic
def close_event(event: Event, user) -> Event:
    """Running → Closed.

    The close safety check (REQ-EVT-08 to 10) is added in card P4-13 and must run
    before this transition.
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
    event.save()
    return event
