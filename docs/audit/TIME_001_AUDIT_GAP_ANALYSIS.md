# TIME-001 — audit gap analysis

Дата: 2026-12-29
Ветка/HEAD: `ci/fix-bootstrap` / `aaed1cef4766a18a620dfe2ad2a14e7d11346574`
Статус: prototype present; Android 1.0 acceptance is not proven.

## Что уже реализовано

- В `apps/android_storage_probe/tool/android_templates/timeguard/TimeGuardEngine.kt`
  объявлены пять состояний: `TRUSTED`, `TIME_ANOMALY`, `BOOT_UNVERIFIED`,
  `RESTORE_UNVERIFIED`, `INTEGRITY_LOCKED`.
- Pure Kotlin policy использует `elapsedRealtimeMs`, отдельные `lastObserved` и
  `lastTrusted`, `BOOT_COUNT`, 24-часовое окно наблюдения и сброс monotonic anchor
  при reboot. Во время same-boot anomaly расчёт использует ожидаемое UTC по trusted
  anchor, а не изменённые wall-clock значения.
- `TimeGuardStateStore.kt` содержит Android Keystore HMAC и `AtomicFile` под
  `noBackupFilesDir`; `TimeGuardRuntime.kt` сериализует доступ внутри процесса.
- `TimeSetReceiver.kt` и `MainActivity.kt` подключают time/timezone broadcasts;
  `time_guard_bridge.dart` экспортирует snapshot через MethodChannel.
- `applyDatabaseContext()` различает `restore`, `key_rotation`, `migration`,
  `purge` и `normal` в pure policy; после restore очищается trusted anchor.
- Pure Kotlin and source-contract tests покрывают state-machine cases, но это не
  runtime-доказательство Android framework, Keystore, broadcast или Flutter channel.

## Пробелы и противоречия

### 1. Приоритет состояний

ADR задаёт порядок `INTEGRITY_LOCKED > RESTORE_UNVERIFIED > TIME_ANOMALY >
BOOT_UNVERIFIED > TRUSTED`. Код явно удерживает `INTEGRITY_LOCKED`, но не содержит
единой функции нормализации/приоритета. В отдельных ветках `bootChanged` и
`sample.bootCount == null` состояние выбирается локальными `when`; это трудно
аудировать при одновременных restore, anomaly и reboot. Нужен unit/property test
для всех пар переходов и единый helper, если он не изменит принятую модель.

### 2. Reward/evidence boundary отсутствует

`TimeGuardAssessment` выставляет `canGrantNonCalendarRewards` и
`canGrantCalendarRewards`, но в репозитории нет RewardEngine, completion evidence
repository или SQL transaction, который принимает этот результат перед созданием
`HabitCompletion`/`RewardGrant`. Поэтому доказано только policy decision, а не
правило «факт выполнения сохраняется, календарная награда не начисляется».

### 3. `restore_journal.json` не является источником доказательства restore

`applyDatabaseContext()` получает строку `operation` и `databaseGeneration` через
MethodChannel. Он проверяет согласованность полей, но не читает и не аутентифицирует
`tools/backup_restore_probe/restore_journal.json` и не связывает transition с
owner token/operation ID. В production restore/key rotation/migration можно будет
различить только после интеграции с реальным journal service. Нельзя считать
текущую проверку эквивалентом restore-journal доказательства.

### 4. Network/AUTO_TIME

`SystemClock.currentNetworkTimeClock()` передаётся как диагностический sample, но
policy не использует его для re-anchor. Это соответствует запрету считать network
time самостоятельным доказательством, однако нет отдельного regression test,
который меняет только `networkUtcMs` и доказывает неизменность trust state.

### 5. Device/runtime proof

Не выполнены в текущем окружении: Gradle/JUnit Android tests, AndroidX
instrumentation, Keystore HMAC, `AtomicFile` recovery, `Settings.Global.BOOT_COUNT`,
`SystemClock.elapsedRealtime()` across reboot/deep sleep, manifest broadcast delivery,
Flutter MethodChannel, SQLCipher/Drift and reward transaction. Hosted runs for the
current HEAD were still in progress at reassessment time.

## Требуемые тесты

1. Pure policy: explicit precedence matrix; same-process stop/resume preserves the
   24-hour observation; reboot resets it; reboot during anomaly preserves cause.
2. Pure policy: restore, migration and key rotation transitions with valid/invalid
   journal receipts; duplicate restore ID; old generation; unknown operation.
3. Pure policy: network time/AUTO_TIME changes never create trust or re-anchor;
   elapsed regression locks integrity; no historical calendar reward is backfilled.
4. Domain/SQL integration: unverified completion evidence is stored; DAY/PERIOD
   decisions are `unverifiable`; NONE may grant only with exact evidence binding;
   no duplicate historical grant after trust recovery.
5. Android instrumentation: real Keystore/AtomicFile, missing key/state, tamper,
   force-stop, reboot, time/timezone broadcasts and BOOT_COUNT behavior.
6. Flutter integration: actual MethodChannel and SQLCipher DB context transition.

## Изменения по слоям

- **Kotlin:** only isolated policy/runtime hardening and tests are safe now. Do not
  add a fake production RewardEngine. Integrate real restore journal and database
  metadata only when the owner confirms the existing backup/rotation contract.
- **Dart:** keep `TimeGuardBridge` as a fail-closed boundary; production completion
  service must consume the snapshot before calendar writes. No change is made here
  without a real application layer.
- **SQL:** no schema change at this stage. Existing TIME-001 DDL guards remain the
  contract; they do not replace application evidence/reward orchestration.
- **Specification:** no rewrite. ADR-TIME-001 is the accepted decision; thresholds
  remain device-validation parameters as explicitly stated there.

## Decision / blocker

Independent parts can be tested and the current prototype can be audited further,
but complete TIME-001 cannot be declared implemented without the missing production
completion/reward layer and real restore journal integration. Creating those layers
inside the storage probe would be a fictitious production implementation and is
therefore intentionally not done. This is an Android 1.0 release blocker requiring
the owner to provide or approve the application/domain integration boundary.
