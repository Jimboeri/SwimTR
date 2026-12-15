"""Device API, version 1 (spec §7)."""

from django.db import transaction
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from events.models import Event

from .models import Device


def event_data(event: Event) -> dict:
    return {
        "id": event.id,
        "name": event.name,
        "date": event.date.isoformat(),
        "site": event.site,
        "mode": event.mode,
        "state": event.state,
    }


def device_data(device: Device) -> dict:
    return {"device_id": device.id, "label": device.label, "event": event_data(device.event)}


class PairSerializer(serializers.Serializer):
    event_id = serializers.IntegerField()
    secret = serializers.CharField(max_length=64)
    label = serializers.CharField(max_length=50)


class PairView(APIView):
    """Exchange the QR pairing secret for a device token (REQ-DEV-02).

    The token is returned once; only its hash is stored. An unknown event and a wrong
    secret give the same answer, so the endpoint doesn't reveal which events exist.
    """

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        data = PairSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        event = Event.objects.filter(pk=data.validated_data["event_id"]).first()
        if event is None or not event.pairing_secret_matches(data.validated_data["secret"]):
            raise PermissionDenied("Event or pairing code not recognised.")
        if not event.accepts_devices:
            raise PermissionDenied("This event is not open for pairing.")

        raw, token_hash = Device.new_token()
        with transaction.atomic():
            device = Device.objects.create(
                event=event, label=data.validated_data["label"].strip(), token_hash=token_hash
            )
        return Response({"token": raw, **device_data(device)}, status=status.HTTP_201_CREATED)


class DeviceView(APIView):
    """Which event this phone is paired to; lets the app check its token still works."""

    def get(self, request):
        return Response(device_data(request.auth))
