"""Tagging data stays with the group that ran the event (REQ-SEC-02, REQ-REG-16)."""

from django.db.models import QuerySet

from registry.visibility import groups_for_user

from .models import Device, Review, TagEvent


def devices_for_user(user) -> QuerySet[Device]:
    return Device.objects.filter(event__group__in=groups_for_user(user))


def tag_events_for_user(user) -> QuerySet[TagEvent]:
    return TagEvent.objects.filter(event__group__in=groups_for_user(user))


def reviews_for_user(user) -> QuerySet[Review]:
    return Review.objects.filter(entry__event__group__in=groups_for_user(user))
