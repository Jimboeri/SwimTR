from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm


class OrganizerSignupForm(UserCreationForm):
    """Account creation from an invite link only (REQ-ROL-05/06). Django's password
    validators apply (REQ-SEC-01)."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username", "first_name", "last_name")
