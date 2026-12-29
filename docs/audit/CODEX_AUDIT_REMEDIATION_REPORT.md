# Project Bloom — audit remediation report

Дата: 2026-12-29
Рабочая ветка: `ci/fix-bootstrap`
Актуальный локальный HEAD: `4793bdec6d31221cac57b9a0536a0c8bed98fd1c`
Удалённый HEAD на начало работы: `aaed1cef4766a18a620dfe2ad2a14e7d11346574`

## Выполнено

### AUD-003 — XP projection

Исправлен `database/migrations/2.5_to_2.6/migrate_reference.py`:

- после legacy backfill сумма XP `RewardGrant` явно проецируется в `Pet.experience`
  до установки production projection triggers и до commit той же транзакции;
- отрицательный итог XP отклоняется без изменения cache;
- invariant проверяет одновременно ledger и фактическое `Pet.experience`;
- добавлены проверки нулевого XP, положительного XP, нескольких grants, допустимой
  отрицательной correction, отрицательного итогового баланса, rollback, закрытия и
  повторного открытия БД, а также безопасного повторного запуска с существующим
  destination.

Статус: **исправлено в reference migration**, но это не production 2.5 Drift/
SQLCipher migration. Исправление сохранено commit `cbb76a982e7d17a238fa36f77a225dda6719e407`.

### AUD-007 — serialization в backup harness

В `tools/backup_restore_probe/backup_restore_probe.py` добавлены:

- `OperationLock` на OS file-lock уровне с owner token;
- сериализация `prepare` и `recover` для операций swap/rotation;
- уникальные временные имена с очисткой orphan artifacts;
- operation ID, связанный с owner token;
- тест конкурирующего владельца lock.

Статус: **частично исправлено** для Python reference harness. Это не доказательство
межпроцессной защиты Flutter isolates или Android production service. Purge/migration
и реальный backup service отсутствуют и не были фиктивно добавлены. Исправление
сохранено commit `4793bdec6d31221cac57b9a0536a0c8bed98fd1c`.

### Этап 0 и TIME-001

- создан `docs/audit/CODEX_AUDIT_REASSESSMENT.md` для всех AUD-001..AUD-012;
- создан `docs/audit/TIME_001_AUDIT_GAP_ANALYSIS.md`;
- старый `CODEX_AUDIT.md` сохранён в репозитории без подмены его snapshot-выводов;
- TIME-001 prototype не переписывался: pure Kotlin engine, state store, broadcast
  receiver и Flutter bridge уже существуют в изолированном storage probe.

## Остаточные статусы

- **AUD-001:** открыт — consumer application и application/domain/data слои отсутствуют.
- **AUD-002:** частично закрыт — state machine prototype есть, но нет production
  completion evidence/reward boundary, restore-journal integration и device proof.
- **AUD-004:** открыт — нет физической 2.5 Drift/SQLCipher schema и production migration.
- **AUD-005/AUD-006:** открыты — Android Keystore, SQLCipher native assets, WAL/SHM,
  backup/restore и key rotation в runtime не выполнялись.
- **AUD-008:** открыт — DDL не связан с generated Drift model. Следующий безопасный
  шаг: derived schema manifest/introspection validator, не выбор нового source of truth.
- **AUD-009:** открыт — SQL guards проходят reference scenarios, но RewardEngine и
  repository protocol отсутствуют. Минимальный контракт: stable source ID,
  component key, grant batch, fingerprint, transactional atomicity, retry returning
  existing result, cancellation before commit, concurrent duplicate conflict и
  сохранение существующих UNIQUE constraints.
- **AUD-010:** частично закрыт через TIME-001 SQL guards, но timestamp trust остаётся
  domain boundary.
- **AUD-011:** открыт — runtime privacy/consent enforcement отсутствует.
- **AUD-012:** открыт — workflow содержит нужные команды, но актуальные remote runs
  на исходном HEAD падают на Android SQLCipher integration; локальные commits не
  отправлялись и потому CI для них не запускался.

## Android 1.0 privacy gates

До release должны быть обязательными: отсутствие сетевых side effects до explicit
consent; allowlist логирования без текста дневника, токенов, ключей и raw backup
payload; повторная OS permission reconciliation после restore/device change;
re-consent для purpose/version mismatch; profile/data purge с удалением database,
sidecars, journals, backup staging and derived artifacts; manifest/data-extraction
audit; отсутствие Health Connect, спортивных интеграций, рекламы и реальных платежей
в Android 1.0.

## Реально выполненные проверки

- Проверен актуальный remote HEAD и refs `ci/fix-bootstrap`/`main`.
- Проверено сравнение ветки с `main` и последние GitHub Actions через GitHub API.
- Для remote HEAD `aaed1cef` оба актуальных run завершились `failure`: jobs
  `python-reference-tests` и `analyze-unit-and-build` были `success`, а
  `android-emulator-integration` упал на шаге `Run SQLCipher integration test on
  Android emulator`. Эти runs не включают локальные commits `cbb76a9` и `4793bde`.
- `git diff --check` прошёл перед обоими локальными commits.
- Обычные Python, Flutter, Dart, Java, Gradle, Kotlin compiler и `adb` в текущем
  окружении не обнаружены. Поэтому migration tests, backup unittest, source-contract
  Python tests, Kotlin/Gradle tests, Flutter analyze/test/build и emulator tests в
  этой сессии **не запускались**. PASS из repository summaries не повышены до
  independently executed PASS.

## Непроверенные компоненты

Реальный Flutter/Dart/Drift build; SQLCipher 4 `cipher_version` и wrong-key runtime;
Android Keystore lifecycle; Android `AtomicFile`/HMAC instrumentation; WAL/SHM;
force-stop/reboot/deep sleep; `BOOT_COUNT`; time broadcasts; Flutter MethodChannel;
physical 2.5 migration; Android A→B backup/restore; power-loss fault injection;
consumer UI/domain/repositories/RewardEngine; consent/network/log scrub; release
APK/AAB signing/R8/ABI inspection; GitHub Actions run containing these local commits.

## Требует решения владельца

1. Предоставить/утвердить production application/domain integration boundary для
   TIME-001, включая completion evidence и RewardEngine, вместо расширения probe.
2. Предоставить физическую 2.5 schema/fixtures для production migration.
3. Определить supported Android devices/API/ABI и разрешённые thresholds TIME-001.
4. Подключить настоящий Android runtime/CI runner для SQLCipher, Keystore, backup,
   reboot и instrumentation evidence.

## Release blockers

Android 1.0 остаётся заблокирован отсутствием consumer application, production
RewardEngine/repository layer, physical migration, real SQLCipher/Keystore/backup
validation, privacy enforcement and completed CI/device evidence. Никаких фиктивных
PASS или production implementations для этих компонентов не добавлялось.
