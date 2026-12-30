from pathlib import Path
import re
import sys

root = Path(__file__).resolve().parents[1]
checks = []

def check(name, condition):
    checks.append((name, bool(condition)))

pubspec = (root / 'pubspec.yaml').read_text()
executor = (root / 'lib/database/bloom_probe_database.dart').read_text()
keys = (root / 'lib/database/database_key_store.dart').read_text()
integration = (root / 'integration_test/sqlcipher_drift_smoke_test.dart').read_text()
key_tests = (root / 'test/database_key_store_test.dart').read_text()
main_dart = (root / 'lib/main.dart').read_text()
factory = (root / 'lib/database/bloom_database_factory.dart').read_text()
android_prep = (root / 'tool/prepare_android_project.py').read_text()
time_engine = (root / 'tool/android_templates/timeguard/TimeGuardEngine.kt').read_text()
time_store = (root / 'tool/android_templates/timeguard/TimeGuardStateStore.kt').read_text()
time_runtime = (root / 'tool/android_templates/timeguard/TimeGuardRuntime.kt').read_text()
time_receiver = (root / 'tool/android_templates/timeguard/TimeSetReceiver.kt').read_text()
main_activity_template = (root / 'tool/android_templates/MainActivity.kt').read_text()
time_bridge = (root / 'lib/timeguard/time_guard_bridge.dart').read_text()
time_test = (root / 'tool/android_templates/tests/TimeGuardEngineTest.kt').read_text()
time_android_test = (root / 'tool/android_templates/android_tests/TimeGuardStateStoreInstrumentedTest.kt').read_text()
workflow = (root.parents[1] / '.github/workflows/android-storage-probe.yml').read_text()
local_runner = (root / 'tool/verify_local.sh').read_text()

check('Drift exact pin 2.36.0', bool(re.search(r'^  drift: 2\.36\.0$', pubspec, re.M)))
check('sqlite3 exact pin 3.9.4', bool(re.search(r'^  sqlite3: 3\.9\.4$', pubspec, re.M)))
check('SQLCipher 4 hook configured', bool(re.search(r'^      source: sqlcipher4$', pubspec, re.M)))
check('SQLCipher cipher runtime guard exists', 'PRAGMA cipher_version' in executor)
check('SQLCipher runtime explicitly enforces major version 4', "RegExp(r'^4\\.')" in executor and 'Expected SQLCipher 4.x' in executor)
check('foreign keys/WAL/FULL synchronous are verified after setup', all(token in executor for token in ['PRAGMA foreign_keys', 'PRAGMA journal_mode', 'PRAGMA synchronous']))
check('key is set before sqlite_master validation', executor.index('PRAGMA key') < executor.index('SELECT count(*) FROM sqlite_master'))
check('foreign keys and WAL are enabled', 'PRAGMA foreign_keys = ON' in executor and 'PRAGMA journal_mode = WAL' in executor)
check('missing-key fail-closed logic exists', 'Refusing to create a new key' in keys)
check('database key is 32 bytes / 64 hex chars', "List<int>.generate(32" in keys and "RegExp(r'^[0-9a-f]{64}$')" in keys)
check('wrong-key runtime test exists', 'wrong key' in integration.lower() and 'wrongKey' in integration)
check('ciphertext header assertion exists', "startsWith('SQLite format 3')" in integration)
check('key policy unit tests cover new/missing/malformed/WAL cases', all(term in key_tests for term in ['creates and verifies', 'DB/WAL exists', 'malformed stored key', 'WAL sidecar']))
check('smoke UI imports the generated Drift companion type', "import 'database/bloom_probe_database.dart';" in main_dart)
check('failed authenticated open closes executor and preserves original error', 'await database.close()' in factory and 'Error.throwWithStackTrace(error, stackTrace)' in factory)
check('database factory clears failed Future to permit safe retry', 'if (identical(_opening, attempt)) _opening = null' in factory)
check('Android bootstrap pins minSdk to 24 and disables legacy backup', 'minSdkVersion 24' in android_prep and 'android:allowBackup' in android_prep and 'false' in android_prep)
check('Android 12+ cloud and device-transfer exclusions cover app and device-protected stores', all(domain in android_prep for domain in ['cloud-backup', 'device-transfer', 'device_root', 'device_file', 'device_database', 'device_sharedpref']))

check('TimeGuard defines all five trust states and priority-safe integrity lock', all(state in time_engine for state in ['TRUSTED', 'TIME_ANOMALY', 'BOOT_UNVERIFIED', 'RESTORE_UNVERIFIED', 'INTEGRITY_LOCKED']))
check('TimeGuard uses monotonic expected UTC and preserves anchor during same-boot anomaly', 'TRUSTED_MONOTONIC_CHAIN' in time_engine and 'Preserve lastTrusted' in time_engine and 'safeSubtract' in time_engine)
check('TimeGuard requires full observation after reboot/restore and avoids retroactive calendar awards', 'observationDurationMs' in time_engine and 'Do not retroactively grant calendar rewards' in time_engine)
check('TimeGuard uses BOOT_COUNT, elapsedRealtime and optional network clock only as diagnostic', all(token in time_runtime for token in ['Settings.Global.BOOT_COUNT', 'SystemClock.elapsedRealtime()', 'currentNetworkTimeClock']))
check('TimeGuard state is stored in noBackupFilesDir with AtomicFile and directory fsync', all(token in time_store for token in ['noBackupFilesDir', 'AtomicFile', 'Os.fsync', 'time_state.json']))
check('TimeGuard HMAC key is generated in Android Keystore and compared in constant time', all(token in time_store for token in ['AndroidKeyStore', 'HmacSHA256', 'MessageDigest.isEqual']))
check('Missing Keystore key with an existing time state fails closed', 'hmac_key_missing_for_existing_state' in time_store and 'createIfMissing = false' in time_store)
check('Missing state file with an existing HMAC key fails closed', 'time_state_missing_for_existing_hmac_key' in time_store and 'getMacKey(createIfMissing = false)' in time_store)
check('Unknown boot identity does not create an invalid observation', 'sample.bootCount?.let { observation(sample, \"initial_boot\") }' in time_engine and 'missingBootCountDoesNotPersistAnInvalidObservation' in time_test)
check('Stable same-boot sampling does not mutate persisted state', 'current.state == TrustState.TRUSTED) current' in time_engine and 'steadyTrustedSamplingDoesNotMutateDurableState' in time_test)
check('Event sample returns the current timezone even when durable state is unchanged', 'currentSample = sample' in time_engine and 'liveSampleCarriesTravelTimezoneWithoutMutatingTrustedState' in time_test and 'currentSample?.timezoneId' in main_activity_template)
check('Resolved timezone offset is calculated at resolved UTC, not observed wall time', 'getOffset(it) / 1000' in time_engine and 'resolvedUtcOffsetSeconds' in main_activity_template and 'resolvedUtcOffsetSeconds' in time_bridge)
check('Native Android Gradle unit tests are wired into CI and local pipeline', ':app:testDebugUnitTest' in workflow and ':app:testDebugUnitTest' in local_runner)
check('Android CI runs Keystore/AtomicFile instrumentation tests on emulator', ':app:connectedDebugAndroidTest' in workflow and 'AndroidJUnitRunner' in android_prep)
check('TIME-001 SQL temporal/reward tests are included in hosted Python CI', 'python tests/reference/test_time001.py' in workflow)
emulator_pin = 'uses: reactivecircus/android-emulator-runner@a421e43855164a8197daf9d8d40fe71c6996bb0d'
emulator_block = workflow[workflow.find(emulator_pin):] if emulator_pin in workflow else ''
kvm_step = workflow.find('name: Enable KVM acceleration for Android emulator')
check('Android instrumentation test runs inside the pinned emulator action after KVM enablement with stable absolute paths', emulator_block != '' and 0 <= kvm_step < workflow.find(emulator_pin) and 'sudo udevadm trigger --name-match=kvm' in workflow and 'cd \"$GITHUB_WORKSPACE/apps/android_storage_probe/android\"' in emulator_block and 'cd \"$GITHUB_WORKSPACE/apps/android_storage_probe\"' in emulator_block and emulator_block.find('connectedDebugAndroidTest') < emulator_block.find('flutter test integration_test/sqlcipher_drift_smoke_test.dart'))
check('Keystore and AtomicFile instrumentation tests cover HMAC, missing key/state and backup recovery', all(token in time_android_test for token in ['modifiedStatePayloadFailsHmacVerification', 'missingStateFileWithExistingKeystoreKeyFailsClosed', 'existingStateWithoutItsKeystoreKeyFailsClosed', 'atomicFileRestoresLastCommittedBackupBeforeReading']))
check('TimeGuard runtime DB-context transitions delegate to the pure tested engine', 'TimeGuardEngine.applyDatabaseContext' in time_runtime and 'restoreIntoFreshInstallationStartsRestoreObservation' in time_test)
check('Manifest receiver is installed for documented system time and timezone broadcasts', all(token in android_prep for token in ['TIME_SET', 'TIMEZONE_CHANGED', '.timeguard.TimeSetReceiver']) and 'TIMEZONE_OFFSET_CHANGED' not in android_prep)
check('Foreground receiver includes TIME_TICK and API 37 timezone-offset updates, then unregisters on pause', 'Intent.ACTION_TIME_TICK' in main_activity_template and 'TIMEZONE_OFFSET_CHANGED' in main_activity_template and 'unregisterReceiver(receiver)' in main_activity_template)
check('Platform channel exposes sample, DB context and integrity lock', all(token in main_activity_template for token in ['"sample"', '"setDatabaseContext"', '"lockIntegrity"']))
check('Dart bridge is integrated in the probe app and Android integration test', 'TimeGuardBridge().sample()' in main_dart and 'TimeGuardBridge' in integration)
check('Kotlin unit tests cover reboot, anomaly recovery, lock, no-backfill and boot-count loss', all(token in time_test for token in ['rebootDuringAnomaly', 'anomalyRecoveryRequiresFullStableWindow', 'integrityLockBlocksAllRewardClasses', 'initialBootRequiresObservation', 'missingBootCountDoesNotPersistAnInvalidObservation']))
check('TimeGuard emits SQL schema evidence-quality values and keeps boot-stability assumption distinct', all(token in time_engine for token in ['TRUSTED_ANCHOR_CHAIN', 'BOOT_STABILITY_ASSUMED', 'UNVERIFIED_BOOT', 'UNVERIFIED_RESTORE', 'UNVERIFIED_INTEGRITY']))
check('A later wall anomaly retains the root anchor evidence quality instead of upgrading assumed UTC', 'expectedUtc, anchor.quality, offset' in time_engine and 'laterWallClockAnomalyDoesNotUpgradeAssumedRootToTrustedAnchorChain' in time_test)
check('TimeGuard evidence includes deterministic boot session and trusted-anchor revision', all(token in main_activity_template for token in ['bootSessionId', 'anchorRevision']) and all(token in time_bridge for token in ['bootSessionId', 'anchorRevision']))
check('Restore into a fresh installation starts RESTORE_UNVERIFIED; key rotation preserves anchor', all(token in time_engine for token in ['database_operation_without_prior_binding', 'verified_restore_requires_new_time_observation']) and all(token in time_test for token in ['restoreIntoFreshInstallationStartsRestoreObservation', 'keyRotationPreservesTrustedAnchorButUnexpectedGenerationLocks']))
check('Android integration test checks restore state persistence and calendar reward hold', all(token in integration for token in ['probe-restored-generation-', 'RESTORE_UNVERIFIED', 'canGrantCalendarRewards']))

failed = [name for name, passed in checks if not passed]
for name, passed in checks:
    print(('PASS' if passed else 'FAIL') + ': ' + name)
print(f'RESULT: {len(checks)-len(failed)}/{len(checks)} source-contract checks passed')
if failed:
    sys.exit(1)
