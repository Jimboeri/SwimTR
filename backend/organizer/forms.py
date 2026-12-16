from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import PasswordResetForm, UserCreationForm

from events.models import Event
from notifications.email import send_email
from registry.models import AccessRequest, GroupMembership, Swimmer
from registry.services import SHARED_FIELDS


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


class SwimmerSectionsMixin:
    """Show swimmer fields under headings, so the emergency contact's details can't be
    mistaken for the swimmer's (P4-02d)."""

    SECTIONS = [
        ("Swimmer", ["first_name", "last_name", "email", "birth_month", "birth_year"]),
        ("Emergency contact", ["emergency_contact_name", "emergency_contact_phone"]),
        ("Privacy", ["only_my_groups"]),
        ("Your group only", ["notes"]),
    ]

    def sections(self) -> list[tuple[str, list]]:
        """(heading, bound fields) for the sections this form has fields in."""
        result = []
        for heading, names in self.SECTIONS:
            fields = [self[name] for name in names if name in self.fields]
            if fields:
                result.append((heading, fields))
        return result


class NewSwimmerForm(SwimmerSectionsMixin, forms.ModelForm):
    """Add a swimmer to a group (REQ-REG-01): name, email and emergency contact
    required; the rest optional. The group's notes aren't shared."""

    notes = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Only your group's organizers see these.",
    )

    class Meta:
        model = Swimmer
        fields = list(SHARED_FIELDS)
        labels = {
            "only_my_groups": "Only my groups",
            "emergency_contact_name": "Emergency contact name",
            "emergency_contact_phone": "Emergency contact phone",
        }
        help_texts = {
            "only_my_groups": "Tick if the swimmer asks not to be found by other groups.",
            "birth_month": "The swimmer's. Optional, 1 to 12. Needs the year too.",
            "birth_year": "The swimmer's. Optional.",
        }

    def __init__(self, *args, group, **kwargs):
        super().__init__(*args, **kwargs)
        self.group = group

    def details(self) -> dict:
        return {field: self.cleaned_data[field] for field in SHARED_FIELDS}


class SwimmerDetailsForm(SwimmerSectionsMixin, forms.ModelForm):
    """The shared details any of the swimmer's groups may edit (REQ-REG-14/17).
    Saved through registry.services.update_swimmer_details, which records each change."""

    class Meta:
        model = Swimmer
        fields = list(SHARED_FIELDS)
        labels = NewSwimmerForm.Meta.labels
        help_texts = NewSwimmerForm.Meta.help_texts

    def details(self) -> dict:
        return {field: self.cleaned_data[field] for field in SHARED_FIELDS}


class GroupFieldsForm(forms.ModelForm):
    """This group's own notes about the swimmer; not shared with other groups."""

    class Meta:
        model = GroupMembership
        fields = ["notes"]
        help_texts = {"notes": "Only your group's organizers see these."}
        widgets = {"notes": forms.Textarea(attrs={"rows": 3})}

    def clean_notes(self):
        return self.cleaned_data["notes"].strip()


class EventForm(forms.ModelForm):
    """Set up a Draft event (spec §6.1): name, date, location (site) and mode."""

    # Each mode with what it means; no blank option. Tag-in required is the default
    # because it never counts anyone as in the water who hasn't tagged in.
    MODE_CHOICES = [
        (
            Event.Mode.SINGLE_TAG_IN,
            "Single-leg, tag-in required: swimmers count as in the water once they tag in.",
        ),
        (
            Event.Mode.SINGLE_AUTO,
            "Single-leg, mass start: the swim starts when staff press Start on the phone "
            "app or an organizer clicks Start on the event page. Every active swimmer is "
            "then in the water.",
        ),
        (
            Event.Mode.MULTI_LEG,
            "Multi-leg: several phases; swimmers tag in and out for each one they swim.",
        ),
    ]

    mode = forms.ChoiceField(
        choices=MODE_CHOICES, initial=Event.Mode.SINGLE_TAG_IN, widget=forms.RadioSelect
    )

    class Meta:
        model = Event
        fields = ["name", "date", "site", "mode"]
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }
        help_texts = {
            "site": "Where the swim is. Starts as your group's usual location.",
        }
