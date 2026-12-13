"""Django admin for super users (P2-09). Event state changes go through
events.services (open, start, close), so state fields are read-only here."""

from django.contrib import admin

from .models import Event, EventEntry, Phase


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
        "closed_at",
        "closed_by",
    ]
    inlines = [PhaseInline]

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
    autocomplete_fields = ["event", "swimmer", "pool_band"]
    # Cached results of the status engine: corrections are Reviews, not edits.
    readonly_fields = ["status", "needs_review", "added_at", "added_by"]

    def save_model(self, request, obj, form, change):
        from tagging.status import recalculate_entry  # tagging depends on events

        if not change:
            obj.added_by = request.user
        super().save_model(request, obj, form, change)
        recalculate_entry(obj)  # e.g. active changed, or late arrival in auto-start
