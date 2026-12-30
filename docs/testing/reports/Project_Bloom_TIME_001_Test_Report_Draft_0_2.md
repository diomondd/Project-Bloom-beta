# Project Bloom — TIME-001 Test Report Draft 0.2

- **Date:** 29 December 2026
- **Scope:** TIME-001 temporal evidence, reward decisions, existing economy/domain guards and logical 2.5→2.6 migration.
- **Result:** PASS for ordinary-SQLite and reference-fixture layers; Android/SQLCipher gates remain open.

## Executed commands

```bash
python tests/reference/test_time001.py
python tests/reference/test_economy_domain.py
python database/migrations/2.5_to_2.6/migrate_reference.py --test
```

## Results

| Suite | Result | Coverage |
|---|---:|---|
| TIME-001 | **13/13 PASS** | Evidence creation/materialization; unverified action does not claim occurrence key; completion target/time/timezone matching; no decisions before materialization; dependency class matches reward plan; exact grant/source/component match; integrity lock blocks all grants; immutability/no-replace |
| Economy/domain | **14/14 PASS** | Purchase and balance atomicity; XP projection; inventory/placement; append-only and no-replace guards; all profile ownership triggers; full 30-table purge isolation/restart; coin RewardGrant↔CurrencyTransaction invariants |
| 2.5→2.6 reference migration | **17/17 PASS** | Profile, history, coin balance, XP, items and activity preserved; old completion rows receive legacy evidence; no guessed GoalCompletion/rewards; source untouched; staging rollback; input schema guards |

## DDL smoke check

`Project_Bloom_DB_Schema_2_6_Draft_0_6.sql` executed with ordinary SQLite and `PRAGMA foreign_keys=ON`.

- Tables: **34**
- Indexes: **112**
- Triggers: **189**
- `PRAGMA user_version`: **26**
- `PRAGMA integrity_check`: `ok`
- `PRAGMA foreign_key_check`: empty

The DDL adds `CompletionTimeEvidence` and `CompletionRewardDecision`. Canonical HabitCompletion/TaskCompletion/GoalCompletion rows require matching trusted evidence and matching `completedAtUtc`/timezone; inserting a canonical row consumes pending evidence. Unverified actions stay outside canonical occurrence/period keys. RewardGrant guards require exact event type, evidence, component key/type and reward-plan membership; unresolved evidence may issue only NONE components, and INTEGRITY_LOCKED blocks all completion-sourced grants.

## Migration behavior

Imported historical HabitCompletion and TaskCompletion rows receive `LEGACY_IMPORT` / `LEGACY_UNVERIFIABLE` / `legacy_materialized` evidence. The source database remains unchanged. No GoalCompletion is fabricated from old goal progress and no retroactive RewardGrant/CurrencyTransaction is created. The fixture retains legacy coin balance and XP.

## Android-native TimeGuard source tests

The pure Kotlin `TimeGuardEngine.kt` was compiled with the locally available Kotlin/JVM compiler 1.9.0. Its 16 JUnit-style test methods were compiled against a minimal local JUnit API shim and executed with a local reflection runner: **16/16 PASS**. The 16 tests cover first boot, unknown BOOT_COUNT, observation/no-backfill, same-boot anomaly resolution, reboot, recovery window, integrity lock, elapsedRealtime regression, missing BOOT_COUNT, stable-sample write suppression, live timezone propagation, resolved-UTC DST offset selection, fresh-install restore, validated key-rotation anchor preservation, invalid restore metadata, non-clearable integrity lock and preservation of BOOT_STABILITY_ASSUMED after a later wall-clock anomaly.

Python source/bootstrap contracts now pass **46/46** and Android project preparation fixtures pass **16/16**. The project workflow now contains `:app:testDebugUnitTest` and `:app:connectedDebugAndroidTest`, which will run the pure JVM tests and Android instrumentation suite using real Gradle/JUnit after the Android host project is generated.

## Test limitations

The local Kotlin execution covers the pure policy engine only. It does **not** compile `TimeGuardRuntime`, `TimeGuardStateStore`, `MainActivity`, `TimeSetReceiver` against Android framework classes. Six Android instrumentation test methods have been authored for AndroidKeyStore HMAC round-trip/tampering, missing key/state fail-closed, AtomicFile backup recovery and manifest receiver export policy, but have not yet been executed. No local execution has exercised Settings.Global.BOOT_COUNT, SystemClock.elapsedRealtime, manifest broadcast delivery or a Flutter MethodChannel. The container has no Flutter, Dart, Android SDK, Gradle wrapper or `adb`; therefore the generated Android app has not been built or run here.

Other suites run against standard SQLite, not SQLCipher. The migration source is a logical fixture, not a physical 2.5 Drift/SQLCipher database. Tests do not prove anti-rollback against restoration of an older correctly HMAC-signed file. No numeric clock thresholds are production-approved.

## Required next gate

Push the source package and require hosted CI to run the new native Gradle unit-test step, Flutter compile/analyze/tests and SQLCipher emulator integration. Then test BOOT_COUNT, elapsedRealtime across deep sleep, manifest time receiver delivery, Android Keystore/AtomicFile recovery and cross-store crash injection on API 24+ emulator and representative physical Android devices. Connect `setDatabaseContext` to verified live `DatabaseMetadata` and restore/key-rotation journal records before production use. Add OEM-specific handling only when backed by reproducible device evidence.


## Draft 0.2 additions

- SQL evidence quality now contains a distinct `BOOT_STABILITY_ASSUMED`; boundary event after the observation window remains unresolved, later events can be calendar-eligible.
- Added reboot-after-TIME_ANOMALY schema combination and integration checks.
- Added Kotlin database-context pure policy tests: fresh-install restore, key-rotation anchor preservation, invalid restore metadata, non-clearable integrity lock.
- Android instrumentation source covers actual Keystore HMAC + AtomicFile recovery, but remains unexecuted until hosted emulator CI.


## Documentation correction

The README now reports the current pure Kotlin test count of 16/16 (not the earlier 15-case count). No Android framework execution is implied by this correction.
