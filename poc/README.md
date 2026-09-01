# SwimTR NFC PoC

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

From the workspace root:

```bash
cd /home/jim/docker/swimTR
python3 -m http.server 8000
```

Then open this URL on the Android device:

```text
http://<your-computer-ip>:8000/poc/
```

For real browser NFC support, it is strongly recommended to use Chrome on Android and serve the page on localhost or HTTPS.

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
