"""Django admin for super users (P2-09). Event state changes go through
events.services (open, start, close), so state fields are read-only here."""

from django.contrib import admin, messages
from django.core.exceptions import ValidationError

from . import services
from .models import EntryActiveChange, Event, EventEntry, NotSafeAtClose, Phase


class PhaseInline(admin.TabularInline):
    model = Phase
    extra = 0
    fields = ["number", "started_at", "started_by", "ended_at"]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Event)
class EventAdmin(admin.ModelAdmin):
    list_display = ["name", "date", "group", "mode", "state"]
    list_filter = ["state", "mode", "group"]
    search_fields = ["name", "site"]
    autocomplete_fields = ["group"]
    readonly_fields = [
        "state",
        "created_at",
        "created_by",
        "opened_at",
        "opened_by",
        "started_at",
        "started_by",
        "started_by_device",
        "closed_at",
        "closed_by",
        "close_not_safe_reason",
        "close_phones_reason",
    ]
    inlines = [PhaseInline]
    actions = ["open_events", "start_events", "start_next_phase", "close_events"]

    def _run(self, request, queryset, verb, transition):
        for event in queryset:
            try:
                transition(event)
            except ValidationError as exc:  # InvalidTransition, or the close check
                self.message_user(
                    request, f"{event}: not {verb}. {' '.join(exc.messages)}", messages.ERROR
                )
            else:
                self.message_user(request, f"{event}: {verb}.", messages.SUCCESS)

    @admin.action(description="Open selected events (devices can pair)")
    def open_events(self, request, queryset):
        self._run(request, queryset, "opened", lambda e: services.open_event(e, request.user))

    @admin.action(description="Start selected events")
    def start_events(self, request, queryset):
        self._run(request, queryset, "started", lambda e: services.start_event(e, request.user))

    @admin.action(description="Start next phase (multi-leg)")
    def start_next_phase(self, request, queryset):
        self._run(
            request,
            queryset,
            "moved to the next phase",
            lambda e: services.start_next_phase(e, request.user),
        )

    @admin.action(
        description="Close selected events (only when everyone is safe and phones synced)"
    )
    def close_events(self, request, queryset):
        self._run(request, queryset, "closed", lambda e: _close(e, request.user))

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def get_readonly_fields(self, request, obj=None):
        fields = list(super().get_readonly_fields(request, obj))
        if obj is not None and obj.state != Event.State.DRAFT:
            fields += ["group", "mode"]  # fixed once devices can pair
        return fields


@admin.register(EventEntry)
class EventEntryAdmin(admin.ModelAdmin):
    list_display = ["swimmer", "event", "active", "status", "needs_review"]
    list_filter = ["status", "needs_review", "active", "event"]
    search_fields = ["swimmer__first_name", "swimmer__last_name", "event__name"]
    autocomplete_fields = ["event", "swimmer", "loan_band"]
    # Cached results of the status engine: corrections are Reviews, not edits.
    readonly_fields = ["status", "needs_review", "added_at", "added_by"]

    def get_readonly_fields(self, request, obj=None):
        # Changing "active" must be recorded with who and why (P4-05a): use the event's
        # Swimmers page, which super users can open for any group.
        if obj is not None:
            return [*self.readonly_fields, "active"]
        return self.readonly_fields

    def save_model(self, request, obj, form, change):
        from tagging.status import recalculate_entry  # tagging depends on events

        if not change:
            obj.added_by = request.user
        super().save_model(request, obj, form, change)
        recalculate_entry(obj)  # e.g. active changed, or late arrival in a mass start


def _close(event: Event, user) -> Event:
    """Admin close: the same safety check as the organizer close page (REQ-EVT-08 to
    10), but with no way to acknowledge; that is done on the organizer close page."""
    from tagging.closing import close  # tagging depends on events

    return close(user, event)


@admin.register(EntryActiveChange)
class EntryActiveChangeAdmin(admin.ModelAdmin):
    """Read-only audit trail of "did not start" / active changes (P4-05a)."""

    list_display = ["entry", "active", "previous_status", "changed_by", "changed_at"]
    list_filter = ["active", "entry__event"]
    search_fields = ["entry__swimmer__first_name", "entry__swimmer__last_name", "reason"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(NotSafeAtClose)
class NotSafeAtCloseAdmin(admin.ModelAdmin):
    """Read-only: swimmers acknowledged as not confirmed safe at close (P4-13)."""

    list_display = ["entry", "status", "needs_review", "recorded_at"]
    list_filter = ["entry__event"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
