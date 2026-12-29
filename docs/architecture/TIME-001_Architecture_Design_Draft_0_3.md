# TIME-001 — Device-local time trust and reward eligibility

- **Project:** Project Bloom 2.6 / Android 1.0
- **Revision:** Draft 0.3
- **Status:** Architecture selected for prototype; production device validation required
- **Date:** 29 December 2026
- **Normative decision:** `docs/architecture/ADR-TIME-001.md`

## 1. Purpose

TIME-001 prevents a changed or unverified Android wall clock from creating false local dates, occupying unique completion keys or producing calendar-dependent rewards. It is a local-only safety mechanism, not a guarantee of absolute UTC against a privileged attacker or an incorrect date established before the first post-reboot observation.

The design keeps the existing Project Bloom domain facts and economic journals. It adds temporal evidence around a user action; it does not replace `HabitCompletion`, `TaskCompletion`, `GoalCompletion`, `RewardGrant` or `CurrencyTransaction`.

## 2. Clock model

At each observation capture:

- `wallNowMs = System.currentTimeMillis()`;
- `elapsedNowMs = SystemClock.elapsedRealtime()`;
- `bootCount = Settings.Global.BOOT_COUNT`, where readable;
- `bootSessionId` — deterministic UUID derived from the authenticated random installationId and current BOOT_COUNT;
- IANA zone ID and observed UTC offset.

`elapsedRealtime()` is monotonic and includes deep sleep. `BOOT_COUNT` is the primary discriminator for a reboot between app process lifetimes; a missing/denied read breaks continuity. A lower elapsed counter is also evidence of reboot, but a higher counter alone does not prove that the device did not reboot while the app was stopped.

For a confirmed same boot:

```text
expectedUtcMs = lastTrusted.wallUtcMs
              + (elapsedNowMs - lastTrusted.elapsedRealtimeMs)
clockOffsetMs = wallNowMs - expectedUtcMs
```

The trusted anchor is never replaced with an anomalous wall sample. The expected UTC value advances from monotonic elapsed time. Thresholds, hysteresis widths and sample-gap limits are injected settings and remain unselected until device tests.

### 2.1 Event eligibility while the wall clock is anomalous

If `TIME_ANOMALY` occurs but the same-boot monotonic chain is still continuous, each action is resolved from `expectedUtcMs` and receives `TRUSTED_ANCHOR_CHAIN`. Calendar rewards remain eligible from that derived time. The observed wall time is retained for diagnostics only. The resolved quality remains that of the root anchor: `TRUSTED_ANCHOR_CHAIN` must not replace `BOOT_STABILITY_ASSUMED` after a post-boot assumed root.

When wall time returns to recovery tolerance, the anomaly state remains until a full 24-hour stable recovery window completes. The monotonic chain remains usable during this window. A further anomaly resets the recovery window.

## 3. Five-state model

Priority: `INTEGRITY_LOCKED > RESTORE_UNVERIFIED > TIME_ANOMALY > BOOT_UNVERIFIED > TRUSTED`.

| State | Entry | Exit |
|---|---|---|
| `TRUSTED` | Valid current-boot anchor and no active anomaly | `TIME_ANOMALY`, `BOOT_UNVERIFIED`, `RESTORE_UNVERIFIED`, `INTEGRITY_LOCKED` |
| `TIME_ANOMALY` | Wall offset crosses anomaly entry threshold, or a reboot breaks a chain whose last state was anomalous | Return to `TRUSTED` after 24h recovery observation; or enter `INTEGRITY_LOCKED` |
| `BOOT_UNVERIFIED` | First install/missing anchor/reboot without retained anomaly reason | `TRUSTED` after 24h stable observation, or stronger state |
| `RESTORE_UNVERIFIED` | Restore receipt confirms new DB generation | `TRUSTED` after 24h stable observation, or `INTEGRITY_LOCKED` |
| `INTEGRITY_LOCKED` | HMAC/key/state integrity failure or critical DB/evidence mismatch | Only explicit recovery/reinitialization protocol; never by timer alone |

A reboot while in `TIME_ANOMALY` keeps the anomaly cause and state priority, but marks `monotonicChainContinuous=false` and starts a boot observation. Calendar actions are unverified until the new observation completes.

### 3.1 New installation and reboot observation

An installation without a valid trusted anchor begins `BOOT_UNVERIFIED`. The 24-hour interval starts at the first successful TimeGuard observation after launch; it is measured with `elapsedRealtime()`. A reboot during the interval resets the interval. Any detected clock/timezone inconsistency, missing continuity marker or excessive gap prevents promotion to trusted.

At the end of a complete stable interval, TimeGuard adopts a new anchor with root quality `BOOT_STABILITY_ASSUMED`, changes the state to `TRUSTED`, and records the transition. This only means that no anomaly was observed during the required interval; it does not prove absolute UTC at the start of the interval.

If `BOOT_COUNT` cannot be read on the target device, persisted same-boot continuity is not assumed after process death. This target-device behavior is a mandatory prototype gate.

## 4. Broadcast and sampling behavior

Declare a small manifest receiver for `ACTION_TIME_CHANGED` and `ACTION_TIMEZONE_CHANGED`; Android documents these as implicit-broadcast exceptions. On API 37+, listen for `TIMEZONE_OFFSET_CHANGED` through the foreground dynamic receiver only; do not assume it is a manifest-deliverable exception. The receiver takes a sample and performs a short durable state update only. It does not launch a UI or run a long job.

Also sample at:

1. application startup;
2. process/activity foreground;
3. before calendar-dependent reward evaluation;
4. after successful restore/key rotation/migration/purge recovery;
5. after a time/timezone broadcast.

A force-stopped application may miss broadcasts. Startup checks detect a still-present offset but cannot detect a change that was both made and reversed while the app could not observe it.

## 5. Device-local state file

Path: `noBackupFilesDir/time/time_state.json`.

Suggested versioned payload:

- `formatVersion`, `installationId`, `revision`;
- `state`, `stateReason`, `stateSince`;
- `databaseGeneration`, `restoreId`, `schemaVersion`;
- `bootSessionId`, `bootCount`, `firstObservedElapsedMs`;
- `lastObserved` (wall, elapsed, boot count/session, IANA zone and offset);
- `lastTrusted` (wall UTC anchor, elapsed anchor, boot count/session, anchor revision and root quality);
- `observation` (kind, start elapsed, boot identifiers, start sample, last healthy sample, sample count, max allowed gap and fixed duration 24h);
- `lastAnomaly`, `pendingTimezoneChange`;
- last 128 state transitions.

The state is HMAC-SHA256 authenticated using an installation-scoped, non-exportable Android Keystore MAC key. JSON bytes must be canonical before MAC calculation. `revision` increments on each durable state change. `lastObserved` and `lastTrusted` remain separate.

Use `AtomicFile` for synced atomic replacement and a single serialized native Kotlin storage service for mutual exclusion. `AtomicFile` is not a lock. A malformed file, mismatched installation ID, missing key with an existing file or failed MAC moves to `INTEGRITY_LOCKED`; never generate a replacement MAC key over an existing state file.

`noBackupFilesDir` is excluded from Android Auto Backup. The HMAC key is not exported and neither state nor key is included in portable backup.

## 6. Action evidence and canonical materialization

### 6.1 CompletionTimeEvidence

The schema is in `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_6.sql`.

It stores:

- generated `id`, `profileId`, event type and target ID;
- `clientActionId` for request idempotency;
- trust state and evidence quality at capture;
- resolution status;
- observed wall time and elapsed realtime;
- optional boot count/session and anchor revision;
- IANA timezone snapshot and observed offset;
- nullable resolved UTC and resolved offset;
- immutable source payload/hash and reward plan/hash.

It deliberately does not store an observed wall-clock local date as a canonical field.

Evidence qualities:

| Quality | `resolvedUtcMs` | Calendar eligibility |
|---|---:|---|
| `TRUSTED_ANCHOR_CHAIN` | Required | Eligible |
| `BOOT_STABILITY_ASSUMED` | Required after the observation boundary | Eligible only for events captured after the new assumed root anchor; the exact boundary event remains unresolved |
| `UNVERIFIED_BOOT` | NULL | Never backfilled |
| `UNVERIFIED_RESTORE` | NULL | Never backfilled |
| `UNVERIFIED_STORAGE` | NULL | Never backfilled |
| `UNVERIFIED_INTEGRITY` | NULL | Never backfilled; no reward component may be granted |
| `LEGACY_UNVERIFIABLE` | NULL | Historical display only; no new grants |

Resolution statuses:

- `pending` — valid same-boot evidence inserted inside the SQL transaction before canonical row materialization; must not remain committed;
- `materialized` — matching canonical completion exists;
- `unverifiable` — action is retained but has no canonical calendar completion;
- `legacy_materialized` — migration-only evidence linked to a historical canonical completion.

Only an AFTER INSERT trigger on the corresponding canonical completion may transition `pending → materialized`. All other evidence fields are immutable. A committed pending record is an integrity finding; no automatic reward reconciliation is attempted.

### 6.2 Canonical completion rules

For trusted evidence, in one SQL transaction:

1. Resolve idempotency and validate source payload.
2. Insert `CompletionTimeEvidence` with `pending` status and a verified `resolvedUtcMs`.
3. Resolve the appropriate schedule/period and timezone from that UTC instant.
4. Insert `HabitCompletion`, `TaskCompletion` or `GoalCompletion` with the same `(profileId,id)`.
5. The canonical-table trigger consumes the evidence and changes it to `materialized`.
6. Insert reward decisions and any eligible RewardGrant/CurrencyTransaction rows.
7. Commit; the UI presents the canonical result only after commit.

For unverified evidence:

1. Insert `CompletionTimeEvidence` with `unverifiable` and NULL resolved UTC.
2. Do not insert canonical completion with a guessed date.
3. Create final reward decisions in the same transaction; only genuinely non-calendar `NONE` components may be granted.
4. Mark DAY/PERIOD components `unverifiable`; never grant them after the observation later completes.
5. UI displays a captured action with an explicitly unverified date. It does not consume occurrence keys, streaks, goal progress or the daily paid slot.

A later verified action is a new action with a new `clientActionId`; no retroactive promotion is performed.

## 7. Reward dependency and ledger rules

`dependencyClass` is assigned per reward component:

- `NONE`: no calendar or daily/period limit dependency;
- `DAY`: local day, day key, daily limit or five paid habit completions/day dependency;
- `PERIOD`: week/other calendar period or period-dependent streak/goal dependency.

XP is not automatically NONE; if capped per day it is DAY. Bloom Coins are at least DAY. Every decision is tied to a hash-verified component snapshot.

`CompletionRewardDecision` stores immutable final statuses:

- `granted` / `satisfied_existing` — exact matching RewardGrant required;
- `skipped` — valid time but component not awarded by configuration/cap/rule;
- `unverifiable` — calendar-dependent component could not be proven.

There is no persisted `pending` decision state. This removes the need for a background `RewardReconciler`; no calendar grant is deferred to a later moment. The completion transaction writes decision and economic ledger rows together.

`RewardGrant` remains the component reward / XP ledger. `CurrencyTransaction` remains the only Bloom Coins ledger. The decision table never stores a balance or becomes a second ledger.

## 8. File/database ordering and crash consistency

TimeGuard file and SQLCipher cannot share a transaction. The required order for a verified action is:

1. Acquire the serialized TimeGuard operation.
2. Read and evaluate time sample.
3. Durably write updated TimeGuard state via AtomicFile.
4. Release the file operation lock with its revision/anchor snapshot.
5. Start `BEGIN IMMEDIATE` and commit evidence, canonical completion, decisions and grants atomically.

If file persistence fails, save the action as `UNVERIFIED_STORAGE` if the SQLCipher DB is healthy; no calendar grant is issued. A `NONE` component may be granted only if TimeGuard is not `INTEGRITY_LOCKED` and the rule is truly calendar-independent.

If the process stops after step 3 but before SQL commit, only the time anchor advances; no completion or reward is displayed. If SQL fails, the whole transaction rolls back. The next action recomputes from the last trusted monotonic anchor.

A critical HMAC/state or DB/evidence mismatch enters `INTEGRITY_LOCKED`; it is not repaired by merely waiting.

## 9. Restore, rotation, migration and purge

### 9.1 Key rotation

The existing `restore_journal.json` must prove `operation=key_rotation`, same installation, old/new key IDs and old/new database generations. After new main is validated and active key pointer switched, update the TimeGuard database-generation receipt while preserving anchors. Do not delete rollback or operation journal until this update is durable and verified.

### 9.2 Restore

After successful DB swap and validation, invalidate old anchors and write `RESTORE_UNVERIFIED` with new `restoreId`/generation. Only then finalize restore journal and delete rollback. If the TimeGuard update fails, retain journal/rollback and block repository writes. On a confirmed rollback to the same original DB/generation, retain prior anchors only when journal evidence proves the exact rollback.

### 9.3 Migration

Schema migration is distinct from restore and must have a durable migration receipt including operation ID, old/new database generation and schema version. TIME-001 is added before Android 1.0 release; therefore the existing 2.5→2.6 reference migration is updated to import `LEGACY_UNVERIFIABLE` evidence for old HabitCompletion and TaskCompletion rows. It preserves canonical history and does not fabricate GoalCompletion or new reward decisions/grants. Since no Draft 0.4 database was released, Draft 0.6 remains schema version/user_version 26; any already-created local Draft 0.4 test DB must be rebuilt from source or migrated using a separate test-only repair path.

### 9.4 Profile purge

The device-local TimeGuard anchor survives a same-installation profile purge. The purge journal must update the DB-generation receipt before final cleanup. SQL child-before-parent order includes CompletionRewardDecision before RewardGrant/evidence, canonical completions before CompletionTimeEvidence, then the remaining profile tables.

## 10. SQL schema delta

Draft 0.6 tightens the evidence-quality CHECK contract:

- `CompletionTimeEvidence`;
- `CompletionRewardDecision`;
- composite evidence FK from `HabitCompletion`, `TaskCompletion`, `GoalCompletion`;
- target/type/evidence and reward-decision integrity triggers;
- immutable-profile and purge-gate guards for both tables;
- REPLACE/duplicate guards for all unique evidence/decision keys.

Current validated SQLite DDL totals: 34 tables, 112 indexes, 189 triggers; `PRAGMA integrity_check=ok`, `foreign_key_check` empty, `user_version=26`.

## 11. Validation status

Executed locally against ordinary SQLite:

- Existing SQL/domain regression suite: 14/14 PASS.
- TIME-001 SQL evidence/reward tests: 9/9 PASS.
- 2.5→2.6 logical reference migration: 17/17 PASS; migrated one HabitCompletion and one TaskCompletion with legacy evidence, zero invented GoalCompletion, preserved coin balance and XP.
- DDL integrity/FK smoke test: PASS.

Not yet executed: SQLCipher/Drift native binding, Android Keystore HMAC, `BOOT_COUNT` app-level access on target OEM devices, real `AtomicFile` crash behavior, manifest receiver delivery, force-stop/reboot/deep-sleep tests. The migration remains a logical reference fixture, not proof of a physical historical 2.5 Drift DB.

## 12. Next device gates

1. Build Android bridge for wall/elapsed/bootCount/timezone sample capture.
2. Validate `BOOT_COUNT` access on each supported API/OEM device; if unavailable, fail closed for persisted chain.
3. Implement HMAC-SHA256 Keystore key lifecycle and `AtomicFile` serialization.
4. Register system `TIME_SET`/`TIMEZONE_CHANGED` manifest receiver and foreground `TIMEZONE_OFFSET_CHANGED` observer; verify supported delivery; startup/foreground checks remain mandatory.
5. Run process death, deep sleep, clock step forward/back, reboot during observation, restore/key-rotation recovery and HMAC tampering tests.
6. Measure drift/tolerance/sample-gap parameters before fixing release thresholds.


## 11. Draft 0.3 schema guard refinements

- DDL constrains trust-state/evidence-quality combinations: only TRUSTED/TIME_ANOMALY can use TRUSTED_ANCHOR_CHAIN; BOOT_STABILITY_ASSUMED is separate and may be used for resolved events after the observation boundary; INTEGRITY_LOCKED maps to UNVERIFIED_INTEGRITY; LEGACY_IMPORT maps to LEGACY_UNVERIFIABLE.
- Every canonical completion's `completedAtUtc` and `timezoneSnapshot` must exactly equal the evidence values.
- CompletionRewardDecision may be inserted only after evidence is `materialized` or final `unverifiable`; it cannot point to transaction-internal `pending`.
- A BEFORE INSERT trigger on RewardGrant checks source evidence and that the exact component key/type exists in rewardPlanSnapshotJson. Unresolved evidence may grant only `NONE`; INTEGRITY_LOCKED blocks all completion-sourced grants.


## 13. Android-native prototype implementation (Draft 0.3)

The current isolated probe implements the pure Kotlin `TimeGuardEngine`, Android `TimeGuardStateStore` (AndroidKeyStore HMAC-SHA256 + AtomicFile + directory fsync), serialized `TimeGuardRuntime`, manifest `TimeSetReceiver`, foreground clock sampling and Dart MethodChannel bridge. The state store is under `noBackupFilesDir/time/time_state.json`. Steady-state samples do not cause file rewrites; the live sample is returned to the caller for each operation.

`bootSessionId` is generated deterministically as a name-based UUID from the persisted installationId and current BOOT_COUNT. A trusted-anchor revision is surfaced separately as `anchorRevision`. Evidence quality maps exactly to SQL DDL: `TRUSTED_ANCHOR_CHAIN`, `BOOT_STABILITY_ASSUMED`, `UNVERIFIED_BOOT`, `UNVERIFIED_RESTORE`, `UNVERIFIED_INTEGRITY`.

Database-context transition policy lives in the pure Kotlin engine so it is JVM-testable. A restore into a fresh installation still enters `RESTORE_UNVERIFIED`; key rotation/migration/purge preserve the anchor only when `restoreId` remains unchanged and an existing database binding is present. Unexpected generation/restoreId changes fail closed.

Local validation: 16/16 Kotlin/JVM tests; 46/46 source-contract checks; 17/17 Android project-preparation fixtures; 13/13 TIME-001 SQL tests; 14/14 economy/domain tests; 17/17 logical migration tests. The local JUnit tests used a JUnit shim; Android framework sources and instrumentation tests have not run in the container. `connectedDebugAndroidTest` is wired into the workflow to exercise Keystore HMAC, tamper detection, missing state/key and AtomicFile backup recovery on the hosted emulator.

The probe still uses a synthetic database generation; it does not read the actual main-app DatabaseMetadata or operation journal and it does not write CompletionTimeEvidence or invoke RewardEngine. Production integration remains a separate gate.
