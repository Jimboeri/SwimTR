from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.db import connection
from django.http import HttpRequest, JsonResponse
from django.urls import include, path

from organizer.forms import SwimTRPasswordResetForm
from tagging import api


def health(request: HttpRequest) -> JsonResponse:
    """Liveness check: the app is up and can reach the database."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT 1")
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("api/v1/pair/", api.PairView.as_view(), name="api-pair"),
    path("api/v1/device/", api.DeviceView.as_view(), name="api-device"),
    path("api/v1/roster/", api.RosterView.as_view(), name="api-roster"),
    path("api/v1/scans/", api.ScanUploadView.as_view(), name="api-scans"),
    path("api/v1/start/", api.StartView.as_view(), name="api-start"),
    path("login/", auth_views.LoginView.as_view(), name="login"),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    # Password reset by emailed one-time link (REQ-ROL-08).
    path(
        "password-reset/",
        auth_views.PasswordResetView.as_view(form_class=SwimTRPasswordResetForm),
        name="password_reset",
    ),
    path(
        "password-reset/sent/",
        auth_views.PasswordResetDoneView.as_view(),
        name="password_reset_done",
    ),
    path(
        "password-reset/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(),
        name="password_reset_confirm",
    ),
    path(
        "password-reset/done/",
        auth_views.PasswordResetCompleteView.as_view(),
        name="password_reset_complete",
    ),
    path("", include("organizer.urls")),
]
