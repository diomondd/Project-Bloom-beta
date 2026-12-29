import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:project_bloom_storage_probe/database/database_key_store.dart';

class MemorySecureStore implements SecureValueStore {
  final Map<String, String> values = {};
  int writes = 0;

  @override
  Future<String?> read(String key) async => values[key];

  @override
  Future<void> write(String key, String value) async {
    writes++;
    values[key] = value;
  }
}

void main() {
  late Directory temp;
  late File databaseFile;

  setUp(() async {
    temp = await Directory.systemTemp.createTemp('bloom_key_store_');
    databaseFile = File('${temp.path}/bloom.db');
  });

  tearDown(() async {
    if (await temp.exists()) await temp.delete(recursive: true);
  });

  test('creates and verifies a 256-bit key only for a new database', () async {
    final store = MemorySecureStore();
    final key = await DatabaseKeyStore(store).loadOrCreate(databaseFile);

    expect(key, matches(RegExp(r'^[0-9a-f]{64}$')));
    expect(store.writes, 1);
    expect(await DatabaseKeyStore(store).loadOrCreate(databaseFile), key);
    expect(store.writes, 1);
  });

  test('fails closed when DB/WAL exists but the key is missing', () async {
    await databaseFile.writeAsBytes(List<int>.filled(128, 7));
    final store = MemorySecureStore();

    await expectLater(
      DatabaseKeyStore(store).loadOrCreate(databaseFile),
      throwsA(isA<StateError>()),
    );
    expect(store.writes, 0);
  });

  test('fails closed for malformed stored key', () async {
    final store = MemorySecureStore()
      ..values[DatabaseKeyStore.storageKeyName] = 'not-a-key';

    await expectLater(
      DatabaseKeyStore(store).loadOrCreate(databaseFile),
      throwsA(isA<StateError>()),
    );
    expect(store.writes, 0);
  });

  test('recognizes a non-empty WAL sidecar even when main DB is absent', () async {
    await File('${databaseFile.path}-wal').writeAsBytes(List<int>.filled(32, 1));
    final store = MemorySecureStore();

    await expectLater(
      DatabaseKeyStore(store).loadOrCreate(databaseFile),
      throwsA(isA<StateError>()),
    );
    expect(store.writes, 0);
  });
}
