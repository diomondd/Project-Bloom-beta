import 'package:flutter/services.dart';

class TimeGuardSnapshot {
  const TimeGuardSnapshot({
    required this.state,
    required this.stateReason,
    required this.revision,
    required this.evidenceQuality,
    required this.canGrantNonCalendarRewards,
    required this.canGrantCalendarRewards,
    this.resolvedUtcMs,
    this.clockOffsetMs,
    this.timezoneId,
    this.observedWallUtcMs,
    this.elapsedRealtimeMs,
    this.observedUtcOffsetSeconds,
    this.resolvedUtcOffsetSeconds,
    this.bootCount,
    this.bootSessionId,
    this.anchorRevision,
    this.databaseGeneration,
    this.restoreId,
  });

  final String state;
  final String stateReason;
  final int revision;
  final String evidenceQuality;
  final bool canGrantNonCalendarRewards;
  final bool canGrantCalendarRewards;
  final int? resolvedUtcMs;
  final int? clockOffsetMs;
  final String? timezoneId;
  final int? observedWallUtcMs;
  final int? elapsedRealtimeMs;
  final int? observedUtcOffsetSeconds;
  final int? resolvedUtcOffsetSeconds;
  final int? bootCount;
  final String? bootSessionId;
  final int? anchorRevision;
  final String? databaseGeneration;
  final String? restoreId;

  factory TimeGuardSnapshot.fromMap(Map<Object?, Object?> map) {
    return TimeGuardSnapshot(
      state: map['state'] as String? ?? 'INTEGRITY_LOCKED',
      stateReason: map['stateReason'] as String? ?? 'missing_native_state_reason',
      revision: (map['revision'] as num?)?.toInt() ?? 0,
      evidenceQuality: map['evidenceQuality'] as String? ?? 'UNVERIFIABLE',
      canGrantNonCalendarRewards:
          map['canGrantNonCalendarRewards'] as bool? ?? false,
      canGrantCalendarRewards:
          map['canGrantCalendarRewards'] as bool? ?? false,
      resolvedUtcMs: (map['resolvedUtcMs'] as num?)?.toInt(),
      clockOffsetMs: (map['clockOffsetMs'] as num?)?.toInt(),
      timezoneId: map['timezoneId'] as String?,
      observedWallUtcMs: (map['observedWallUtcMs'] as num?)?.toInt(),
      elapsedRealtimeMs: (map['elapsedRealtimeMs'] as num?)?.toInt(),
      observedUtcOffsetSeconds: (map['observedUtcOffsetSeconds'] as num?)?.toInt(),
      resolvedUtcOffsetSeconds: (map['resolvedUtcOffsetSeconds'] as num?)?.toInt(),
      bootCount: (map['bootCount'] as num?)?.toInt(),
      bootSessionId: map['bootSessionId'] as String?,
      anchorRevision: (map['anchorRevision'] as num?)?.toInt(),
      databaseGeneration: map['databaseGeneration'] as String?,
      restoreId: map['restoreId'] as String?,
    );
  }
}

/// Flutter boundary for the Android-native TimeGuard implementation.
/// Call setDatabaseContext only after the restore/migration journal has been
/// authenticated and DatabaseMetadata has been verified.
class TimeGuardBridge {
  static const MethodChannel _channel = MethodChannel('com.projectbloom/time_guard');

  Future<TimeGuardSnapshot> sample() async {
    final result = await _channel.invokeMapMethod<Object?, Object?>('sample');
    if (result == null) {
      throw const PlatformException(
        code: 'empty_timeguard_result',
        message: 'Native TimeGuard returned no state.',
      );
    }
    return TimeGuardSnapshot.fromMap(result);
  }

  Future<TimeGuardSnapshot> setDatabaseContext({
    required String databaseGeneration,
    String? restoreId,
    required String operation,
  }) async {
    final result = await _channel.invokeMapMethod<Object?, Object?>(
      'setDatabaseContext',
      <String, Object?>{
        'databaseGeneration': databaseGeneration,
        'restoreId': restoreId,
        'operation': operation,
      },
    );
    if (result == null) {
      throw const PlatformException(
        code: 'empty_timeguard_result',
        message: 'Native TimeGuard returned no state.',
      );
    }
    return TimeGuardSnapshot.fromMap(result);
  }

  Future<TimeGuardSnapshot> lockIntegrity(String reason) async {
    final result = await _channel.invokeMapMethod<Object?, Object?>(
      'lockIntegrity',
      <String, Object?>{'reason': reason},
    );
    if (result == null) {
      throw const PlatformException(
        code: 'empty_timeguard_result',
        message: 'Native TimeGuard returned no state.',
      );
    }
    return TimeGuardSnapshot.fromMap(result);
  }
}
