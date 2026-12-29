import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:project_bloom_storage_probe/database/bloom_probe_database.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('SQLCipher 4 encrypts, persists, reopens and rejects a wrong key', (tester) async {
    final temp = await Directory.systemTemp.createTemp('bloom_sqlcipher_probe_');
    final file = File('${temp.path}/probe.db');
    const correctKey = '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
    const wrongKey = 'abcdef0123456789abcdef0123456789abcdef0123456789abcdef0123456789';

    try {
      final first = BloomProbeDatabase(createSqlCipher4Executor(file, correctKey));
      await first.into(first.probeRecords).insert(
        ProbeRecordsCompanion.insert(
          id: 'sentinel',
          payload: 'encrypted-data-check',
          createdAtUtcMs: 1000,
        ),
      );
      expect((await first.select(first.probeRecords).get()).single.payload,
          'encrypted-data-check');
      await first.customStatement('PRAGMA wal_checkpoint(TRUNCATE)');
      await first.close();

      expect(await file.exists(), isTrue);
      final handle = await file.open();
      final headerBytes = await handle.read(16);
      await handle.close();
      expect(ascii.decode(headerBytes, allowInvalid: true).startsWith('SQLite format 3'),
          isFalse);

      final reopened = BloomProbeDatabase(createSqlCipher4Executor(file, correctKey));
      expect((await reopened.select(reopened.probeRecords).get()).single.payload,
          'encrypted-data-check');
      await reopened.close();

      final wrong = BloomProbeDatabase(createSqlCipher4Executor(file, wrongKey));
      await expectLater(
        wrong.customSelect('SELECT count(*) AS object_count FROM sqlite_master').get(),
        throwsA(anything),
      );
      try {
        await wrong.close();
      } catch (_) {
        // Closing a connection that failed key authentication may also report an error.
      }

      final finalOpen = BloomProbeDatabase(createSqlCipher4Executor(file, correctKey));
      expect((await finalOpen.select(finalOpen.probeRecords).get()).single.id, 'sentinel');
      await finalOpen.close();
    } finally {
      if (await temp.exists()) await temp.delete(recursive: true);
    }
  });
}
