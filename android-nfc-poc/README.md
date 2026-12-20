# SwimTR Native NFC PoC

This is a native Android proof-of-concept for validating the actual NFC wristbands without relying on browser Web NFC.

## Goal

Validate that:
- Android can read the physical NFC wristband using the native NFC API,
- the tag ID is captured reliably,
- the app can support a tag-in and tag-out mode,
- the wristband technology is suitable for the SwimTR MVP.

## Project structure

- `settings.gradle` - Gradle project settings
- `build.gradle` - root build configuration
- `app/build.gradle` - app build configuration
- `app/src/main/AndroidManifest.xml` - NFC permissions and activity setup
- `app/src/main/java/com/swimtr/nfcpoc/MainActivity.kt` - NFC read logic
- `app/src/main/res/layout/activity_main.xml` - simple UI

## Requirements

- Android Studio
- Android SDK 34 or newer
- NFC-enabled Android device
- working NFC wristband or test tag
- full JDK 17 with `jlink`

## How to run

1. Open the project in Android Studio.
2. Connect an NFC-enabled Android device.
3. Select the device and run the app.
4. Tap the wristband to the phone.
5. Observe the tag ID and the mode change.

Android Studio should use the project Gradle distribution (currently Gradle
9.3.0) and a full JDK 17, such as `/usr/lib/jvm/java-17-openjdk-amd64`.
The embedded JetBrains Runtime 25.0.2 is not compatible with the current
Kotlin plugin's incremental compiler.

## Building without Android Studio

From the repo root, using the Docker toolchain (P3-00):

```bash
make android-image                 # once: JDK 21 + Android SDK in an image
make android-build DIR=android-nfc-poc
adb install -r android-nfc-poc/app/build/outputs/apk/debug/app-debug.apk
```

## Expected results

The PoC passes if:
- the tag is detected,
- the unique tag ID is displayed,
- the app can record tag-in or tag-out mode,
- the result is stable enough to move into the MVP design.

## Notes

This app is intentionally minimal. It is only a validation tool for hardware compatibility and app-level NFC reliability.

## Validation status

The POC has been built successfully and run on a physical NFC-enabled Android
phone. The phone recognised multiple NFC tags and displayed their tag IDs.

The app currently displays tag-in or tag-out results in the UI only. It does
not yet persist scan events or send them to the SwimTR backend.

Still to record (Phase 0 cards in [SwimTR-Plan.md](../SwimTR-Plan.md)):

| Item | Value |
|---|---|
| Phone model / Android version | OnePlus 13 (CPH2653), Android 17, build CPH2653_17.0.1.202(EX01); recorded 2026-12-16 |
| Wristband model | _to record_ |
| Tag type (e.g. NTAG213) | _to record_ |
| Read success rate (dry, 20 taps per band) | _to record_ |
| Read success rate (wet) | _to record_ |

This PoC is not extended further; the production app will be built in `android/`
(Phase 3), reusing its NFC code.
