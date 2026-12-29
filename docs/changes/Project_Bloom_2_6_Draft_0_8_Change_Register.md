# Project Bloom 2.6 Draft 0.8 — Change Register

**Status:** interim engineering package; not a release candidate.
**Base:** Draft 0.7.
**Scope:** harden the Android Drift + SQLCipher source probe and add a reproducible hosted CI gate. Physical SQL DDL remains unchanged.

## Changes

| ID | Change | Evidence | Status |
|---|---|---|---|
| DBENC-002 | Require SQLCipher major version 4 at runtime | Source setup checks `PRAGMA cipher_version` and rejects non-4.x before schema reads | Static source contract PASS; runtime open untested |
| DBENC-003 | Verify connection security PRAGMAs after setup | Read-back checks require `foreign_keys=1`, `journal_mode=wal`, `synchronous=2` | Static source contract PASS; native execution untested |
| ANDROID-CI-001 | Add pinned Flutter 3.50.4 CI workflow | Bootstrap Android host, run Dart generation/analyze/tests, API 35 x86_64 emulator integration test, release APK artifacts | First hosted run: Python reference job PASS; Flutter analysis failed before test/build/emulator |
| ANDROID-CI-002 | Add local verification runner | `tool/verify_local.sh` runs static checks, bootstrap, codegen, tests, integration when device ID is supplied and release build | Script available; hosted run found bootstrap/template mismatch |
| ANDROID-CI-003 | Correct Flutter 3.50 bootstrap imports, lint package and generated test handling | Add standalone `material_ui`, `flutter_lints`, tracked analyzer config, and remove only the generated counter-app test | Patch prepared; hosted re-run pending |
| ANDROID-CI-004 | Preserve dependency resolution evidence | Upload CI-generated `pubspec.lock` as a workflow artifact | Patch prepared; hosted re-run pending |
| TOOLCHAIN-001 | Align effective Flutter floor with verified baseline | pubspec Flutter constraint set to `>=3.50.4`; Dart constraint remains `>=3.11.0` | Source updated; lockfile pending real `pub get` |

## Test results recorded before the CI fix

- Static Drift/source contract: **18/18 PASS**.
- Android Gradle/Manifest fixture checks: **5/5 PASS**.
- Backup/restore/key-rotation harness: **14/14 methods PASS**; 14 restore and 18 rotation crash checkpoints.
- SQL DDL/domain regression: **14/14 domain tests PASS**, DDL integrity and FK checks clean.
- 2.5 reference migration: **17/17 tests PASS**, logical reference fixture only.
- First hosted workflow: Python reference tests **PASS**; Flutter `pub get`, Drift code generation and `dart format` **PASS**; `flutter analyze --fatal-infos` **FAIL** due missing `flutter_lints`, deprecated `material.dart` import and generated counter-app test mismatch. Unit tests, APK build and emulator job were skipped.

## Not executed / blockers

No successful post-fix workflow run is recorded yet. No successful Flutter unit-test job, release APK build, Android emulator/physical-device test, SQLCipher runtime check, native asset inspection, Android Keystore validation, or production backup/restore proof is claimed. The CI-generated `pubspec.lock` has not yet been reviewed or committed.

The Python backup/restore harness uses AES-GCM surrogate files and mock keyring; it does not exercise SQLCipher, Drift, Android Keystore or Android filesystem power-loss semantics. No production acceptance is implied.

## Release gate

Run `.github/workflows/android-storage-probe.yml` on the patch branch, review/commit `pubspec.lock`, inspect native assets and notices, and execute integration tests on Android emulator and arm64 device. Keep `DBENC-001 = DEVICE_VALIDATION_REQUIRED` until all critical runtime and backup/export gates pass.
