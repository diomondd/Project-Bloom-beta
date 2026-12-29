#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 tool/verify_source_contract.py
python3 tool/test_prepare_android_project.py
command -v flutter >/dev/null || { echo "Flutter SDK is required for the compile/runtime stages." >&2; exit 2; }
flutter create --platforms=android --org com.projectbloom --project-name project_bloom_storage_probe .
if [[ -f test/widget_test.dart ]] \
  && grep -qF "package:material_ui/material_ui.dart" test/widget_test.dart \
  && grep -q "MyApp" test/widget_test.dart \
  && grep -q "Icons\." test/widget_test.dart; then
  rm test/widget_test.dart
fi
python3 tool/prepare_android_project.py
flutter pub get
dart run build_runner build
dart format lib test integration_test
flutter analyze --fatal-infos
flutter test
if [[ -n "${ANDROID_DEVICE_ID:-}" ]]; then
  flutter test integration_test/sqlcipher_drift_smoke_test.dart -d "$ANDROID_DEVICE_ID"
else
  echo "ANDROID_DEVICE_ID is unset; skipping device integration test."
fi
flutter build apk --release --split-per-abi
