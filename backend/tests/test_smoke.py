"""Smoke tests: the project is wired up correctly."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse


@pytest.mark.django_db
def test_health_endpoint_reports_ok(client):
    response = client.get(reverse("health"))

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_custom_user_model_is_active():
    assert get_user_model()._meta.label == "accounts.User"
