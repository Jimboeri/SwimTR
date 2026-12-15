"""Django admin for super users (P2-09)."""

from django.contrib import admin, messages

from .invites import cancel_invite, create_invite
from .models import (
    AccessRequest,
    GroupMembership,
    OrganizerInvite,
    SwimGroup,
    Swimmer,
    SwimmerChange,
    Wristband,
)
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


@admin.register(OrganizerInvite)
class OrganizerInviteAdmin(admin.ModelAdmin):
    """A super user invites a group's first organizer (REQ-ROL-05). The link is shown
    once, as a message, and sent by the super user themselves."""

    list_display = ["group", "status", "created_by", "created_at", "expires_at", "accepted_by"]
    list_filter = ["group"]
    fields = ["group"]
    autocomplete_fields = ["group"]
    actions = ["cancel_invites"]

    def has_change_permission(self, request, obj=None):
        return False  # invites are created or cancelled, never edited

    def save_model(self, request, obj, form, change):
        invite, raw = create_invite(form.cleaned_data["group"], request.user)
        # The admin logs and redirects using obj: make it the saved invite.
        obj.__dict__.update({k: v for k, v in invite.__dict__.items() if not k.startswith("_")})
        link = request.build_absolute_uri(f"/invite/{raw}/")
        self.message_user(
            request,
            f"Invite link for {invite.group} (copy it now, it won't be shown again): {link}",
            messages.WARNING,
        )

    def response_add(self, request, obj, post_url_continue=None):
        return self.response_post_save_add(request, obj)

    @admin.action(description="Cancel selected invites")
    def cancel_invites(self, request, queryset):
        for invite in queryset:
            cancel_invite(invite, request.user)
        self.message_user(request, "Selected pending invites cancelled.", messages.SUCCESS)


@admin.register(AccessRequest)
class AccessRequestAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    """Requests for organizer access (REQ-ROL-10), super users only. View-only for
    now; approving and declining is P4-01e."""

    list_display = ["created_at", "name", "group_name", "group_kind", "status", "decided_by"]
    list_filter = ["status", "group_kind"]
    search_fields = ["name", "email", "group_name"]
    date_hierarchy = "created_at"

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser
