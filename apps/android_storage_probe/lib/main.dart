import 'package:material_ui/material_ui.dart';

import 'database/bloom_database_factory.dart';
import 'database/bloom_probe_database.dart';
import 'timeguard/time_guard_bridge.dart';

void main() {
  WidgetsFlutterBinding.ensureInitialized();
  runApp(const StorageProbeApp());
}

class StorageProbeApp extends StatefulWidget {
  const StorageProbeApp({super.key});

  @override
  State<StorageProbeApp> createState() => _StorageProbeAppState();
}

class _StorageProbeAppState extends State<StorageProbeApp> {
  String _status = 'Проверка зашифрованной базы…';

  @override
  void initState() {
    super.initState();
    _runProbe();
  }

  Future<void> _runProbe() async {
    try {
      final factory = BloomDatabaseFactory();
      final db = await factory.open();
      final now = DateTime.now().toUtc().millisecondsSinceEpoch;
      await db.into(db.probeRecords).insert(
        ProbeRecordsCompanion.insert(
          id: 'startup-$now',
          payload: 'project-bloom-sqlcipher-drift-probe',
          createdAtUtcMs: now,
        ),
      );
      final rows = await db.select(db.probeRecords).get();
      final time = await TimeGuardBridge().sample();
      if (!mounted) return;
      setState(() => _status =
          'SQLCipher + Drift открыты. Записей: ${rows.length}\n'
          'TimeGuard: ${time.state} / ${time.evidenceQuality}\n'
          'Календарные награды: ${time.canGrantCalendarRewards ? "разрешены" : "ожидают подтверждения"}');
    } catch (_) {
      if (!mounted) return;
      setState(() => _status = 'Не удалось безопасно открыть зашифрованную БД.');
    }
  }

  @override
  Widget build(BuildContext context) => MaterialApp(
        title: 'Bloom Storage Probe',
        home: Scaffold(
          appBar: AppBar(title: const Text('Project Bloom · Storage Probe')),
          body: Center(
            child: Padding(
              padding: const EdgeInsets.all(24),
              child: Text(_status, textAlign: TextAlign.center),
            ),
          ),
        ),
      );
}
