import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:integration_test/integration_test.dart';
import 'package:project_bloom_storage_probe/database/bloom_probe_database.dart';
import 'package:project_bloom_storage_probe/timeguard/time_guard_bridge.dart';

void main() {
  IntegrationTestWidgetsFlutterBinding.ensureInitialized();

  testWidgets('TimeGuard channel persists an authenticated boot snapshot', (tester) async {
    final bridge = TimeGuardBridge();
    final first = await bridge.sample();
    expect(first.state, isIn(<String>{
      'TRUSTED', 'TIME_ANOMALY', 'BOOT_UNVERIFIED', 'RESTORE_UNVERIFIED',
    }));
    expect(first.bootCount, isNotNull);
    expect(first.canGrantNonCalendarRewards, isTrue);
    expect(first.timezoneId, isNotNull);
    expect(first.observedWallUtcMs, isNotNull);
    expect(first.elapsedRealtimeMs, isNotNull);
    if (first.canGrantCalendarRewards) {
      expect(first.resolvedUtcMs, isNotNull);
      expect(first.resolvedUtcOffsetSeconds, isNotNull);
      expect(first.bootSessionId, isNotNull);
      expect(first.anchorRevision, isNotNull);
    }

    if (first.databaseGeneration == null) {
      final initialized = await bridge.setDatabaseContext(
        databaseGeneration: 'probe-database-generation-001',
        restoreId: null,
        operation: 'normal',
      );
      expect(initialized.databaseGeneration, 'probe-database-generation-001');
      expect(initialized.state, isNot('INTEGRITY_LOCKED'));
    }

    // Use unique values so this persistence test remains repeatable on the same emulator.
    final runId = DateTime.now().microsecondsSinceEpoch.toString();
    final restored = await bridge.setDatabaseContext(
      databaseGeneration: 'probe-restored-generation-$runId',
      restoreId: 'probe-restore-$runId',
      operation: 'restore',
    );
    expect(restored.state, 'RESTORE_UNVERIFIED');
    expect(restored.canGrantCalendarRewards, isFalse);
    expect(restored.resolvedUtcMs, isNull);

    final reopened = await bridge.sample();
    expect(reopened.databaseGeneration, 'probe-restored-generation-$runId');
    expect(reopened.restoreId, 'probe-restore-$runId');
    expect(reopened.state, 'RESTORE_UNVERIFIED');
  });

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
