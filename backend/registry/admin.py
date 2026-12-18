"""Django admin for super users (P2-09)."""

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.html import format_html

from .access_requests import (
    RequestAlreadyDecided,
    approve_access_request,
    decline_access_request,
    email_decline,
    email_invite,
)
from .anonymise import AnonymiseRefused, anonymise, open_events
from .forms import ApproveForm, DeclineForm, OrganizerInviteForm
from .invites import cancel_invite, create_invite, send_invite_email
from .merge import MergeRefused, merge
from .merge import check as merge_check
from .models import (
    AccessRequest,
    BandChange,
    GroupMembership,
    OrganizerInvite,
    OrganizerRemoval,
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
    fields = ["group", "notes", "added_at", "added_by"]
    readonly_fields = ["added_at", "added_by"]
    autocomplete_fields = ["group"]


class SwimmerChangeInline(ReadOnlyAdminMixin, admin.TabularInline):
    model = SwimmerChange
    extra = 0
    fields = ["changed_at", "field", "old_value", "new_value", "changed_by"]
    readonly_fields = fields


@admin.register(Swimmer)
class SwimmerAdmin(admin.ModelAdmin):
    list_display = ["id", "last_name", "first_name", "birth_year", "only_my_groups", "anonymised"]
    search_fields = ["first_name", "last_name", "email"]
    fields = [*SHARED_FIELDS, "created_at", "updated_at", "anonymise_link"]
    readonly_fields = ["created_at", "updated_at", "anonymise_link"]
    inlines = [MembershipInline, SwimmerChangeInline]
    actions = ["merge_two"]

    @admin.action(description="Merge two swimmers…")
    def merge_two(self, request, queryset):
        ids = sorted(queryset.values_list("pk", flat=True))
        if len(ids) != 2:
            self.message_user(request, "Select exactly two swimmers to merge.", messages.ERROR)
            return None
        url = reverse("admin:registry_swimmer_merge")
        return redirect(f"{url}?a={ids[0]}&b={ids[1]}")

    @admin.display(boolean=True, ordering="anonymised_at")
    def anonymised(self, obj):
        return obj.is_anonymised

    @admin.display(description="Anonymise")
    def anonymise_link(self, obj):
        if obj is None or obj.pk is None:
            return "-"
        if obj.merged_into_id:
            url = reverse("admin:registry_swimmer_change", args=[obj.merged_into_id])
            return format_html('Merged into <a href="{}">swimmer {}</a>', url, obj.merged_into_id)
        if obj.is_anonymised:
            by = obj.anonymised_by or "a removed user"
            return f"Anonymised {obj.anonymised_at:%d %b %Y} by {by}"
        url = reverse("admin:registry_swimmer_anonymise", args=[obj.pk])
        return format_html('<a href="{}">Anonymise this swimmer…</a>', url)

    def get_readonly_fields(self, request, obj=None):
        if obj is not None and obj.is_anonymised:
            return [*SHARED_FIELDS, "created_at", "updated_at", "anonymise_link"]
        return self.readonly_fields

    def get_urls(self):
        view = path(
            "<int:pk>/anonymise/",
            self.admin_site.admin_view(self.anonymise_view),
            name="registry_swimmer_anonymise",
        )
        merge_view = path(
            "merge/",
            self.admin_site.admin_view(self.merge_view),
            name="registry_swimmer_merge",
        )
        return [view, merge_view, *super().get_urls()]

    def merge_view(self, request):
        """Compare two swimmers, choose the one to keep, then merge (REQ-REG-15)."""
        if not request.user.is_superuser:
            raise PermissionDenied
        data = request.POST if request.method == "POST" else request.GET
        try:
            a = Swimmer.objects.get(pk=int(data.get("a", "")))
            b = Swimmer.objects.get(pk=int(data.get("b", "")))
        except (ValueError, Swimmer.DoesNotExist):
            self.message_user(request, "Select two swimmers to merge.", messages.ERROR)
            return redirect("admin:registry_swimmer_changelist")
        keep_id = data.get("keep", "")
        keep, drop = (b, a) if keep_id == str(b.pk) else (a, b)
        if request.method == "POST" and keep_id in (str(a.pk), str(b.pk)):
            try:
                merge(request.user, keep, drop)
            except MergeRefused as error:
                self.message_user(request, " ".join(error.messages), messages.ERROR)
            else:
                self.message_user(
                    request,
                    f"Swimmer {drop.pk} merged into swimmer {keep.pk}.",
                    messages.SUCCESS,
                )
                return redirect("admin:registry_swimmer_change", keep.pk)
        rows = [
            (
                Swimmer._meta.get_field(name).verbose_name.capitalize(),
                getattr(a, name),
                getattr(b, name),
            )
            for name in SHARED_FIELDS
        ]
        context = {
            **self.admin_site.each_context(request),
            "title": "Merge swimmers",
            "opts": self.model._meta,
            "a": a,
            "b": b,
            "keep": keep,
            "rows": rows,
            "check": merge_check(keep, drop),
            "summary": [
                (
                    s,
                    s.memberships.select_related("group"),
                    s.entries.count(),
                    s.personal_bands.count(),
                )
                for s in (a, b)
            ],
        }
        return TemplateResponse(request, "admin/registry/swimmer/merge.html", context)

    def anonymise_view(self, request, pk):
        """Confirm, then anonymise (REQ-PRV-04). Super users only."""
        if not request.user.is_superuser:
            raise PermissionDenied
        swimmer = get_object_or_404(Swimmer, pk=pk)
        change_url = reverse("admin:registry_swimmer_change", args=[pk])
        if request.method == "POST":
            try:
                anonymise(request.user, swimmer)
            except AnonymiseRefused as error:
                self.message_user(request, " ".join(error.messages), messages.ERROR)
            else:
                self.message_user(request, f"Swimmer {pk} has been anonymised.", messages.SUCCESS)
            return redirect(change_url)
        context = {
            **self.admin_site.each_context(request),
            "title": "Anonymise swimmer",
            "opts": self.model._meta,
            "swimmer": swimmer,
            "change_url": change_url,
            "open_events": open_events(swimmer).distinct().order_by("date"),
            "groups": swimmer.memberships.select_related("group"),
            "entries": swimmer.entries.count(),
            "bands": swimmer.personal_bands.filter(status=Wristband.Status.ALLOCATED),
        }
        return TemplateResponse(request, "admin/registry/swimmer/anonymise.html", context)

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

    def get_readonly_fields(self, request, obj=None):
        # Changes to an existing band must be recorded with who made them (P4-06e):
        # use the group's band page, which super users can open for any group.
        if obj is not None:
            return ["issuing_group", "tag_uid", "kind", "status", "allocated_swimmer"]
        return []

    def save_model(self, request, obj, form, change):
        if change:
            super().save_model(request, obj, form, change)
        else:
            from .bands import register_band

            register_band(request.user, obj.issuing_group, obj)


@admin.register(BandChange)
class BandChangeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["changed_at", "band", "change", "old_swimmer", "new_swimmer", "changed_by"]
    list_filter = ["change", "band__issuing_group"]


@admin.register(SwimmerChange)
class SwimmerChangeAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    list_display = ["changed_at", "swimmer", "field", "changed_by"]
    list_filter = ["field"]


@admin.register(OrganizerInvite)
class OrganizerInviteAdmin(admin.ModelAdmin):
    """A super user invites an organizer directly (REQ-ROL-05). With an email
    address SwimTR sends the link; otherwise, or if sending fails, the link is
    shown once to copy (REQ-EML-03)."""

    form = OrganizerInviteForm
    list_display = [
        "group",
        "email",
        "status",
        "created_by",
        "created_at",
        "expires_at",
        "accepted_by",
    ]
    list_filter = ["group"]
    search_fields = ["email", "group__name"]
    fields = ["group", "email", "name"]
    autocomplete_fields = ["group"]
    actions = ["cancel_invites"]

    def has_change_permission(self, request, obj=None):
        return False  # invites are created or cancelled, never edited

    def save_model(self, request, obj, form, change):
        data = form.cleaned_data
        invite, raw = create_invite(data["group"], request.user, email=data["email"])
        # The admin logs and redirects using obj: make it the saved invite.
        obj.__dict__.update({k: v for k, v in invite.__dict__.items() if not k.startswith("_")})
        link = request.build_absolute_uri(reverse("organizer:invite", args=[raw]))
        if invite.email:
            sent = send_invite_email(
                invite,
                link,
                name=data["name"].strip(),
                reason=f"a SwimTR administrator invited you to help organize {invite.group}.",
                sent_by=request.user,
            )
            if sent:
                self.message_user(
                    request,
                    f"Invite to {invite.group} emailed to {invite.email}.",
                    messages.SUCCESS,
                )
                return
            prefix = f"The email to {invite.email} could not be sent. "
        else:
            prefix = ""
        self.message_user(
            request,
            f"{prefix}Invite link for {invite.group} "
            f"(copy it now, it won't be shown again): {link}",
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
    """Requests for organizer access (REQ-ROL-10), super users only. Approve or
    decline from the review page (REQ-ROL-05); the request itself isn't edited."""

    list_display = ["created_at", "name", "group_name", "group_kind", "status", "review_link"]
    list_filter = ["status", "group_kind"]
    search_fields = ["name", "email", "group_name"]
    date_hierarchy = "created_at"
    readonly_fields = ["review_link"]

    def has_module_permission(self, request):
        return request.user.is_active and request.user.is_superuser

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    @admin.display(description="Review")
    def review_link(self, obj):
        label = "Approve or decline" if obj.is_pending else "View decision"
        url = reverse("admin:registry_accessrequest_review", args=[obj.pk])
        return format_html('<a href="{}">{}</a>', url, label)

    def get_urls(self):
        review = path(
            "<int:pk>/review/",
            self.admin_site.admin_view(self.review_view),
            name="registry_accessrequest_review",
        )
        return [review, *super().get_urls()]

    def review_view(self, request, pk):
        if not self.has_view_permission(request):
            raise PermissionDenied
        req = get_object_or_404(AccessRequest, pk=pk)
        action = request.POST.get("action") if request.method == "POST" else None
        approve_form = ApproveForm(
            request.POST if action == "approve" else None, access_request=req
        )
        decline_form = DeclineForm(request.POST if action == "decline" else None)
        try:
            if action == "approve" and approve_form.is_valid():
                self._approve(request, req, approve_form.cleaned_data)
                return redirect(request.path)
            if action == "decline" and decline_form.is_valid():
                self._decline(request, req, decline_form.cleaned_data["reason"])
                return redirect(request.path)
        except RequestAlreadyDecided as exc:
            self.message_user(request, str(exc), messages.ERROR)
            return redirect(request.path)
        context = {
            **self.admin_site.each_context(request),
            "title": f"Review access request from {req.name}",
            "opts": self.model._meta,
            "req": req,
            "approve_form": approve_form,
            "decline_form": decline_form,
        }
        return TemplateResponse(request, "admin/registry/accessrequest/review.html", context)

    def _approve(self, request, req, data):
        req, raw = approve_access_request(
            req,
            request.user,
            group=data["existing_group"],
            new_group_name=data["new_group_name"],
        )
        link = request.build_absolute_uri(reverse("organizer:invite", args=[raw]))
        if email_invite(req, link, request.user):
            self.message_user(
                request,
                f"Approved. {req.name} has been emailed an invite to {req.group}.",
                messages.SUCCESS,
            )
        else:
            # REQ-EML-03: the action stands; show the link so it can be sent another way.
            self.message_user(
                request,
                f"Approved, but the invite email could not be sent. Send {req.name} this "
                f"link yourself (it won't be shown again): {link}",
                messages.WARNING,
            )

    def _decline(self, request, req, reason):
        req = decline_access_request(req, request.user, reason)
        if email_decline(req, request.user):
            self.message_user(request, f"Declined. {req.name} has been emailed.", messages.SUCCESS)
        else:
            self.message_user(
                request,
                f"Declined, but the email to {req.name} could not be sent. "
                f"Contact them at {req.email}.",
                messages.WARNING,
            )


@admin.register(OrganizerRemoval)
class OrganizerRemovalAdmin(ReadOnlyAdminMixin, admin.ModelAdmin):
    """Who stopped being an organizer of which group, and who removed them (REQ-ROL-07)."""

    list_display = ["removed_at", "group", "user", "removed_by"]
    list_filter = ["group"]
