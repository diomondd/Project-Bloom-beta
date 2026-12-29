# Project Bloom — Android CI readiness handoff (Draft 0.8)

Date: 2026-12-28

## Status

The Android SQLCipher/Drift probe source and a GitHub Actions workflow are prepared.
The workflow has NOT been executed on GitHub. No APK, AAB, Android emulator result,
or compiled Dart result is claimed.

## Checks executed locally

| Check | Result |
|---|---:|
| SQLCipher/Drift source-contract checks | 18/18 PASS |
| Android backup-preparation fixtures | 5/5 PASS |
| Backup/restore/key-rotation Python surrogate | 14/14 PASS |
| SQL DDL/domain regression suite | 14/14 PASS |
| 2.5 reference-fixture migration suite | 17/17 PASS |
| GitHub Actions YAML parse + expected jobs | PASS |

Total local assertions represented by these suites: 68, plus workflow structure validation.
The Python backup/restore and migration suites are reference/surrogate tests, not Android
runtime tests. The SQL DDL suite uses Python sqlite3, not SQLCipher.

## Android workflow

Workflow file:
`.github/workflows/android-storage-probe.yml`

Jobs:
1. `analyze-unit-and-build`
   - Flutter 3.50.4 / Java 17
   - Android host bootstrap
   - backup hardening
   - pub get + Drift code generation
   - dart format + flutter analyze
   - unit tests
   - release APK split by ABI
2. `android-emulator-integration`
   - Android API 35 x86_64 emulator
   - Drift + SQLCipher 4 integration smoke test

## Why the workflow has not run

The current execution environment has Java but no Flutter, Dart, Android SDK, adb, Gradle,
or GitHub CLI. External DNS resolution is unavailable. The GitHub connector is not connected
to a repository in this session.

## Required next action

Connect GitHub in ChatGPT and select the repository where this probe should be committed.
Then run the `Android storage probe` workflow. Review the generated `pubspec.lock`, Gradle
wrapper/plugin versions, analyzer output, APK artifacts, and emulator logs.

## Acceptance criteria for the real Android gate

- `flutter pub get` succeeds and `pubspec.lock` is committed.
- Drift code generation succeeds without warnings/errors.
- `flutter analyze --fatal-infos` succeeds.
- Unit tests pass.
- Release APK builds for configured ABIs.
- Runtime `PRAGMA cipher_version` reports SQLCipher 4.x.
- Correct key opens the database; wrong key is rejected.
- Database header is not the plaintext SQLite header.
- Data persists after close/reopen.
- Android 12+ cloud backup and device-transfer exclusions are present in the generated manifest/resources.
- Emulator integration test passes.

Until these criteria pass, SQLCipher/Drift Android integration remains unverified.
