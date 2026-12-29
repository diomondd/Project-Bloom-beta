# Project Bloom — Migration 2.5 → 2.6 — Test Report Draft 0.1

- **Статус:** `REFERENCE_TESTED / PRODUCTION_BLOCKED`
- **Дата:** 28 декабря 2026
- **Target DDL:** `Project_Bloom_DB_Schema_2_6_Draft_0_6.sql` (без изменений)
- **Runner:** `migrate_project_bloom_v25_reference.py`

## 1. Граница достоверности

Исходная спецификация 2.5 описывает логическую модель. В материалах нет физического DDL 2.5, schema manifest Drift или реального зашифрованного файла БД. Поэтому тестируется **reference fixture**, восстановленный из описанных в 2.5 полей. Этот отчёт не утверждает, что миграция реальной БД 2.5 уже подтверждена.

## 2. Проверенный fixture

Файл fixture содержит один legacy-профиль, питомца с 420 XP, одну привычку и её completion, выполненную задачу и TaskCompletion, одну цель, глобальное достижение и user unlock, три валютные CT (включая неизвестный sourceType, отсутствующий sourceId, нулевую сумму и списание покупки), один Purchase, один ItemInstance и PlacedItem, локацию, ActivitySource/ActivityRecord/DailyActivity, MoodEntry, OnboardingStep, UserConsent, DataSourcePermission и BackupManifest.

## 3. Результаты

<badge>17/17 migration tests PASS</badge>

1. End-to-end перенос сохраняет profile ID, Pet XP, Habit и occurrence, TaskCompletion, Goal, item, location и placement; `integrity_check=ok`, `foreign_key_check=empty`. В том же тесте совпали баланс монет **3 → 3** и XP питомца **420 → 420**.
2. Исторические sourceType, для которых нельзя доказать новые связи RewardGrant/PurchaseRequest, перенесены как `legacy`; оригинальное значение сохранено в `legacySourceType`; отсутствующий sourceId заменён на стабильный `legacy:{id}`; zero legacy transaction сохранена.
3. Purchase без доказуемых `duplicatePolicyAtPurchase` и PurchaseRequest fingerprint помещается в IntegrityFinding; связанная CT остаётся в ledger.
4. Историческое расписание сохраняется как `legacy_unresolved/backfilled`; occurrence не выводится из `periodKey`.
5. Consent не превращается в действующее согласие без точного document hash.
6. Для global Achievement не создаётся выдуманный `contentConfigVersion`; unmatched user unlock и исходное определение сохраняются в IntegrityFinding.
7. `GoalCompletion` не создаётся из текущего снимка прогресса.
8. ActivityRecord и DailyActivity переносятся; старые OS permissions очищаются и отмечаются для повторной проверки.
9. Исходная БД остаётся неизменной (SHA-256 до/после одинаков); output формируется только в staging.
10. Fault injection после backfill удаляет незавершённый staging output; исходник остаётся неизменным.
11. Неподдерживаемый source `user_version` отклоняется до миграции.
12. Источник с несколькими legacy-профилями отклоняется для ручного mapping.
13. Источник с изменённой, не прошедшей review схемой (включая состав и порядок колонок таблиц) отклоняется до миграции.
14. Дублирующий legacy idempotency key получает детерминированный технический ключ, исходное значение фиксируется в IntegrityFinding; баланс не меняется.
15. Повторные HabitCompletion для одной пары `habitId/localDate` помещаются в отдельные findings; произвольная строка не выбирается и не схлопывается.
16. Старый onboarding status `unlocked` преобразуется в допустимый `available`; неизвестный status консервативно переводится в `locked` с IntegrityFinding.
17. Неизвестный тип локации маппится в `other` с сохранением исходного типа в finding; orphan TaskCompletion карантинируется; energy MoodEntry вне диапазона 1–5 очищается до NULL с finding.

## 4. Что не проверено / не закрыто

- Реальная физическая схема 2.5 и generated Drift mapping.
- Точные типы/единицы времени и реальная структура `scheduleJson`.
- Маппинг текущего bundled Achievement/CatalogItem/reward config.
- Все исторические варианты Purchase и reward provenance.
- Перенос всех возможных consent/permission edge cases.
- SQLCipher native binding, Android storage, WAL/SHM, ключи и atomic file swap.
- Реальные backups и миграция на устройстве с crash injection.

## 5. Вывод

Reference mapping для ключевых сущностей и критичных инвариантов исполняется на тестовом fixture и проходит 17/17 сценариев. Не использовать этот runner как production migration code до получения реальной 2.5 Drift schema и device prototype.
