# Project Bloom — независимый технический аудит

Дата аудита: 2026-12-29
Источник: `https://github.com/diomondd/Project-Bloom-beta`
Проверенный snapshot: `main`, commit `e4492739c0a13c938ee677e5f8e64c73b9faa7b`

## Границы и методика

Локальный рабочий каталог, переданный для аудита, был пустым и не являлся Git-репозиторием. Поэтому неизменённый snapshot публичного `main` был получен во временный каталог только для чтения. Исходники snapshot не изменялись. В рабочем каталоге создан только этот отчёт.

Аудит включает чтение спецификации, DDL, migration/reference harness, Flutter storage probe, backup/restore harness, тестов и GitHub Actions workflow. В текущем окружении не обнаружены `python`, `flutter`, `dart`, `adb`, `java` и `gradle`, поэтому runtime-тесты и сборки независимо не запускались. Результаты `PASS`, записанные в репозитории, рассматриваются только как заявленные результаты соответствующих fixture/static suites.

Классификация:

- **Подтверждённая ошибка/пробел** — непосредственно следует из файлов и строк snapshot.
- **Потенциальный риск** — опасный путь очевиден, но production runtime или целевой сценарий отсутствует/не исполнялся.
- **Гипотеза** — требует device/runtime или production-данных для подтверждения.

## Итог

Проект не готов к Android 1.0. Это инженерный baseline и набор reference/probe-артефактов, а не consumer-приложение. Наиболее существенные блокеры: отсутствуют UI/application/domain/integration слои, TIME-001 не реализован, реальная Android/SQLCipher/Keystore цепочка не проверена, production migration отсутствует, а reference migration оставляет `Pet.experience` рассинхронизированным с XP ledger.

Сильные стороны baseline: DDL содержит составные FK, append-only guards, защиту `INSERT OR REPLACE`, проверки purchase delivery и отдельный `RewardGrant`/`CurrencyTransaction` контракт; backup harness явно маркирует AES-GCM и JSON keyring как surrogate, а README не выдаёт probe за release build.

## Замечания

### AUD-001 — отсутствует основное приложение и архитектурные слои

- **Статус:** подтверждённый пробел; **критичность:** Critical / release blocker.
- **Файлы и строки:** `README.md:3-11,19-24`; `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:249-280`; дерево snapshot содержит только `apps/android_storage_probe/`, `database/`, `tools/`, `tests/`.
- **Сценарий:** попытка собрать Android 1.0 с привычками, питомцем, целями, дневником, магазином, напоминаниями, backup и onboarding.
- **Последствия:** нет consumer UI, Riverpod/GoRouter/Rive, application/domain/data repositories, RewardEngine, Health Connect adapter, backup service или полноценного профиля. Приёмочные сценарии Android 1.0 не имеют реализации.
- **Исправление:** реализовать минимальный vertical slice по спецификации: Presentation → Application → Domain → Data → Integrations; подключить реальную Drift schema, repositories, transaction boundaries и release manifest. Storage probe оставить отдельным тестовым модулем.
- **Тест исправления:** end-to-end widget/integration matrix для onboarding, habit completion, reminder, reward, purchase, restore и restart; release APK/AAB с smoke test на чистом устройстве.

### AUD-002 — TIME-001 не реализован: нет доверенного времени

- **Статус:** подтверждённый пробел; **критичность:** Critical / economy and release blocker.
- **Файлы и строки:** `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:1010-1012,325-327` прямо оставляют политику скачков часов и монотонный сигнал отдельным gate; `apps/android_storage_probe/lib/main.dart:27-37` использует `DateTime.now()`; `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:88-127,132-153,317-340` хранит календарные/UTC поля, но не содержит trusted-time state, boot marker, monotonic sample или quarantine status.
- **Сценарий:** пользователь переводит часы вперёд, закрывает/перезапускает приложение, меняет timezone или восстанавливает старую БД; будущий `completedAtUtc`/`occurredAtUtc` попадает в доменный обработчик.
- **Последствия:** текущая база сама по себе не отличает реальное событие от подделанного wall-clock; будущие периоды могут получить награду, повторные локальные даты — вторую попытку после clock rollback, а reboot/restore не имеют проверяемой continuity-модели. В snapshot нет кода, который бы это предотвращал.
- **Исправление:** ввести единый `ClockTrustService`: сохранять wall-clock вместе с `SystemClock.elapsedRealtime`, boot/session id и последним trusted anchor; обнаруживать forward/backward jumps, reboot, timezone/DST и restore generation; невозможные timestamps помещать в quarantine/`IntegrityFinding`; RewardEngine должен принимать только проверенный time context и не пересчитывать исторические grants.
- **Тест исправления:** fake-clock/property-based matrix: forward jump, backward jump, reboot, process death, timezone change, DST gap/overlap, restore старой копии и повторный grant. Проверять отсутствие rewards за future event и сохранение идемпотентности после восстановления.

### AUD-003 — reference migration ломает XP projection

- **Статус:** подтверждённая ошибка; **критичность:** High.
- **Файлы и строки:** `database/migrations/2.5_to_2.6/migrate_reference.py:271-286` вставляет `Pet` с `experience=0`, затем вставляет legacy XP `RewardGrant`; триггер `trg_reward_xp_update_pet_cache` появляется только из DDL на `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:1640-1650`; проверка migration в `database/migrations/2.5_to_2.6/migrate_reference.py:580-585,638-640` сравнивает только сумму ledger, но не `Pet.experience`.
- **Сценарий:** legacy Pet имеет `experience=420`; migration backfill создаёт XP grant до установки trigger set.
- **Последствия:** итоговая БД содержит XP ledger `420`, но `Pet.experience=0`. Это нарушает заявленный invariant derived cache и может показать пользователю нулевой прогресс. Последующий обычный XP grant исправит cache, но чистый migrated state уже некорректен.
- **Исправление:** после backfill явно установить `Pet.experience` равным сумме XP ledger внутри той же транзакции до валидации/commit либо ставить projection triggers до вставки данных с безопасным режимом backfill. Добавить post-migration invariant check.
- **Тест исправления:** fixture с XP `0`, положительным XP и отрицательной correction: после миграции `Pet.experience = SUM(RewardGrant.amount)`; проверять это до и после close/reopen и при rollback.

### AUD-004 — нет production migration для физической 2.5 БД

- **Статус:** подтверждённый пробел; **критичность:** Critical / release blocker.
- **Файлы и строки:** `database/migrations/2.5_to_2.6/migrate_reference.py:193-216` принимает только один reference profile и точный набор таблиц/порядок колонок; `docs/testing/reports/Project_Bloom_Migration_2_5_to_2_6_Test_Report.md:8-10,38-50`; `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:1374-1407` признаёт отсутствие физического DDL 2.5, Drift schema и зашифрованного файла.
- **Сценарий:** пользователь обновляет реальную установку 2.5, где generated Drift schema, индексы, nullable semantics, timestamps или порядок колонок отличаются от reconstructed fixture.
- **Последствия:** migration либо откажет без пользовательского recovery path, либо production adapter ещё не существует. Нельзя подтвердить сохранение исторических rewards, purchases, consent, permissions и расписаний.
- **Исправление:** получить реальную schema manifest/DDL и анонимизированные encrypted v2.5 DB; реализовать Drift `onUpgrade`/staging migration с schema hash, version gate, row/domain audits и crash-safe swap.
- **Тест исправления:** matrix реальных v2.5 fixtures с legacy edge cases, duplicate events, повреждённым ledger, несколькими профилями и clock/timezone cases; force-stop на каждом этапе migration.

### AUD-005 — SQLCipher/Keystore цепочка не доказана на Android

- **Статус:** подтверждённый пробел; **критичность:** Critical / security and release blocker.
- **Файлы и строки:** `apps/android_storage_probe/pubspec.yaml:10-33`; `apps/android_storage_probe/lib/database/database_key_store.dart:11-23,33-63`; `apps/android_storage_probe/lib/database/bloom_probe_database.dart:28-76`; `README.md:39-42`; `docs/testing/Draft_0_8_Test_Summary.txt:19-33`.
- **Сценарий:** APK собирается на реальном ABI, открывает БД после install/update, clear app data, lock-screen credential change, force-stop или backup/restore.
- **Последствия:** `flutter_secure_storage` здесь только вызывается через abstraction; Android Keystore alias/lifecycle, native asset loading, SQLCipher 4 ABI packaging, WAL/SHM close semantics и ошибочные ключи runtime не подтверждены. Static check может пройти при несовместимом generated Android project.
- **Исправление:** добавить production Android project и runtime adapter с fail-closed open contract, явной проверкой `cipher_version`, Keystore lifecycle, key IDs, clear-data semantics и безопасным UI error path; не считать `flutter_secure_storage` mock/test abstraction доказательством Keystore.
- **Тест исправления:** device/emulator test на каждом target ABI: create/write/checkpoint/close/reopen, wrong key, missing/malformed key, clear app data, lock-screen change, force-stop/reboot и release APK native-asset inspection.

### AUD-006 — backup/restore harness заменяет production crypto и storage

- **Статус:** подтверждённый пробел; **критичность:** Critical для Android 1.0 backup.
- **Файлы и строки:** `tools/backup_restore_probe/backup_restore_probe.py:1-6,95-193`; `tools/backup_restore_probe/backup_restore_probe.py:198-275` проверяет маленькую in-memory SQLite fixture; `tools/backup_restore_probe/backup_restore_probe.py:293-372` хранит mock keys в `TestKeyring`; `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:1701-1703,1735-1743` перечисляет незакрытые device gates.
- **Сценарий:** restore/export на устройстве A→B и rotation ключа во время WAL write или process kill.
- **Последствия:** PASS 14/14 доказывает только AES-GCM envelope, HMAC journal и surrogate file state machine. Он не доказывает `sqlcipher_export`, SQLCipher WAL, Drift connections, Android Keystore, no-plaintext staging или power-loss durability.
- **Исправление:** реализовать production backup service: SQLCipher snapshot/ATTACH/export, backup-derived key, staging under receiver local key, full schema/domain checks, authenticated journal и serialized file operation lock. Исключить DB/sidecars/secure storage из OS backup и проверить фактический D2D.
- **Тест исправления:** реальный Android A→B roundtrip с разными local keys; tampered header/password/journal; SQLCipher `cipher_version`, `user_version`, integrity/FK/domain checks; crash/force-stop после каждого fsync/rename/key-pointer switch.

### AUD-007 — journal state machine не защищена от параллельных file operations

- **Статус:** потенциальный риск в имеющемся harness; **критичность:** High.
- **Файлы и строки:** `tools/backup_restore_probe/backup_restore_probe.py:410-418,425-452,490-524`; `prepare()` проверяет наличие journal, но в `CrashSafeDatabaseSwap` нет process/file mutex; временное имя фиксировано как `*.tmp`; спецификация требует operation lock на `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:1341-1344`.
- **Сценарий:** одновременно стартуют restore и key rotation, либо два isolate/worker вызывают `prepare()` до того, как один из них durable-записал journal.
- **Последствия:** конкурирующие writers могут перезаписать journal/temp, получить неоднозначное сочетание `main/stage/rollback` и заблокировать recovery. Harness не подтверждает сериализацию, требуемую спецификацией.
- **Исправление:** единый app-private operation mutex с межизолятной/межпроцессной семантикой; одна очередь для restore, rotation, purge, migration и backup; unique temp names, owner token и recovery-проверка lock state.
- **Тест исправления:** параллельный stress test с двумя restore, restore+rotation и rotation+purge; fault injection перед/после journal write и каждого rename; результатом должна быть одна валидная БД или fail-closed artifacts без потери данных.

### AUD-008 — DDL не связан с реальной Drift schema/migration code

- **Статус:** подтверждённый пробел; **критичность:** High.
- **Файлы и строки:** `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:1-4` называет DDL canonical target, но repository не содержит `*.g.dart`, generated Drift schema, migration implementation или Android app; `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:1597-1603` требует эквивалентности Drift и DDL.
- **Сценарий:** SQL DDL остаётся корректным в ordinary SQLite, но generated Drift model/migration позже отличается в nullable field, trigger, index или FK.
- **Последствия:** Python `sqlite3` PASS может скрывать runtime divergence, а production connection может не иметь критичного trigger/index. Доменная защита будет зависеть от несуществующего или непроверенного слоя.
- **Исправление:** сделать Drift schema source of truth либо воспроизводимо генерировать DDL; ручные triggers/indexes регистрировать через `customStatement`; добавить schema introspection/hash и migration version checks.
- **Тест исправления:** на реальном SQLCipher connection сравнивать `sqlite_master`, PRAGMA FK/index/trigger inventory с canonical manifest; прогонять migration и domain regression через Drift, а не только через Python SQLite.

### AUD-009 — идемпотентность экономики проверена только на SQL fixture, RewardEngine отсутствует

- **Статус:** подтверждённый пробел; **критичность:** High.
- **Файлы и строки:** `tests/reference/test_economy_domain.py:45-218,253-364` содержит 14 SQL-domain scenarios; `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:375-418,1493-1670` содержит ledger/trigger guards; при этом отсутствуют application/domain services и код, который реализует `RewardEngine`, `BEGIN IMMEDIATE`, stable event IDs или purchase retry protocol.
- **Сценарий:** два worker/retry процесса одновременно обрабатывают один completion, либо purchase retry приходит с тем же request ID и другим fingerprint.
- **Последствия:** DDL guards являются полезной последней линией, но не доказывают, что runtime сначала читает сохранённый результат, не начисляет reward после cancellation и корректно возвращает existing result. Нет concurrency/property-based тестов на реальном repository.
- **Исправление:** реализовать единый transactional RewardEngine/PurchaseService; сохранить grant batch, source instance ID, component key, fingerprint и результат; отделить domain DB transaction от WorkManager/UI effects.
- **Тест исправления:** concurrent writers на SQLCipher/Drift, retry после каждого отказа, cancellation/re-enable, duplicate event, idempotency conflict, insufficient funds и rollback после каждого INSERT/UPDATE; проверять баланс и grant count.

### AUD-010 — схема защищает часть invariants, но не является time/security boundary

- **Статус:** потенциальный риск; **критичность:** Medium/High.
- **Файлы и строки:** `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:132-153,317-340,375-418` ограничивает enum/уникальность, но многие event timestamps не имеют общей проверки порядка/доверия; `trg_currency_tx_no_negative_coin_balance` на `1493-1500` защищает баланс, а не происхождение времени или корректность source event.
- **Сценарий:** корректный по SQL типу, но поддельный `occurredAtUtc`/`completedAtUtc` используется сервисом при начислении.
- **Последствия:** SQL ledger может быть атомарным и append-only, но экономический факт всё равно окажется ложным. PASS на insufficient funds/duplicate key не покрывает manipulation системных часов.
- **Исправление:** вынести timestamp acceptance в domain policy, сохранять trusted-time provenance и audit finding; запрещать reward для untrusted/future facts, не пытаясь исправить историю задним числом.
- **Тест исправления:** negative tests с любыми timestamp jumps и restore generation; проверять, что DDL/repository отклоняет или карантинирует событие до создания `RewardGrant`/`CurrencyTransaction`.

### AUD-011 — privacy/consent/permissions не реализованы и не могут быть подтверждены

- **Статус:** подтверждённый пробел в реализации; **критичность:** High для Android 1.0 с дневником/интеграциями.
- **Файлы и строки:** требования находятся в `docs/spec/Project_Bloom_Technical_Specification_2_6_Draft_0_8.md:329-342,1335-1337`; snapshot не содержит Android manifest, permissions, Health Connect adapter, analytics transport, logging/crash-report config или consent enforcement; schema-only поля видны в `database/schema/Project_Bloom_DB_Schema_2_6_Draft_0_4.sql:552-605`.
- **Сценарий:** при добавлении Health Connect/analytics или restore приложение использует старое разрешение/consent без повторной проверки OS и без `reconsent_required` gate.
- **Последствия:** возможна отправка fitness/medical data или текста дневника без подтверждённого consent; невозможно проверить минимальность разрешений, purge imported data и scrub crash payload.
- **Исправление:** реализовать ConsentService/DataSourcePermission reconciliation с OS, restore re-consent flow, analytics allowlist и scrub-list; запретить network/analytics side effects до explicit consent.
- **Тест исправления:** permission denied/revoked/restore/device-change matrix, consent withdrawal, profile purge, log/crash payload inspection и static manifest permission audit.

### AUD-012 — CI не даёт подтверждения реального Android quality gate и покрытие не измеряется

- **Статус:** подтверждённый пробел; **критичность:** High для release, Medium для baseline.
- **Файлы и строки:** `.github/workflows/android-storage-probe.yml:12-31,33-78,80-122`; `docs/testing/Draft_0_8_Test_Summary.txt:19-33`; отсутствуют `pubspec.lock`, generated Android project, coverage/lcov configuration и code coverage threshold.
- **Сценарий:** workflow изменился или запускается на hosted runner после обновления Flutter/Gradle/action; repository принимает зелёный static/Python suite как release evidence.
- **Последствия:** нет независимо подтверждённых `flutter pub get`, Drift generation, analyzer, APK/AAB, emulator, SQLCipher native asset, Keystore или reboot results. `flutter test` не означает покрытие домена, схемы и crash recovery. Mutable action tags (`@v2`, `@v4`) и отсутствие lockfile снижают воспроизводимость.
- **Исправление:** реально запустить workflow, сохранить artifact/log evidence, зафиксировать `pubspec.lock`, Gradle/plugin versions и action SHAs; добавить coverage для Dart/domain/repository, SQLCipher device tests и required threshold. Не принимать release при незакрытых gates.
- **Тест исправления:** clean hosted-runner build from fresh checkout, release APK/AAB inspection for each ABI, emulator/device integration, `flutter test --coverage`, schema/domain coverage report и reproducible rerun.

## Оценка по запрошенным областям

1. **Архитектура и спецификация:** спецификация детальная, но реализация отсутствует за пределами storage/migration probes. Соответствие заявлять нельзя.
2. **TIME-001:** не реализован и не протестирован. Это отдельный critical blocker, а не minor missing test.
3. **SQL schema/migrations:** DDL выглядит тщательно защищённым и проходит заявленный ordinary-SQLite fixture suite, но не связан с Drift runtime; migration только reference fixture и содержит XP cache defect.
4. **Экономика/idempotency:** SQL guards полезны, но application transaction protocol и concurrent runtime отсутствуют.
5. **Keystore/SQLCipher/backup:** design/probe есть, production Android execution отсутствует; backup harness намеренно использует surrogate.
6. **Flutter/Dart/Kotlin:** несколько Dart probe-файлов есть; Kotlin/Android project и интеграции отсутствуют.
7. **CI/CD/tests:** workflow подготовлен, но в snapshot не было реального hosted run; тесты не дают системного coverage.
8. **Security/privacy:** намерения хорошо описаны, enforcement не реализован; отсутствие сетевого приложения сейчас не является доказательством будущей privacy compliance.
9. **Android 1.0:** архитектурно не готов; минимум storage gate, TIME-001, migration, domain/app layers, backup/restore и device validation блокируют выпуск.

## Непроверенные компоненты

- Реальная consumer Flutter application, включая UI, Riverpod, GoRouter, Rive и onboarding.
- Реальные domain/application repositories: Habit, Task, Goal, RewardEngine, PurchaseService, profile purge и reminder coordinator.
- Drift generated code, `onCreate/onUpgrade`, physical schema hash и migration path.
- SQLCipher 4 native asset, `cipher_version`, `sqlcipher_export`, WAL/SHM lifecycle и wrong-key behavior на Android ABI.
- Android Keystore/`flutter_secure_storage`: aliases, clear app data, lock-screen changes, key rotation and deletion.
- Android manifest, permissions, `dataExtractionRules` after `aapt2`/Gradle packaging and OEM D2D behavior.
- WorkManager/AlarmManager, Kotlin MethodChannel, reboot/force-stop scheduling and timezone/DST firing checks.
- Real 2.5 encrypted databases and production migration edge cases.
- Portable backup on device, SAF import/export, no-plaintext staging and power-loss semantics.
- Consent/analytics/crash-report implementation and actual log scrub behavior.
- Release signing, R8/shrinker, licenses, APK/AAB artifact inspection and Play-release configuration.
- iOS compatibility, Keychain and iOS backup/file replacement.
- Any actual GitHub Actions run for this snapshot.

## Рекомендованный порядок закрытия блокеров

1. Зафиксировать production scope и реализовать минимальное Android приложение с Drift schema/migrations и domain transaction services.
2. Закрыть TIME-001 до включения rewards/reminders.
3. Исправить XP projection migration и добавить invariant checks.
4. Провести реальный SQLCipher/Keystore/backup device gate и concurrency/crash matrix.
5. Получить физическую 2.5 schema/fixtures и провести staging migration.
6. После этого запускать release CI с lockfiles, action pinning, coverage и artifact review.
