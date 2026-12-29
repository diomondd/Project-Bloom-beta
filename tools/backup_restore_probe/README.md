# Project Bloom — Portable backup / restore / key rotation probe

**Status: protocol and filesystem state-machine test harness. Not a SQLCipher/Android implementation.**

## Run

Python 3.11+ with `cryptography` and `argon2-cffi`:

```bash
python -m pip install -r requirements.txt
PYTHONPATH=. python -m unittest discover -s tests -v
```

## What the tests execute

- Argon2id password KDF, HKDF-SHA256 domain separation, outer AES-256-GCM authentication and an independent inner-key encryption boundary.
- Authenticated `restore_journal.json` (HMAC-SHA256), durable write (`flush` + file `fsync` + `os.replace` + directory `fsync`).
- Device A → B backup roundtrip where A and B have different local key bytes. The destination database must authenticate only under B's key.
- In-memory SQLite snapshot, `integrity_check`, `foreign_key_check`, small domain invariants, committed-WAL snapshot behaviour.
- Restore swap state machine: main → rollback, stage → main, re-open/verify, rollback on failure, idempotent startup recovery.
- DB-key rotation state machine: create/reuse new key, stage under new key, swap, verify, durable active-key switch, only then retire old key.
- Fault injection after every durable protocol checkpoint, plus tampered journal, wrong password, damaged AEAD tag, invalid stage, sidecar and ambiguous file-state checks.

## Critical boundary: test surrogate

The harness deliberately uses AES-GCM envelopes as a **test surrogate** for both:

1. the inner backup SQLCipher database file; and
2. the local SQLCipher database file.

SQLite data is serialized from an in-memory SQLite connection. The harness does **not** link or execute SQLCipher, Drift, `ATTACH`, `sqlcipher_export`, SQLCipher `PRAGMA rekey`, Flutter, Android Keystore or `flutter_secure_storage`. `TestKeyring` writes mock key material as base64 in a temporary JSON file and is not secure storage. It only lets the tests exercise key IDs, active-pointer switching, idempotency, and deletion ordering.

The harness is useful evidence for the **crypto envelope, metadata authentication, file transition/recovery logic, and test fixtures**, but does not prove SQLCipher file-format compatibility, native asset loading, real Android durability, Keystore semantics, or no-plaintext guarantees of the final production adapter.

## Production mapping required

- Local SQLCipher DB is opened using its local key.
- Export a backup-specific SQLCipher DB with `ATTACH DATABASE ... KEY "x'<raw-256-bit-key-hex>'"` and `SELECT sqlcipher_export('backup_db')`.
- Set target `user_version` explicitly; SQLCipher documents that `sqlcipher_export` does not copy it.
- Wrap the encrypted SQLCipher file bytes in outer AES-256-GCM. Header is AAD. Inner/outer keys use independent HKDF salts and context strings derived from the password KDF master.
- On restore, authenticate the outer container, open the still-encrypted inner SQLCipher database with its backup key, validate, then `sqlcipher_export` into staging under the receiver's local key.
- Key rotation uses staging export + crash-safe swap. Old key deletion is permitted only after new main reopens and passes schema/integrity/FK/domain checks and `activeKeyId` is durably switched.

## Candidate KDF parameters

The harness uses Argon2id `t=3`, `m=65536 KiB`, `p=4`, 16-byte salt, 32-byte output. This matches the lower-memory recommendation in RFC 9106; final parameters and hard bounds remain subject to Android device performance/memory testing and a separate ADR.
