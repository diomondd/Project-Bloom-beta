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

The recorded Draft 0.10 local evidence covers Python backup/restore surrogate tests, ordinary-SQLite DDL/domain and TIME-001 tests, logical 2.5-to-2.6 reference migration, Kotlin/JVM TimeGuard tests, source contracts and Android bootstrap fixtures. An Android-native TimeGuard prototype and Keystore/AtomicFile instrumentation tests are included. This does **not** establish physical-device behavior, crash/reboot durability, production backup/restore safety, or that every DBENC/TIME hardware case has been tested.

Hosted CI on commit `81b9a3973c64ce86379be409ff29710dfc5b74ab` (`ci/fix-bootstrap`, 2026-12-30) completed successfully in both the `pull_request` run [52676916693](https://github.com/diomondd/Project-Bloom-beta/actions/runs/52676916693) and the `push` run [52676911525](https://github.com/diomondd/Project-Bloom-beta/actions/runs/52676911525). On the GitHub-hosted Ubuntu 26.04 image (`20261214.36.1`, runner image provisioner `20261207.648`), with Temurin Java 17.0.21+2, Flutter 3.50.4 and Dart 3.14.4:

- `python-reference-tests`: TIME-001 13/13, economy/domain 14/14, logical 2.5-to-2.6 migration 20/20.
- `analyze-unit-and-build`: source contracts and Android project preparation fixtures, `:app:testDebugUnitTest` (BUILD SUCCESSFUL), Flutter analyze with no issues, 4 Flutter unit tests, and release APK build for configured ABIs.
- `android-emulator-integration`: the KVM enablement step succeeded (`/dev/kvm` was `crw-rw-rw-`); the pinned emulator runner `a421e43855164a8197daf9d8d40fe71c6996bb0d` reported `disable Linux hardware acceleration: false` and launched Android emulator 37.3.10.0 without `-accel off`. The API 35 emulator booted in 31,541 ms (PR run) / 30,949 ms (push run). `connectedDebugAndroidTest` ran and finished 6 tests with BUILD SUCCESSFUL; the Flutter SQLCipher/TimeGuard integration task passed 2 tests.

These hosted results prove the probe's current CI path, including a real hardware-accelerated emulator run of the Keystore/AtomicFile instrumentation and the Flutter SQLCipher/TimeGuard integration tests on that image. They do not prove physical-device behavior, reboot/force-stop/power-loss durability, BOOT_COUNT OEM semantics, production backup/restore safety, or results for other commits and branches. `DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`; TIME-001 remains `ANDROID_DEVICE_VALIDATION_REQUIRED`.
