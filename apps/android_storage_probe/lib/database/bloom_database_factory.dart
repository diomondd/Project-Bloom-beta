import 'dart:io';

import 'package:path/path.dart' as p;
import 'package:path_provider/path_provider.dart';

import 'bloom_probe_database.dart';
import 'database_key_store.dart';

class BloomDatabaseFactory {
  BloomDatabaseFactory({DatabaseKeyStore? keyStore})
      : _keyStore = keyStore ?? DatabaseKeyStore(FlutterSecureValueStore());

  final DatabaseKeyStore _keyStore;
  Future<BloomProbeDatabase>? _opening;

  /// Coalesces concurrent opens. A failed attempt is cleared so a transient
  /// secure-storage or filesystem error can be retried without restarting app.
  Future<BloomProbeDatabase> open() async {
    final pending = _opening;
    if (pending != null) return pending;

    final attempt = _openOnce();
    _opening = attempt;
    try {
      return await attempt;
    } catch (_) {
      if (identical(_opening, attempt)) _opening = null;
      rethrow;
    }
  }

  Future<BloomProbeDatabase> _openOnce() async {
    final support = await getApplicationSupportDirectory();
    final dbDirectory = Directory(p.join(support.path, 'database'));
    await dbDirectory.create(recursive: true);

    final dbFile = File(p.join(dbDirectory.path, 'project_bloom_probe.db'));
    final keyHex = await _keyStore.loadOrCreate(dbFile);
    final database = BloomProbeDatabase(createSqlCipher4Executor(dbFile, keyHex));

    // Force connection creation and key authentication before returning the DB.
    // Close the executor if authentication/schema initialization fails.
    try {
      await database.customSelect('SELECT count(*) AS object_count FROM sqlite_master').get();
      return database;
    } catch (error, stackTrace) {
      try {
        await database.close();
      } catch (_) {
        // Preserve the original authentication/open failure.
      }
      Error.throwWithStackTrace(error, stackTrace);
    }
  }
}
