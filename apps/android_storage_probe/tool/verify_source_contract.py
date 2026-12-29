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

failed = [name for name, passed in checks if not passed]
for name, passed in checks:
    print(('PASS' if passed else 'FAIL') + ': ' + name)
print(f'RESULT: {len(checks)-len(failed)}/{len(checks)} source-contract checks passed')
if failed:
    sys.exit(1)
