# Project Bloom — Backup / Restore / Key Rotation Test Report

**Draft:** 0.7 interim engineering gate  
**Date:** 28 December 2026  
**Result:** PASS for the protocol/filesystem harness; SQLCipher/Android gates remain open.

## Test run

Command:

```bash
PYTHONPATH=. python -m unittest discover -s tests -v
```

Result:

- 14 test methods — all passed.
- 14 restore crash-injection checkpoints — all recovered to an authenticated old or new database.
- 18 key-rotation crash-injection checkpoints — all recovered to an authenticated database with a consistent active key.
- 32 fault-injection checkpoints in total.

The crash matrix injects a process stop after durable journal states, key store writes, staging writes/renames, both database renames, validation, active-key pointer switch, old-key removal and cleanup. Recovery is executed using a newly constructed service instance (simulated process restart).

## Covered behaviours

| Area | Verification |
|---|---|
| Backup KDF | Argon2id candidate; out-of-bounds memory/time/parallelism rejected before KDF execution |
| Key derivation | Separate HKDF-SHA256 contexts and salts for outer container and inner DB key |
| Container authentication | AES-256-GCM; wrong password and modified ciphertext fail authentication |
| Header | Magic/version/length/format/KDF bounds checked; header authenticated as AAD |
| Portability | Device A backup restored on B with different local key bytes; B opens under B key, A key fails authentication |
| Plaintext handling | Test payload stays in memory; backup bytes do not contain SQLite header or fixture profile marker |
| WAL snapshot | SQLite backup API captures last committed transaction while source WAL sidecar is non-empty |
| Restore swap | Staging → main swap, generation/restoreId verification, rollback on failed authentication |
| Journal | HMAC-SHA256 authentication; tampered journal stops recovery without deleting files |
| Sidecar safety | Non-empty `-wal` sidecar blocks file swap |
| Ambiguous state | main+rollback unexpected combination is fail-closed; evidence is preserved |
| Key rotation | New key created/reused before stage; active pointer changes only after new main verification; old key deletion follows durable pointer switch |
| Rotation rollback | Failed new DB authentication restores old main and retains old key; unused new key is deleted only after old main verifies |
| Active key guard | Active DB key cannot be deleted |

## Crash recovery outcome

For each injected point, after restart one of two outcomes is accepted:

1. **Before `staging_ready`:** staging is discarded; original main and old active key remain unchanged.
2. **At/after `staging_ready`:** the validated new stage is installed and verified; recovery completes swap. During key rotation, the active pointer is updated after verification and old key deletion is retried idempotently if the process stopped after deletion but before journal advancement.

If journal authentication fails or file combinations are ambiguous, the system does not guess. It preserves main, rollback, staging and journal artifacts and blocks automatic opening/recovery.

## Test implementation boundary

This harness uses real Python `cryptography` AES-256-GCM, `argon2-cffi` Argon2id, HKDF-SHA256, filesystem `fsync`/`os.replace`, and SQLite in-memory serialization. It intentionally uses AES-GCM encrypted-file wrappers as a **test surrogate** for SQLCipher-encrypted local DB and inner backup DB files.

It does not execute:

- SQLCipher native library or `cipher_version`;
- SQLCipher `ATTACH`, `sqlcipher_export`, `PRAGMA rekey`;
- Drift database executor or migrations;
- Flutter/Dart code;
- Android Keystore / `flutter_secure_storage`;
- Android `AtomicFile`, SAF, actual force-stop/reboot or device storage power-loss semantics.

`TestKeyring` stores mock key bytes in a JSON file in isolated temporary test directories. It is not production secure storage. Therefore these PASS results must not be interpreted as production cryptographic or Android security certification.

## Required next gate

Run the same cases against the actual Flutter + Drift + SQLCipher 4 Android build, using `sqlcipher_export` with different keys. Inspect resulting files after removing the outer AES-GCM layer to confirm the inner file remains SQLCipher ciphertext, verify `cipher_version`, and repeat crash injection on a real device/emulator after every file rename/fsync/key-store operation. Benchmark Argon2id on the minimum supported device before locking KDF parameters.
