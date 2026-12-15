from django.urls import path

from . import views

app_name = "organizer"

urlpatterns = [
    path("", views.home, name="home"),
    path("groups/<int:group_id>/", views.group_detail, name="group"),
    path("events/<int:event_id>/", views.event_detail, name="event"),
    path("invite/<str:token>/", views.invite, name="invite"),
    path("request-access/", views.request_access, name="request_access"),
    path("request-access/sent/", views.request_sent, name="request_sent"),
]
