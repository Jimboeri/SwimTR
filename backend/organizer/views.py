"""Organizer web app (Phase 4). Every view needs a login and reads through the
group-scoped helpers, so an organizer can never reach another group's data: a wrong
ID is simply "not found" (REQ-SEC-02, P2-10)."""

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Prefetch
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from events.models import Event
from events.visibility import events_for_user
from registry.access_requests import notify_access_request
from registry.invites import InviteNotUsable, accept_invite, find_invite
from registry.visibility import groups_for_user

from .forms import AccessRequestForm, OrganizerSignupForm

CONFIRMATION_FAILED = "confirmation_failed"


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


@require_http_methods(["GET", "POST"])
def invite(request, token: str):
    """Accept an organizer invite (REQ-ROL-05/06). Newcomers create an account here;
    someone already logged in just confirms. The link works once."""
    found = find_invite(token)
    if found is None or not found.is_usable:
        status = found.status if found else "not recognised"
        return render(
            request,
            "organizer/invite_unusable.html",
            {"status": status, "contact": admin_contact()},
            status=410 if found else 404,
        )

    form = None
    if request.user.is_authenticated:
        if request.method == "POST":
            return _join(request, found, request.user)
    else:
        form = OrganizerSignupForm(request.POST or None)
        if request.method == "POST" and form.is_valid():
            with transaction.atomic():
                user = form.save()
                response = _join(request, found, user)
            login(request, user)
            return response

    login_url = f"{reverse('login')}?next={request.path}"
    return render(
        request, "organizer/invite.html", {"invite": found, "form": form, "login_url": login_url}
    )


def _join(request, found, user):
    already = found.group.organizers.filter(pk=user.pk).exists()
    try:
        accept_invite(found, user)
    except InviteNotUsable as exc:
        messages.error(request, str(exc))
        return redirect("organizer:home")
    if already:
        messages.success(request, f"You were already an organizer of {found.group.name}.")
    else:
        messages.success(request, f"You are now an organizer of {found.group.name}.")
    return redirect("organizer:group", group_id=found.group_id)


@require_http_methods(["GET", "POST"])
def request_access(request):
    """Public form to ask for organizer access (REQ-ROL-10)."""
    form = AccessRequestForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        if form.is_bot:
            # Look the same as success, so bots learn nothing; store and send nothing.
            return redirect("organizer:request_sent")
        access_request = form.save()
        review_url = request.build_absolute_uri(
            reverse("admin:registry_accessrequest_change", args=[access_request.pk])
        )
        notified = notify_access_request(access_request, review_url)
        if not notified.requester:
            request.session[CONFIRMATION_FAILED] = True
        return redirect("organizer:request_sent")
    return render(request, "organizer/request_access.html", {"form": form})


def request_sent(request):
    confirmation_failed = request.session.pop(CONFIRMATION_FAILED, False)
    return render(
        request,
        "organizer/request_sent.html",
        {"confirmation_failed": confirmation_failed, "contact": admin_contact()},
    )
