# ADR-DB-ENC-001 — Drift and encrypted SQLite binding

- **Status:** Candidate selected for prototype; not production-approved.
- **Date:** 2026-12-28
- **Scope:** Android 1.0 storage prototype; preserve SQLCipher as the database cipher family.

## Context

The 2.6 specification requires Drift over an encrypted SQLite database. The earlier implementation assumption referenced `sqlcipher_flutter_libs`; that package is obsolete after the `sqlite3` 3.x transition. The current `sqlite3` package build hooks expose a distinct `source: sqlcipher4` build. The current Drift encryption guide also documents SQLite3MultipleCiphers and notes that old `sqlcipher_flutter_libs` is no longer needed; the lower-level `sqlite3` build-hook documentation explicitly lists SQLCipher as a packaged native asset choice.

## Decision for the prototype

Use:

- Drift `2.36.0` with `NativeDatabase.createInBackground`.
- `sqlite3` `3.9.4` with `hooks.user_defines.sqlite3.source: sqlcipher4`.
- SQLCipher 4 Community Edition native assets supplied by the pinned `sqlite3` build.
- `flutter_secure_storage` `11.2.0` for the app-held random database key.
- `path_provider` `2.1.6` for the app-private database directory.

Do not include `sqlcipher_flutter_libs`. Do not switch the on-device database format to SQLite3MultipleCiphers in this prototype. Revisit only if the SQLCipher4 native asset fails target-device or licensing/security review.

## Database open contract

Android minSdk is set to at least API 24 for the selected secure-storage package.

1. Resolve/create the app-private database directory.
2. Read the existing key from secure storage.
3. If the key is absent, refuse key generation whenever the DB, `-wal`, or `-shm` contains non-empty data.
4. For a genuinely new database, generate 32 random bytes, persist the 64-character hex encoding, then read it back and compare.
5. Create a Drift background executor.
6. Before any schema/table access, verify `PRAGMA cipher_version` is present and reports SQLCipher major version 4.
7. Apply `PRAGMA key` before the first schema read; immediately query `sqlite_master` to authenticate the key.
8. Enable `foreign_keys`, `busy_timeout`, WAL and `synchronous=FULL`.
9. Any missing cipher, absent/malformed key, authentication error, or secure-store error is fail-closed. Never fall back to plaintext SQLite and never replace a lost key automatically.

The key is a high-entropy 256-bit random passphrase represented as 64 lowercase hex characters and passed to SQLCipher's passphrase KDF path. It is not a human password. It is not written into the database, logs, analytics, or backup metadata.

`flutter_secure_storage` 11.0.0 raised Android `minSdk` to API 24. The prototype baseline is Flutter 3.50.4 / Dart 3.14.4; Flutter 3.50 requires AGP 9.1.1+, Gradle 9.3.1+ and Java 17+. Android 12+ D2D exclusions are explicit because `allowBackup=false` alone may not suppress device-to-device migration on some OEM builds.

## Required verification before approval

- Flutter/Dart code generation, `flutter analyze`, unit tests.
- Android debug and release builds for every shipped ABI; inspect APK/AAB for the SQLCipher native asset and OpenSSL dependencies.
- Runtime `cipher_version` verification on device; ensure there is no fallback to system SQLite.
- Create/write/checkpoint/close/reopen with the same key.
- Wrong-key open fails before reads/writes; correct key still opens the same DB afterward.
- Header/ciphertext check is supplemental only; successful authenticated query is the decisive test.
- Kill/reboot during committed write, WAL checkpoint, copy, migration swap, restore and purge; verify DB + sidecars + external journal remain recoverable.
- Verify Android backup exclusions for DB, WAL, SHM and secure key storage on Android 11 and lower and Android 12+ cloud + device-to-device transfer.
- Verify key rotation and purge behavior, including secure-storage key deletion only after durable database state transition.
- Separate iOS SQLCipher build/Keychain test before any iOS release.

## Known caveats

- This source package has not been compiled in the preparation environment because Flutter, Dart and Android SDK tools are unavailable there.
- SQLCipher build binaries and SQLCipher/OpenSSL licensing and notices require a release review.
- The Dart key string cannot be guaranteed to be zeroized from managed memory. Keep its scope short, never log it, and avoid retaining it in application state.
- SQLCipher 3 or older database files, if ever discovered, require explicit compatibility detection and a tested migration; do not infer cipher version from app/document version.
- A missing key with existing DB artifacts is a recovery incident, not a reason to generate a new key.

## References checked 2026-12-28

- Drift encryption guide: https://drift.simonbinder.eu/platforms/encryption/
- Drift native database / background isolate guide: https://drift.simonbinder.eu/platforms/vm/
- sqlite3 package build hook documentation: https://github.com/simolus3/sqlite3.dart/blob/main/sqlite3/doc/hook.md
- sqlite3 3.9.4 changelog: https://pub.dev/packages/sqlite3/changelog
- flutter_secure_storage 11.2.0 and changelog (Android minSdk 24): https://pub.dev/packages/flutter_secure_storage/changelog
- Android 12 backup/device-transfer behavior: https://developer.android.com/about/versions/12/behavior-changes-12
