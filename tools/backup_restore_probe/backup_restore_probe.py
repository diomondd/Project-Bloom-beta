"""Project Bloom backup/restore + DB-key rotation protocol probe.

IMPORTANT: This is a protocol/filesystem/crypto harness, not a SQLCipher runtime.
The inner encrypted database and local encrypted DB file use AES-GCM envelopes
as an explicit test surrogate for SQLCipher. The production adapter must replace
those two boundaries with SQLCipher ATTACH/sqlcipher_export and Drift open/verify.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import shutil
import sqlite3
import struct
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from argon2.low_level import Type, hash_secret_raw
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

BACKUP_MAGIC = b"PBLOOMBK"
LOCAL_DB_MAGIC = b"PBLMDB01"
JOURNAL_VERSION = 1
MAX_BACKUP_BYTES = 256 * 1024 * 1024
MAX_HEADER_BYTES = 4096
ARGON2_DEFAULT = {"time_cost": 3, "memory_kib": 65536, "parallelism": 4}


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str, expected_len: Optional[int] = None) -> bytes:
    try:
        value = base64.b64decode(text, validate=True)
    except Exception as exc:
        raise ValueError("Invalid base64 field in backup header") from exc
    if expected_len is not None and len(value) != expected_len:
        raise ValueError("Invalid binary field length in backup header")
    return value


def _canonical(value: dict) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")


def _hkdf(master: bytes, salt: bytes, info: bytes) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=salt, info=info).derive(master)


def _derive_password_master(password: str, salt: bytes, params: dict) -> bytes:
    _validate_kdf(params)
    if len(password) < 12:
        raise ValueError("Backup password must contain at least 12 characters")
    return hash_secret_raw(
        secret=password.encode("utf-8"),
        salt=salt,
        time_cost=params["time_cost"],
        memory_cost=params["memory_kib"],
        parallelism=params["parallelism"],
        hash_len=32,
        type=Type.ID,
        version=19,
    )


def _validate_kdf(params: dict) -> None:
    required = {"time_cost", "memory_kib", "parallelism"}
    if set(params) != required:
        raise ValueError("Unsupported or incomplete KDF parameters")
    # Hard bounds are checked before running Argon2id to prevent KDF resource abuse.
    if not (2 <= int(params["time_cost"]) <= 6):
        raise ValueError("KDF time_cost is outside accepted bounds")
    if not (65536 <= int(params["memory_kib"]) <= 262144):
        raise ValueError("KDF memory_kib is outside accepted bounds")
    if not (1 <= int(params["parallelism"]) <= 4):
        raise ValueError("KDF parallelism is outside accepted bounds")


@dataclass(frozen=True)
class BackupDecoded:
    sqlite_payload: bytes
    header: dict


class PortableBackupCodec:
    """AES-GCM outer container + separately derived inner key test surrogate."""

    @staticmethod
    def export(sqlite_payload: bytes, password: str, params: dict | None = None,
               source_app_version: str = "2.6.0-probe") -> bytes:
        if len(sqlite_payload) > MAX_BACKUP_BYTES:
            raise ValueError("Snapshot exceeds portable backup size limit")
        if not isinstance(source_app_version, str) or not source_app_version or len(source_app_version) > 64:
            raise ValueError("Invalid source app version metadata")
        source_meta = inspect_sqlite_payload(sqlite_payload)
        params = dict(params or ARGON2_DEFAULT)
        _validate_kdf(params)
        kdf_salt = secrets.token_bytes(16)
        outer_salt = secrets.token_bytes(32)
        inner_salt = secrets.token_bytes(32)
        outer_nonce = secrets.token_bytes(12)
        inner_nonce = secrets.token_bytes(12)
        master = _derive_password_master(password, kdf_salt, params)
        outer_key = _hkdf(master, outer_salt, b"ProjectBloom/backup/outer-aes-256-gcm/v1")
        inner_key = _hkdf(master, inner_salt, b"ProjectBloom/backup/inner-sqlcipher-key/v1")
        header = {
            "format": "project_bloom_portable_backup",
            "format_version": 1,
            "source_app_version": source_app_version,
            "source_schema_version": source_meta["schema_version"],
            "kdf": {"name": "argon2id", **params, "salt": _b64(kdf_salt)},
            "key_derivation": {
                "name": "hkdf_sha256",
                "outer_salt": _b64(outer_salt),
                "inner_salt": _b64(inner_salt),
                "inner_test_cipher": "AES-256-GCM-SURROGATE-NOT-SQLCIPHER",
            },
            "outer": {"cipher": "AES-256-GCM", "nonce": _b64(outer_nonce)},
            "inner": {"nonce": _b64(inner_nonce)},
            "payload_length": len(sqlite_payload),
        }
        header_bytes = _canonical(header)
        inner_aad = b"ProjectBloom/portable-inner-payload/v1"
        inner_ciphertext = AESGCM(inner_key).encrypt(inner_nonce, sqlite_payload, inner_aad)
        outer_aad = BACKUP_MAGIC + struct.pack(">I", len(header_bytes)) + header_bytes
        outer_ciphertext = AESGCM(outer_key).encrypt(outer_nonce, inner_ciphertext, outer_aad)
        return outer_aad + outer_ciphertext

    @staticmethod
    def import_backup(blob: bytes, password: str) -> BackupDecoded:
        if len(blob) > MAX_BACKUP_BYTES + MAX_HEADER_BYTES + 128:
            raise ValueError("Backup file exceeds maximum allowed size")
        if len(blob) < len(BACKUP_MAGIC) + 4 or blob[:8] != BACKUP_MAGIC:
            raise ValueError("Invalid backup magic/header")
        header_len = struct.unpack(">I", blob[8:12])[0]
        if header_len <= 0 or header_len > MAX_HEADER_BYTES:
            raise ValueError("Invalid backup header length")
        header_end = 12 + header_len
        if len(blob) <= header_end:
            raise ValueError("Truncated backup payload")
        try:
            header = json.loads(blob[12:header_end].decode("utf-8"))
        except Exception as exc:
            raise ValueError("Malformed backup header") from exc
        if header.get("format") != "project_bloom_portable_backup" or header.get("format_version") != 1:
            raise ValueError("Unsupported backup format version")
        source_app_version = header.get("source_app_version")
        source_schema_version = header.get("source_schema_version")
        if not isinstance(source_app_version, str) or not source_app_version or len(source_app_version) > 64:
            raise ValueError("Invalid source app version metadata")
        if not isinstance(source_schema_version, int) or source_schema_version < 1 or source_schema_version > 26:
            raise ValueError("Backup schema version is newer than or incompatible with this probe")
        if header.get("outer", {}).get("cipher") != "AES-256-GCM":
            raise ValueError("Unsupported outer cipher")
        if header.get("key_derivation", {}).get("name") != "hkdf_sha256":
            raise ValueError("Unsupported key derivation")
        kdf = header.get("kdf", {})
        params = {k: kdf.get(k) for k in ("time_cost", "memory_kib", "parallelism")}
        _validate_kdf(params)
        if kdf.get("name") != "argon2id":
            raise ValueError("Unsupported password KDF")
        kdf_salt = _unb64(kdf.get("salt", ""), 16)
        outer_salt = _unb64(header["key_derivation"].get("outer_salt", ""), 32)
        inner_salt = _unb64(header["key_derivation"].get("inner_salt", ""), 32)
        outer_nonce = _unb64(header["outer"].get("nonce", ""), 12)
        inner_nonce = _unb64(header.get("inner", {}).get("nonce", ""), 12)
        payload_length = header.get("payload_length")
        if not isinstance(payload_length, int) or payload_length < 0 or payload_length > MAX_BACKUP_BYTES:
            raise ValueError("Invalid payload length")
        master = _derive_password_master(password, kdf_salt, params)
        outer_key = _hkdf(master, outer_salt, b"ProjectBloom/backup/outer-aes-256-gcm/v1")
        inner_key = _hkdf(master, inner_salt, b"ProjectBloom/backup/inner-sqlcipher-key/v1")
        outer_aad = blob[:header_end]
        try:
            inner_ciphertext = AESGCM(outer_key).decrypt(outer_nonce, blob[header_end:], outer_aad)
            payload = AESGCM(inner_key).decrypt(
                inner_nonce, inner_ciphertext, b"ProjectBloom/portable-inner-payload/v1"
            )
        except Exception as exc:
            raise ValueError("Backup password, authentication tag, or encrypted payload is invalid") from exc
        if len(payload) != payload_length:
            raise ValueError("Decrypted payload length does not match authenticated header")
        return BackupDecoded(payload, header)


# -- SQLite fixture and in-memory domain validation ---------------------------------

def create_sqlite_payload(generation: str, restore_id: str, marker: str) -> bytes:
    con = sqlite3.connect(":memory:")
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript("""
        CREATE TABLE DatabaseMetadata(
            singletonKey TEXT PRIMARY KEY,
            databaseGeneration TEXT NOT NULL,
            schemaVersion INTEGER NOT NULL,
            restoreId TEXT,
            createdAtUtc INTEGER NOT NULL DEFAULT 0,
            activePurgeId TEXT,
            purgeProfileId TEXT,
            purgeStartedAtUtc INTEGER,
            purgeDatabaseGeneration TEXT
        );
        CREATE TABLE UserProfile(
            id TEXT PRIMARY KEY,
            displayName TEXT NOT NULL
        );
        CREATE TABLE Habit(
            id TEXT PRIMARY KEY,
            profileId TEXT NOT NULL REFERENCES UserProfile(id),
            title TEXT NOT NULL
        );
        CREATE TABLE HabitCompletion(
            id TEXT PRIMARY KEY,
            profileId TEXT NOT NULL REFERENCES UserProfile(id),
            habitId TEXT NOT NULL REFERENCES Habit(id),
            occurrenceKey TEXT NOT NULL,
            UNIQUE(profileId, habitId, occurrenceKey)
        );
    """)
    con.execute(
        "INSERT INTO DatabaseMetadata(singletonKey,databaseGeneration,schemaVersion,restoreId,createdAtUtc) "
        "VALUES('database', ?, 26, ?, 0)",
        (generation, restore_id),
    )
    con.execute("INSERT INTO UserProfile VALUES('profile-1', ?)", (marker,))
    con.execute("INSERT INTO Habit VALUES('habit-1','profile-1','Morning walk')")
    con.execute(
        "INSERT INTO HabitCompletion VALUES('completion-1','profile-1','habit-1','2026-12-28')"
    )
    con.commit()
    payload = con.serialize()
    con.close()
    return payload


def inspect_sqlite_payload(payload: bytes) -> dict:
    con = sqlite3.connect(":memory:")
    try:
        con.deserialize(payload)
        integrity = con.execute("PRAGMA integrity_check").fetchone()[0]
        fk = con.execute("PRAGMA foreign_key_check").fetchall()
        if integrity != "ok" or fk:
            raise ValueError("SQLite integrity/FK validation failed")
        metadata = con.execute(
            "SELECT databaseGeneration, schemaVersion, restoreId "
            "FROM DatabaseMetadata WHERE singletonKey='database'"
        ).fetchone()
        if metadata is None or metadata[1] != 26:
            raise ValueError("Missing or unsupported DatabaseMetadata")
        profile_count = con.execute("SELECT count(*) FROM UserProfile").fetchone()[0]
        habit_count = con.execute("SELECT count(*) FROM Habit").fetchone()[0]
        completion_count = con.execute("SELECT count(*) FROM HabitCompletion").fetchone()[0]
        if profile_count != 1 or habit_count != 1 or completion_count != 1:
            raise ValueError("Domain fixture invariant failed")
        return {
            "database_generation": metadata[0],
            "schema_version": metadata[1],
            "restore_id": metadata[2],
            "rotation_id": metadata[0] if str(metadata[0]).startswith("rotation-") else None,
            "profiles": profile_count,
            "habits": habit_count,
            "completions": completion_count,
        }
    finally:
        con.close()


def rewrite_generation(payload: bytes, generation: str, *, restore_id: str | None = None) -> bytes:
    con = sqlite3.connect(":memory:")
    try:
        con.deserialize(payload)
        con.execute(
            "UPDATE DatabaseMetadata SET databaseGeneration=?, restoreId=COALESCE(?,restoreId) "
            "WHERE singletonKey='database'",
            (generation, restore_id),
        )
        con.commit()
        return con.serialize()
    finally:
        con.close()


# -- Test-only local encrypted DB and durable keyring --------------------------------

class TestKeyring:
    """Durable key-store stand-in. Production adapter: flutter_secure_storage/Keystore."""

    def __init__(self, path: Path):
        self.path = path
        if not self.path.exists():
            self._write({"active_key_id": None, "keys": {}})

    def _read(self) -> dict:
        return json.loads(self.path.read_text("utf-8"))

    def _write(self, data: dict) -> None:
        _atomic_write(self.path, _canonical(data))

    def ensure_key(self, key_id: str) -> bytes:
        data = self._read()
        encoded = data["keys"].get(key_id)
        if encoded is None:
            key = secrets.token_bytes(32)
            data["keys"][key_id] = _b64(key)
            self._write(data)
            # Read-back check mirrors secure storage verification.
            encoded = self._read()["keys"].get(key_id)
        key = _unb64(encoded or "", 32)
        return key

    def create_initial_key(self, key_id: str = "local-key-1") -> bytes:
        key = self.ensure_key(key_id)
        data = self._read()
        data["active_key_id"] = key_id
        self._write(data)
        return key

    def get_key(self, key_id: str) -> bytes:
        value = self._read()["keys"].get(key_id)
        if value is None:
            raise KeyError(f"Key {key_id} is missing")
        return _unb64(value, 32)

    def active_key_id(self) -> str:
        value = self._read()["active_key_id"]
        if not value:
            raise KeyError("No active local database key")
        return value

    def set_active(self, key_id: str) -> None:
        self.get_key(key_id)
        data = self._read()
        data["active_key_id"] = key_id
        self._write(data)

    def delete_key(self, key_id: str) -> None:
        data = self._read()
        if data["active_key_id"] == key_id:
            raise RuntimeError("Refusing to delete the active database key")
        data["keys"].pop(key_id, None)
        self._write(data)

    def contains(self, key_id: str) -> bool:
        return key_id in self._read()["keys"]


def seal_local_db(payload: bytes, path: Path, key_id: str, key: bytes) -> None:
    meta = inspect_sqlite_payload(payload)
    header = {
        "format": "project_bloom_local_db_test_surrogate",
        "key_id": key_id,
        "database_generation": meta["database_generation"],
        "restore_id": meta["restore_id"],
        "rotation_id": meta["rotation_id"],
        "nonce": _b64(secrets.token_bytes(12)),
        "cipher": "AES-256-GCM-TEST-SURROGATE-NOT-SQLCIPHER",
    }
    hb = _canonical(header)
    nonce = _unb64(header["nonce"], 12)
    aad = LOCAL_DB_MAGIC + struct.pack(">I", len(hb)) + hb
    encrypted = AESGCM(key).encrypt(nonce, payload, aad)
    _atomic_write(path, aad + encrypted)


def open_local_db(path: Path, keyring: TestKeyring, expected_key_id: str | None = None) -> tuple[bytes, dict]:
    data = path.read_bytes()
    if len(data) < 12 or data[:8] != LOCAL_DB_MAGIC:
        raise ValueError("Invalid local database envelope")
    n = struct.unpack(">I", data[8:12])[0]
    if n <= 0 or n > MAX_HEADER_BYTES or len(data) <= 12 + n:
        raise ValueError("Invalid local database header")
    hb = data[12:12+n]
    meta = json.loads(hb.decode("utf-8"))
    if expected_key_id and meta.get("key_id") != expected_key_id:
        raise ValueError("Unexpected local DB key ID")
    key = keyring.get_key(meta["key_id"])
    nonce = _unb64(meta["nonce"], 12)
    try:
        payload = AESGCM(key).decrypt(nonce, data[12+n:], data[:12+n])
    except Exception as exc:
        raise ValueError("Local DB authentication failed") from exc
    actual = inspect_sqlite_payload(payload)
    for key, field in (("database_generation", "database_generation"),
                       ("restore_id", "restore_id"), ("rotation_id", "rotation_id")):
        if meta.get(key) != actual[field]:
            raise ValueError(f"Local DB header/contents mismatch: {key}")
    return payload, meta


# -- Atomic filesystem journal and crash-safe file swap -------------------------------

def _fsync_dir(path: Path) -> None:
    fd = os.open(str(path), os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        _fsync_dir(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


def _temporary_paths(path: Path):
    yield path.with_name(path.name + ".tmp")
    yield path.with_name(path.name + ".tmp.tmp")
    yield from path.parent.glob(path.name + ".*.tmp")


class OperationLock:
    """Cross-process lock for the reference file-operation state machine."""

    def __init__(self, path: Path):
        self.path = path
        self.handle = None
        self.owner_token = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.handle = open(self.path, "a+b")
        try:
            self.handle.seek(0)
            if self.handle.read(1) == b"":
                self.handle.seek(0)
                self.handle.write(b" ")
                self.handle.flush()
            self.handle.seek(0)
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.owner_token = str(uuid.uuid4())
            self.handle.seek(0)
            self.handle.truncate()
            self.handle.write(_canonical({"ownerToken": self.owner_token, "pid": os.getpid()}))
            self.handle.flush()
            os.fsync(self.handle.fileno())
            return self
        except Exception as error:
            self.handle.close()
            self.handle = None
            raise RuntimeError(f"database operation lock is held: {self.path}") from error

    def __exit__(self, exc_type, exc_value, traceback):
        if self.handle is None:
            return False
        try:
            if os.name == "nt":
                import msvcrt
                self.handle.seek(0)
                msvcrt.locking(self.handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.handle.fileno(), fcntl.LOCK_UN)
        finally:
            self.handle.close()
            self.handle = None
        return False


class CrashInjected(RuntimeError):
    pass


class CrashSafeDatabaseSwap:
    """Rename/recovery state machine; never discards the last validated database."""

    def __init__(self, directory: Path, keyring: TestKeyring,
                 fault_at: str | None = None, trace: list[str] | None = None):
        self.directory = directory
        self.keyring = keyring
        self.main = directory / "main.db"
        self.stage = directory / "staging.db"
        self.rollback = directory / "rollback.db"
        self.journal = directory / "restore_journal.json"
        self.operation_lock = OperationLock(directory / "database-operation.lock")
        self.fault_at = fault_at
        self.trace = trace if trace is not None else []

    def _point(self, name: str) -> None:
        self.trace.append(name)
        if self.fault_at == name:
            raise CrashInjected(name)

    def _write_journal(self, value: dict, point: str) -> None:
        body = dict(value)
        body.pop("journal_mac", None)
        body["journal_version"] = JOURNAL_VERSION
        mac_key = self.keyring.ensure_key("db-operation-journal-mac-v1")
        mac = hmac.new(mac_key, _canonical(body), hashlib.sha256).hexdigest()
        signed = {**body, "journal_mac": mac}
        _atomic_write(self.journal, _canonical(signed))
        self._point(point)

    def read_journal(self) -> dict | None:
        if not self.journal.exists():
            for path in _temporary_paths(self.journal):
                path.unlink(missing_ok=True)
            return None
        data = json.loads(self.journal.read_text("utf-8"))
        if data.get("journal_version") != JOURNAL_VERSION or not isinstance(data.get("journal_mac"), str):
            raise RuntimeError("Unsupported or corrupt restore journal; preserving all files")
        mac = data.pop("journal_mac")
        mac_key = self.keyring.get_key("db-operation-journal-mac-v1")
        expected = hmac.new(mac_key, _canonical(data), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(mac, expected):
            raise RuntimeError("Restore journal authentication failed; preserving all files")
        return data

    def _validate_new_main(self, journal: dict) -> dict:
        _, meta = open_local_db(self.main, self.keyring, journal["new_key_id"])
        if (meta["database_generation"] != journal["expected_generation"] or
                meta["restore_id"] != journal["expected_restore_id"]):
            raise ValueError("New main DB generation/restoreId mismatch")
        return meta

    def _validate_old_db(self, path: Path, journal: dict) -> dict:
        _, meta = open_local_db(path, self.keyring, journal["old_key_id"])
        if (meta["database_generation"] != journal["old_database_generation"] or
                meta["restore_id"] != journal["old_restore_id"]):
            raise ValueError("Previous DB generation/restoreId mismatch")
        return meta

    def _assert_no_sidecars(self, file: Path) -> None:
        for suffix in ("-wal", "-shm", "-journal"):
            sidecar = Path(str(file) + suffix)
            if sidecar.exists() and sidecar.stat().st_size:
                raise RuntimeError(f"Cannot swap while non-empty SQLite sidecar exists: {sidecar.name}")

    def prepare(self, operation: str, old_key_id: str, new_key_id: str,
                expected_generation: str, expected_restore_id: str,
                stage_payload: bytes) -> None:
        with self.operation_lock:
            return self._prepare_unlocked(
                operation, old_key_id, new_key_id, expected_generation,
                expected_restore_id, stage_payload,
            )

    def _prepare_unlocked(self, operation: str, old_key_id: str, new_key_id: str,
                          expected_generation: str, expected_restore_id: str,
                          stage_payload: bytes) -> None:
        if self.journal.exists():
            raise RuntimeError("An unfinished database operation already exists")
        if not self.main.exists():
            raise FileNotFoundError("Main database is missing")
        if self.rollback.exists():
            raise RuntimeError("Unexpected rollback file; refusing to overwrite it")
        if any(path.exists() for path in (self.stage, *tuple(_temporary_paths(self.stage)))):
            raise RuntimeError("Unexpected staging artifact without journal; refusing to overwrite it")
        self._assert_no_sidecars(self.main)
        _, old_meta = open_local_db(self.main, self.keyring, old_key_id)
        journal = {
            "operation": operation,
            "operation_id": self.operation_lock.owner_token,
            "state": "staging_in_progress",
            "old_key_id": old_key_id,
            "new_key_id": new_key_id,
            "old_database_generation": old_meta["database_generation"],
            "old_restore_id": old_meta["restore_id"],
            "expected_generation": expected_generation,
            "expected_restore_id": expected_restore_id,
        }
        self._write_journal(journal, "journal:staging_in_progress")
        key = self.keyring.ensure_key(new_key_id)
        self._point("keyring:new_key_created_or_reused")
        stage_tmp = self.stage.with_name(f"{self.stage.name}.{uuid.uuid4().hex}.tmp")
        try:
            seal_local_db(stage_payload, stage_tmp, new_key_id, key)
            self._point("stage:file_written")
            _fsync_dir(self.directory)
            os.replace(stage_tmp, self.stage)
            _fsync_dir(self.directory)
            self._point("stage:renamed_into_place")
        finally:
            stage_tmp.unlink(missing_ok=True)
        # Authenticate the staged payload before it can enter the swap protocol.
        _, meta = open_local_db(self.stage, self.keyring, new_key_id)
        if meta["database_generation"] != expected_generation or meta["restore_id"] != expected_restore_id:
            raise RuntimeError("Staging DB metadata does not match restore journal")
        journal["state"] = "staging_ready"
        self._write_journal(journal, "journal:staging_ready")

    def run(self) -> None:
        self.recover()

    def recover(self) -> str:
        with self.operation_lock:
            return self._recover_unlocked()

    def _recover_unlocked(self) -> str:
        journal = self.read_journal()
        if journal is None:
            orphaned = [p for p in (self.rollback, self.stage, *_temporary_paths(self.stage)) if p.exists()]
            if orphaned or not self.main.exists():
                raise RuntimeError("Database operation artifacts exist without a valid journal; preserving all files")
            return "clean"
        operation = journal.get("operation")
        state = journal.get("state")
        old_key = journal.get("old_key_id")
        new_key = journal.get("new_key_id")

        if state == "staging_in_progress":
            # Main DB has not been touched. Verify it before discarding an incomplete stage.
            self._validate_old_db(self.main, journal)
            self.stage.unlink(missing_ok=True)
            for path in _temporary_paths(self.stage):
                path.unlink(missing_ok=True)
            if operation == "key_rotation" and new_key != self.keyring.active_key_id():
                self.keyring.delete_key(new_key)
            self.journal.unlink(missing_ok=True)
            _fsync_dir(self.directory)
            self._point("recovery:abort_incomplete_staging")
            return "rolled_back"

        if state == "staging_ready":
            self._validate_old_db(self.main, journal)
            try:
                _, staged_meta = open_local_db(self.stage, self.keyring, new_key)
                if (staged_meta["database_generation"] != journal["expected_generation"] or
                        staged_meta["restore_id"] != journal["expected_restore_id"]):
                    raise ValueError("Staging DB metadata does not match journal")
            except Exception:
                self._rollback(journal)
                return "rolled_back"
            self._write_journal({**journal, "state": "moving_main_to_rollback"},
                                "journal:moving_main_to_rollback")
            journal = self.read_journal()
            state = journal["state"]

        if state == "moving_main_to_rollback":
            if self.main.exists() and not self.rollback.exists():
                self._validate_old_db(self.main, journal)
                self._assert_no_sidecars(self.main)
                os.replace(self.main, self.rollback)
                _fsync_dir(self.directory)
                self._point("rename:main_to_rollback")
            elif self.main.exists() and self.rollback.exists():
                raise RuntimeError("Ambiguous main+rollback files; preserving both")
            elif not self.main.exists() and not self.rollback.exists():
                raise RuntimeError("Both main and rollback DB are missing; preserving staging/journal")
            if self.rollback.exists():
                self._validate_old_db(self.rollback, journal)
            self._write_journal({**journal, "state": "moving_staging_to_main"},
                                "journal:moving_staging_to_main")
            journal = self.read_journal()
            state = journal["state"]

        if state == "moving_staging_to_main":
            if self.rollback.exists():
                self._validate_old_db(self.rollback, journal)
            if self.rollback.exists() and self.stage.exists() and not self.main.exists():
                try:
                    _, staged_meta = open_local_db(self.stage, self.keyring, new_key)
                    if (staged_meta["database_generation"] != journal["expected_generation"] or
                            staged_meta["restore_id"] != journal["expected_restore_id"]):
                        raise ValueError("Staging DB metadata does not match journal")
                except Exception:
                    self._rollback(journal)
                    return "rolled_back"
                os.replace(self.stage, self.main)
                _fsync_dir(self.directory)
                self._point("rename:staging_to_main")
            elif self.rollback.exists() and self.main.exists() and not self.stage.exists():
                # Rename completed before process death; journal lag is expected.
                pass
            elif not self.rollback.exists():
                raise RuntimeError("Rollback DB missing before staged DB installation")
            else:
                raise RuntimeError("Ambiguous staging/main/rollback combination; preserving files")
            self._write_journal({**journal, "state": "verifying"}, "journal:verifying")
            journal = self.read_journal()
            state = journal["state"]

        if state in ("verifying", "verified", "active_key_switched", "old_key_deleted", "completed"):
            if state in ("verifying", "verified", "active_key_switched", "old_key_deleted", "completed"):
                try:
                    self._validate_new_main(journal)
                except Exception:
                    # If old key is still available, restore the previous DB. If it
                    # has already been retired, preserve every artifact for manual recovery.
                    if self.keyring.contains(old_key) and self.rollback.exists():
                        self._rollback(journal)
                        return "rolled_back"
                    raise RuntimeError("New DB failed verification after old key retirement; preserving rollback/journal")
            if state == "verifying":
                self._write_journal({**journal, "state": "verified"}, "journal:verified")
                journal = self.read_journal()
                state = journal["state"]

            if operation == "key_rotation" and state == "verified":
                # Switch active pointer only after new DB has authenticated and passed domain checks.
                self.keyring.set_active(new_key)
                self._point("keyring:active_pointer_written")
                self._write_journal({**journal, "state": "active_key_switched"},
                                    "keyring:active_key_switched")
                journal = self.read_journal()
                state = journal["state"]

            if operation == "key_rotation" and state == "active_key_switched":
                # Idempotent: if power fails after deletion but before journal update,
                # recovery repeats this harmless delete.
                self.keyring.delete_key(old_key)
                self._point("keyring:old_key_deleted")
                self._write_journal({**journal, "state": "old_key_deleted"},
                                    "journal:old_key_deleted")
                journal = self.read_journal()
                state = journal["state"]

            if operation == "restore" and state == "verified":
                self._write_journal({**journal, "state": "completed"}, "journal:completed")
                journal = self.read_journal()
                state = journal["state"]
            elif operation == "key_rotation" and state == "old_key_deleted":
                self._write_journal({**journal, "state": "completed"}, "journal:completed")
                journal = self.read_journal()
                state = journal["state"]

            if state == "completed":
                # The new main is verified. For rotation the old key is already retired.
                if self.rollback.exists():
                    self.rollback.unlink()
                    _fsync_dir(self.directory)
                    self._point("cleanup:rollback_removed")
                self.stage.unlink(missing_ok=True)
                for path in _temporary_paths(self.stage):
                    path.unlink(missing_ok=True)
                self.journal.unlink(missing_ok=True)
                _fsync_dir(self.directory)
                self._point("cleanup:journal_removed")
                return "completed"

        if state == "rolling_back":
            self._rollback(journal)
            return "rolled_back"
        if state == "rolled_back":
            self.journal.unlink(missing_ok=True)
            _fsync_dir(self.directory)
            return "rolled_back"
        raise RuntimeError(f"Unknown/unsupported recovery state: {state}")

    def _rollback(self, journal: dict) -> None:
        journal = {**journal, "state": "rolling_back"}
        self._write_journal(journal, "journal:rolling_back")
        if self.rollback.exists():
            self.main.unlink(missing_ok=True)
            os.replace(self.rollback, self.main)
            _fsync_dir(self.directory)
            self._point("rollback:old_main_restored")
        elif not self.main.exists():
            raise RuntimeError("Cannot roll back: no validated previous DB remains")
        # Verify the restored DB before removing evidence/journal.
        open_local_db(self.main, self.keyring, journal["old_key_id"])
        self.stage.unlink(missing_ok=True)
        for path in _temporary_paths(self.stage):
            path.unlink(missing_ok=True)
        if journal.get("operation") == "key_rotation":
            # The restored main is authenticated with old_key_id; only now may
            # an unused new key be retired. delete_key is intentionally idempotent.
            if self.keyring.active_key_id() != journal["old_key_id"]:
                self.keyring.set_active(journal["old_key_id"])
            if journal.get("new_key_id") != journal["old_key_id"]:
                self.keyring.delete_key(journal["new_key_id"])
        journal["state"] = "rolled_back"
        self._write_journal(journal, "journal:rolled_back")
        self.journal.unlink(missing_ok=True)
        _fsync_dir(self.directory)


# -- Operations ----------------------------------------------------------------------

def create_initial_local_database(directory: Path, marker: str = "device-A") -> tuple[TestKeyring, str, bytes]:
    directory.mkdir(parents=True, exist_ok=True)
    keyring = TestKeyring(directory / "keyring.json")
    key_id = "local-key-1"
    key = keyring.create_initial_key(key_id)
    generation = "generation-1"
    restore_id = "initial-install"
    payload = create_sqlite_payload(generation, restore_id, marker)
    seal_local_db(payload, directory / "main.db", key_id, key)
    return keyring, key_id, payload


def export_device_backup(directory: Path, password: str) -> bytes:
    keyring = TestKeyring(directory / "keyring.json")
    key_id = keyring.active_key_id()
    payload, _ = open_local_db(directory / "main.db", keyring, key_id)
    # Test surrogate: inner encrypted file payload; production uses SQLCipher ATTACH/sqlcipher_export.
    return PortableBackupCodec.export(payload, password)


def restore_device_backup(directory: Path, backup: bytes, password: str,
                          fault_at: str | None = None, trace: list[str] | None = None) -> str:
    keyring = TestKeyring(directory / "keyring.json")
    current_key_id = keyring.active_key_id()
    decoded = PortableBackupCodec.import_backup(backup, password)
    source_meta = inspect_sqlite_payload(decoded.sqlite_payload)
    restore_id = str(uuid.uuid4())
    generation = "restore-" + str(uuid.uuid4())
    staged_payload = rewrite_generation(decoded.sqlite_payload, generation, restore_id=restore_id)
    swap = CrashSafeDatabaseSwap(directory, keyring, fault_at=fault_at, trace=trace)
    swap.prepare("restore", current_key_id, current_key_id, generation, restore_id, staged_payload)
    swap.run()
    return restore_id


def rotate_local_database_key(directory: Path, fault_at: str | None = None,
                              trace: list[str] | None = None) -> tuple[str, str]:
    keyring = TestKeyring(directory / "keyring.json")
    old_key_id = keyring.active_key_id()
    old_payload, old_meta = open_local_db(directory / "main.db", keyring, old_key_id)
    new_key_id = "local-key-" + str(uuid.uuid4())
    generation = "rotation-" + str(uuid.uuid4())
    staged_payload = rewrite_generation(old_payload, generation)
    swap = CrashSafeDatabaseSwap(directory, keyring, fault_at=fault_at, trace=trace)
    swap.prepare("key_rotation", old_key_id, new_key_id, generation, old_meta["restore_id"], staged_payload)
    swap.run()
    return old_key_id, new_key_id


def recover_directory(directory: Path) -> str:
    keyring = TestKeyring(directory / "keyring.json")
    return CrashSafeDatabaseSwap(directory, keyring).recover()
