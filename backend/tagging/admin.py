"""Django admin for super users (P2-09). TagEvents and Reviews are an append-only
safety audit trail, so they are view only."""

from django.contrib import admin

from registry.admin import ReadOnlyAdminMixin

from .models import Device, Review, TagEvent


@admin.register(Device)
class DeviceAdmin(admin.ModelAdmin):
    list_display = ["label", "event", "paired_at", "last_sync_at", "revoked_at"]
    list_filter = ["event"]
    fields = [
        "event",
        "label",
        "paired_at",
        "last_sync_at",
        "clock_offset_ms",
        "revoked_at",
        "revoked_by",
    ]
    readonly_fields = [f for f in fields if f != "label"]

    def has_add_permission(self, request, obj=None):
        return False  # devices pair through the app (P3-01)


@admin.register(TagEvent)
class TagEventAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["device_time", "event", "device", "tag_uid", "action", "outcome", "entry"]
    list_filter = ["action", "outcome", "event"]
    search_fields = ["tag_uid", "scan_uuid"]


@admin.register(Review)
class ReviewAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["created_at", "entry", "previous_status", "new_status", "reviewer"]
    list_filter = ["new_status", "post_close"]
