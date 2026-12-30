# Project Bloom — Handoff для нового чата Codex

**Назначение:** передать контекст разработки Project Bloom в новый чат Codex без зависимости от истории предыдущего диалога.  
**Дата подготовки:** 2026-12-29.  
**Репозиторий:** https://github.com/diomondd/Project-Bloom-beta  
**Известная рабочая ветка:** `ci/fix-bootstrap`  
**Последний подтверждённый SHA из доступного контекста:** `e4492739c0a13c938ee677e5f8e64c73b9faa7b8`  
**Важно:** SHA и состояние ветки необходимо перепроверить при старте. Не считать эту запись гарантией актуального HEAD.

---

## 1. Что такое Project Bloom

Project Bloom — Android-first приложение для формирования привычек, задач, целей и wellbeing с виртуальным котом-компаньоном и постепенно развиваемым игровым пространством. Технологическая основа — Flutter/Dart, локальное хранение, архитектура с перспективой iOS.

Позиционирование:
> Project Bloom — уютное пространство для формирования привычек, где рядом с вами живёт кот-компаньон, а Дом и Сад постепенно становятся вашим личным миром. Здесь можно двигаться в своём темпе — без наказаний за пропуски.

Ключевой принцип: приложение поддерживает пользователя, а не наказывает. Пропуски не отнимают монеты, уровни, достижения или доверие питомца. Нельзя формировать чувство вины или стимулировать чрезмерную активность.

## 2. Продуктовые решения, которые нельзя менять без согласования

### Питомец и мир
- В Android 1.0 один питомец — пушистый мейн-кун.
- Внешность: серо-коричневая полосатая шерсть, тёплые карие глаза, большие уши с кисточками, крупные лапы, объёмный хвост; мягкая рисованная/акварельная эстетика.
- Имя питомца задаёт пользователь.
- Питомец взаимодействует с пользователем и окружением, имеет автономное поведение.
- Локации должны быть изменяемыми; базовые — Дом и Сад. Пользователь открывает и оформляет их, покупая декор за игровые очки.
- Не удалять питомца, локации или игровой мир ради упрощения MVP без прямого решения владельца продукта.

### Привычки и расписания
- Не вводить искусственный лимит на количество создаваемых привычек.
- Android 1.0: ежедневные привычки и выбранные дни недели.
- Гибкий режим N раз в неделю отложен.
- Пропуск привычки не является наказанием.
- Экономические ограничения применяются к начислению наград, а не к созданию привычек.
- Первые пять оплачиваемых завершений за день получают полную награду; дальнейшее правило должно соответствовать спецификации и не должно самовольно перепроектироваться.

### Экономика
- Основная валюта — Bloom Coins.
- XP, Trust и Mood имеют разные назначения; не смешивать их семантику.
- Не добавлять вторую премиальную валюту или реальные платежи в Android 1.0.
- Идемпотентность начислений обязательна.
- Факты выполнения и реальные выдачи наград должны оставаться различимыми.
- Не создавать параллельный журнал экономики: `RewardGrant` и `CurrencyTransaction` остаются журналами фактических начислений/денежных транзакций согласно текущей схеме.

### Границы Android 1.0
- Android-first, Flutter/Dart; iOS — позже, но архитектуру не закрывать для него.
- Локальное хранение, обязательный аккаунт не нужен.
- Bloom Active, Health Connect/HealthKit, Bloom Gym и Hevy — последующие этапы, не включать в Android 1.0.
- Нет рекламы и реальных платежей.
- Ru-first; целевые магазины — RuStore и Google Play.
- Project Bloom 2.5 не выпускалась для пользователей. Не требуется миграция реальных пользовательских баз из выпущенной 2.5, но нужна расширяемая инфраструктура миграций будущих версий.

## 3. Архитектурный контекст репозитория

Репозиторий: `diomondd/Project-Bloom-beta`.

Из README на `ci/fix-bootstrap`:
- `docs/spec/` — консолидированная спецификация.
- `docs/changes/` — журнал изменений.
- `database/schema/` — SQLite DDL.
- `database/migrations/2.5_to_2.6/` — mapping matrix и logical reference migration harness.
- `apps/android_storage_probe/` — изолированный Flutter + Drift + SQLCipher 4 storage probe, не полноценное приложение.
- `tools/backup_restore_probe/` — Python протокол/файловый harness для backup, restore и локальной ротации ключей; AES-GCM используется как тестовый surrogate SQLCipher.
- `tests/reference/` — SQL DDL, economy/domain и TIME-001 reference regression tests.
- `.github/workflows/android-storage-probe.yml` — Python и Android storage-probe CI.

### Важная проблема с версиями документов
На ветке обнаружено расхождение:
- README описывает **Project Bloom 2.6 Draft 0.10**, SQL schema Draft 0.6 и TIME-001 integrated.
- Некоторые доступные пути/имена файлов всё ещё содержат `Draft_0_8`, а содержимое спецификации по указанному пути начинается с Draft 0.8 от 28 декабря 2026.
- Change Register по старому пути также обозначен Draft 0.8.
- DDL по указанному пути имеет заголовок Draft 0.4.

Это нужно перепроверить по фактическому HEAD и устранить рассинхронизацию метаданных. Не переименовывать/перезаписывать документы механически, пока не выяснено, какой документ является актуальным нормативным источником.

### Известные технические решения SQLCipher
ADR: `docs/architecture/ADR-DB-ENC-001.md`.
Текущий prototype candidate:
- Drift 2.36.0.
- `sqlite3` 3.9.4 с build hook `source: sqlcipher4`.
- `flutter_secure_storage` 11.2.0 для случайного 256-bit DB key.
- `path_provider` 2.1.6.
- Android minSdk 24.
- Flutter 3.50.4 / Dart 3.14.4 в CI; Java 17.
- Никакого plaintext SQLite fallback.
- При существующих DB/WAL/SHM и отсутствии ключа запрещено генерировать новый ключ.
- Проверка `PRAGMA cipher_version` должна подтвердить SQLCipher 4.x до доступа к схеме.
- ADR имеет статус prototype candidate, не production-approved.

## 4. TIME-001 — согласованный алгоритм и ограничения

TIME-001 — защита календарной логики и наград от недостоверного времени устройства. Ниже зафиксированы решения из обсуждений владельца проекта. Это не разрешение Codex самостоятельно менять спецификацию или схему.

### Согласованные решения
1. При остановке процесса 24-часовой период наблюдения сохраняется, если Android не перезагружался (вариант A).
2. Награды: начислять только подтверждённые. Серии и календарные награды пересчитывать только при подтверждённом историческом периоде (вариант B).
3. Неподтверждённые календарные награды окончательно не начислять, но факт выполнения сохранять (вариант A).
4. Восстановление доверия после 24 часов допускается, если временные якоря согласуются с последним доверенным состоянием и нет новых аномалий.
5. Перезагрузка Android до завершения 24 часов полностью сбрасывает период наблюдения (вариант A).
6. Контрольные измерения комбинированные: при запуске, возвращении из фона, перед экономическими операциями; дополнительно рассматривать системное событие изменения времени.
7. Числовые пороги пока не утверждены. Сначала алгоритм, затем подбор порогов тестами на реальных Android.

### Состояния доверия
- `TRUSTED` — обычные временные и экономические операции.
- `TIME_ANOMALY` — обнаружен скачок wall clock/monotonic; факты можно сохранять, календарные награды ограничены.
- `BOOT_UNVERIFIED` — новая загрузка; monotonic предыдущей загрузки нельзя сравнивать.
- `RESTORE_UNVERIFIED` — restore или необъяснимое изменение DB generation; старые локальные якоря нельзя использовать.
- `INTEGRITY_LOCKED` — реальная ошибка целостности; экономические операции блокируются до разрешения.

Приоритет:
`INTEGRITY_LOCKED` > `RESTORE_UNVERIFIED` > `TIME_ANOMALY` > `BOOT_UNVERIFIED` > `TRUSTED`.

Перезагрузка не должна стирать причину ранее обнаруженной `TIME_ANOMALY`.

### Временные технические факты
- Android `elapsedRealtime()` монотонен в рамках одной загрузки, учитывает глубокий сон, переживает process death, сбрасывается при reboot.
- `BOOT_COUNT` помогает обнаружить новую загрузку, но не доказывает elapsed real-world time между загрузками.
- Новый `dayKey` не доказывает естественное наступление нового дня.
- Смена timezone сама по себе не является аномалией UTC.
- Простая 24-часовая стабильность после reboot не доказывает истинную UTC-дату. Нельзя обещать полную защиту от ручного сдвига часов до первого запуска после reboot.
- В рамках одной загрузки:
  `expectedUtc = trustedWallUtcMs + (elapsedNow - trustedElapsedMs)`
  `clockOffset = wallNow - expectedUtc`
- Если wall clock сдвинут и остаётся сдвинутым, нельзя нормализовать его новым доверенным якорем.
- Для восстановления после TIME_ANOMALY часы должны вернуться к ожидаемому значению и пройти 24 часа стабильного наблюдения.
- Если доверенного якоря нет или цепочка нарушена — `UNVERIFIABLE`; не вычислять время из подозрительных данных.
- `AUTO_TIME` и Android `currentNetworkTimeClock()` не являются корнем доверия; сетевое время может быть только дополнительным сигналом.

### Предложенное локальное состояние
Предварительная структура: `noBackupFilesDir/time/time_state.json`, HMAC-SHA256 отдельным ключом Android Keystore, AtomicFile + сериализация обращений. Не считать AtomicFile файловым mutex.

Поля обсуждались: formatVersion, installationId, revision, state/stateReason/stateSince, databaseGeneration, restoreId, schemaVersion, bootCount, firstObservedElapsedMs, lastObserved/lastTrusted anchors, observation start and last healthy check, requiredDurationMs, lastAnomaly, time sync diagnostics, bounded transitions history.

- `lastObserved` обновляется после каждого измерения, включая подозрительные.
- `lastTrusted` отдельно, обновляется только после восстановления доверия.
- Не каждое измерение пишется в журнал; записываются переходы состояний.
- Файл и ключи не переносить с backup на другое устройство.
- HMAC не защищает от rollback старой корректно подписанной копии при привилегированном доступе.

### Связь с DB metadata и restore
В схеме есть `DatabaseMetadata` singleton. `databaseGeneration` меняется не только при restore, но и при key rotation. Не считать любое изменение generation restore. Сверять с `restore_journal.json`, который различает restore и key rotation. Успешная key rotation должна сохранять временные якоря после проверки журнала. Валидная schema migration сама по себе не должна считаться restore.

### Связь с наградами
- Existing unique constraints должны обеспечивать idempotency:
  - `RewardGrant`: `(profileId,grantBatchId,componentKey)`, `(profileId,sourceType,sourceId,componentKey)`, `(profileId,idempotencyKey)`.
  - `CurrencyTransaction`: `(profileId,idempotencyKey)`.
  - `HabitCompletion`: `(profileId,habitId,occurrenceKey)`; occurrenceKey = localDate.
  - `GoalCompletion`: `(profileId,goalId,periodKey)`.
- В схеме используется `profileId`, не `user_id`.
- Existing completion/reward transaction design: проверить idempotency и completion; записать факт выполнения; создать RewardGrant компоненты; CurrencyTransaction для coin в той же транзакции; XP RewardGrant обновляет `Pet.experience` projection через trigger; commit; UI показывает complete только после commit.
- Не предполагать названия таблиц: `HabitCompletion`, `TaskCompletion`, `GoalCompletion` нужно читать из актуального DDL.
- Обсуждалась `CompletionTimeEvidence` как отдельная сущность, чтобы не мутировать immutable completion facts. Предварительные поля: profileId, sourceType/sourceId, boot session/count, elapsedRealtimeMs, wallUtcMs, resolvedUtcMs, timezoneSnapshot, dayKey/periodKey, anchorRevision, evidenceQuality, resolutionStatus, rewardPlanSnapshot/hash.
- Предлагались зависимости компонентов награды: `NONE`, `DAY`, `PERIOD`; XP тоже может быть DAY, если ограничен дневным лимитом.
- Pending/verified/unverifiable и `RewardReconciler` обсуждались, но окончательная модель хранения ещё требует решения. Не вводить новую экономическую ledger-таблицу.
- Snapshot reward plan нужен для защиты от изменения конфигурации после выполнения, но объём и формат ещё требуют проверки.

## 5. Codex audit от 29.12.2026

Последний известный независимый аудит был выполнен Codex по snapshot `main`, commit `e4492739c0a13c938ee677e5f8e64c73b9faa7b8`. Codex отметил, что workspace был пустым/non-git, поэтому он загрузил read-only snapshot. В его среде не было Python/Flutter/Dart/adb/Java/Gradle; runtime тесты независимо не запускались. Не выдавать его результаты за свежую проверку текущей ветки.

### Замечания AUD-001 — AUD-012
- **AUD-001 Critical:** нет полноценного consumer app / UI, application и domain layers; есть probe, schema, tooling и tests.
- **AUD-002 Critical:** TIME-001 не реализован в consumer app; probe ранее использовал `DateTime.now()`, схема не имела полного trusted-time state/boot/monotonic/quarantine слоя.
- **AUD-003 High:** reference migration создаёт `Pet.experience=0`, затем backfill legacy XP RewardGrant до создания XP trigger; после миграции projection может не совпадать с ledger (пример: ledger 420, Pet.experience 0).
- **AUD-004 Critical:** нет production migration для физической пользовательской DB 2.5. Но 2.5 не выпускалась, поэтому не требуется миграция реальных пользователей из 2.5; нужен общий механизм миграций будущих версий.
- **AUD-005 Critical:** SQLCipher/Keystore chain не доказан на Android runtime.
- **AUD-006 Critical:** backup/restore harness использует AES-GCM и mock TestKeyring, а не SQLCipher/Android Keystore.
- **AUD-007 High risk:** отсутствует mutex/serialization в backup harness; fixed temp names и риск конкурентных restore/key rotation/purge.
- **AUD-008 High:** DDL не связан с реальной Drift schema/migration; generated Drift code/actual migration отсутствуют.
- **AUD-009 High:** economy idempotency проверена SQL fixture, но нет production RewardEngine/PurchaseService/concurrency behavior.
- **AUD-010 Medium/High:** timestamps валидируются типами/уникальностью, но не защищены как trusted-time boundary.
- **AUD-011 High:** privacy/consent/permissions не реализованы; нет полноценного manifest/adapter/log scrubbing.
- **AUD-012 High/Medium:** CI quality gate и coverage требуют проверки. Состояние CI из старого аудита может устареть; перепроверить Actions по текущему HEAD.

### Как трактовать аудит
Не принимать все пункты как требования немедленно перепроектировать продукт.
- AUD-003 — конкретный дефект reference migration, исправить и покрыть тестами.
- AUD-002 — сверить реализацию с уже согласованным TIME-001, не начинать дизайн заново.
- AUD-004 — не создавать ненужную миграцию несуществующих пользовательских баз 2.5; обеспечить migration framework для будущих версий.
- AUD-001/008/009/011 — частично запланированные implementation gaps, не основание отказываться от питомца/локаций или менять продукт.
- AUD-005/006 — честно закрывать только реальными Android/SQLCipher/Keystore тестами.
- AUD-012 — проверять актуальный run и логи, не делать вывод по старому snapshot.

## 6. CI и среда разработки

### Известные результаты
- Пользователь работает с Termux; Python и OpenJDK 17 установлены.
- На локальном устройстве пользователя нет Flutter/Dart/Android SDK/Gradle/adb; не давать инструкции запускать `flutter analyze`, `flutter build` или adb локально.
- Пользователь умеет делать push через собственный PAT; никогда не просить передавать PAT или секреты.
- GitHub connector ранее возвращал 403 на write operations; не рассчитывать на него для push. Codex может работать с Git remote в собственной среде, но push только с разрешения владельца.
- Ранее CI job падал из-за emulator hardware acceleration. `ANDROID_I_WANT_MY_TCG=yes` был добавлен.
- В предыдущем CI emulator boot прошёл, но Gradle не запускался из-за `cd` в отдельном shell. Исправление — держать `cd` и команду в одной строке через `&&`.
- На последнем известном workflow YAML в `android-emulator-integration` уже есть:
  `cd "$GITHUB_WORKSPACE/apps/android_storage_probe/android" && ./gradlew :app:connectedDebugAndroidTest`
  и отдельная команда Flutter integration test с `cd ... &&`.
- Это подтверждает содержимое workflow, но не успешное выполнение теста.
- README в текущем просмотренном состоянии говорит, что hosted Actions run #13 `52484901245` прошёл Flutter codegen/analyze/unit, release APK и Python reference tests, но emulator SQLCipher integration был in progress при проверке. Это pre-TIME-001 baseline и не доказывает текущую TIME-001 интеграцию.
- `DBENC-001 = DEVICE_VALIDATION_REQUIRED`.
- README также указывает `TIME-001 = ANDROID_DEVICE_VALIDATION_REQUIRED`.
- Не заявлять, что SQLCipher runtime, Android Keystore, backup/restore production или Android instrumentation tests прошли, пока не прочитаны актуальные логи.

## 7. Последовательность следующей работы

Приоритеты:
1. Проверить актуальный HEAD, ветки, PR #1 и Actions; зафиксировать состояние до изменений.
2. Сверить текущие файлы README/spec/DDL/change register и устранить версионные несоответствия только после определения authoritative docs.
3. Разобрать AUD-003: исправить порядок backfill/trigger или выполнить корректную projection reconciliation; тесты должны покрывать нулевой, положительный, множественный, отрицательный correction, idempotency, rollback и reopen.
4. Сопоставить актуальный код с TIME-001 и документировать gap analysis. Не менять согласованный алгоритм без решения владельца.
5. Закрыть реальные Android gates SQLCipher 4, Keystore, Drift, backup exclusions, restore/key rotation и crash behavior; не подменять Android runtime суррогатными тестами.
6. Выстроить DDL ↔ Drift schema ↔ migration consistency.
7. Постепенно реализовывать production domain/application services (RewardEngine и т. п.) после стабилизации contracts.
8. Создать первую сквозную вертикаль приложения: startup/storage → profile/pet → habit CRUD/schedule → completion → reward → UI. Не пытаться сразу писать всю игру.
9. Добавлять privacy/consent/permission gates до подключения соответствующих Android API.
10. Вести change register, тестовые отчёты и audit remediation report.

## 8. Правила инженерной работы

- Сначала изучить актуальные файлы и git status, затем планировать.
- Перед правками показать конкретные файлы и ожидаемые изменения.
- Не выполнять массовый rewrite или rename без доказанной необходимости.
- Не менять утверждённые продуктовые решения, TIME-001 или границы Android 1.0 без прямого согласования.
- Не подменять реальную реализацию mock/stub, если задача заявлена как production.
- Разделять статические source-contract tests, Python reference tests, SQLite tests, JVM tests, Android instrumentation и физические device tests.
- В отчёте всегда указывать, что именно запускалось, где, каким toolchain и на каком commit SHA.
- Не объявлять тест PASS по наличию тестового файла или по старому отчёту.
- Для Android/SQLCipher/Keystore/backup security не делать claims без runtime evidence.
- Не добавлять фиктивные generated Drift files или mock application layer ради закрытия аудита.
- Сохранять существующие SQL constraints, idempotency keys, transaction atomicity и immutable completion facts.
- Не добавлять новую экономическую ledger-таблицу без согласования.
- Любые миграции должны быть воспроизводимыми, проверять preconditions и postconditions, корректно обрабатывать rollback/failure.
- Работать в отдельной ветке. Не push, не merge, не менять `main` без явного разрешения.
- Секреты, PAT, keystore passwords и ключи никогда не помещать в репозиторий, логи или отчёты.

## 9. Требуемые deliverables текущего аудита/ремедиации

Если соответствующая работа ещё не выполнена, ориентир:
- `docs/audit/CODEX_AUDIT_REASSESSMENT.md`
- `docs/audit/CODEX_AUDIT_REMEDIATION_REPORT.md`
- `docs/audit/TIME_001_AUDIT_GAP_ANALYSIS.md`
- Исправления кода и тестов по подтверждённым дефектам.
- Список отдельных commit SHAs.
- Таблица открытых blockers и доказательств.

Не считать эти deliverables уже созданными: их наличие нужно проверить.

## 10. Источники истины и порядок разрешения противоречий

1. Сначала проверить актуальный git HEAD и рабочее дерево.
2. Для продуктовых решений — последняя явно утверждённая владельцем проекта спецификация/решение, а не предположение аудитора.
3. Для физической схемы — актуальный canonical DDL и соответствующая версия change register.
4. Для прототипа — фактический код и тесты, но код не отменяет согласованное решение, если это не было одобрено.
5. Для статуса тестов — актуальные CI logs/artifacts и reproducible runtime evidence.
6. Если два документа противоречат друг другу, зафиксировать конфликт и запросить решение; не выбирать молча.

---

## 11. Первое действие в новом чате Codex

Выполнить read-only reconnaissance:
- `git status --short --branch`
- `git rev-parse HEAD`
- `git branch -vv`
- `git log -8 --oneline --decorate`
- проверить PR #1 и workflow runs для фактического HEAD;
- прочитать `AGENTS.md`, этот handoff, README, текущую спецификацию, change register, DDL, ADR-DB-ENC-001, TIME-001 материалы, migration harness и тесты;
- определить, какие документы действительно Draft 0.10 и какие остались Draft 0.8;
- выдать короткий status report: HEAD, ветка, dirty files, актуальные документы, CI evidence, blockers и предлагаемый план.

**Не начинать изменения до завершения read-only reconnaissance и отчёта.**
