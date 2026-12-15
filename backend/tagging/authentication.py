"""Device token authentication for the phone API (REQ-SEC-03/04, REQ-DEV-04).

A phone sends ``Authorization: Device <token>``. The token identifies one Device,
paired to one event. It stops working when the device is revoked or the event is no
longer Open or Running.
"""

from rest_framework import authentication, exceptions, permissions

from .models import Device, hash_token

KEYWORD = "Device"


class DeviceTokenAuthentication(authentication.BaseAuthentication):
    def authenticate(self, request):
        header = authentication.get_authorization_header(request).split()
        if not header or header[0].decode(errors="replace") != KEYWORD:
            return None  # not a device request; IsPairedDevice will refuse it
        if len(header) != 2:
            raise exceptions.AuthenticationFailed("Malformed device token header.")
        raw = header[1].decode(errors="replace")

        device = Device.objects.select_related("event").filter(token_hash=hash_token(raw)).first()
        if device is None:
            raise exceptions.AuthenticationFailed("Unknown device token.")
        if not device.is_active:
            raise exceptions.AuthenticationFailed("This device has been revoked.")
        if not device.event.accepts_devices:
            raise exceptions.AuthenticationFailed("This event is closed.")
        # No user: a device acts for its event only (REQ-SEC-03).
        return (None, device)

    def authenticate_header(self, request):
        return KEYWORD  # makes refusals 401 rather than 403


class IsPairedDevice(permissions.BasePermission):
    def has_permission(self, request, view):
        return isinstance(request.auth, Device)
