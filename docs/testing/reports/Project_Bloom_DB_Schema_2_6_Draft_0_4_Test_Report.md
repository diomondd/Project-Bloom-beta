# Project Bloom 2.6 Draft 0.4 — отчёт регрессионной проверки SQL

**Дата:** 2026-12-28  
**Проверяемый DDL:** `Project_Bloom_DB_Schema_2_6_Draft_0_4.sql`  
**Статус:** SQLite regression suite — PASS; не является release candidate.

## Среда и базовая проверка DDL

- Python: `3.13.5`
- SQLite: `3.46.1`
- `PRAGMA foreign_keys`: `1`
- `PRAGMA recursive_triggers`: `0` (отдельный REPLACE-тест дополнительно прогоняется при `0` и `1`)
- Таблицы: `32`
- Индексы SQLite: `102` (21 явно созданный, 81 autoindex PK/UNIQUE)
- Триггеры: `163`
- `PRAGMA integrity_check`: `ok`
- `PRAGMA foreign_key_check`: пустой результат
- `PRAGMA user_version`: `26`

## Регрессионные сценарии

| № | Сценарий | Результат |
|---:|---|---|
| 1 | `allow_multiple`, quantity=2: одна Purchase, одна CurrencyTransaction, ровно два ItemInstance; итоговый баланс корректен | PASS |
| 2 | Нельзя перевести PurchaseRequest в `completed`, если создано меньше ItemInstance, чем `quantity` | PASS |
| 3 | Нельзя выдать ItemInstance сверх `Purchase.quantity` | PASS |
| 4 | Недостаток Bloom Coins: CT отклоняется, Purchase/ItemInstance не появляются, баланс не меняется | PASS |
| 5 | `unique` quantity=1; `already_owned` без повторной покупки/списания; `unique` quantity=2 отклоняется | PASS |
| 6 | Pet REPLACE, прямое изменение XP-кэша, downgrade `Pet.level` и XP-сумма ниже нуля отклоняются; `Pet.experience` пересчитывается из RewardGrant | PASS |
| 7 | PlacedItem синхронизирует ItemInstance.state; ручное рассогласование и удаление приобретённого экземпляра при активном профиле отклоняются | PASS |
| 8 | `INSERT OR REPLACE` по альтернативным UNIQUE-ключам CurrencyTransaction, RewardGrant, PurchaseRequest и частичному UNIQUE-ключу ConsentHistory отклоняется при `recursive_triggers=OFF` и `ON` | PASS |
| 9 | Перенос `MoodEntry.profileId` между профилями отклоняется | PASS |
| 10 | Schema-driven inventory находит корректный `BEFORE UPDATE OF profileId` trigger для всех 28 таблиц с колонкой `profileId`; runtime mutation отдельно проверена на MoodEntry | PASS |
| 11 | Append-only DELETE вне purge-контекста отклоняется; открыть purge context для активного профиля нельзя; точечный purge разрешён только после `deletionState='deleting'`; context очищается после удаления профиля | PASS |
| 12 | Coin RewardGrant↔CT связаны в обе стороны: orphan reward CT отклоняется BEFORE INSERT guard; orphan coin RewardGrant не проходит COMMIT из-за deferred composite FK; coin `system_correction` CT допускается без RewardGrant | PASS |

## Запуск

```bash
python test_project_bloom_draft04_economy.py
```

Скрипт: `test_project_bloom_draft04_economy.py`.

## Что именно подтверждено

Подтверждена исполнимость полного DDL на обычном SQLite и выполнение перечисленных локальных сценариев. Purchase flow требует `BEGIN IMMEDIATE` и единой DB-транзакции: вставка CurrencyTransaction → Purchase → ожидаемое количество ItemInstance → перевод PurchaseRequest в `completed`. Если любой шаг транзакции завершается ошибкой, приложение обязано откатить весь набор записей.

Coin reward flow использует другой порядок, потому что `RewardGrant` содержит ссылку на будущую CT: в явной транзакции сначала вставляется `RewardGrant` с заранее выделенным `currencyTransactionId`, затем `CurrencyTransaction(sourceType='reward')`. FK на стороне RewardGrant отложен до COMMIT; BEFORE INSERT guard на стороне CT требует уже существующий и совпадающий coin RewardGrant. Тест отдельно проверяет обе стороны, включая orphan-записи. `system_correction` CT проверена как отдельный путь без RewardGrant.

SQL-триггеры проверяют баланс при добавлении расходной CurrencyTransaction, соответствие покупки сохранённому PurchaseRequest, точное число выданных экземпляров при финализации, правила `unique`/`allow_multiple`, автоматическую проекцию XP в Pet.experience, согласованность PlacedItem с ItemInstance.state и двустороннюю связь coin RewardGrant↔CT.

Для purge добавлен DB-enforced контекст в `DatabaseMetadata`: активный purgeId/profileId/generation. Открыть контекст можно только для существующего профиля со статусом `deleting`; append-only DELETE-триггеры разрешают удаление только для совпадающего профиля и поколения; контекст закрывается только после удаления UserProfile. Проверен базовый purge-транш на ограниченном наборе профильно-зависимых записей и последующий `foreign_key_check`.

## Не проверено / остаётся открытым

- SQLCipher, Drift и конкретная Flutter/Android/iOS интеграция.
- Параллельные покупки/coin grants из нескольких соединений или изолятов и kill-injection на каждом шаге сервиса.
- Поведенческий UPDATE-тест `profileId` на каждой из 28 таблиц не выполнялся: автоматический inventory проверяет наличие/форму триггера у всех таблиц, а реальное изменение проверено отдельно на MoodEntry.
- Полный purge всех 32 таблиц, crash injection на всех состояниях, файловые поколения, WAL/SHM, удаление ключей и восстановление после перезапуска.
- Миграция 2.5 → 2.6, schema hash, restore/backup, ключи, WorkManager и fault-injection.
- Поведение схемы под реальным build приложения и на целевых устройствах.
- Service/repository orchestration, cross-isolate concurrency, idempotency/retry и reconciliation исторических данных для DB-006.

**Итог:** 13/13 domain regression tests PASS плюс отдельная проверка полного DDL на обычном SQLite. Нельзя трактовать это как завершение аудита, подтверждение SQLCipher/Drift или готовность Draft 0.4 к release.


## Дополнение: TX-001 (GoalCompletion)

Добавлен 14-й domain regression test: `GoalCompletion` + XP `RewardGrant` + coin `RewardGrant`/`CurrencyTransaction` выполняются в одной write transaction. Проверен успешный COMMIT и искусственный ROLLBACK после записи completion и XP grant. При rollback не остаётся `GoalCompletion`, `RewardGrant`, `CurrencyTransaction`; `Pet.experience` остаётся исходным. Результат: PASS.

Ограничение: тест выполняет последовательность SQL через Python sqlite3 и доказывает транзакционную атомарность БД. Он не тестирует фактический Dart/Drift repository, `HabitCompletion` flow, GoalProgress calculation, WorkManager или SQLCipher native binding.


## PUR-002 — full profile purge SQL regression

**PASS.** Добавлен 14-й domain test `test_full_profile_purge_isolation_and_restart`. Он использует file-backed SQLite и проверяет:

- child-first delete order для всех 28 таблиц с `profileId` (оставшиеся 4 таблицы — глобальные/системные);
- заполненную цепочку RewardGrant↔CurrencyTransaction, PurchaseRequest→Purchase→ItemInstance и PlacedItem→ItemInstance/Location;
- имитацию аварийного завершения до COMMIT: после закрытия и повторного открытия незавершённые удаления и purge context откатились;
- успешный purge в одной транзакции: после COMMIT и повторного открытия целевой профиль и все его строки отсутствуют;
- второй профиль, его Pet, глобальный CatalogItem и DatabaseMetadata сохранены; `foreign_key_check` пустой.

### Найденная и исправленная ошибка
Первый полный прогон выявил конфликт: `trg_placed_item_after_delete` пытался вернуть `ItemInstance.state` в `inventory`, но профиль уже находился в `deleting`, поэтому write-gate блокировал UPDATE и purge не мог удалить размещённый предмет. Триггер изменён: обратная синхронизация выполняется в обычной работе, но подавляется при активном purge context для того же профиля и поколения. Повторный прогон прошёл.

### Ограничения
Проверен SQL transaction crash/rollback и повторное открытие file-backed SQLite. Не проверены внешний `profile_purge_state.json`, удаление DB/WAL/SHM, SQLCipher key deletion/recreation, аварии на каждой внешней фазе, Android process kill, Drift и native bindings. Это не подтверждает полную end-to-end очистку ключей/файлов.
