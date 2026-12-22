from django.urls import path

from . import views

app_name = "organizer"

urlpatterns = [
    path("", views.home, name="home"),
    path("groups/<int:group_id>/", views.group_detail, name="group"),
    path(
        "groups/<int:group_id>/events/past/",
        views.group_past_events,
        name="group_past_events",
    ),
    path("groups/<int:group_id>/invites/", views.group_invite, name="group_invite"),
    path("groups/<int:group_id>/swimmers/", views.group_swimmers, name="group_swimmers"),
    path("groups/<int:group_id>/swimmers/add/", views.swimmer_add, name="swimmer_add"),
    path("groups/<int:group_id>/swimmers/import/", views.swimmer_import, name="swimmer_import"),
    path(
        "groups/<int:group_id>/swimmers/import/template.csv",
        views.swimmer_import_template,
        name="swimmer_import_template",
    ),
    path("groups/<int:group_id>/bands/", views.group_bands, name="group_bands"),
    path("groups/<int:group_id>/bands/add/", views.band_add, name="band_add"),
    path("groups/<int:group_id>/bands/<int:band_id>/", views.band_detail, name="band"),
    path(
        "groups/<int:group_id>/bands/<int:band_id>/change/",
        views.band_change,
        name="band_change",
    ),
    path(
        "groups/<int:group_id>/swimmers/<int:swimmer_id>/",
        views.swimmer_detail,
        name="swimmer",
    ),
    path(
        "groups/<int:group_id>/swimmers/<int:swimmer_id>/bands/<int:band_id>/lost/",
        views.swimmer_band_lost,
        name="swimmer_band_lost",
    ),
    path(
        "groups/<int:group_id>/swimmers/<int:swimmer_id>/edit/",
        views.swimmer_edit,
        name="swimmer_edit",
    ),
    path(
        "groups/<int:group_id>/swimmers/add-existing/",
        views.swimmer_add_existing,
        name="swimmer_add_existing",
    ),
    path(
        "groups/<int:group_id>/invites/<int:invite_id>/cancel/",
        views.group_invite_cancel,
        name="group_invite_cancel",
    ),
    path(
        "groups/<int:group_id>/organizers/<int:user_id>/remove/",
        views.group_remove_organizer,
        name="group_remove_organizer",
    ),
    path("groups/<int:group_id>/events/add/", views.event_add, name="event_add"),
    path("events/<int:event_id>/", views.event_detail, name="event"),
    path("events/<int:event_id>/edit/", views.event_edit, name="event_edit"),
    path("events/<int:event_id>/swimmers/", views.event_swimmers, name="event_swimmers"),
    path(
        "events/<int:event_id>/swimmers/live/",
        views.event_swimmers_live,
        name="event_swimmers_live",
    ),
    path(
        "events/<int:event_id>/swimmers/add/",
        views.event_swimmers_add,
        name="event_swimmers_add",
    ),
    path(
        "events/<int:event_id>/swimmers/add-found/",
        views.event_swimmers_add_found,
        name="event_swimmers_add_found",
    ),
    path(
        "events/<int:event_id>/swimmers/copy/",
        views.event_swimmers_copy,
        name="event_swimmers_copy",
    ),
    path(
        "events/<int:event_id>/entries/<int:entry_id>/active/",
        views.event_entry_active,
        name="event_entry_active",
    ),
    path(
        "events/<int:event_id>/entries/<int:entry_id>/did-not-start/",
        views.event_entry_did_not_start,
        name="event_entry_did_not_start",
    ),
    path("events/<int:event_id>/dashboard/", views.event_dashboard, name="event_dashboard"),
    path(
        "events/<int:event_id>/dashboard/live/",
        views.event_dashboard_live,
        name="event_dashboard_live",
    ),
    path(
        "events/<int:event_id>/devices/<int:device_id>/revoke/",
        views.event_device_revoke,
        name="event_device_revoke",
    ),
    path("events/<int:event_id>/qr/", views.event_qr, name="event_qr"),
    path(
        "events/<int:event_id>/qr/regenerate/",
        views.event_qr_regenerate,
        name="event_qr_regenerate",
    ),
    path("events/<int:event_id>/register/", views.event_register, name="event_register"),
    path("events/<int:event_id>/loan-bands/", views.event_loan_bands, name="event_loan_bands"),
    path(
        "events/<int:event_id>/entries/<int:entry_id>/band/return/",
        views.event_band_return,
        name="event_band_return",
    ),
    path(
        "events/<int:event_id>/entries/<int:entry_id>/band/",
        views.event_entry_band,
        name="event_entry_band",
    ),
    path(
        "events/<int:event_id>/entries/<int:entry_id>/out/",
        views.event_entry_out,
        name="event_entry_out",
    ),
    path("events/<int:event_id>/review/", views.event_review, name="event_review"),
    path("events/<int:event_id>/close/", views.event_close, name="event_close"),
    path("events/<int:event_id>/summary/", views.event_summary, name="event_summary"),
    path("events/<int:event_id>/summary.csv", views.event_summary_csv, name="event_summary_csv"),
    path("events/<int:event_id>/open/", views.event_open, name="event_open"),
    path("events/<int:event_id>/start/", views.event_start, name="event_start"),
    path("events/<int:event_id>/next-phase/", views.event_next_phase, name="event_next_phase"),
    path("invite/<str:token>/", views.invite, name="invite"),
    path("request-access/", views.request_access, name="request_access"),
    path("request-access/sent/", views.request_sent, name="request_sent"),
]
