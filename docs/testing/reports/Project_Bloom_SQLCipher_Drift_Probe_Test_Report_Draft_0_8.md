# Project Bloom — Android Drift + SQLCipher Probe Report

**Draft:** 0.8 interim engineering gate  
**Date:** 28 December 2026  
**Result:** Static/source-fixture checks pass; native Flutter/Android execution is blocked by the preparation environment.

## Toolchain research

The candidate is pinned to Flutter 3.50.4 / Dart 3.14.4, Drift 2.36.0, sqlite3 3.9.4 with `source: sqlcipher4`, flutter_secure_storage 11.2.0, and path_provider 2.1.6. Flutter 3.50 requires AGP 9.1.1+, Gradle 9.3.1+ and Java 17+. Android minSdk is 24. The sqlite3 build-hook documentation confirms SQLCipher 4 support and explicitly warns that native asset loading may silently fall back to system SQLite; therefore the probe rejects missing `cipher_version`.

## Changes in source

1. `PRAGMA cipher_version` must exist and start with major version `4.` before database schema access.
2. `PRAGMA key` is set before querying `sqlite_master`.
3. After successful authentication, the executor reads back and requires `foreign_keys=1`, `journal_mode=wal` and `synchronous=2` (`FULL`).
4. The Android workflow uses Flutter 3.50.4, generates the Android host template, applies minSdk and backup rules, generates Drift code, analyzes/tests, runs API 35 x86_64 emulator integration, and builds release APKs.
5. A local `tool/verify_local.sh` command provides equivalent steps for a developer workstation.

## Executed tests

| Suite | Result | Meaning |
|---|---:|---|
| Drift/source contract | 18/18 PASS | Static source-text contracts only |
| Android helper fixtures | 5/5 PASS | Temporary Gradle/Manifest/XML fixture tests |
| Backup/restore/rotation harness | 14/14 PASS | Python crypto/filesystem surrogate; 32 crash checkpoints |
| SQL DDL/domain suite | 14/14 PASS | Ordinary SQLite DDL and domain regression tests |
| 2.5 reference migration | 17/17 PASS | Logical reference fixture, not actual Drift schema |

## Not run

No Flutter/Dart/adb/Android SDK/Gradle executable is installed here. Java 21 is present. DNS resolution from the container fails, preventing SDK/package download. Therefore these commands have **not** been run: `flutter pub get`, `build_runner`, `dart format`, `flutter analyze`, `flutter test`, Android emulator integration, release APK build, SQLCipher PRAGMA runtime, APK native-asset inspection, SQLCipher `ATTACH/sqlcipher_export`, Android Keystore, and force-stop/reboot tests. No `pubspec.lock` was generated.

## Gate decision

`DBENC-001 = DEVICE_VALIDATION_REQUIRED`. The source and CI harness are ready for a developer/hosted runner, but this report does not claim a compiled APK or actual Android SQLCipher test result.
