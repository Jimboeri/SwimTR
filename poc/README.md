# SwimTR NFC PoC (Web NFC) — retired

> **Status: reference only.** On 2026-12-11 the project chose a native Android app for tagging
> (see [SwimTR-Plan.md](../SwimTR-Plan.md) decisions log and [android-nfc-poc](../android-nfc-poc/README.md)).
> Web NFC only works in Chrome on Android, and this prototype was never validated on a phone.
> It is kept in case a no-install option is wanted later.

This is a minimal proof-of-concept for validating whether the NFC wristbands work with a web page running on an Android phone.

## Goal

Confirm that:
- a compatible Android device can access a browser page,
- the browser can read the wristband tag ID,
- the page can trigger a simple tag-in or tag-out event,
- the hardware and browser environment are suitable for the MVP.

## Requirements

- Android phone with NFC support
- Chrome browser
- NFC wristband or tag
- page served locally or over HTTPS

## How to run locally

Web NFC only works in a secure context (HTTPS or `localhost`), so opening
`http://<your-computer-ip>:8000` on the phone will **not** work.

From the repository root:

```bash
python3 -m http.server 8000
```

Then either:

- forward the port to the phone over USB with `adb reverse tcp:8000 tcp:8000` and open
  `http://localhost:8000/poc/` in Chrome on the phone, or
- serve the folder over HTTPS (e.g. behind a reverse proxy with a valid certificate).

## How to test

1. Open the page on the Android phone.
2. Choose Tag In or Tag Out.
3. Tap the NFC wristband to the phone.
4. Check that the tag ID is displayed.
5. Note whether the result is stable and repeatable.

## Expected outcomes

The PoC passes if:
- the wristband is readable,
- the tag ID appears on screen,
- repeated taps produce consistent results,
- the flow is stable enough to support the MVP.

## Notes

Web NFC support is browser and device dependent. Some Android devices and browsers may not support all tag types. If the tag cannot be read in-browser, that is a blocker for the MVP design and must be addressed before building the full system.
