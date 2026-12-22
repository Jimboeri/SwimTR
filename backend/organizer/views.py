"""Organizer web app (Phase 4). Every view needs a login and reads through the
group-scoped helpers, so an organizer can never reach another group's data: a wrong
ID is simply "not found" (REQ-SEC-02, P2-10)."""

import csv
from urllib.parse import quote

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, Prefetch, Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_http_methods, require_POST

from events.entries import (
    EntryChangeRefused,
    add_from_search,
    add_swimmers,
    copy_from_event,
    needs_reason,
    previous_events,
    set_active,
)
from events.loan_bands import (
    available_loan_bands,
    can_undo_hand_out,
    collect_loan_band,
    hand_out_loan_band,
    mark_loan_band_lost,
    uncollected,
    undo_hand_out,
)
from events.models import Event, EventEntry, NotSafeAtClose
from events.onsite import register_on_site
from events.pairing import pairing_uri, qr_svg
from events.pairing import regenerate as regenerate_pairing
from events.services import InvalidTransition, open_event, start_event, start_next_phase
from events.visibility import events_for_user
from registry import bands as band_changes
from registry import csv_import
from registry.access_requests import notify_access_request
from registry.invites import InviteNotUsable, accept_invite, cancel_invite, find_invite
from registry.models import GroupMembership, Swimmer, Wristband
from registry.organizers import (
    OrganizerChangeRefused,
    invite_organizer,
    pending_invites,
    remove_organizer,
)
from registry.services import (
    add_existing_swimmer,
    register_swimmer,
    update_swimmer_details,
)
from registry.visibility import (
    groups_for_user,
    possible_matches,
    search_swimmers,
    visible_personal_bands,
)
from tagging import closing, dashboard, devices, review_list, summary
from tagging.counts import event_counts
from tagging.reviews import StaleReview, record_review
from tagging.roster import band_owners

from .forms import (
    AccessRequestForm,
    AddEmailForm,
    BandForm,
    CoOrganizerInviteForm,
    EventForm,
    GroupFieldsForm,
    NewSwimmerForm,
    OrganizerSignupForm,
    SwimmerDetailsForm,
)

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


def _my_group(request, group_id: int):
    """The group, if the user may manage it; otherwise 404 (REQ-SEC-02)."""
    return get_object_or_404(groups_for_user(request.user), pk=group_id)


@login_required
def group_detail(request, group_id: int):
    return _group_page(request, _my_group(request, group_id))


RECENT_CLOSED = 5


def _group_page(request, group, invite_form=None, new_link: str = ""):
    events = events_for_user(request.user).filter(group=group).order_by("-date", "-id")
    closed = events.filter(state=Event.State.CLOSED)
    context = {
        "group": group,
        # Events not closed yet, then the most recent closed ones (REQ-RPT-03).
        "events": [*events.exclude(state=Event.State.CLOSED), *closed[:RECENT_CLOSED]],
        "past_count": closed.count(),
        "organizers": group.organizers.order_by("first_name", "last_name", "username"),
        "invites": pending_invites(group).order_by("-created_at"),
        "invite_form": invite_form or CoOrganizerInviteForm(),
        "new_link": new_link,
    }
    return render(request, "organizer/group.html", context)


PAST_PER_PAGE = 50


@login_required
def group_past_events(request, group_id: int):
    """Closed events of the group, newest first, by year, with their summaries
    (REQ-RPT-03)."""
    group = _my_group(request, group_id)
    closed = events_for_user(request.user).filter(group=group, state=Event.State.CLOSED)
    years = [d.year for d in closed.dates("date", "year", order="DESC")]
    year = request.GET.get("year", "")
    year = year if year.isdigit() else ""
    shown = closed.filter(date__year=int(year)) if year else closed
    shown = shown.annotate(
        swimmers=Count("entries", filter=Q(entries__active=True), distinct=True),
        not_safe_at_close=Count("entries__not_safe_at_close", distinct=True),
    ).order_by("-date", "-closed_at", "-id")
    page = Paginator(shown, PAST_PER_PAGE).get_page(request.GET.get("page"))
    context = {"group": group, "page": page, "years": years, "year": year}
    return render(request, "organizer/group_past_events.html", context)


@login_required
@require_POST
def group_invite(request, group_id: int):
    """Invite a co-organizer by email, or create a link to copy (REQ-ROL-06)."""
    group = _my_group(request, group_id)
    form = CoOrganizerInviteForm(request.POST)
    if not form.is_valid():
        return _group_page(request, group, invite_form=form)
    invite, link, emailed = invite_organizer(
        group,
        request.user,
        lambda raw: request.build_absolute_uri(reverse("organizer:invite", args=[raw])),
        email=form.cleaned_data["email"],
    )
    if emailed:
        messages.success(request, f"Invite emailed to {invite.email}.")
        return redirect("organizer:group", group_id=group.pk)
    if invite.email:
        messages.warning(
            request, f"The email to {invite.email} could not be sent. Copy the link below instead."
        )
    # The link is shown once, in this response only; it is never stored (REQ-EML-03).
    return _group_page(request, group, new_link=link)


@login_required
@require_POST
def group_invite_cancel(request, group_id: int, invite_id: int):
    group = _my_group(request, group_id)
    invite = get_object_or_404(group.invites, pk=invite_id)
    cancel_invite(invite, request.user)
    messages.success(request, "Invite cancelled.")
    return redirect("organizer:group", group_id=group.pk)


@login_required
@require_POST
def group_remove_organizer(request, group_id: int, user_id: int):
    """Remove an organizer, or leave the group if it's yourself (REQ-ROL-07)."""
    group = _my_group(request, group_id)
    user = get_object_or_404(get_user_model(), pk=user_id)
    leaving = user == request.user
    try:
        remove_organizer(group, user, request.user)
    except OrganizerChangeRefused as exc:
        messages.error(request, str(exc))
        return redirect("organizer:group", group_id=group.pk)
    if leaving:
        messages.success(request, f"You have left {group.name}.")
        return redirect("organizer:home")
    name = user.get_full_name() or user.username
    messages.success(request, f"{name} is no longer an organizer of {group.name}.")
    return redirect("organizer:group", group_id=group.pk)


@login_required
def event_detail(request, event_id: int):
    event = get_object_or_404(events_for_user(request.user).select_related("group"), pk=event_id)
    context = {
        "event": event,
        "State": Event.State,
        "uncollected": uncollected(event).count(),
        "flagged": event.entries.filter(needs_review=True).count(),
        "not_safe_at_close": NotSafeAtClose.objects.filter(entry__event=event).count(),
    }
    return render(request, "organizer/event.html", context)


def _dashboard_live(event) -> dict:
    """Everything that refreshes on the dashboard (REQ-MON-01/02/04)."""
    now = timezone.now()
    return {
        "event": event,
        "State": Event.State,
        "counts": event_counts(event),
        "uncollected": uncollected(event).count(),
        "board": dashboard.build(event, now),
        "phones": (phones := devices.device_rows(event, now)),
        "phone_warnings": devices.warnings(phones),
        "updated_at": now,
        # Keep polling until the event is closed (REQ-MON-03).
        "live": event.state != Event.State.CLOSED,
    }


@login_required
def event_dashboard(request, event_id: int):
    """Live dashboard: leads with Not confirmed safe (REQ-MON-01), then the swimmer
    lists; refreshes itself every 10 seconds (REQ-MON-03)."""
    event = _my_event(request, event_id)
    return render(request, "organizer/event_dashboard.html", _dashboard_live(event))


@login_required
@require_POST
def event_device_revoke(request, event_id: int, device_id: int):
    """Revoke a paired phone; its token stops working at once (REQ-DEV-04)."""
    event = _my_event(request, event_id)
    device = get_object_or_404(event.devices, pk=device_id)
    devices.revoke(request.user, device)
    messages.success(request, f"{device.label} revoked. It can no longer send scans.")
    return redirect(reverse("organizer:event_dashboard", args=[event.pk]) + "#phones")


@login_required
def event_dashboard_live(request, event_id: int):
    """The refreshing part of the dashboard, fetched every 10 seconds by HTMX."""
    event = _my_event(request, event_id)
    return render(request, "organizer/_dashboard_live.html", _dashboard_live(event))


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
        # Every organizer has an email for password resets (REQ-ROL-08).
        if not request.user.email:
            form = AddEmailForm(
                request.POST or None, user=request.user, initial={"email": found.email}
            )
        if request.method == "POST":
            if form is None:
                return _join(request, found, request.user)
            if form.is_valid():
                request.user.email = form.cleaned_data["email"]
                request.user.save(update_fields=["email"])
                return _join(request, found, request.user)
    else:
        form = OrganizerSignupForm(request.POST or None, initial={"email": found.email})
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
            reverse("admin:registry_accessrequest_review", args=[access_request.pk])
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


# --- Swimmers (P4-02) -----------------------------------------------------------


@login_required
def group_swimmers(request, group_id: int):
    """The group's swimmers, with a name filter (REQ-REG-01)."""
    group = _my_group(request, group_id)
    # Anonymised swimmers (REQ-PRV-04) are kept only for event records.
    current = group.memberships.filter(swimmer__anonymised_at__isnull=True)
    memberships = current.select_related("swimmer").order_by(
        "swimmer__last_name", "swimmer__first_name", "swimmer_id"
    )
    query = request.GET.get("q", "").strip()
    for term in query.split():
        memberships = memberships.filter(
            Q(swimmer__first_name__istartswith=term) | Q(swimmer__last_name__istartswith=term)
        )
    context = {
        "group": group,
        "memberships": memberships,
        "query": query,
        "total": current.count(),
    }
    return render(request, "organizer/swimmers.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def swimmer_add(request, group_id: int):
    """Add a swimmer. The match check runs first (REQ-REG-13): the organizer picks an
    existing swimmer or confirms a new record."""
    group = _my_group(request, group_id)
    form = NewSwimmerForm(request.POST or None, group=group)
    if request.method == "POST" and form.is_valid():
        if not request.POST.get("confirm_new"):
            data = form.cleaned_data
            matches = possible_matches(
                request.user, data["first_name"], data["last_name"], data["email"]
            )
            if matches:
                members = set(
                    group.memberships.filter(
                        swimmer_id__in=[m.swimmer_id for m in matches]
                    ).values_list("swimmer_id", flat=True)
                )
                context = {"group": group, "form": form, "matches": matches, "members": members}
                return render(request, "organizer/swimmer_matches.html", context)
        swimmer = register_swimmer(
            request.user,
            group,
            notes=form.cleaned_data["notes"],
            **form.details(),
        )
        messages.success(request, f"{swimmer.full_name} added to {group.name}.")
        return redirect("organizer:group_swimmers", group_id=group.pk)
    return render(request, "organizer/swimmer_add.html", {"group": group, "form": form})


@login_required
@require_POST
def swimmer_add_existing(request, group_id: int):
    """Use an existing swimmer from the match check (REQ-REG-13)."""
    group = _my_group(request, group_id)
    swimmer = get_object_or_404(Swimmer, pk=request.POST.get("swimmer_id") or 0)
    # Carry over this group's notes from the add form, if they were valid.
    form = NewSwimmerForm(request.POST, group=group)
    form.is_valid()
    try:
        _, created = add_existing_swimmer(
            request.user,
            group,
            swimmer,
            notes=form.cleaned_data.get("notes", ""),
        )
    except PermissionDenied:
        raise Http404 from None
    if created:
        messages.success(request, f"{swimmer.full_name} added to {group.name}.")
    else:
        messages.info(request, f"{swimmer.full_name} is already in {group.name}.")
    return redirect("organizer:group_swimmers", group_id=group.pk)


# --- CSV import (P4-03) ---------------------------------------------------------


@login_required
@require_http_methods(["GET", "POST"])
def swimmer_import(request, group_id: int):
    """Import swimmers from CSV (REQ-REG-02). Uploading shows a preview with errors,
    duplicates within the file and possible matches (REQ-REG-13); "confirm" re-posts
    the file text with the organizer's choices and saves. Nothing is saved before."""
    group = _my_group(request, group_id)
    context = {"group": group, "columns": csv_import.COLUMNS, "labels": csv_import.LABELS}
    if request.method == "GET":
        return render(request, "organizer/swimmer_import.html", context)

    if "confirm" in request.POST:
        text = request.POST.get("csv", "")
        decisions = {}
        for key, value in request.POST.items():
            if key.startswith("row_") and key[4:].isdigit():
                decisions[int(key[4:])] = value
        try:
            result = csv_import.apply(request.user, group, text, decisions)
        except csv_import.ImportRefused as error:
            for message in error.messages:
                messages.error(request, message)
            checked = csv_import.preview(request.user, group, text)
            return _import_preview(request, context, checked, text, decisions)
        parts = [f"{result.created} new swimmer{'s' if result.created != 1 else ''} created"]
        if result.added:
            parts.append(f"{result.added} existing swimmer{'s' if result.added != 1 else ''} added")
        if result.unchanged:
            parts.append(f"{result.unchanged} already in {group.name}")
        if result.skipped:
            parts.append(f"{result.skipped} row{'s' if result.skipped != 1 else ''} skipped")
        messages.success(request, "Import done: " + ", ".join(parts) + ".")
        return redirect("organizer:group_swimmers", group_id=group.pk)

    upload = request.FILES.get("file")
    if upload is None:
        context["upload_error"] = "Choose a CSV file to import."
        return render(request, "organizer/swimmer_import.html", context)
    if upload.size > csv_import.MAX_BYTES:
        context["upload_error"] = "The file is too big: the limit is 1 MB."
        return render(request, "organizer/swimmer_import.html", context)
    text = csv_import.decode(upload.read())
    checked = csv_import.preview(request.user, group, text)
    if checked.file_errors:
        context["upload_error"] = " ".join(checked.file_errors)
        return render(request, "organizer/swimmer_import.html", context)
    return _import_preview(request, context, checked, text, {})


def _import_preview(request, context, checked, text: str, decisions: dict[int, str]):
    rows = [
        {
            "row": row,
            "decision": decisions.get(row.line) or row.default,
            "options": [(m, f"{csv_import.USE}{m.swimmer_id}") for m in row.matches],
        }
        for row in checked.rows
    ]
    context.update(preview=checked, rows=rows, csv_text=text)
    return render(request, "organizer/swimmer_import_preview.html", context)


@login_required
def swimmer_import_template(request, group_id: int):
    """An empty CSV with the expected columns."""
    _my_group(request, group_id)
    response = HttpResponse(
        "\ufeff" + csv_import.template_csv(), content_type="text/csv; charset=utf-8"
    )
    response["Content-Disposition"] = 'attachment; filename="swimtr-swimmers.csv"'
    return response


# --- Swimmer page (P4-02b) ------------------------------------------------------


def _my_membership(request, group_id: int, swimmer_id: int) -> GroupMembership:
    """The swimmer's membership of one of the user's groups; otherwise 404. Reaching a
    swimmer through the group keeps other groups' swimmers out (REQ-SEC-02)."""
    group = _my_group(request, group_id)
    return get_object_or_404(
        group.memberships.select_related("group", "swimmer"), swimmer_id=swimmer_id
    )


def _field_label(field: str) -> str:
    if field == "merged_from":
        return "Merged from swimmer"  # REQ-REG-15: new value is the merged record's ID
    label = SwimmerDetailsForm.Meta.labels.get(field) or Swimmer._meta.get_field(field).verbose_name
    return str(label).capitalize()


@login_required
def swimmer_detail(request, group_id: int, swimmer_id: int):
    """A swimmer's record as this group sees it: shared details, personal bands, this
    group's notes, and the change history (REQ-REG-14). Other groups'
    memberships and notes are not shown (REQ-REG-11)."""
    membership = _my_membership(request, group_id, swimmer_id)
    swimmer = membership.swimmer
    changes = [
        {"change": change, "label": _field_label(change.field)}
        for change in swimmer.changes.select_related("changed_by")
    ]
    context = {
        "group": membership.group,
        "membership": membership,
        "swimmer": swimmer,
        "bands": visible_personal_bands(request.user, swimmer),
        "changes": changes,
    }
    return render(request, "organizer/swimmer.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def swimmer_edit(request, group_id: int, swimmer_id: int):
    """Edit shared details (each change recorded, REQ-REG-14), the "only my groups"
    tick (REQ-REG-17), and this group's notes."""
    membership = _my_membership(request, group_id, swimmer_id)
    group, swimmer = membership.group, membership.swimmer
    if swimmer.is_anonymised:
        messages.info(request, "This swimmer has been anonymised: there are no details to edit.")
        return redirect("organizer:swimmer", group_id=group.pk, swimmer_id=swimmer.pk)
    data = request.POST or None
    # The details form works on its own copy; the service re-reads and compares.
    details_form = SwimmerDetailsForm(data, instance=Swimmer.objects.get(pk=swimmer.pk))
    group_form = GroupFieldsForm(data, instance=membership)
    if request.method == "POST" and details_form.is_valid() and group_form.is_valid():
        try:
            with transaction.atomic():
                update_swimmer_details(request.user, swimmer, **details_form.details())
                group_form.save()
        except ValidationError as error:
            details_form.add_error(None, error)
        else:
            messages.success(request, f"{details_form.instance.full_name} updated.")
            return redirect("organizer:swimmer", group_id=group.pk, swimmer_id=swimmer.pk)
    context = {
        "group": group,
        "swimmer": swimmer,
        "details_form": details_form,
        "group_form": group_form,
    }
    return render(request, "organizer/swimmer_edit.html", context)


# --- Event setup (P4-04) --------------------------------------------------------


def _my_event(request, event_id: int) -> Event:
    """The event, if it belongs to one of the user's groups; otherwise 404."""
    return get_object_or_404(events_for_user(request.user).select_related("group"), pk=event_id)


@login_required
@require_http_methods(["GET", "POST"])
def event_add(request, group_id: int):
    """Create a Draft event (spec §6.1). The site starts as the group's usual site."""
    group = _my_group(request, group_id)
    form = EventForm(request.POST or None, initial={"site": group.default_site})
    if request.method == "POST" and form.is_valid():
        event = form.save(commit=False)
        event.group = group
        event.created_by = request.user
        event.save()
        messages.success(request, f"{event.name} created as a draft.")
        return redirect("organizer:event", event_id=event.pk)
    return render(request, "organizer/event_form.html", {"group": group, "form": form})


@login_required
@require_http_methods(["GET", "POST"])
def event_edit(request, event_id: int):
    """Edit an event's setup, only while it is a Draft (REQ-EVT-04)."""
    event = _my_event(request, event_id)
    if event.state != Event.State.DRAFT:
        messages.error(request, "Only a draft event can be edited.")
        return redirect("organizer:event", event_id=event.pk)
    form = EventForm(request.POST or None, instance=event)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{event.name} saved.")
        return redirect("organizer:event", event_id=event.pk)
    context = {"group": event.group, "event": event, "form": form}
    return render(request, "organizer/event_form.html", context)


def _transition(request, event_id: int, action, done: str):
    event = _my_event(request, event_id)
    try:
        action(event)
    except InvalidTransition as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, done)
    return redirect("organizer:event", event_id=event.pk)


@login_required
@require_POST
def event_open(request, event_id: int):
    """Draft → Open: devices can pair (REQ-EVT-05). One live event per group (REQ-EVT-07)."""
    return _transition(
        request,
        event_id,
        lambda e: open_event(e, request.user),
        "Event opened. Phones can now pair.",
    )


@login_required
@require_POST
def event_start(request, event_id: int):
    """Open → Running (REQ-EVT-06)."""
    return _transition(request, event_id, lambda e: start_event(e, request.user), "Event started.")


@login_required
@require_POST
def event_next_phase(request, event_id: int):
    """Start the next phase of a multi-leg event (REQ-EVT-06). The phase number shown
    on the page is sent, so a double press or another phone can't skip a phase."""
    try:
        expected = int(request.POST.get("expected_phase", ""))
    except ValueError:
        expected = None
    return _transition(
        request,
        event_id,
        lambda e: start_next_phase(e, request.user, expected_phase=expected),
        "Next phase started.",
    )


@login_required
def event_summary(request, event_id: int):
    """Event summary (REQ-RPT-01/02, REQ-EVT-12): print-friendly; provisional until
    the event is closed."""
    event = _my_event(request, event_id)
    context = {"event": event, "summary": summary.build(event), "State": Event.State}
    return render(request, "organizer/event_summary.html", context)


@login_required
def event_summary_csv(request, event_id: int):
    """The summary's swimmer table as CSV, without contact details (REQ-RPT-02)."""
    event = _my_event(request, event_id)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    name = slugify(event.name) or "event"
    response["Content-Disposition"] = f'attachment; filename="{event.date:%Y-%m-%d}-{name}.csv"'
    response.write("\ufeff")  # so Excel reads UTF-8 names correctly
    writer = csv.writer(response)
    writer.writerows(summary.csv_rows(summary.build(event)))
    return response


def _ids(values) -> set[int]:
    return {int(v) for v in values if v.isdigit()}


@login_required
@require_http_methods(["GET", "POST"])
def event_close(request, event_id: int):
    """Close with the safety check (REQ-EVT-08 to 10): list everyone not confirmed safe
    and phones that may hold scans; close only when they are resolved or acknowledged
    with a written reason. Uncollected loan bands are a warning (REQ-WRB-09)."""
    event = _my_event(request, event_id)
    if event.state != Event.State.RUNNING:
        messages.info(request, "Only a running event can be closed.")
        return redirect("organizer:event", event_id=event.pk)
    errors: list[str] = []
    if request.method == "POST":
        try:
            closing.close(
                request.user,
                event,
                not_safe_reason=request.POST.get("not_safe_reason", ""),
                phones_reason=request.POST.get("phones_reason", ""),
                seen_entries=_ids(request.POST.getlist("seen_entry")),
                seen_phones=_ids(request.POST.getlist("seen_phone")),
            )
        except ValidationError as exc:  # CloseRefused, or the state changed
            errors = exc.messages
        else:
            messages.success(request, f"{event.name} closed. Phones can no longer send scans.")
            return redirect("organizer:event", event_id=event.pk)
    context = {
        "event": event,
        "check": closing.close_check(event),
        "errors": errors,
        "posted": request.POST,
    }
    return render(request, "organizer/event_close.html", context)


# --- Event swimmers (P4-05) -----------------------------------------------------


def _entered(event) -> dict:
    """The entered list (REQ-REG-09), on the page and in its 10-second refresh."""
    entries = list(
        event.entries.select_related("swimmer", "loan_band", "added_by_device")
        .prefetch_related("active_changes__changed_by", "reviews__reviewer")
        .order_by("swimmer__last_name", "swimmer__first_name", "swimmer_id")
    )
    # The bands that identify each swimmer, from the same source as the phones'
    # roster (REQ-REG-05/06), so this page shows what a scan will count as.
    bands_by_entry: dict[int, list] = {}
    for owner, band in band_owners(event).values():
        bands_by_entry.setdefault(owner.pk, []).append(band)
    for entry in entries:
        entry.bands = sorted(bands_by_entry.get(entry.pk, []), key=lambda b: b.label)
        entry.has_loan_band = any(b.kind == Wristband.Kind.LOAN for b in entry.bands)
        entry.can_undo_band = entry.has_loan_band and can_undo_hand_out(entry)
        entry.has_own_band = any(b.kind == Wristband.Kind.PERSONAL for b in entry.bands)
        # Sections (P4-09a): anyone not confirmed safe first, so they are easy to mark
        # out by hand (§8.3); then swimmers who need a loan band; then those with their
        # own band, for whom a loan band is optional (REQ-REG-06).
        if not entry.is_confirmed_safe:
            entry.section = "not_safe"
        else:
            entry.section = "own_band" if entry.has_own_band else "needs_band"
    order = {"not_safe": 0, "needs_band": 1, "own_band": 2}
    # In the water before only flagged, as on the dashboard. Stable sort keeps name order.
    entries.sort(key=lambda e: (order[e.section], e.status != EventEntry.Status.IN_WATER))
    can_change = event.state != Event.State.CLOSED
    return {
        "event": event,
        "State": Event.State,
        "entries": entries,
        "can_change": can_change,
        "not_safe_count": sum(1 for e in entries if e.section == "not_safe"),
        "loan_bands": available_loan_bands(event.group),
        "updated_at": timezone.now(),
        # Keep refreshing until the event is closed (P4-10a).
        "live": can_change,
    }


@login_required
def event_swimmers(request, event_id: int):
    """Who is entered in the event, the group's swimmers not yet entered, and copying
    from a previous event (REQ-REG-03/08/09)."""
    event = _my_event(request, event_id)
    not_entered = (
        event.group.swimmers.filter(anonymised_at__isnull=True)
        .exclude(entries__event=event)
        .order_by("last_name", "first_name", "id")
    )
    query = request.GET.get("q", "").strip()
    context = {
        **_entered(event),
        "not_entered": not_entered,
        # REQ-REG-10/11: all of SwimTR, limited summaries only.
        "query": query,
        "found": search_swimmers(request.user, query) if query else [],
        "entered_ids": set(event.entries.values_list("swimmer_id", flat=True)),
        "previous": previous_events(event),
    }
    return render(request, "organizer/event_swimmers.html", context)


@login_required
def event_swimmers_live(request, event_id: int):
    """The entered list on its own, fetched every 10 seconds by HTMX (P4-10a), so
    organizers see each other's late arrivals without reloading."""
    event = _my_event(request, event_id)
    return render(request, "organizer/_event_swimmers_entered.html", _entered(event))


def _entries_changed(request, event, change) -> None:
    try:
        change()
    except EntryChangeRefused as exc:
        messages.error(request, exc.messages[0])


def _added_message(request, entries) -> None:
    n = len(entries)
    if n:
        messages.success(request, f"{n} swimmer{'s' if n != 1 else ''} added.")
    else:
        messages.info(request, "No swimmers added: they were already entered.")


@login_required
@require_POST
def event_swimmers_add(request, event_id: int):
    """Enter the ticked swimmers (REQ-REG-09: allowed while running)."""
    event = _my_event(request, event_id)
    ids = [i for i in request.POST.getlist("swimmer") if i.isdigit()]
    if not ids:
        messages.error(request, "Tick at least one swimmer to add.")
    else:
        swimmers = Swimmer.objects.filter(pk__in=ids)
        _entries_changed(
            request,
            event,
            lambda: _added_message(request, add_swimmers(request.user, event, swimmers)),
        )
    return redirect("organizer:event_swimmers", event_id=event.pk)


@login_required
@require_POST
def event_swimmers_copy(request, event_id: int):
    """Copy everyone from a previous event, only on this explicit request (REQ-REG-03)."""
    event = _my_event(request, event_id)
    source = get_object_or_404(previous_events(event), pk=request.POST.get("source") or 0)
    _entries_changed(
        request,
        event,
        lambda: _added_message(request, copy_from_event(request.user, event, source)),
    )
    return redirect("organizer:event_swimmers", event_id=event.pk)


@login_required
@require_POST
def event_entry_active(request, event_id: int, entry_id: int):
    """Mark an entry active or inactive (did not start, REQ-REG-08). A swimmer shown
    in the water goes to a page that asks why first (P4-05a)."""
    event = _my_event(request, event_id)
    entry = get_object_or_404(event.entries.select_related("swimmer"), pk=entry_id)
    active = request.POST.get("active") == "1"
    reason = request.POST.get("reason", "").strip()
    if needs_reason(entry, active) and not reason:
        if "reason" in request.POST:
            messages.error(request, "Give a reason to mark them as did not start.")
        return redirect("organizer:event_entry_did_not_start", event_id=event.pk, entry_id=entry.pk)

    def change():
        set_active(request.user, entry, active, reason)
        state = "as started" if active else "did not start"
        messages.success(request, f"{entry.swimmer.full_name} marked {state}.")

    _entries_changed(request, event, change)
    return redirect("organizer:event_swimmers", event_id=event.pk)


@login_required
def event_entry_did_not_start(request, event_id: int, entry_id: int):
    """Ask why a swimmer shown in the water did not start (P4-05a). The form posts to
    event_entry_active."""
    event = _my_event(request, event_id)
    entry = get_object_or_404(event.entries.select_related("swimmer"), pk=entry_id)
    if not needs_reason(entry, False):
        return redirect("organizer:event_swimmers", event_id=event.pk)
    return render(request, "organizer/entry_did_not_start.html", {"event": event, "entry": entry})


@login_required
@require_http_methods(["GET", "POST"])
def event_entry_out(request, event_id: int, entry_id: int):
    """Mark a swimmer shown in the water as Out by hand, with a reason (REQ-REV-03),
    e.g. they left by boat or forgot to tag out. Creates a Review (P4-12a)."""
    event = _my_event(request, event_id)
    entry = get_object_or_404(event.entries.select_related("swimmer"), pk=entry_id)
    if entry.status != EventEntry.Status.IN_WATER:
        messages.info(request, f"{entry.swimmer.full_name} is not shown in the water.")
        return redirect("organizer:event_swimmers", event_id=event.pk)
    error = ""
    if request.method == "POST":
        try:
            record_review(
                request.user, entry, EventEntry.Status.OUT, request.POST.get("reason", "")
            )
        except ValidationError as exc:
            error = exc.messages[0]
        else:
            messages.success(request, f"{entry.swimmer.full_name} marked out.")
            return redirect("organizer:event_swimmers", event_id=event.pk)
    context = {"event": event, "entry": entry, "error": error}
    return render(request, "organizer/entry_out.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def event_review(request, event_id: int):
    """Review screen (spec §9): one list, flagged swimmers first with why and the scans
    behind it (REQ-REV-01/04); set any swimmer's status with a reason, which records a
    Review and recalculates (REQ-REV-02/03). Works after close, marked (REQ-EVT-11)."""
    event = _my_event(request, event_id)
    error_for, error, posted = None, "", {}
    if request.method == "POST":
        entry = get_object_or_404(
            event.entries.select_related("swimmer"), pk=request.POST.get("entry")
        )
        posted = request.POST
        try:
            record_review(
                request.user,
                entry,
                request.POST.get("status", ""),
                request.POST.get("reason", ""),
                expected_version=request.POST.get("version", ""),
            )
        except StaleReview as exc:
            messages.error(request, f"{entry.swimmer.full_name}: {exc.messages[0]}")
            return redirect(
                reverse("organizer:event_review", args=[event.pk]) + f"#entry-{entry.pk}"
            )
        except ValidationError as exc:
            error_for, error = entry.pk, exc.messages[0]
        else:
            entry.refresh_from_db()
            messages.success(
                request, f"{entry.swimmer.full_name} set to {entry.get_status_display()}."
            )
            return redirect(
                reverse("organizer:event_review", args=[event.pk]) + f"#entry-{entry.pk}"
            )
    rows = review_list.rows(event)
    context = {
        "event": event,
        "rows": rows,
        "flagged_count": sum(r.flagged for r in rows),
        "statuses": review_list.STATUS_CHOICES,
        "reviews": review_list.reviews_made(event),
        "error_for": error_for,
        "error": error,
        "posted": posted,
        "State": Event.State,
    }
    return render(request, "organizer/event_review.html", context)


def _band_mailto(event, entry) -> str:
    """A pre-filled message for the organizer's own email app (REQ-WRB-13)."""
    band = entry.loan_band
    subject = f"Loan band {band.label or band.tag_uid} from {event.name}"
    body = (
        f"Hi {entry.swimmer.first_name},\n\n"
        f"Thanks for swimming with {event.group.name} at {event.name} on "
        f"{event.date:%-d %B %Y}. Our records show you still have loan band "
        f"{band.label or band.tag_uid}. Please return it at our next swim.\n\n"
        f"{event.group.name}"
    )
    return f"mailto:{quote(entry.swimmer.email)}?subject={quote(subject)}&body={quote(body)}"


@login_required
def event_loan_bands(request, event_id: int):
    """Loan bands handed out and not yet collected (REQ-WRB-07/13)."""
    event = _my_event(request, event_id)
    entries = list(uncollected(event))
    for entry in entries:
        entry.mailto = _band_mailto(event, entry)
    context = {
        "event": event,
        "entries": entries,
        "emails": ", ".join(dict.fromkeys(e.swimmer.email for e in entries)),
    }
    return render(request, "organizer/event_loan_bands.html", context)


@login_required
@require_POST
def event_band_return(request, event_id: int, entry_id: int):
    """Tick an uncollected loan band off as collected or lost (REQ-WRB-07)."""
    event = _my_event(request, event_id)
    entry = get_object_or_404(event.entries.select_related("swimmer"), pk=entry_id)
    name = entry.swimmer.full_name
    try:
        if request.POST.get("action") == "lost":
            band = mark_loan_band_lost(request.user, entry)
            messages.success(request, f"Band {band} from {name} marked lost.")
        else:
            band = collect_loan_band(request.user, entry)
            messages.success(request, f"Band {band} collected from {name}.")
    except EntryChangeRefused as exc:
        messages.error(request, exc.messages[0])
    return redirect("organizer:event_loan_bands", event_id=event.pk)


@login_required
def event_qr(request, event_id: int):
    """The event's pairing QR, printable (REQ-DEV-01/02). Shown only while phones can
    pair: Open or Running (REQ-SEC-05)."""
    event = _my_event(request, event_id)
    context = {"event": event, "State": Event.State, "qr": None}
    if event.accepts_devices:
        context["qr"] = qr_svg(pairing_uri(event, request.build_absolute_uri("/")))
    return render(request, "organizer/event_qr.html", context)


@login_required
@require_POST
def event_qr_regenerate(request, event_id: int):
    """New pairing secret if a photo of the QR was shared (REQ-SEC-05)."""
    event = _my_event(request, event_id)
    try:
        regenerate_pairing(request.user, event)
    except EntryChangeRefused as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(
            request,
            "New QR code made. The old one no longer pairs phones; paired phones keep working.",
        )
    return redirect("organizer:event_qr", event_id=event.pk)


@login_required
@require_http_methods(["GET", "POST"])
def event_register(request, event_id: int):
    """On-site registration: new or matched swimmer, entered in the event, with a loan
    band, on one screen (REQ-REG-04). Matches show above the form (REQ-REG-13)."""
    event = _my_event(request, event_id)
    form = NewSwimmerForm(request.POST or None, group=event.group)
    band_code = request.POST.get("band", "").strip()
    band_id = request.POST.get("band_id", "")
    band_id = int(band_id) if band_id.isdigit() else None
    matches, members, error = [], set(), ""
    can_register = event.state != Event.State.CLOSED

    if request.method == "POST" and can_register:
        swimmer = None
        if request.POST.get("swimmer_id"):  # picked from the matches
            swimmer = get_object_or_404(Swimmer, pk=request.POST["swimmer_id"])
            form.is_valid()  # only to carry this group's notes over
            ready = True
        elif form.is_valid():
            data = form.cleaned_data
            if not request.POST.get("confirm_new"):
                matches = possible_matches(
                    request.user, data["first_name"], data["last_name"], data["email"]
                )
                members = set(
                    event.entries.filter(
                        swimmer_id__in=[m.swimmer_id for m in matches]
                    ).values_list("swimmer_id", flat=True)
                )
            ready = not matches
        else:
            ready = False
        if ready:
            try:
                entry, band = register_on_site(
                    request.user,
                    event,
                    swimmer=swimmer,
                    details=None if swimmer else form.details(),
                    notes=(form.cleaned_data or {}).get("notes", ""),
                    band_code=band_code,
                    band_id=band_id,
                )
            except EntryChangeRefused as exc:
                error = exc.messages[0]
            except PermissionDenied:
                raise Http404 from None
            else:
                done = f"{entry.swimmer.full_name} registered for {event.name}"
                done += f" with loan band {band}." if band else ". No loan band handed out."
                messages.success(request, done)
                return redirect("organizer:event_register", event_id=event.pk)

    context = {
        "event": event,
        "form": form,
        "matches": matches,
        "entered_ids": members,
        "loan_bands": available_loan_bands(event.group),
        "band_code": band_code,
        "band_id": band_id,
        "error": error,
        "can_register": can_register,
    }
    return render(request, "organizer/event_register.html", context)


@login_required
@require_POST
def event_entry_band(request, event_id: int, entry_id: int):
    """Hand out a loan band by its label or tag UID, or undo a hand-out made by
    mistake (REQ-REG-05, REQ-WRB-04, P4-06a)."""
    event = _my_event(request, event_id)
    entry = get_object_or_404(event.entries.select_related("swimmer", "event"), pk=entry_id)
    name = entry.swimmer.full_name
    try:
        if request.POST.get("action") == "undo":
            band = undo_hand_out(request.user, entry)
            messages.success(request, f"Band {band} taken back from {name}.")
        else:
            # A scanned or typed band wins over the drop-down, so a USB reader's
            # UID + Enter works whatever the drop-down shows.
            code = request.POST.get("band", "").strip()
            band_id = request.POST.get("band_id", "")
            if code:
                band = hand_out_loan_band(request.user, entry, code=code)
            elif band_id.isdigit():
                band = hand_out_loan_band(request.user, entry, band_id=int(band_id))
            else:
                band = None
                messages.error(request, f"Choose or scan a loan band for {name}.")
            if band:
                messages.success(request, f"Band {band} handed out to {name}.")
    except EntryChangeRefused as exc:
        messages.error(request, exc.messages[0])
    return redirect(reverse("organizer:event_swimmers", args=[event.pk]) + f"#entry-{entry.pk}")


@login_required
@require_POST
def event_swimmers_add_found(request, event_id: int):
    """Enter a swimmer found by search; they also join the event's group (REQ-REG-12)."""
    event = _my_event(request, event_id)
    swimmer = get_object_or_404(Swimmer, pk=request.POST.get("swimmer_id") or 0)
    try:
        entry = add_from_search(request.user, event, swimmer)
    except PermissionDenied:
        raise Http404 from None  # not findable by this group (REQ-REG-17)
    except EntryChangeRefused as exc:
        messages.error(request, exc.messages[0])
    else:
        if entry:
            messages.success(
                request, f"{swimmer.full_name} added to {event.name} and to {event.group.name}."
            )
        else:
            messages.info(request, f"{swimmer.full_name} is already entered.")
    return redirect("organizer:event_swimmers", event_id=event.pk)


# --- Wristband register (P4-06) ----------------------------------------------------


@login_required
def group_bands(request, group_id: int):
    """Bands the group issued (REQ-WRB-01/11), with a label or UID filter."""
    group = _my_group(request, group_id)
    bands = group.wristbands.select_related("allocated_swimmer").order_by("label", "tag_uid")
    query = request.GET.get("q", "").strip()
    if query:
        compact = "".join(ch for ch in query if ch.isalnum()).upper()
        bands = bands.filter(Q(label__iexact=query) | Q(tag_uid__contains=compact or query))
    context = {
        "group": group,
        "bands": bands,
        "query": query,
        "total": group.wristbands.count(),
    }
    return render(request, "organizer/bands.html", context)


@login_required
@require_http_methods(["GET", "POST"])
def band_add(request, group_id: int):
    """Add bands one after another (REQ-WRB-01). After saving, the form is ready for the
    next band with the same kind."""
    group = _my_group(request, group_id)
    kind = request.GET.get("kind")
    initial = {"kind": kind} if kind in Wristband.Kind.values else {}
    form = BandForm(request.POST or None, initial=initial, group=group)
    if request.method == "POST" and form.is_valid():
        band = band_changes.register_band(request.user, group, form.save(commit=False))
        messages.success(request, f"Band {band} added ({band.get_kind_display().lower()}).")
        return redirect(f"{reverse('organizer:band_add', args=[group.pk])}?kind={band.kind}")
    added = group.wristbands.order_by("-created_at", "-id")[:5]
    return render(
        request, "organizer/band_add.html", {"group": group, "form": form, "added": added}
    )


def _my_band(request, group_id: int, band_id: int) -> tuple:
    """A band the user's group issued; otherwise 404 (REQ-WRB-12, REQ-SEC-02)."""
    group = _my_group(request, group_id)
    band = get_object_or_404(
        group.wristbands.select_related("issuing_group", "allocated_swimmer"), pk=band_id
    )
    return group, band


@login_required
def band_detail(request, group_id: int, band_id: int):
    """A band's page: allocate a personal band, change kind or status (P4-06d)."""
    group, band = _my_band(request, group_id, band_id)
    context = {
        "group": group,
        "band": band,
        "Kind": Wristband.Kind,
        "Status": Wristband.Status,
        "swimmers": group.swimmers.filter(anonymised_at__isnull=True).order_by(
            "last_name", "first_name", "id"
        ),
        "changes": band.changes.select_related("old_swimmer", "new_swimmer", "changed_by"),
        # REQ-WRB-10: the swimmer's other bands, to mark an old one lost; never blocking.
        "other_bands": (
            visible_personal_bands(request.user, band.allocated_swimmer).exclude(pk=band.pk)
            if band.status == Wristband.Status.ALLOCATED
            else []
        ),
    }
    return render(request, "organizer/band.html", context)


@login_required
@require_POST
def band_change(request, group_id: int, band_id: int):
    """Apply one change from the band page; refusals are shown as messages."""
    group, band = _my_band(request, group_id, band_id)
    action = request.POST.get("action")
    try:
        if action == "allocate":
            swimmer = get_object_or_404(
                group.swimmers.filter(anonymised_at__isnull=True),
                pk=request.POST.get("swimmer") or 0,
            )
            band_changes.allocate(request.user, band, swimmer)
            done = f"Band {band} allocated to {swimmer.full_name}."
        elif action == "unallocate":
            band_changes.unallocate(request.user, band)
            done = f"Band {band} is available again."
        elif action == "kind":
            band = band_changes.set_kind(request.user, band, request.POST.get("kind", ""))
            done = f"Band {band} is now a {band.get_kind_display().lower()} band."
        elif action == "status":
            band = band_changes.set_status(request.user, band, request.POST.get("status", ""))
            done = f"Band {band} marked {band.get_status_display().lower()}."
        else:
            raise Http404
    except band_changes.BandChangeRefused as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, done)
    return redirect("organizer:band", group_id=group.pk, band_id=band.pk)


@login_required
@require_POST
def swimmer_band_lost(request, group_id: int, swimmer_id: int, band_id: int):
    """Mark one of a swimmer's personal bands lost. Any of the swimmer's groups may,
    whichever group issued it (REQ-WRB-12). Returns to the band page it came from, or
    the swimmer page."""
    membership = _my_membership(request, group_id, swimmer_id)
    band = get_object_or_404(
        membership.swimmer.personal_bands.select_related("issuing_group"), pk=band_id
    )
    try:
        band_changes.mark_lost(request.user, band)
    except PermissionDenied:
        raise Http404 from None
    except band_changes.BandChangeRefused as exc:
        messages.error(request, exc.messages[0])
    else:
        messages.success(request, f"Band {band} ({band.issuing_group.name}) marked lost.")
    back_band = request.POST.get("back_band", "")
    if back_band.isdigit():
        return redirect("organizer:band", group_id=group_id, band_id=int(back_band))
    return redirect("organizer:swimmer", group_id=group_id, swimmer_id=swimmer_id)
