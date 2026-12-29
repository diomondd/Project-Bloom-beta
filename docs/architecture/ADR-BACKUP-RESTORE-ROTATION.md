# ADR — Portable backup, restore journal and local DB key rotation

- **Project:** Bloom 2.6 / Android 1.0
- **Draft:** 0.7 interim
- **Status:** protocol selected for device prototype; not production-approved
- **Related sections:** specification 42.1–42.5 and 48

## 1. Portable backup format

The file contains an authenticated outer AES-256-GCM container. The encrypted plaintext of that outer layer is not a plaintext SQLite database: it is the already SQLCipher-encrypted inner database file encrypted under an independent backup-derived SQLCipher key.

Password processing:

1. Generate a random 128-bit Argon2id salt.
2. Derive a 256-bit master key with Argon2id.
3. Use HKDF-SHA256 with independent random salts and fixed purpose strings to derive:
   - outer AES-256-GCM key;
   - inner SQLCipher database key.
4. Store KDF parameters, salts, nonces, format/app/schema versions and ciphertext length in a small canonical header. Authenticate `magic || header_length || header` as GCM AAD.
5. Never include a password, key material, profile identifier, display name, diary data or other PII in the header.

Candidate KDF values for the prototype: Argon2id `t=3`, `m=65536 KiB`, `p=4`, 16-byte salt, 32-byte output. These align with the lower-memory recommendation in RFC 9106; final values require performance/memory testing on the minimum Android device. The Python harness currently bounds `t=2..6`, `m=65536..262144 KiB`, `p=1..4`, header to 4096 bytes and test payload to 256 MiB. Those are harness limits, not release format limits.

## 2. SQLCipher export mapping

Export source local DB (main) is already open under its local key. Generate a backup key as raw 32-byte material and encode it only as hex for the SQLCipher key literal.

```sql
ATTACH DATABASE '/app-private/tmp/portable-inner.db'
  AS portable
  KEY "x'<64-lowercase-hex-characters>'";

SELECT sqlcipher_export('portable');
PRAGMA portable.user_version = 26;
DETACH DATABASE portable;
```

The actual binding must validate the exact SQLCipher syntax and parameter handling. The target file remains SQLCipher ciphertext. Do not copy the original `main.db` bytes: those are encrypted under the source device's local key and are not portable.

SQLCipher documents `sqlcipher_export()` as copying the schema and data to the attached DB; it does not transfer `user_version`, so that pragma is set explicitly after export. The API also supports raw-key literals and `PRAGMA rekey`; in-place rekey is not the selected crash-safe workflow.

## 3. Restore on device B

1. Validate container magic/version/size/header and KDF bounds before Argon2id.
2. Authenticate and decrypt the outer AES-GCM layer. The result remains an encrypted SQLCipher DB under the backup key.
3. Open and validate the inner SQLCipher DB using the backup key.
4. If needed, migrate only in staging. Validate `cipher_version`, `user_version`, `integrity_check`, `foreign_key_check`, and domain invariants.
5. Create a fresh local SQLCipher staging database encrypted under device B's local key using a second `sqlcipher_export`.
6. Write a new `restoreId` and `databaseGeneration`, set `user_version`, close all connections, check sidecars, then begin file swap.
7. Complete swap only after the new main is re-opened with B's local key and passes checks. The old device's local key is neither included nor needed.

Plaintext SQLite files are not written to persistent storage. The inner SQLCipher ciphertext may be materialized as a temporary encrypted file in app-private storage if streaming SQLCipher API does not support a file descriptor. Secure deletion on flash is not promised.

## 4. Restore/key-rotation journal

The current probe uses one external `restore_journal.json` for mutually exclusive `restore` and `key_rotation` operations. Its payload is HMAC-SHA256 authenticated with an installation-scoped MAC key held outside the database. Atomic update: write temporary file, flush, `fsync` the file, rename, then `fsync` the directory. All file operations are serialized by an app-level operation lock; Android `AtomicFile` alone does not provide locking.

The state values and recovery behavior are in specification 42.2 / 48.2. The core rule is: do not discard rollback or the journal until the replacement DB has authenticated and all checks have passed. Ambiguous filesystem combinations or journal authentication failure are fail-closed and preserve all artifacts.

## 5. Local key rotation

1. Write durable journal intent with old/new key IDs and expected target generation.
2. Create new key in secure storage idempotently; keep old and new key available.
3. Open main under old key and export into a new staging SQLCipher file under the new key with `sqlcipher_export`.
4. Set `user_version` and new `databaseGeneration`; validate and close staging.
5. Swap main → rollback and staging → main. Reopen new main with new key and validate `cipher_version`, integrity/FK/domain checks and metadata.
6. Durably switch `activeKeyId` to new key.
7. Delete old key idempotently. Persist `old_key_deleted`, then `completed`; only then remove rollback.

If validation fails before old-key deletion, restore rollback using old key and only then delete unused new key. If recovery detects a failed new main after old-key deletion, preserve all files/journal and block automatic startup; do not generate a new empty DB over the artifacts.

## 6. What remains unproven

The accompanying Python harness replaces SQLCipher-encrypted files with AES-GCM test envelopes, and `TestKeyring` replaces Android Keystore/secure storage with a temporary JSON stand-in. It validates cryptography and filesystem protocol logic, not the SQLCipher/Drift native binding or Android durability. Device validation must execute the SQL examples above using the pinned `sqlite3` SQLCipher 4 native asset and the actual Drift executor, then run real Android force-stop/reboot fault injection.
