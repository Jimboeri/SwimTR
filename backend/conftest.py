"""Project-wide pytest fixtures. All personal data here is obviously fake."""

import pytest
from django.contrib.auth import get_user_model

from registry.models import GroupMembership, SwimGroup, Swimmer


@pytest.fixture(autouse=True)
def _fast_password_hashing(settings):
    # Real hashing is deliberately slow; tests don't need it.
    settings.PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]


@pytest.fixture
def make_swimmer(db):
    def _make(first="Test", last="Swimmer", phone="000 000 0123", **kwargs):
        kwargs.setdefault("email", f"{first}.{last}@example.com".lower())
        return Swimmer.objects.create(
            first_name=first,
            last_name=last,
            emergency_contact_name="Test Contact",
            emergency_contact_phone=phone,
            **kwargs,
        )

    return _make


@pytest.fixture
def make_organizer(db):
    def _make(username, *groups):
        user = get_user_model().objects.create_user(
            username, email=f"{username}@example.com", password="x-test-pass-1"
        )
        for group in groups:
            group.organizers.add(user)
        return user

    return _make


@pytest.fixture
def group_a(db):
    return SwimGroup.objects.create(name="Test Group A")


@pytest.fixture
def group_b(db):
    return SwimGroup.objects.create(name="Test Group B")


@pytest.fixture
def join(db):
    def _join(swimmer, group, **kwargs):
        return GroupMembership.objects.create(swimmer=swimmer, group=group, **kwargs)

    return _join
