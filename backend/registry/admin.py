"""Django admin for super users (P2-09)."""

from django.contrib import admin

from .models import GroupMembership, SwimGroup, Swimmer, SwimmerChange, Wristband
from .services import SHARED_FIELDS, update_swimmer_details


class ReadOnlyAdminMixin:
    """For append-only and history records: view only."""

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(SwimGroup)
class SwimGroupAdmin(admin.ModelAdmin):
    list_display = ["name", "default_site", "duplicate_window_seconds"]
    search_fields = ["name"]
    filter_horizontal = ["organizers"]


class MembershipInline(admin.TabularInline):
    model = GroupMembership
    extra = 0
    fields = ["group", "group_swimmer_id", "notes", "added_at", "added_by"]
    readonly_fields = ["added_at", "added_by"]
    autocomplete_fields = ["group"]


class SwimmerChangeInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = SwimmerChange
    extra = 0
    fields = ["changed_at", "field", "old_value", "new_value", "changed_by"]
    readonly_fields = fields


@admin.register(Swimmer)
class SwimmerAdmin(admin.ModelAdmin):
    list_display = ["id", "last_name", "first_name", "birth_year", "only_my_groups"]
    search_fields = ["first_name", "last_name", "email"]
    fields = [*SHARED_FIELDS, "created_at", "updated_at"]
    readonly_fields = ["created_at", "updated_at"]
    inlines = [MembershipInline, SwimmerChangeInline]

    def save_model(self, request, obj, form, change):
        if not change:
            super().save_model(request, obj, form, change)
            return
        # REQ-REG-14: changes to shared details are recorded, even by super users.
        changes = {f: form.cleaned_data[f] for f in form.changed_data if f in SHARED_FIELDS}
        if changes:
            update_swimmer_details(request.user, obj, **changes)

    def save_formset(self, request, form, formset, change):
        instances = formset.save(commit=False)
        for instance in instances:
            if isinstance(instance, GroupMembership) and instance.pk is None:
                instance.added_by = request.user
            instance.save()
        for obj in formset.deleted_objects:
            obj.delete()
        formset.save_m2m()

    def has_delete_permission(self, request, obj=None):
        # Swimmers are anonymised (REQ-PRV-04) or merged (REQ-REG-15), never deleted.
        return False


@admin.register(Wristband)
class WristbandAdmin(admin.ModelAdmin):
    list_display = ["tag_uid", "label", "issuing_group", "kind", "status", "allocated_swimmer"]
    list_filter = ["kind", "status", "issuing_group"]
    search_fields = ["tag_uid", "label", "allocated_swimmer__last_name"]
    autocomplete_fields = ["issuing_group", "allocated_swimmer"]


@admin.register(SwimmerChange)
class SwimmerChangeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["changed_at", "swimmer", "field", "changed_by"]
    list_filter = ["field"]
