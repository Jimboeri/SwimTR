from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, UserCreationForm

from notifications.email import send_email
from registry.models import AccessRequest


def _email_in_use(email: str, exclude_pk=None) -> bool:
    users = get_user_model().objects.filter(email__iexact=email)
    if exclude_pk is not None:
        users = users.exclude(pk=exclude_pk)
    return users.exists()


EMAIL_IN_USE = (
    "Another SwimTR account uses this email. Log in to it instead, "
    'or use "Forgotten password?" on the login page.'
)


class OrganizerSignupForm(UserCreationForm):
    """Account creation from an invite link only (REQ-ROL-05/06). Django's password
    validators apply (REQ-SEC-01). The email is required: it is how a forgotten
    password is reset (REQ-ROL-08)."""

    email = forms.EmailField(help_text="Used to reset your password if you forget it.")

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if _email_in_use(email):
            raise forms.ValidationError(EMAIL_IN_USE)
        return email


class AddEmailForm(forms.Form):
    """For an existing account without an email, when it joins a group (REQ-ROL-08)."""

    email = forms.EmailField(
        label="Your email", help_text="Used to reset your password if you forget it."
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_email(self):
        email = self.cleaned_data["email"].strip()
        if _email_in_use(email, exclude_pk=self.user.pk):
            raise forms.ValidationError(EMAIL_IN_USE)
        return email


class SwimTRPasswordResetForm(PasswordResetForm):
    """Django's reset form, sending through SwimTR's email helper so resets carry
    the reason footer and appear in the sent mail list (REQ-ROL-08, REQ-EML-05).
    Sending never raises, so the page never shows whether an address has an account.
    """

    def send_mail(
        self,
        subject_template_name,
        email_template_name,
        context,
        from_email,
        to_email,
        html_email_template_name=None,
    ):
        send_email(
            "password_reset",
            to_email,
            "password_reset",
            context,
            reason="someone asked to reset the password for your SwimTR account.",
        )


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
