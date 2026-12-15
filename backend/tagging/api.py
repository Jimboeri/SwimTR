"""Device API, version 1 (spec §7)."""

from django.core.exceptions import ValidationError
from django.db import transaction
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from events.models import Event

from .models import Device
from .roster import band_owners
from .sync import MAX_BATCH, store_scans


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


class RosterView(APIView):
    """The event roster for a paired phone (REQ-OFF-01): who is entered and every tag
    UID that identifies them. Names only: no email, emergency contact or birth details
    (REQ-PRV-02). Inactive entries are included so a did-not-start swimmer who taps
    is still recognised."""

    def get(self, request):
        event = request.auth.event
        bands: dict[int, list[dict]] = {}
        for entry, band in band_owners(event).values():
            bands.setdefault(entry.id, []).append(
                {"tag_uid": band.tag_uid, "label": band.label, "kind": band.kind}
            )
        entries = event.entries.select_related("swimmer").order_by(
            "swimmer__last_name", "swimmer__first_name", "id"
        )
        phase = event.current_phase
        return Response(
            {
                "event": event_data(event),
                "current_phase": phase.number if phase else None,
                "swimmers": [
                    {
                        "entry_id": entry.id,
                        "swimmer_id": entry.swimmer_id,
                        "first_name": entry.swimmer.first_name,
                        "last_name": entry.swimmer.last_name,
                        "active": entry.active,
                        "bands": sorted(bands.get(entry.id, []), key=lambda b: b["tag_uid"]),
                    }
                    for entry in entries
                ],
            }
        )


class ScanBatchSerializer(serializers.Serializer):
    device_now = serializers.CharField()  # the phone's clock when it sent the batch
    # Each scan is checked on its own by store_scans, so one bad scan can't block the rest.
    scans = serializers.ListField(
        child=serializers.DictField(), allow_empty=True, max_length=MAX_BATCH
    )


class ScanUploadView(APIView):
    """Upload scans saved on the phone (REQ-OFF-02 to 05). Safe to resend."""

    def post(self, request):
        data = ScanBatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            results = store_scans(
                request.auth, data.validated_data["device_now"], data.validated_data["scans"]
            )
        except ValidationError as exc:
            raise serializers.ValidationError({"device_now": exc.messages}) from exc
        device = request.auth
        return Response(
            {
                "server_time": device.last_sync_at.isoformat(),
                "clock_offset_ms": device.clock_offset_ms,
                "results": [r.as_dict() for r in results],
            }
        )
