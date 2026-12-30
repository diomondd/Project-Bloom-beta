# Project Bloom — Drift + SQLCipher 4 storage probe

This is a **prototype source package**, not a production implementation and not a verified Android build. It isolates the encrypted persistence boundary for the next Project Bloom engineering gate.

## Candidate dependency pins

- `material_ui: 1.14.0` — standalone Material widgets for Flutter 3.50.
- `flutter_lints: 6.0.0` — lint configuration used by `analysis_options.yaml`.
- `drift: 2.36.0`
- `sqlite3: 3.9.4`, native asset build hook `source: sqlcipher4`
- `flutter_secure_storage: 11.2.0`
- `path_provider: 2.1.6`
- AndroidX Test stable pins: `core: 1.7.0`, `runner: 1.7.0`, `ext:junit: 1.3.0` (instrumentation only)
- Dart SDK `>=3.11.0`; Flutter `>=3.50.4`; Android minSdk `24`. The verification workflow pins Flutter `3.50.4` (Dart `3.14.4`) for reproducibility. Flutter 3.50 requires AGP 9.1.1+, Gradle 9.3.1+, and Java 17+; the generated 3.50 Android template supplies the current defaults.

The `sqlite3` package exposes a dedicated SQLCipher 4 native build. `sqlcipher_flutter_libs` is intentionally not included. See the accompanying ADR for the current rationale and references.

## Run on a Flutter development machine

The archive intentionally contains the Flutter app sources but not a generated Android Gradle wrapper/project. From this directory, bootstrap Android once and apply the required platform settings:

```bash
flutter create --platforms=android --org com.projectbloom --project-name project_bloom_storage_probe .
python3 tool/prepare_android_project.py
```

The preparation script sets Android `minSdk` to 24, disables legacy Android Auto Backup, and writes explicit Android 12+ cloud-backup/device-transfer exclusions for credential-protected and device-protected app files, database files, and shared preferences (including secure-storage material). The bootstrap step also removes Flutter's generated counter-app `widget_test.dart` only when its template signature is present; project-owned widget tests are preserved. This distinction matters because `allowBackup=false` alone may not block device-to-device transfer on some Android 12+ devices. Review its generated diff before building. This probe expects portable backups to be handled by the app's separate encrypted backup flow, not OS-level file copying.

Or execute the full local pipeline with `./tool/verify_local.sh` (set `ANDROID_DEVICE_ID` to include the emulator/device integration test).

Then run:

```bash
flutter pub get
dart run build_runner build
(cd android && ./gradlew :app:testDebugUnitTest)
flutter analyze --fatal-infos
flutter test
(cd android && ./gradlew :app:connectedDebugAndroidTest)
flutter test integration_test/sqlcipher_drift_smoke_test.dart -d <android-device-id>
flutter run -d <android-device-id>
```

The integration test must run on a real Android emulator/device. It checks cipher availability, authenticated open, encrypted file header, persistence after close/reopen, wrong-key rejection, and ability to reopen with the correct key afterward.

## Fail-closed key rules

- A new 256-bit random key is generated only when the DB and its `-wal` / `-shm` sidecars do not contain data.
- The key is stored in `flutter_secure_storage` and verified after write.
- Existing database artifacts without a stored key cause startup failure; a replacement key is never silently generated.
- Missing SQLCipher native asset or wrong key causes open failure. Plain SQLite fallback is not accepted.
- Android Auto Backup is disabled for API 30 and lower; explicit Android 12+ cloud-backup and device-transfer rules exclude credential-protected and device-protected app files, database files, and shared preferences. This avoids restoring encrypted DB files without the originating Android Keystore key.

## What is not verified here

The execution environment used to prepare this source archive has no `flutter`, `dart`, `adb`, or Android SDK executable. The Dart/Flutter sources and integration test have therefore **not** been compiled or run here. `tool/verify_source_contract.py` is a static source-contract check only; it is not a substitute for `flutter analyze`, Dart tests, Android integration tests, release APK/AAB inspection, or crash-injection tests. A GitHub Actions workflow is provided under `.github/workflows/android-storage-probe.yml`; it bootstraps the Android host project, runs Dart checks, starts an Android emulator for the integration test, and creates release APKs. The workflow uploads the generated `pubspec.lock` as an artifact for review and commit. A successful hosted run is still required before any build claim is made.

No real application database, external purge journal, Android Keystore key rotation, WAL/SHM crash matrix, or iOS validation is included. Android project scaffolding and backup hardening are applied by `tool/prepare_android_project.py` after `flutter create` and have not been executed in this environment.
