# Project Bloom 2.6 Draft 0.10 — Change Register

- **Status:** interim engineering package; not a release candidate.
- **Base:** Draft 0.9 / schema Draft 0.5.
- **Scope:** integrate TIME-001 temporal trust and calendar-reward eligibility into the architecture, SQLite DDL, reference migration and regression tests.

## Changes

| ID | Change | Evidence | Status |
|---|---|---|---|
| TIME-001-ARCH | Define five trust states, same-boot monotonic projection, reboot/restore recovery, time-change sampling, local authenticated state file and cross-store ordering | `docs/architecture/ADR-TIME-001.md`; `TIME-001_Architecture_Design_Draft_0_2.md` | Accepted for prototype; Android device validation required |
| TIME-001-EVIDENCE | Add immutable `CompletionTimeEvidence`; canonical completion only materializes from verified evidence; unverified actions do not consume occurrence keys | SQL Draft 0.6; 13 TIME-001 tests | Ordinary-SQLite tests PASS; Drift/SQLCipher runtime untested |
| TIME-001-REWARD | Add immutable `CompletionRewardDecision`; bind each decision to reward-plan component and exact RewardGrant; unverified DAY/PERIOD never backfill; INTEGRITY_LOCKED blocks all grants | SQL triggers and TIME-001 tests | Ordinary-SQLite tests PASS; app transaction adapter not yet implemented |
| TIME-001-MIGRATION | Import LEGACY_UNVERIFIABLE evidence for old HabitCompletion/TaskCompletion without inventing GoalCompletion or rewards | Updated 2.5→2.6 reference migration; 17/17 tests | Logical reference fixture PASS; physical 2.5 schema gate remains open |
| DB-SCHEMA-005 | Add two TIME-001 tables, composite FKs, typed target checks, timestamp/timezone matching guards, immutable and purge guards | 34 tables, 112 indexes, 189 triggers; integrity/FK clean | Ordinary SQLite PASS; SQLCipher/Drift native execution untested |
| PURGE-TIME-001 | Update child-before-parent order for CompletionRewardDecision, CompletionTimeEvidence and canonical completion rows | 14/14 economy/domain tests, full 30-table profile purge | Ordinary SQLite PASS; Android crash/device test required |

## Test results executed in the current container

- TIME-001 temporal evidence/reward decisions: **13/13 PASS**.
- Economy/domain/profile ownership/purge: **14/14 PASS**.
- Logical 2.5→2.6 reference migration: **17/17 PASS**.
- DDL smoke: **34 tables / 112 indexes / 189 triggers**, `integrity_check=ok`, `foreign_key_check` empty, `user_version=26`.

The 2.5 reference migration confirms legacy evidence rows for imported HabitCompletion and TaskCompletion, preservation of coin balance and XP, and no fabricated GoalCompletion or historical grants.

Hosted baseline CI run #13 (`30ff831dff22b3026e30978fb4e00b4a6868035d`) passed Flutter bootstrap/code generation, format, analyze, unit tests, release APK builds and Python reference tests. At the time of this register, the Android emulator SQLCipher integration job was still running. This run predates TIME-001 Draft 0.5 and is not acceptance evidence for the new schema or TimeGuard.

## Important schema-version note

`PRAGMA user_version=26` remains unchanged. Draft 0.4 was an unreleased engineering draft, not an installed user schema. Draft 0.5 first introduced TIME-001 tables; Draft 0.6 tightens evidence-quality CHECK constraints without changing table/index/trigger counts. Draft 0.4/0.5 are unreleased engineering drafts. Local test DBs from those drafts must be rebuilt from source. Release schema versioning must be frozen with the first shipped database contract.

## Android-native probe implementation

- Kotlin five-state engine, serialized runtime, HMAC-SHA256/AndroidKeyStore state store using AtomicFile + directory fsync, manifest time receiver and Flutter MethodChannel bridge added to the isolated storage probe.
- Database-context logic is now pure Kotlin and tests fresh-install restore, same-install key rotation, migration/purge receipt preservation, unexplained generation changes and non-clearable INTEGRITY_LOCKED.
- Evidence quality is aligned with SQL: `TRUSTED_ANCHOR_CHAIN`, distinct `BOOT_STABILITY_ASSUMED`, `UNVERIFIED_BOOT`, `UNVERIFIED_RESTORE`, `UNVERIFIED_INTEGRITY`. A 24-hour boundary event has no resolved UTC; later events may use the new assumed anchor.
- Added Android instrumentation tests for Keystore HMAC roundtrip/tamper detection, missing file/key, AtomicFile backup recovery and non-exported system time receiver. CI is wired to `connectedDebugAndroidTest`, not yet executed in this preparation environment.

## Not executed / blockers

- Actual Android Gradle compile and instrumented Keystore/AtomicFile tests in hosted CI.
- Flutter/Dart compile and full app-level transaction integration for TimeGuard.
- Real SQLCipher 4 runtime execution of Draft 0.6, native asset inspection or encrypted DB migration.
- Runtime verification of `Settings.Global.BOOT_COUNT` on supported API levels/OEMs.
- Android manifest receiver delivery for wall-clock/timezone changes and force-stop/reboot behavior.
- AndroidX instrumentation task and emulator integration outcome after this package is pushed.
- Deep-sleep, process-death, reboot, time-change and DB/file crash-injection on physical Android devices.
- Final anomaly/recovery thresholds; intentionally open pending device measurements.
- Physical Drift schema 2.5 compatibility; current migration is a conservative logical fixture only.

`DBENC-001` remains `DEVICE_VALIDATION_REQUIRED`. TIME-001 remains `ANDROID_DEVICE_VALIDATION_REQUIRED`.

## Release gate

Implement the Kotlin TimeGuard storage/clock adapter and Dart domain transaction coordinator; execute TIME-001 state-machine/property tests and SQL tests through actual Drift + SQLCipher 4; then run the reboot/deep-sleep/time-change/file and database crash matrix on API 24+ emulator and representative physical devices. Do not select numeric thresholds before collecting those measurements.

## TIME-001 Android probe implementation (source package)

- Added a pure Kotlin five-state TimeGuard engine and JVM unit tests; same-boot anomalies resolve event time from the preserved monotonic anchor, while reboot/restore observations do not retroactively grant calendar rewards.
- Added Android Keystore HMAC-SHA256 + AtomicFile persistence in `noBackupFilesDir/time/`, a serialized runtime, BOOT_COUNT/elapsedRealtime sampling, protected system time/timezone receiver and Flutter MethodChannel bridge.
- Added native Gradle unit-test execution to Android CI.
- Prototype thresholds remain non-production values. The probe binds a synthetic DB generation; integration with the real `DatabaseMetadata`, restore journal, completion-evidence tables and RewardEngine remains a separate gate.
- Local JVM engine tests: 16/16; Python source-contract checks: 46/46; Android preparation fixtures: 16/16; TIME-001 SQL: 13/13; economy/domain: 14/14; reference migration: 17/17. Android Keystore/AtomicFile instrumentation is authored and wired to CI but not yet run. Android/Flutter compile and emulator/device fault injection remain unverified until hosted CI/device execution.


## Draft 0.10 notes

The schema file is `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_6.sql`; table/index/trigger counts remain 34/112/189 and user_version=26. Draft 0.6 changes CHECK constraints only. `BOOT_STABILITY_ASSUMED` has a distinct DDL value and is not conflated with `TRUSTED_ANCHOR_CHAIN`. This is not a release schema freeze.
