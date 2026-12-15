"""Admin forms for reviewing access requests (REQ-ROL-05)."""

from django import forms

from .models import AccessRequest, OrganizerInvite, SwimGroup


class ApproveForm(forms.Form):
    existing_group = forms.ModelChoiceField(
        SwimGroup.objects.order_by("name"),
        required=False,
        label="Existing group",
        help_text="Choose this if the group is already on SwimTR.",
    )
    new_group_name = forms.CharField(
        max_length=200,
        required=False,
        label="Or create a new group called",
    )

    def __init__(self, *args, access_request: AccessRequest, **kwargs):
        super().__init__(*args, **kwargs)
        if not self.is_bound:
            match = SwimGroup.objects.filter(name__iexact=access_request.group_name.strip()).first()
            if match:
                self.initial["existing_group"] = match
            elif access_request.group_kind == AccessRequest.GroupKind.NEW:
                self.initial["new_group_name"] = access_request.group_name.strip()

    def clean(self):
        cleaned = super().clean()
        group = cleaned.get("existing_group")
        name = (cleaned.get("new_group_name") or "").strip()
        if bool(group) == bool(name):
            raise forms.ValidationError(
                "Choose an existing group or enter a new group name, not both."
            )
        if name and SwimGroup.objects.filter(name__iexact=name).exists():
            self.add_error(
                "new_group_name", "A group with this name already exists: choose it above."
            )
        cleaned["new_group_name"] = name
        return cleaned


class DeclineForm(forms.Form):
    reason = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 4, "cols": 60}),
        help_text="Optional. Included in the email to the requester.",
    )


class OrganizerInviteForm(forms.ModelForm):
    """Direct invite from admin (REQ-ROL-05). With an email address the link is
    emailed; without one it is shown once to copy."""

    name = forms.CharField(
        max_length=150,
        required=False,
        help_text="Optional: used to greet them in the email. Not stored.",
    )

    class Meta:
        model = OrganizerInvite
        fields = ["group", "email", "name"]
        help_texts = {
            "email": "Optional: SwimTR emails the link here. Leave blank to copy the link yourself."
        }
