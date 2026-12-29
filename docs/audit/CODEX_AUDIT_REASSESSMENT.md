# Project Bloom — reassessment of AUD-001..AUD-012

Дата: 2026-12-29
Ветка: `ci/fix-bootstrap`
Актуальный HEAD: `aaed1cef4766a18a620dfe2ad2a14e7d11346574`
Сравнение: `main` = `e4492739c0a13c938ee677e5f8e64c73b9faa7b`

## Контекст проверки

Ветка содержит изменения после исходного snapshot: изолированный native TIME-001
prototype, Kotlin JVM tests, Android template/instrumentation tests и несколько CI
исправлений. Это не consumer Android application: в репозитории по-прежнему нет
production Flutter application, generated Drift schema, физической 2.5 БД и
подтверждённого hosted/device результата для актуального HEAD.

Последние GitHub Actions для `aaed1cef` на момент проверки: два запуска находятся
в `in_progress`. Предыдущие runs для `d47b2cc` и `d35ad15` завершились `failure`.
Записи `PASS` в документации не принимаются как доказательство runtime-проверки,
если соответствующий runtime в текущем окружении не запускался.

## Статусы замечаний

| ID | Актуален сейчас | Подтверждение текущим кодом | Уже устранён | Android 1.0 | Предлагаемый следующий шаг | Файлы к изменению |
|---|---|---|---|---|---|---|
| AUD-001 | Да | Да: есть probe/reference tooling, но нет consumer UI, application/domain/data слоёв и release app | Нет | Critical blocker | Зафиксировать минимальный vertical slice, не подменяя probe приложением | `README.md`, `docs/spec/*`, новые app/domain/data файлы |
| AUD-002 | Частично | Да: `TimeGuardEngine`, durable state и MethodChannel template существуют; нет production reward coordinator/DB evidence path и device run | Нет | Critical blocker | Сначала gap analysis; не расширять архитектуру без согласования, затем закрыть независимые тестовые пробелы | `docs/audit/TIME_001_AUDIT_GAP_ANALYSIS.md`, `apps/android_storage_probe/tool/android_templates/timeguard/*`, `tests/reference/test_time001.py` |
| AUD-003 | Нет для текущего локального HEAD | Да для исходного кода; исправление добавляет projection и фактическую проверку `Pet.experience` | Да, `cbb76a9` | High для production migration | Сохранить ту же invariant-проверку при появлении физической Drift/SQLCipher migration | `database/migrations/2.5_to_2.6/migrate_reference.py`, migration tests |
| AUD-004 | Да | Да: migration принимает реконструированный logical fixture, а не физическую 2.5 Drift/SQLCipher БД | Нет | Critical blocker | Получить schema manifest/анонимизированные fixtures и реализовать production staging migration | `database/migrations/2.5_to_2.6/*`, `docs/testing/*`, будущий Drift migration |
| AUD-005 | Да | Да: Keystore/SQLCipher код только в generated probe template; текущий runtime не выполнен на Android ABI | Нет | Critical blocker | Запустить реальный APK/emulator/device gate; не выдавать static/source contract за Keystore proof | `apps/android_storage_probe/tool/*`, generated `android/`, CI workflow |
| AUD-006 | Да | Да: backup harness использует AES-GCM и `TestKeyring` surrogate, не SQLCipher/Keystore | Нет | Critical blocker для backup | Сохранить surrogate как reference, добавить реальный Android backup path и fault matrix | `tools/backup_restore_probe/*`, Android backup service, CI |
| AUD-007 | Частично | Да для исходного harness; локальный fix добавляет OS file lock, owner token и unique temp artifacts | Частично, `4793bde` | High для production storage | Запустить concurrency/fault matrix и отдельно реализовать/проверить Android service serialization | `tools/backup_restore_probe/backup_restore_probe.py`, `tools/backup_restore_probe/tests/*` |
| AUD-008 | Да | Да: DDL не связан с generated Drift model/migrations; schema equivalence не автоматизирована | Нет | High | Сначала ввести manifest/introspection validator, затем подключить его к Drift/SQLCipher runtime | `database/schema/*`, новый manifest/validator, CI |
| AUD-009 | Да | Да: SQL guards есть, application `RewardEngine`/repository/concurrency protocol отсутствуют | Нет | High | Зафиксировать минимальный contract и тестировать существующие guards; не создавать фиктивный engine | `docs/audit/CODEX_AUDIT_REMEDIATION_REPORT.md`, `tests/reference/*` |
| AUD-010 | Да | Частично: DDL защищает ledger invariants, но trusted-time boundary остаётся domain responsibility | Нет | Medium/High | Связать reward acceptance с verified TimeGuard evidence только после согласования production integration | `database/schema/*`, TIME-001 integration, reward domain |
| AUD-011 | Да | Да: consent/permissions/network/logging enforcement отсутствуют в runtime | Нет | High для функций с данными | Подготовить Android 1.0 privacy gates; не добавлять Health Connect/analytics | `docs/audit/CODEX_AUDIT_REMEDIATION_REPORT.md`, будущий manifest/consent layer |
| AUD-012 | Да | Да: workflow стал лучше, но latest runs не завершены, прошлые runs падали; lockfile/coverage/device evidence отсутствуют | Нет | High | Исправлять только проверяемые CI gates, pin/reproduce dependencies, не считать job успешной без фактических Android tests | `.github/workflows/android-storage-probe.yml`, `pubspec.lock`, CI docs |

## Обновлённые выводы

- **TIME-001** больше не является полностью отсутствующим: pure Kotlin state machine,
  HMAC/AtomicFile template, broadcast receiver и Flutter bridge находятся в probe.
  Это изолированный prototype с заявленными, но не выполненными в текущем окружении
  Android instrumentation tests; production completion/reward path не подключён.
- **AUD-003** исправлен в локальном reference migration: теперь проверяется и ledger,
  и фактический `Pet.experience`; physical production migration остаётся открытой.
- **AUD-012** нельзя закрыть по наличию команд в YAML: для актуального SHA нужен
  завершённый workflow и отдельное доказательство, что emulator/Gradle/Flutter test
  дошли до исполнения.

## Непроверенные компоненты на этом этапе

Реальный Flutter/Dart compile и Drift generation, SQLCipher native runtime,
Android Keystore/AtomicFile instrumentation, `BOOT_COUNT`/`elapsedRealtime()` на
устройстве, reboot/force-stop/power-loss, physical 2.5 migration, production
backup/restore, consumer application, RewardEngine, consent/network/logging,
release APK/AAB/signing/R8 and Play configuration.
