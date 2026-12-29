# Project Bloom — TIME-001 Test Report Draft 0.1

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
| TIME-001 | **11/11 PASS** | Evidence creation/materialization; unverified action does not claim occurrence key; completion target/time/timezone matching; no decisions before materialization; dependency class matches reward plan; exact grant/source/component match; integrity lock blocks all grants; immutability/no-replace |
| Economy/domain | **14/14 PASS** | Purchase and balance atomicity; XP projection; inventory/placement; append-only and no-replace guards; all profile ownership triggers; full 30-table purge isolation/restart; coin RewardGrant↔CurrencyTransaction invariants |
| 2.5→2.6 reference migration | **17/17 PASS** | Profile, history, coin balance, XP, items and activity preserved; old completion rows receive legacy evidence; no guessed GoalCompletion/rewards; source untouched; staging rollback; input schema guards |

## DDL smoke check

`Project_Bloom_DB_Schema_2_6_Draft_0_5.sql` executed with ordinary SQLite and `PRAGMA foreign_keys=ON`.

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

The pure Kotlin `TimeGuardEngine.kt` was compiled with the locally available Kotlin/JVM compiler 1.9.0. Its 12 JUnit-style test methods were compiled against a minimal local JUnit API shim and executed with a local reflection runner: **12/12 PASS**. A separate deterministic smoke runner executed 14 state-machine scenarios: **14/14 PASS**. Coverage includes first boot, unknown BOOT_COUNT, observation/no-backfill, same-boot anomaly resolution, reboot, recovery window, integrity lock, elapsedRealtime regression, missing BOOT_COUNT, no state mutation during stable sampling, live timezone propagation and resolved-UTC DST offset selection.

Python source/bootstrap contracts now pass **36/36** and Android project preparation fixtures pass **12/12**. The project workflow now contains `:app:testDebugUnitTest`, which will run these tests using real Gradle/JUnit and compile Android framework sources after the Android host project is generated.

## Test limitations

The local Kotlin execution covers the pure policy engine only. It does **not** compile `TimeGuardRuntime`, `TimeGuardStateStore`, `MainActivity`, `TimeSetReceiver` against Android framework classes. It does not execute Android Keystore, `AtomicFile`, Settings.Global.BOOT_COUNT, `SystemClock.elapsedRealtime`, manifest broadcast delivery or a Flutter MethodChannel. The container has no Flutter, Dart, Android SDK, Gradle wrapper or `adb`; therefore the generated Android app has not been built or run here.

Other suites run against standard SQLite, not SQLCipher. The migration source is a logical fixture, not a physical 2.5 Drift/SQLCipher database. Tests do not prove anti-rollback against restoration of an older correctly HMAC-signed file. No numeric clock thresholds are production-approved.

## Required next gate

Push the source package and require hosted CI to run the new native Gradle unit-test step, Flutter compile/analyze/tests and SQLCipher emulator integration. Then test BOOT_COUNT, elapsedRealtime across deep sleep, manifest time receiver delivery, Android Keystore/AtomicFile recovery and cross-store crash injection on API 24+ emulator and representative physical Android devices. Connect `setDatabaseContext` to verified live `DatabaseMetadata` and restore/key-rotation journal records before production use. Add OEM-specific handling only when backed by reproducible device evidence.
