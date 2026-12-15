from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm

from registry.models import AccessRequest


class OrganizerSignupForm(UserCreationForm):
    """Account creation from an invite link only (REQ-ROL-05/06). Django's password
    validators apply (REQ-SEC-01)."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name")


class AccessRequestForm(forms.ModelForm):
    """Public request for organizer access (REQ-ROL-10).

    `website` is a honeypot: hidden from people, so only bots fill it in.
    """

    website = forms.CharField(required=False, label="Leave this empty")

    class Meta:
        model = AccessRequest
        fields = ("name", "email", "phone", "group_name", "group_kind", "message")
        widgets = {
            "group_kind": forms.RadioSelect,
            "message": forms.Textarea(attrs={"rows": 5}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["group_kind"].choices = AccessRequest.GroupKind.choices
        self.fields["website"].widget.attrs.update({"tabindex": "-1", "autocomplete": "off"})

    @property
    def is_bot(self) -> bool:
        return bool(self.cleaned_data.get("website", "").strip())


class CoOrganizerInviteForm(forms.Form):
    """Invite a co-organizer (REQ-ROL-06). Without an address, the link is shown
    to copy."""

    email = forms.EmailField(
        required=False,
        label="Their email",
        help_text="SwimTR emails them the link. Leave blank to copy the link yourself.",
    )
