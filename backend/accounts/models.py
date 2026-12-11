from django.contrib.auth.models import AbstractUser


class User(AbstractUser):
    """SwimTR user account (super users and organizers).

    Kept minimal for now; group membership for organizers is added in P2-03.
    """
