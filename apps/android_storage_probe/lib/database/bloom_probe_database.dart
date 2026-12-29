import 'package:drift/drift.dart';
import 'package:drift/native.dart';
import 'package:sqlite3/sqlite3.dart' as sqlite;
import 'dart:io';

part 'bloom_probe_database.g.dart';

class ProbeRecords extends Table {
  TextColumn get id => text()();
  TextColumn get payload => text()();
  IntColumn get createdAtUtcMs => integer()();

  @override
  Set<Column<Object>> get primaryKey => {id};
}

@DriftDatabase(tables: [ProbeRecords])
class BloomProbeDatabase extends _$BloomProbeDatabase {
  BloomProbeDatabase(QueryExecutor executor) : super(executor);

  @override
  int get schemaVersion => 1;
}

/// Creates a Drift executor whose native asset is configured as SQLCipher 4.
/// The key is a random 256-bit value rendered as 64 lowercase hex characters.
/// It is used as a high-entropy passphrase; it is never written to the DB file.
QueryExecutor createSqlCipher4Executor(File databaseFile, String keyHex) {
  if (!RegExp(r'^[0-9a-f]{64}$').hasMatch(keyHex)) {
    throw ArgumentError.value(keyHex, 'keyHex', 'Expected 32 random bytes in hex form.');
  }

  return NativeDatabase.createInBackground(
    databaseFile,
    setup: (sqlite.Database rawDb) {
      // Do not allow the app to continue with system/plain SQLite by fallback.
      final cipherVersion = rawDb.select('PRAGMA cipher_version');
      if (cipherVersion.isEmpty) {
        throw StateError('SQLCipher native asset is unavailable; refusing plaintext DB.');
      }
      final cipherVersionText =
          cipherVersion.first['cipher_version']?.toString() ?? '';
      if (!RegExp(r'^4\.').hasMatch(cipherVersionText)) {
        throw StateError(
          'Expected SQLCipher 4.x, found "$cipherVersionText"; refusing to open DB.',
        );
      }

      // The generated key is hex-only, so the SQL literal cannot contain quotes.
      // Set key before any schema/table query. This is a passphrase, not a raw-key
      // SQLCipher x'...' expression; SQLCipher applies its configured KDF.
      rawDb.execute("PRAGMA key = '$keyHex'");

      // Forces authentication immediately. A wrong key must fail closed here.
      rawDb.select('SELECT count(*) FROM sqlite_master');

      rawDb.execute('PRAGMA foreign_keys = ON');
      rawDb.execute('PRAGMA busy_timeout = 5000');
      rawDb.execute('PRAGMA journal_mode = WAL');
      rawDb.execute('PRAGMA synchronous = FULL');

      final foreignKeys = rawDb.select('PRAGMA foreign_keys');
      if (foreignKeys.isEmpty || foreignKeys.first.values.first != 1) {
        throw StateError('SQLite foreign-key enforcement is unavailable.');
      }
      final journalMode = rawDb.select('PRAGMA journal_mode');
      if (journalMode.isEmpty ||
          journalMode.first.values.first.toString().toLowerCase() != 'wal') {
        throw StateError('WAL mode could not be enabled.');
      }
      final synchronous = rawDb.select('PRAGMA synchronous');
      if (synchronous.isEmpty || synchronous.first.values.first != 2) {
        throw StateError('SQLite synchronous=FULL could not be enabled.');
      }
    },
  );
}
