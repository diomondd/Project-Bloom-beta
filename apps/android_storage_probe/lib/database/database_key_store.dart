import 'dart:io';
import 'dart:math';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

abstract interface class SecureValueStore {
  Future<String?> read(String key);
  Future<void> write(String key, String value);
}

class FlutterSecureValueStore implements SecureValueStore {
  FlutterSecureValueStore([FlutterSecureStorage? storage])
      : _storage = storage ?? const FlutterSecureStorage();

  final FlutterSecureStorage _storage;

  @override
  Future<String?> read(String key) => _storage.read(key: key);

  @override
  Future<void> write(String key, String value) =>
      _storage.write(key: key, value: value);
}

class DatabaseKeyStore {
  DatabaseKeyStore(this._store);

  static const String storageKeyName = 'project_bloom.db_key.v1';
  static final Random _secureRandom = Random.secure();

  final SecureValueStore _store;

  Future<String> loadOrCreate(File databaseFile) async {
    final stored = await _store.read(storageKeyName);
    if (stored != null) {
      if (!_isValidKey(stored)) {
        throw StateError('Stored database key is malformed; refusing to regenerate it.');
      }
      return stored;
    }

    if (await _hasDatabaseArtifacts(databaseFile)) {
      throw StateError(
        'Database files exist but the encryption key is missing. '
        'Refusing to create a new key or overwrite the existing database.',
      );
    }

    final generated = List<int>.generate(32, (_) => _secureRandom.nextInt(256));
    final keyHex = generated
        .map((byte) => byte.toRadixString(16).padLeft(2, '0'))
        .join();

    await _store.write(storageKeyName, keyHex);
    final persisted = await _store.read(storageKeyName);
    if (persisted != keyHex) {
      throw StateError('Secure storage did not persist the database key reliably.');
    }
    return keyHex;
  }

  static bool _isValidKey(String value) =>
      RegExp(r'^[0-9a-f]{64}$').hasMatch(value);

  static Future<bool> _hasDatabaseArtifacts(File databaseFile) async {
    final paths = <String>[
      databaseFile.path,
      '${databaseFile.path}-wal',
      '${databaseFile.path}-shm',
      '${databaseFile.path}-journal',
    ];

    for (final path in paths) {
      final file = File(path);
      if (await file.exists() && await file.length() > 0) return true;
    }
    return false;
  }
}
