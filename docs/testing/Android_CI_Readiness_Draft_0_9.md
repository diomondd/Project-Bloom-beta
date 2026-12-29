# Project Bloom — Android CI readiness handoff (Draft 0.9)

Date: 29 December 2026

## Current hosted CI snapshot

GitHub Actions run #13 for commit `30ff831dff22b3026e30978fb4e00b4a6868035d`:

- `python-reference-tests`: **success**.
- `analyze-unit-and-build`: **success** — Flutter project bootstrap, Drift code generation, formatting, analyze, unit tests and release APK builds all completed.
- `android-emulator-integration`: **in progress** when checked; the SQLCipher Android emulator test had started, but no final conclusion is recorded here.

Run: https://github.com/diomondd/Project-Bloom-beta/actions/runs/52484901245

This hosted run validates the existing Android storage-probe baseline only. It predates TIME-001 Draft 0.5 and does not validate the new evidence schema, TimeGuard state machine, Android time broadcasts, BOOT_COUNT continuity, Keystore HMAC or cross-store crash recovery.

## Local reference evidence for Draft 0.9

| Check | Result |
|---|---:|
| TIME-001 temporal evidence/reward decisions | 11/11 PASS |
| SQL DDL + economy/domain/purge | 14/14 PASS |
| 2.5 logical reference migration | 17/17 PASS |
| Draft 0.5 DDL smoke | 34 tables / 112 indexes / 189 triggers; integrity/FK clean |

These checks run on ordinary SQLite and a logical migration fixture. They are not Android/SQLCipher acceptance tests.

## Required Android validation

1. Apply `TIME-001_Draft_0_2.patch` to the current branch and rerun CI; verify the new Python test suite is included in `python-reference-tests`.
2. Implement the native Kotlin TimeGuard sample/storage service and Dart transaction coordinator.
3. Run actual Drift + SQLCipher 4 against Draft 0.5, including wrong-key, reopen, migration and trigger tests.
4. Verify `Settings.Global.BOOT_COUNT` read behavior on API 24+ and representative OEMs; verify `elapsedRealtime()` across deep sleep, process death and reboot.
5. Verify manifest `ACTION_TIME_CHANGED`/`ACTION_TIMEZONE_CHANGED` receiver behavior and startup/foreground checks.
6. Fault-inject AtomicFile/HMAC and SQL transaction failures; verify no partial completion/reward transaction.
7. Run restore, key-rotation, migration and purge crash matrix on target Android devices.
8. Select numerical anomaly/recovery thresholds only after real-device measurements; Draft 0.9 deliberately leaves them open.

`DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`; TIME-001 remains `ANDROID_DEVICE_VALIDATION_REQUIRED`.

### TIME-001 native Android probe follow-up

- Kotlin engine, authenticated file-store, runtime, broadcast receiver and MethodChannel source templates are included in `apps/android_storage_probe/tool/android_templates/` and installed by `prepare_android_project.py`.
- CI now runs `cd android && ./gradlew :app:testDebugUnitTest` after Android project generation.
- This check is not yet a production integration: the probe passes a synthetic `databaseGeneration`, and the main application `DatabaseMetadata` / restore journal / RewardEngine are not present in the repository as a runnable consumer application.
- Before production use, connect `setDatabaseContext` to verified database/journal metadata, execute restore/key-rotation crash tests, test Android Keystore key invalidation and AtomicFile recovery on supported devices, and finalize thresholds from measurements.
