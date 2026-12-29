# ADR-TIME-001 — Device-local time trust and calendar reward eligibility

- **Project:** Project Bloom 2.6 / Android 1.0
- **Status:** Accepted for prototype; production/device validation required
- **Revision:** 0.3
- **Date:** 29 December 2026
- **Decision scope:** Android local time, completion evidence, calendar rewards, reboot/restore/key-rotation recovery
- **Related decisions:** TX-001, DBENC-001, portable backup/restore and key rotation ADR

## Context

Android wall-clock time can be changed independently of the monotonic clock. The current completion tables require canonical calendar fields; a newly installed, rebooted or restored installation may not yet have a defensible local time anchor. Writing an unverified wall-clock date into canonical completion fields can consume a unique `occurrenceKey`, distort daily limits and contaminate period calculations.

TIME-001 separates five concepts:

1. the device's current trust state;
2. the evidence captured when the user performs an action;
3. the canonical calendar completion, if the evidence supports one;
4. the decision for each reward component;
5. the economic result, which remains in the existing ledgers.

## Decision

### Clock sources and continuity

- `SystemClock.elapsedRealtime()` is the elapsed-time source within one Android boot. It is monotonic and includes deep sleep.
- `System.currentTimeMillis()` is an observed wall-clock sample only. It is not promoted to a trusted anchor after an anomaly.
- `Settings.Global.BOOT_COUNT` (API 24+) is the primary persisted reboot discriminator where the target device permits reading it. A missing, denied, malformed or inconsistent value breaks the persisted monotonic chain; do not infer continuity from `elapsedRealtime()` alone after process restart.
- `bootSessionId` is a random installation-local identifier created for each observed boot session and persisted in `time_state.json`. It supplements, but does not replace, `BOOT_COUNT`.
- If `BOOT_COUNT` cannot be read on a supported device, the implementation must fail closed for cross-process continuity and remain unverified until a safe new observation window completes. This is a device-validation gate, not a reason to guess.
- `SystemClock.currentNetworkTimeClock()` is optional diagnostic input only. It is not a security root or source of calendar truth.

Within one confirmed boot session:

```text
expectedUtcMs = lastTrusted.wallUtcMs
              + (elapsedNowMs - lastTrusted.elapsedRealtimeMs)
clockOffsetMs = wallNowMs - expectedUtcMs
```

A wall-clock anomaly does not invalidate a still-continuous monotonic chain. While that chain is valid, completion timestamps and calendar eligibility use `expectedUtcMs`, not the shifted wall clock. A suspected or confirmed wall-clock value is never used to re-anchor the chain.

Threshold values (`clockAnomalyThresholdMs`, `clockDriftToleranceMs`, maximum observation sample gap and sampling policy) remain open until measurements on supported Android devices. Use hysteresis; the anomaly-entry threshold must exceed the recovery tolerance.

### Five trust states

Priority is:

`INTEGRITY_LOCKED > RESTORE_UNVERIFIED > TIME_ANOMALY > BOOT_UNVERIFIED > TRUSTED`.

| State | Meaning | Calendar event treatment |
|---|---|---|
| `TRUSTED` | A valid same-boot anchor chain is available | Resolve from `expectedUtcMs` |
| `TIME_ANOMALY` | Wall clock differs materially from the expected monotonic projection | Continue resolving from the valid chain; never use shifted wall time |
| `BOOT_UNVERIFIED` | Initial anchor or reboot has no trusted same-boot predecessor | Save action evidence; no canonical calendar completion |
| `RESTORE_UNVERIFIED` | Database restore invalidated device-local time continuity | Save action evidence; no canonical calendar completion |
| `INTEGRITY_LOCKED` | HMAC/state integrity failure or a critical database/time-state inconsistency | Block every reward grant, including NONE; evidence may be retained as `UNVERIFIED_INTEGRITY` only when the DB itself remains safely writable |

A reboot after `TIME_ANOMALY` preserves the anomaly cause. The state remains `TIME_ANOMALY` while its monotonic chain is marked broken and the boot observation runs; it must not silently downgrade to an ordinary `BOOT_UNVERIFIED` state.

### Re-establishing an anchor after reboot or restore

- First install, missing valid anchor, reboot, or restore starts a fresh 24-hour observed-stability window.
- The 24-hour duration is measured by `elapsedRealtime()` within the new boot. A reboot during the window resets it completely.
- Time changes, excessive observation gaps, missing boot continuity or new anomalies reset/extend the observation according to the final parameterized state machine.
- Actions captured during the window receive `UNVERIFIED_BOOT` or `UNVERIFIED_RESTORE`, have no `resolvedUtcMs`, and are permanently ineligible for DAY/PERIOD rewards. They are never backfilled after trust returns.
- After a complete stable window, a new local anchor may be accepted with root quality `BOOT_STABILITY_ASSUMED`. This is an operational assumption about wall-clock stability, not proof of absolute UTC.
- Subsequent events on the same boot may use the resulting monotonic chain. Their evidence quality is `TRUSTED_ANCHOR_CHAIN`; the installation's root-anchor limitation remains documented.

A stable 24-hour window cannot prove that the wall clock was correct at the first observation. Without an independent trusted time service, a local-only application cannot guarantee absolute UTC after reboot.

### Time-change broadcasts

Use a manifest-declared receiver for `ACTION_TIME_CHANGED` and `ACTION_TIMEZONE_CHANGED` as a supplemental signal: Android lists `TIME_SET` and `TIMEZONE_CHANGED` among implicit-broadcast exceptions, so these may be received by manifest receivers on modern Android. The receiver performs only a short observation and durable state update. Also recheck on app startup, foreground and immediately before calendar-dependent operations. A force-stopped package may miss changes; startup reconciliation remains mandatory.

Timezone changes are not UTC clock anomalies. Apply existing `TimezoneTransition` rules; do not create a new transition for a DST offset change inside the same IANA zone.

### Completion evidence and canonical facts

Add `CompletionTimeEvidence` as a durable record of an attempted user action. Its ID is preallocated and reused as the canonical completion ID if verified.

- With `TRUSTED_ANCHOR_CHAIN`, insert evidence, the matching canonical completion, reward decisions and any allowed grants in one SQL transaction.
- Without verified calendar time, insert evidence with `resolutionStatus='unverifiable'`; do not insert `HabitCompletion`, `TaskCompletion` or `GoalCompletion` with a guessed date.
- The UI may show an unverified captured action, but it does not count toward streaks, goal progress, calendar summaries, reminder firing checks or the five-paid-habit-completions/day slot.
- A later verified action is a new action with a new `clientActionId`; the earlier unverified action is not promoted or backfilled.
- Historical canonical completions imported from 2.5 receive `LEGACY_IMPORT` / `LEGACY_UNVERIFIABLE` / `legacy_materialized` evidence. Their existing rows and ledger entries are preserved; no historical grants are created.

`CompletionTimeEvidence` contains the target type and ID, `clientActionId`, capture trust state, evidence quality (including `UNVERIFIED_INTEGRITY`), wall and monotonic readings, boot identifiers, timezone snapshot, optional resolved UTC/offset, a minimal source payload snapshot and its SHA-256, and the reward-plan snapshot/hash. DDL constrains allowed trust-state/evidence-quality pairs. It does not store a guessed observed local date as a canonical fact.

Each canonical completion table gains composite FK `(profileId,id)` to `CompletionTimeEvidence(profileId,id)` and a BEFORE INSERT guard requiring matching target/type, `resolutionStatus='pending'`, `resolvedUtcMs IS NOT NULL`, `evidenceQuality='TRUSTED_ANCHOR_CHAIN'`, `completedAtUtc=resolvedUtcMs` and an equal timezone snapshot. Its AFTER INSERT trigger changes evidence to `materialized`. The payload is immutable; only this trigger-owned `pending → materialized` transition is allowed.

A committed `pending` evidence row is an invariant violation. Startup/domain audit records an `IntegrityFinding` and blocks calendar-sensitive operations. It is not automatically reconciled into a completion or reward.

### Reward dependency and decision records

Each reward component is assigned exactly one dependency class:

- `NONE` — neither eligibility nor amount depends on local date, day, period, daily cap or a period calculation.
- `DAY` — depends on local date/day or a daily limit, including the five paid habit completions/day rule.
- `PERIOD` — depends on a week or another calendar period.

Class is determined by the actual component rule, not its `rewardType`; XP can be DAY if it is daily-capped. Bloom Coins are at least DAY because their ledger and paid-completion limits are calendar-dependent.

Add `CompletionRewardDecision` as an immutable explanation of each component outcome. It is not a ledger. Final statuses are `granted`, `satisfied_existing`, `skipped` or `unverifiable`; there is no persisted pending state and no background reward reconciler.

- A component may be granted only when its dependency class is eligible for the evidence quality.
- An unverified event may receive a `NONE` component if its rule truly has no calendar dependency and the system is not `INTEGRITY_LOCKED`.
- DAY/PERIOD components for unverified evidence are recorded as `unverifiable` in the same transaction. They are never granted later.
- Granted decisions must reference an exact `RewardGrant` with matching evidence ID as `sourceId`, component key and source type. Decision dependency class must equal the class in the immutable reward-plan snapshot. A RewardGrant BEFORE INSERT guard independently requires the matching evidence to be materialized (or unresolved evidence plus a NONE component present in the immutable reward-plan snapshot); `INTEGRITY_LOCKED` blocks all completion-sourced grants. Reward decisions cannot be inserted while evidence remains transaction-internal `pending`.
- Actual coins remain exclusively in `CurrencyTransaction`; actual component rewards and XP remain exclusively in `RewardGrant`.

No new economic ledger is created. Existing `RewardGrant` and `CurrencyTransaction` idempotency, append-only and transaction rules remain authoritative.

### Durable local TimeGuard state

Store `time_state.json` under `noBackupFilesDir/time/`, protected by an installation-scoped HMAC-SHA256 key in Android Keystore.

- Write using `AtomicFile` (or equivalent synced atomic replacement) through one serialized native Kotlin storage service. `AtomicFile` does not provide locking.
- Keep `lastObserved` separate from `lastTrusted`; a suspicious sample updates only the former.
- State includes `installationId`, `revision`, current state/reason, database generation and restore ID, boot session/count, last observed sample, trusted anchor/revision/quality, active observation, last anomaly, pending timezone change and bounded transition history.
- `noBackupFilesDir` and the MAC key are excluded from portable backup. Android Auto Backup also excludes `getNoBackupFilesDir()`.
- Missing key with existing state, HMAC failure, malformed state or installation mismatch is fail-closed; never generate a replacement key over an existing state file.
- HMAC does not prevent rollback to an older correctly signed file; that remains a documented residual risk.

### Restore, key rotation, migration and purge

- **Key rotation:** preserve time anchors only when the existing operation journal proves a same-device key rotation. Update the database-generation receipt before deleting rollback/journal. If the receipt cannot be durably updated, leave the file-operation journal and rollback artifacts intact and keep writes blocked.
- **Restore:** after the new database is validated, write `RESTORE_UNVERIFIED`, invalidate old anchors, and save restore ID/generation receipt before finalizing journal cleanup. A failed/ambiguous state update keeps recovery artifacts and writes blocked.
- **Migration:** schema migration is not restore. Preserve anchors only when an authenticated/validated migration receipt proves old/new generation, schema version and operation ID. The 2.5→2.6 reference migration predates TIME-001 and therefore imports legacy evidence; the app starts a new observation window.
- **Profile purge:** the device-local anchor can survive a profile purge on the same installation, but its database-generation receipt must be updated through the purge journal before file/journal cleanup.

## Consequences

**Positive:**
- A time change does not destroy a valid same-boot monotonic chain.
- Unverified dates cannot consume canonical occurrence keys.
- Calendar rewards are never retroactively granted from later clock stability.
- No transaction is required across the file-based TimeGuard state and SQLCipher DB; the file is durably advanced before SQL begins.
- Existing reward ledgers and idempotency are retained.

**Costs / limitations:**
- Adds `CompletionTimeEvidence` and `CompletionRewardDecision`.
- Adds completion FKs/guards and requires matching profile-purge order.
- The UI must distinguish captured-but-unverified actions from canonical completion facts.
- A stable post-reboot window cannot prove absolute UTC at its start.
- Clock changes that occur and are reversed while the application is force-stopped can remain undetected.
- Local HMAC does not provide complete anti-rollback protection.
- `BOOT_COUNT` read behavior, native Keystore/HMAC and receiver behavior must be validated on supported Android targets.

## Validation gates

- State-machine unit/property tests and event-order tests with thresholds injected, not frozen as release values.
- SQL integration tests for evidence/completion/reward atomicity, unique occurrences, no REPLACE, immutability and purge order.
- 2.5 reference-migration tests that backfill legacy evidence without new awards.
- Crash injection between TimeGuard file persistence and SQL commit.
- HMAC/AtomicFile failure and rollback simulations.
- Restore, key rotation, migration and purge fault-injection tests.
- Android device tests for elapsed time across deep sleep, reboot detection, `BOOT_COUNT` access, manifest time receiver, Keystore HMAC and durable file writes.

## References checked 2026-12-29

- Android SystemClock: https://developer.android.com/reference/android/os/SystemClock
- Android Settings.Global.BOOT_COUNT: https://developer.android.com/reference/android/provider/Settings.Global#BOOT_COUNT
- Android Intent.ACTION_TIME_CHANGED: https://developer.android.com/reference/android/content/Intent#ACTION_TIME_CHANGED
- Android implicit-broadcast exceptions (`TIME_SET`, `TIMEZONE_CHANGED`): https://developer.android.com/develop/background-work/background-tasks/broadcasts/broadcast-exceptions
- Android Auto Backup / `getNoBackupFilesDir()`: https://developer.android.com/identity/data/autobackup
- Android AtomicFile and absence of locking semantics: https://developer.android.com/reference/android/util/AtomicFile
- Android Keystore: https://developer.android.com/reference/android/security/keystore/KeyGenParameterSpec


### Revision 0.3 — DDL guard tightening

- Bind `evidenceQuality` to the captured trust state; add `UNVERIFIED_INTEGRITY` for safely persisted evidence captured while TimeGuard is `INTEGRITY_LOCKED`.
- Require canonical `completedAtUtc` and timezone snapshot to equal the evidence values.
- Disallow reward decisions before evidence is materialized/unverifiable.
- Add an independent RewardGrant guard: the exact component must exist in the evidence reward-plan snapshot; unresolved evidence may issue only NONE; INTEGRITY_LOCKED blocks every grant.
- Ordinary-SQLite regression evidence increased to 11 TIME-001 tests; not a SQLCipher/Android acceptance.
