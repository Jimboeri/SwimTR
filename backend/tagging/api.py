"""Device API, version 1 (spec §7)."""

from django.core.exceptions import ValidationError
from django.db import transaction
from rest_framework import serializers, status
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from events import services
from events.models import Event

from .models import Device
from .roster import band_owners, member_bands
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
    UID that identifies them, plus the group's members who aren't entered and their
    personal bands (REQ-TAG-07). Names only: no email, emergency contact or birth details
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
        # REQ-OFF-01 / REQ-TAG-07: group members not entered yet, so a tag-in with
        # their personal band can be recognised offline. A separate list keeps older
        # apps, which expect an entry_id on every swimmer, working.
        members: dict[int, dict] = {}
        for band in member_bands(event).values():
            swimmer = band.allocated_swimmer
            member = members.setdefault(
                swimmer.id,
                {
                    "swimmer_id": swimmer.id,
                    "first_name": swimmer.first_name,
                    "last_name": swimmer.last_name,
                    "bands": [],
                },
            )
            member["bands"].append(
                {"tag_uid": band.tag_uid, "label": band.label, "kind": band.kind}
            )
        for member in members.values():
            member["bands"].sort(key=lambda b: b["tag_uid"])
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
                "members": sorted(
                    members.values(),
                    key=lambda m: (m["last_name"], m["first_name"], m["swimmer_id"]),
                ),
            }
        )


class ScanBatchSerializer(serializers.Serializer):
    device_now = serializers.CharField()  # the phone's clock when it sent the batch
    # Each scan is checked on its own by store_scans, so one bad scan can't block the rest.
    scans = serializers.ListField(
        child=serializers.DictField(), allow_empty=True, max_length=MAX_BATCH
    )
    # Scans still queued on the phone after this batch (REQ-MON-05). Optional. An empty
    # batch is a heartbeat: it still updates the last sync time (REQ-OFF-06).
    waiting = serializers.IntegerField(required=False, min_value=0)


class ScanUploadView(APIView):
    """Upload scans saved on the phone (REQ-OFF-02 to 05). Safe to resend."""

    def post(self, request):
        data = ScanBatchSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        try:
            results = store_scans(
                request.auth,
                data.validated_data["device_now"],
                data.validated_data["scans"],
                waiting=data.validated_data.get("waiting"),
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


class StartSerializer(serializers.Serializer):
    action = serializers.ChoiceField(choices=["start_event", "start_phase"])
    # The phase the phone currently shows; required for start_phase.
    expected_phase = serializers.IntegerField(required=False, min_value=0)

    def validate(self, attrs):
        if attrs["action"] == "start_phase" and "expected_phase" not in attrs:
            raise serializers.ValidationError({"expected_phase": "Required to start a phase."})
        return attrs


def _state(event: Event) -> dict:
    phase = event.current_phase
    return {"event": event_data(event), "current_phase": phase.number if phase else None}


class StartView(APIView):
    """Start the event or the next phase from a phone (REQ-EVT-06, REQ-TAG-05).

    The app asks for confirmation first. A refused start (already started, or the
    phase has moved on) returns 409 with the current state so the app can catch up.
    """

    def post(self, request):
        data = StartSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        device = request.auth
        try:
            if data.validated_data["action"] == "start_event":
                services.start_event(device.event, None, device=device)
            else:
                services.start_next_phase(
                    device.event,
                    None,
                    device=device,
                    expected_phase=data.validated_data["expected_phase"],
                )
        except services.InvalidTransition as exc:
            device.event.refresh_from_db()
            return Response(
                {"detail": " ".join(exc.messages), "code": exc.code, **_state(device.event)},
                status=status.HTTP_409_CONFLICT,
            )
        device.event.refresh_from_db()
        return Response(_state(device.event))
