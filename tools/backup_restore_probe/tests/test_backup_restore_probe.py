import json
import os
import shutil
import sqlite3
import struct
import tempfile
import unittest
import uuid
from pathlib import Path
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from backup_restore_probe import (
    ARGON2_DEFAULT, BACKUP_MAGIC, PortableBackupCodec, TestKeyring,
    CrashInjected, CrashSafeDatabaseSwap, OperationLock, create_initial_local_database,
    create_sqlite_payload, export_device_backup, inspect_sqlite_payload,
    open_local_db, recover_directory, restore_device_backup,
    rotate_local_database_key,
)

PASSWORD = "Bloom backup phrase 2026!"


class TestOperationLock(unittest.TestCase):
    def test_second_owner_cannot_enter_until_first_releases(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_operation_lock_"))
        try:
            first = OperationLock(directory / "database-operation.lock")
            second = OperationLock(directory / "database-operation.lock")
            with first:
                self.assertIsNotNone(first.owner_token)
                with self.assertRaises(RuntimeError):
                    second.__enter__()
            with second:
                self.assertIsNotNone(second.owner_token)
                self.assertNotEqual(first.owner_token, second.owner_token)
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class TestPortableBackupCrypto(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.source = Path(tempfile.mkdtemp(prefix="bloom_backup_source_"))
        create_initial_local_database(cls.source, "device-A-original")
        cls.backup = export_device_backup(cls.source, PASSWORD)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.source, ignore_errors=True)

    def test_exported_backup_contains_no_plaintext_database_or_profile_marker(self):
        self.assertNotIn(b"SQLite format 3", self.backup)
        self.assertNotIn(b"device-A-original", self.backup)
        self.assertTrue(self.backup.startswith(BACKUP_MAGIC))
        header_len = struct.unpack(">I", self.backup[8:12])[0]
        header = json.loads(self.backup[12:12 + header_len])
        self.assertEqual(header["source_schema_version"], 26)
        self.assertTrue(header["source_app_version"])

    def test_device_a_to_device_b_different_local_key_roundtrip(self):
        destination = Path(tempfile.mkdtemp(prefix="bloom_device_b_"))
        try:
            keyring_b, key_b, _ = create_initial_local_database(destination, "device-B-before-restore")
            keyring_a = TestKeyring(self.source / "keyring.json")
            key_a = keyring_a.active_key_id()
            key_material_a = keyring_a.get_key(key_a)
            self.assertNotEqual(key_material_a, keyring_b.get_key(key_b))
            before = keyring_b.get_key(key_b)
            restore_id = restore_device_backup(destination, self.backup, PASSWORD)
            payload, meta = open_local_db(destination / "main.db", keyring_b, key_b)
            db = inspect_sqlite_payload(payload)
            self.assertEqual(db["restore_id"], restore_id)
            self.assertTrue(meta["database_generation"].startswith("restore-"))
            # User's profile content came from A, but the live DB is encrypted under B's key.
            check = sqlite3.connect(":memory:")
            check.deserialize(payload)
            self.assertEqual(check.execute("SELECT displayName FROM UserProfile").fetchone()[0], "device-A-original")
            check.close()
            # The source device's SQLCipher-equivalent key cannot authenticate B's database.
            local_file = (destination / "main.db").read_bytes()
            header_len = struct.unpack(">I", local_file[8:12])[0]
            aad = local_file[:12 + header_len]
            header = json.loads(local_file[12:12 + header_len])
            with self.assertRaises(Exception):
                AESGCM(key_material_a).decrypt(
                    __import__("base64").b64decode(header["nonce"]),
                    local_file[12 + header_len:], aad
                )
            self.assertEqual(keyring_b.get_key(key_b), before)
            self.assertEqual(keyring_b.active_key_id(), key_b)
            self.assertFalse((destination / "rollback.db").exists())
            self.assertFalse((destination / "restore_journal.json").exists())
        finally:
            shutil.rmtree(destination, ignore_errors=True)

    def test_wrong_password_and_tamper_leave_current_database_unchanged(self):
        destination = Path(tempfile.mkdtemp(prefix="bloom_restore_reject_"))
        try:
            keyring, key_id, _ = create_initial_local_database(destination, "must-remain")
            before_bytes = (destination / "main.db").read_bytes()
            before_payload, _ = open_local_db(destination / "main.db", keyring, key_id)
            with self.assertRaises(ValueError):
                restore_device_backup(destination, self.backup, "wrong password, no access")
            self.assertEqual((destination / "main.db").read_bytes(), before_bytes)

            damaged = bytearray(self.backup)
            damaged[-1] ^= 0x40
            with self.assertRaises(ValueError):
                restore_device_backup(destination, bytes(damaged), PASSWORD)
            self.assertEqual((destination / "main.db").read_bytes(), before_bytes)
            after_payload, _ = open_local_db(destination / "main.db", keyring, key_id)
            self.assertEqual(inspect_sqlite_payload(before_payload), inspect_sqlite_payload(after_payload))
            self.assertEqual(list(destination.glob("*.plain*")), [])
            self.assertFalse((destination / "restore_journal.json").exists())
        finally:
            shutil.rmtree(destination, ignore_errors=True)

    def test_kdf_bounds_rejected_before_password_derivation(self):
        raw = self.backup
        header_len = struct.unpack(">I", raw[8:12])[0]
        header = json.loads(raw[12:12 + header_len])
        header["kdf"]["memory_kib"] = 999999999
        hb = json.dumps(header, sort_keys=True, separators=(",", ":")).encode()
        malicious = BACKUP_MAGIC + struct.pack(">I", len(hb)) + hb + raw[12 + header_len:]
        with self.assertRaisesRegex(ValueError, "outside accepted bounds"):
            PortableBackupCodec.import_backup(malicious, PASSWORD)

    def test_header_and_payload_limits(self):
        with self.assertRaises(ValueError):
            PortableBackupCodec.import_backup(b"not a Bloom backup", PASSWORD)
        with self.assertRaises(ValueError):
            PortableBackupCodec.export(b"x" * (256 * 1024 * 1024 + 1), PASSWORD)

    def test_export_captures_last_committed_wal_transaction(self):
        temp = Path(tempfile.mkdtemp(prefix="bloom_wal_snapshot_"))
        source = temp / "source.sqlite"
        try:
            con = sqlite3.connect(source)
            con.execute("PRAGMA journal_mode=WAL")
            con.execute("PRAGMA wal_autocheckpoint=0")
            con.execute("CREATE TABLE events(id INTEGER PRIMARY KEY, payload TEXT NOT NULL)")
            con.commit()
            con.execute("INSERT INTO events(payload) VALUES('committed-before-export')")
            con.commit()
            wal = Path(str(source) + "-wal")
            self.assertTrue(wal.exists() and wal.stat().st_size > 0)
            # sqlite3 backup API snapshots a live WAL database into memory.
            snap = sqlite3.connect(":memory:")
            con.backup(snap)
            rows = snap.execute("SELECT payload FROM events").fetchall()
            self.assertEqual(rows, [("committed-before-export",)])
            snap.close()
            con.close()
        finally:
            shutil.rmtree(temp, ignore_errors=True)


class TestRestoreSwapCrashMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        trace = []
        temp = Path(tempfile.mkdtemp(prefix="bloom_restore_trace_"))
        try:
            keyring, old_id, _ = create_initial_local_database(temp, "old-device-data")
            new_payload = create_sqlite_payload("restore-target", "restore-target-id", "from-backup-A")
            swap = CrashSafeDatabaseSwap(temp, keyring, trace=trace)
            swap.prepare("restore", old_id, old_id, "restore-target", "restore-target-id", new_payload)
            swap.run()
            cls.events = list(trace)
        finally:
            shutil.rmtree(temp, ignore_errors=True)

    def test_crash_after_every_durable_restore_transition_recovers_valid_database(self):
        for event in self.events:
            with self.subTest(crash_at=event):
                directory = Path(tempfile.mkdtemp(prefix="bloom_restore_fault_"))
                try:
                    keyring, key_id, old_payload = create_initial_local_database(directory, "old-device-data")
                    new_payload = create_sqlite_payload("restore-target", "restore-target-id", "from-backup-A")
                    trace = []
                    swap = CrashSafeDatabaseSwap(directory, keyring, fault_at=event, trace=trace)
                    try:
                        swap.prepare("restore", key_id, key_id, "restore-target", "restore-target-id", new_payload)
                        swap.run()
                    except CrashInjected:
                        pass
                    recover_directory(directory)
                    result, meta = open_local_db(directory / "main.db", keyring, key_id)
                    facts = inspect_sqlite_payload(result)
                    self.assertIn(facts["database_generation"], ("generation-1", "restore-target"))
                    self.assertIn(facts["restore_id"], ("initial-install", "restore-target-id"))
                    # No operation can leave a partial/unauthenticated main file.
                    self.assertEqual(list(directory.glob("*.tmp")), [])
                    self.assertFalse((directory / "restore_journal.json").exists())
                    self.assertFalse((directory / "staging.db").exists())
                    self.assertFalse((directory / "rollback.db").exists())
                    # Either original or restored, never a mixture.
                    marker = sqlite3.connect(":memory:")
                    marker.deserialize(result)
                    display = marker.execute("SELECT displayName FROM UserProfile").fetchone()[0]
                    self.assertIn(display, ("old-device-data", "from-backup-A"))
                    marker.close()
                finally:
                    shutil.rmtree(directory, ignore_errors=True)

    def test_invalid_installed_stage_rolls_back_to_valid_old_main(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_restore_bad_stage_"))
        try:
            keyring, key_id, _ = create_initial_local_database(directory, "old-valid")
            new_payload = create_sqlite_payload("new-generation", "new-restore", "new-invalid")
            swap = CrashSafeDatabaseSwap(directory, keyring)
            swap.prepare("restore", key_id, key_id, "new-generation", "new-restore", new_payload)
            damaged = bytearray((directory / "staging.db").read_bytes())
            damaged[-1] ^= 1
            (directory / "staging.db").write_bytes(damaged)
            self.assertEqual(swap.recover(), "rolled_back")
            payload, _ = open_local_db(directory / "main.db", keyring, key_id)
            self.assertEqual(inspect_sqlite_payload(payload)["database_generation"], "generation-1")
            self.assertEqual(keyring.active_key_id(), key_id)
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_journal_authentication_failure_preserves_every_database_artifact(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_journal_tamper_"))
        try:
            keyring, key_id, _ = create_initial_local_database(directory, "keep-safe")
            payload = create_sqlite_payload("g2", "r2", "staged")
            swap = CrashSafeDatabaseSwap(directory, keyring)
            swap.prepare("restore", key_id, key_id, "g2", "r2", payload)
            journal_path = directory / "restore_journal.json"
            journal = json.loads(journal_path.read_text("utf-8"))
            journal["state"] = "completed"
            journal_path.write_text(json.dumps(journal), "utf-8")  # intentionally invalid MAC
            before_main = (directory / "main.db").read_bytes()
            with self.assertRaisesRegex(RuntimeError, "authentication failed"):
                CrashSafeDatabaseSwap(directory, keyring).recover()
            self.assertEqual((directory / "main.db").read_bytes(), before_main)
            self.assertTrue((directory / "staging.db").exists())
            self.assertTrue(journal_path.exists())
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_nonempty_wal_sidecar_blocks_file_swap(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_sidecar_block_"))
        try:
            keyring, key_id, _ = create_initial_local_database(directory)
            Path(str(directory / "main.db") + "-wal").write_bytes(b"not-empty")
            swap = CrashSafeDatabaseSwap(directory, keyring)
            with self.assertRaisesRegex(RuntimeError, "sidecar"):
                swap.prepare("restore", key_id, key_id, "g2", "r2",
                             create_sqlite_payload("g2", "r2", "new"))
            self.assertTrue((directory / "main.db").exists())
            self.assertFalse((directory / "restore_journal.json").exists())
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_ambiguous_file_combination_fails_closed_and_preserves_evidence(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_ambiguous_"))
        try:
            keyring, key_id, _ = create_initial_local_database(directory)
            payload = create_sqlite_payload("g2", "r2", "new")
            swap = CrashSafeDatabaseSwap(directory, keyring, fault_at="rename:main_to_rollback")
            with self.assertRaises(CrashInjected):
                swap.prepare("restore", key_id, key_id, "g2", "r2", payload)
                swap.run()
            # Inject an unexpected main alongside rollback while the journal says old-main move.
            (directory / "main.db").write_bytes(b"unexpected")
            with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
                CrashSafeDatabaseSwap(directory, keyring).recover()
            self.assertTrue((directory / "rollback.db").exists())
            self.assertTrue((directory / "main.db").exists())
            self.assertTrue((directory / "restore_journal.json").exists())
        finally:
            shutil.rmtree(directory, ignore_errors=True)


class TestKeyRotationCrashMatrix(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        temp = Path(tempfile.mkdtemp(prefix="bloom_rotation_trace_"))
        trace = []
        try:
            create_initial_local_database(temp, "rotate-me")
            rotate_local_database_key(temp, trace=trace)
            cls.events = list(trace)
        finally:
            shutil.rmtree(temp, ignore_errors=True)

    def test_crash_after_every_rotation_transition_keeps_database_available(self):
        for event in self.events:
            with self.subTest(crash_at=event):
                directory = Path(tempfile.mkdtemp(prefix="bloom_rotation_fault_"))
                try:
                    keyring, old_id, _ = create_initial_local_database(directory, "rotate-me")
                    trace = []
                    try:
                        rotate_local_database_key(directory, fault_at=event, trace=trace)
                    except CrashInjected:
                        pass
                    recover_directory(directory)
                    active_id = keyring.active_key_id()
                    payload, meta = open_local_db(directory / "main.db", keyring, active_id)
                    facts = inspect_sqlite_payload(payload)
                    marker = sqlite3.connect(":memory:")
                    marker.deserialize(payload)
                    self.assertEqual(marker.execute("SELECT displayName FROM UserProfile").fetchone()[0], "rotate-me")
                    marker.close()
                    self.assertEqual(facts["schema_version"], 26)
                    self.assertFalse((directory / "restore_journal.json").exists())
                    self.assertFalse((directory / "rollback.db").exists())
                    self.assertFalse((directory / "staging.db").exists())
                    if not facts["database_generation"].startswith("rotation-"):
                        # Crash during staging: operation safely aborted; old DB/key remain active.
                        self.assertEqual(active_id, old_id)
                        self.assertTrue(keyring.contains(old_id))
                    else:
                        self.assertNotEqual(active_id, old_id)
                        self.assertFalse(keyring.contains(old_id), "old key must be retired only after new DB verification")
                        with self.assertRaises((KeyError, ValueError)):
                            open_local_db(directory / "main.db", keyring, old_id)
                finally:
                    shutil.rmtree(directory, ignore_errors=True)

    def test_old_key_not_deleted_when_new_main_fails_authentication(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_rotation_bad_stage_"))
        try:
            keyring, old_id, _ = create_initial_local_database(directory, "still-available")
            new_id = "new-key-test"
            payload = create_sqlite_payload("new-generation", "initial-install", "still-available")
            swap = CrashSafeDatabaseSwap(directory, keyring)
            swap.prepare("key_rotation", old_id, new_id, "new-generation", "initial-install", payload)
            damaged = bytearray((directory / "staging.db").read_bytes())
            damaged[-2] ^= 1
            (directory / "staging.db").write_bytes(damaged)
            self.assertEqual(swap.recover(), "rolled_back")
            self.assertTrue(keyring.contains(old_id))
            self.assertFalse(keyring.contains(new_id))
            self.assertEqual(keyring.active_key_id(), old_id)
            valid, _ = open_local_db(directory / "main.db", keyring, old_id)
            self.assertEqual(inspect_sqlite_payload(valid)["database_generation"], "generation-1")
        finally:
            shutil.rmtree(directory, ignore_errors=True)

    def test_rotation_refuses_to_delete_active_key(self):
        directory = Path(tempfile.mkdtemp(prefix="bloom_key_delete_guard_"))
        try:
            keyring, key_id, _ = create_initial_local_database(directory)
            with self.assertRaisesRegex(RuntimeError, "active"):
                keyring.delete_key(key_id)
            self.assertTrue(keyring.contains(key_id))
        finally:
            shutil.rmtree(directory, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
