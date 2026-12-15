"""Organizer web app (Phase 4). Every view needs a login and reads through the
group-scoped helpers, so an organizer can never reach another group's data: a wrong
ID is simply "not found" (REQ-SEC-02, P2-10)."""

from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, render

from events.models import Event
from events.visibility import events_for_user
from registry.visibility import groups_for_user


def admin_contact() -> dict:
    return {"name": settings.SWIMTR_ADMIN_NAME, "email": settings.SWIMTR_ADMIN_EMAIL}


def home(request):
    """Welcome page for visitors (how to get access, REQ-ROL-09); the organizer's
    groups and events once logged in."""
    if not request.user.is_authenticated:
        return render(request, "organizer/welcome.html", {"contact": admin_contact()})
    return _my_groups(request)


def _my_groups(request):
    events = events_for_user(request.user).order_by("-date", "-id")
    groups = (
        groups_for_user(request.user)
        .order_by("name")
        .prefetch_related(Prefetch("events", queryset=events, to_attr="visible_events"))
    )
    return render(request, "organizer/home.html", {"groups": groups, "contact": admin_contact()})


@login_required
def group_detail(request, group_id: int):
    group = get_object_or_404(groups_for_user(request.user), pk=group_id)
    events = events_for_user(request.user).filter(group=group).order_by("-date", "-id")
    return render(request, "organizer/group.html", {"group": group, "events": events})


@login_required
def event_detail(request, event_id: int):
    event = get_object_or_404(events_for_user(request.user).select_related("group"), pk=event_id)
    return render(request, "organizer/event.html", {"event": event, "State": Event.State})
