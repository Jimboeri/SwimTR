from django.contrib import admin

from registry.admin import ReadOnlyAdminMixin

from .models import SentEmail


@admin.register(SentEmail)
class SentEmailAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    """View-only list of sent emails, for super users only (REQ-EML-05)."""

    list_display = ["created_at", "kind", "recipients", "subject", "status", "error", "sent_by"]
    list_filter = ["status", "kind"]
    search_fields = ["recipients", "subject"]
    date_hierarchy = "created_at"
    list_select_related = ["sent_by"]

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser
