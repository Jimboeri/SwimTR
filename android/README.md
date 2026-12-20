# SwimTR Android app

The tagging app staff use at events: swimmers tap their NFC band on the phone when
they enter and leave the water.
Requirements are in [SwimTR-Specification.md](../SwimTR-Specification.md) (§7 tagging, §9 offline); the cards are in Phase 3 of [SwimTR-Plan.md](../SwimTR-Plan.md).

## Status

P3-05a: a placeholder screen that reads bands and shows the tag UID, with a beep and a buzz.
P3-06a/b: pairing with the event QR code; the paired screen shows the event and still shows band UIDs.
P3-07/07a: the local Room database. The roster is downloaded after pairing and whenever the main screen opens;
a tapped band shows the swimmer's name or "Unknown band".
P3-08: the tagging screen: mode banner in colour and words, big Tag in / Tag out / Collect buttons, unsent count.
P3-07b: the roster also holds the group's members who aren't entered; in Tag in their band shows "Not entered yet · tag in adds them".
P3-09a/b: each tap becomes a scan (`ScanLogic`), saved on the phone by `TapRecorder` before the result is shown.
P3-10a: `ScanSync` sends the waiting scans (this event's only) when the main screen opens; a scan is marked sent only
when the server's reply lists it as stored or duplicate.
P3-10b: `SyncWorker` (WorkManager) refreshes the roster and sends scans in the background.
Each run books the next one (`SyncSchedule`): every minute while the event is Open or Running, backing off when the server can't be reached unless Running, and stopping when unpaired.
Opening the screen syncs straight away; a tap books a one-shot "sync-soon" 5 seconds later (scans only, books nothing after it), so scans reach the server within about 10 seconds (P3-10c).
With the screen off for a long time, Android may run syncs later than booked.
P3-09c: `ScanBacklog` counts this event's waiting scans and any left from an earlier pairing ("never sent, kept on this phone").
Unpair warns when scans are waiting, offers Send now, and asks twice; unpairing never deletes scans.
P3-09d: tapping the red "never sent" line opens the list (`StrandedReport`) with Share (Android share sheet, plain text, band IDs only) and Clear (asked twice; deletes only the scans that were listed).
P3-11a: Collect mode shows "Collected: band 23 · out of the water" under the name (a collect counts as out, P2-07c), and "Already collected on this phone" for a band this phone collected before in the event.
P3-11: Start button (`StartChoice`, `EventStarter`) for mass start and multi-leg events: asks first, sends at once (online only, never queued); a 409 shows the server's message and the event as it now is.

## Build and test

Everything runs in the Docker toolchain image (P3-00), from the repo root:

```bash
make android-image      # once, or after docker/android/Dockerfile changes
make android-check      # lint + unit tests: must pass before an app card is Done
make android-build      # debug APK
adb install -r android/app/build/outputs/apk/debug/app-debug.apk
```

The first run downloads Gradle and the libraries into `~/.cache/swimtr-gradle` and takes a few minutes.
Memory is capped for a 6 GB laptop (see the Makefile).
Android Studio can also open this folder, but it isn't needed.

## Layout

```text
android/
├── settings.gradle.kts     # plugin versions (Android Gradle Plugin, Kotlin)
├── app/build.gradle.kts    # SDK levels, dependencies
├── app/schemas/            # Room schema per database version (commit these)
└── app/src/
    ├── main/java/nz/co/swimscape/swimtr/   # app code
    ├── main/java/nz/co/swimscape/swimtr/data/  # Room database: roster, pending scans
    ├── main/res/                            # layouts, strings, theme
    └── test/java/nz/co/swimscape/swimtr/   # JVM unit tests (JUnit)
```

## Conventions

- Application ID `nz.co.swimscape.swimtr` (decided 2026-12-19).
- Kotlin, Android Studio default style. Views with view binding, not Compose.
- minSdk 26, compileSdk and targetSdk 37, Android 17 (P3-05c). Screens are drawn edge to edge; `EdgeToEdge` keeps content clear of the system bars.
- Toolchain (P3-05c): Gradle 9.9, Android Gradle Plugin 9.5 with its built-in Kotlin (no Kotlin plugin in `app/build.gradle.kts`; `settings.gradle.kts` pins Kotlin 2.5), KSP 2.3 for Room.
- The toolchain image uses JDK 21 (Robolectric needs it for SDK 36 and up); the app is compiled for Java 17.
- OkHttp 5. Tests still use the `okhttp3.mockwebserver` API, which OkHttp 5 keeps in the `mockwebserver` artifact.
- Keep logic in plain Kotlin classes with no Android types, so it can be unit-tested on the JVM.
- Tag UIDs: upper-case hex, no separators, 4 to 10 bytes, as on the server (see CLAUDE.md).
  `TagUid` applies the same rules as `backend/registry/tag_uid.py`; use it on every input path.
- NFC uses reader mode (`NfcAdapter.enableReaderMode`) while a screen is in front, so a tap never opens a system pop-up.
- Server calls go through `DeviceApi` (OkHttp, decided 2026-12-19; JSON with Android's built-in org.json).
  Calls block, so run them off the main thread. Errors are `ApiException`s with messages worded for staff.
  Unit tests use OkHttp `MockWebServer`.
- `PairingLink` parses the event QR (REQ-DEV-02). Plain `http://` servers are allowed only in debug builds
  (`app/src/debug/AndroidManifest.xml` allows cleartext for the development server).
- `PairActivity` scans the QR with the Google code scanner (decided 2026-12-19) or opens from a `swimtr://pair` link.
- `TokenStore` keeps the pairing; the device token is encrypted with an Android Keystore key (`KeystoreCipher`).
- `RosterSync` downloads the roster (REQ-OFF-01) and replaces it in one transaction. The same call checks the token:
  a 401 (revoked or closed) clears the pairing and roster and returns to pairing; anything else keeps both.
- Never log or display the pairing secret or the device token; `toString()` hides them.
- Local data lives in Room (`data/SwimDatabase`), version 2. Any schema change needs a version bump and a migration
  (an `AutoMigration` where Room can work it out), because unsent scans must survive an app update.
  Room exports each version's schema to `app/schemas/`; `MigrationTest` checks each step keeps the scans.
  Debug builds carry the schemas as assets so Robolectric can read them.
- Room DAO tests run on the JVM with Robolectric and an in-memory database.
  The first run downloads Robolectric's Android jar (about 300 MB) into the Gradle cache.
- Modes change on a long press only, so a wet hand can't change mode by brushing a button.
- `ModeState` holds the tagging mode (`TagMode`) and remembers it across restarts. Mode colours are blue (in),
  orange (out) and purple (collect): no red-green pair, and the banner always says the mode in words (REQ-TAG-01).
- `ScanFeedback` gives the sound and vibration for a tap (REQ-TAG-02): `ok()` or `problem()`.
- NFC behaviour is checked by hand on a real phone: record the phone model and result on the Deck card.
