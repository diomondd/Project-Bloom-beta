# Project Bloom

**Project Bloom 2.6 — Draft 0.10** is an interim product and engineering baseline for an Android-first habit, goals and wellbeing app with a virtual companion. It is not a release candidate and the repository does not yet contain the complete consumer application.

## Current repository contents

- `docs/spec/` — consolidated product and technical specification.
- `docs/changes/` — Draft 0.10 change register.
- `database/schema/` — SQLite schema 2.6 Draft 0.6 (TIME-001 integrated).
- `database/migrations/2.5_to_2.6/` — mapping matrix and logical reference migration harness.
- `apps/android_storage_probe/` — isolated Flutter + Drift + SQLCipher 4 storage probe. This is not yet the main UI application.
- `tools/backup_restore_probe/` — Python protocol/filesystem harness for backup, restore and local-key-rotation recovery. AES-GCM is a deliberate SQLCipher surrogate in these tests.
- `tests/reference/` — SQL DDL, economy/domain and TIME-001 temporal evidence regression checks.
- `.github/workflows/android-storage-probe.yml` — Python and Android storage-probe CI pipeline.

## Product principles captured in the specification

- Android-first, Flutter/Dart, with an architecture intended to support a later iOS release.
- Local-first storage; no mandatory account.
- A supportive companion and reward loop. Missed habits do not cause punishment or loss of earned rewards.
- Idempotent reward grants and purchase operations.
- Device-local habit scheduling. Travel/time-zone changes affect future schedule periods only; already granted daily rewards cannot be granted twice.

## Run the reference checks locally

Python 3.11+ is required. Install the backup-probe dependencies, then run:

```bash
python -m pip install -r tools/backup_restore_probe/requirements.txt
(cd tools/backup_restore_probe && python -m unittest discover -s tests -v)
python tests/reference/test_economy_domain.py
python database/migrations/2.5_to_2.6/migrate_reference.py --test
```

For the Flutter storage probe, see [`apps/android_storage_probe/README.md`](apps/android_storage_probe/README.md).

## Verification status

The recorded Draft 0.10 local evidence covers Python backup/restore surrogate tests, ordinary-SQLite DDL/domain and TIME-001 tests, logical 2.5-to-2.6 reference migration, Kotlin/JVM TimeGuard tests, source contracts and Android bootstrap fixtures. An Android-native TimeGuard prototype and Keystore/AtomicFile instrumentation tests are included, but the instrumentation and emulator tasks have not yet been executed. This does **not** establish SQLCipher/Drift runtime success, Android device security or production backup/restore safety. Hosted Actions run #13 on baseline commit `30ff831` passed Flutter code generation/analyze/unit tests, release APK build and Python reference tests; the Android emulator SQLCipher integration job was still in progress when checked. `DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`; TIME-001 remains `ANDROID_DEVICE_VALIDATION_REQUIRED`.

Run #13: https://github.com/diomondd/Project-Bloom-beta/actions/runs/52484901245. This is the pre-TIME-001 baseline and is not evidence for the current prototype. The next run must execute the newly added TIME-001 Python regression suite, Android unit tests and Keystore/AtomicFile `connectedDebugAndroidTest` inside the provisioned emulator step.
