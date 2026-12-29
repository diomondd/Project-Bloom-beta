# Project Bloom

**Project Bloom 2.6 — Draft 0.8** is an interim product and engineering baseline for an Android-first habit, goals and wellbeing app with a virtual companion. It is not a release candidate and the repository does not yet contain the complete consumer application.

## Current repository contents

- `docs/spec/` — consolidated product and technical specification.
- `docs/changes/` — Draft 0.8 change register.
- `database/schema/` — SQLite schema 2.6 Draft 0.4.
- `database/migrations/2.5_to_2.6/` — mapping matrix and logical reference migration harness.
- `apps/android_storage_probe/` — isolated Flutter + Drift + SQLCipher 4 storage probe. This is not yet the main UI application.
- `tools/backup_restore_probe/` — Python protocol/filesystem harness for backup, restore and local-key-rotation recovery. AES-GCM is a deliberate SQLCipher surrogate in these tests.
- `tests/reference/` — SQL DDL and economy/domain regression checks.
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

The recorded Draft 0.8 local evidence covers static source checks, Android helper fixtures, Python backup/restore surrogate tests, ordinary-SQLite DDL/domain tests and a logical 2.5-to-2.6 reference migration fixture. It does **not** establish a successful Flutter compile, SQLCipher native-asset load, Android Keystore behavior, APK build, emulator/device integration result, or production backup/restore safety. `DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`.

The first hosted Actions run is the next validation gate. Review the generated `pubspec.lock`, Gradle/plugin versions, analyzer output, APK artifacts and emulator logs before treating the storage stack as verified.
