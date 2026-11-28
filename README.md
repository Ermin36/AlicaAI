# pgkit

Надстройка над [psycopg2-binary](https://pypi.org/project/psycopg2-binary/) для
комфортной и безопасной работы с PostgreSQL.

psycopg2 — отличный драйвер, но «голый» он оставляет вам пул соединений,
таймауты, повторы, сборку SQL и CRUD-рутину. pgkit закрывает это готовыми
классами, оставляя psycopg2 под капотом.

## Что внутри

| Модуль | Назначение |
|---|---|
| `pgkit.config` | `DatabaseConfig` — неизменяемая конфигурация; сборка из env (`from_env`) и из DSN (`from_dsn`) |
| `pgkit.connection` | `ConnectionPool` — потокобезопасный пул; `acquire()` коммитит/откатывает и возвращает соединение |
| `pgkit.query` | `QueryBuilder` — параметризованные SELECT/INSERT/UPDATE/DELETE/UPSERT; идентификаторы экранируются |
| `pgkit.executor` | `Database` — повторы при сетевых сбоях, батчи, транзакции, savepoint-ы |
| `pgkit.repository` | `Repository` — CRUD с белым списком колонок |

## Быстрый старт

```python
from pgkit import ConnectionPool, Database, DatabaseConfig, Repository

config = DatabaseConfig.from_env()  # или from_dsn("postgresql://...")
with ConnectionPool(config) as pool:
    db = Database(pool)

    # запросы со словарными строками и защитой от инъекций
    users = db.fetch_all(*db.query.select("users", where={"age__gte": 18}, limit=10))
    user = db.fetch_one(*db.query.insert("users", {"name": "Аня", "age": 30}, returning=["id"]))

    # батч-вставка: один сетевой обмен на страницу, а не на строку
    db.insert_many("users", [{"name": f"u{i}", "age": i} for i in range(1000)])

    # транзакция: COMMIT при успехе, ROLLBACK при исключении
    with db.transaction() as tx:
        tx.update("accounts", {"balance": 90}, {"id": 1})
        tx.update("accounts", {"balance": 110}, {"id": 2})

    # частичный откат внутри транзакции
    with db.transaction() as tx:
        with tx.savepoint("try_risky"):
            tx.execute("UPDATE accounts SET balance = balance - 1 WHERE id = 1")
```

## Таймауты и повторы

* `statement_timeout_ms` в конфиге уходит на сервер через `-c options`:
  зависший запрос снимает сам PostgreSQL, а не ваше приложение.
* Сетевые сбои (`InterfaceError`, `OperationalError`) ретраятся на новом
  соединении из пула с экспоненциальной задержкой (`retry_delay * 2^n`).
* Отмена по таймауту (`QueryCanceled`) не ретраится — это ошибка запроса.
* Долгие операции логируются, если они дольше `slow_query_ms`.

## Репозитории

```python
class UserRepo(Repository):
    table = "users"
    primary_key = "id"
    columns = ("id", "name", "age")   # белый список: всё лишнее отсекается

repo = UserRepo(db)
user = repo.add({"name": "Аня", "age": 30})
repo.update(user["id"], {"age": 31})
repo.upsert({"name": "Аня", "age": 32}, conflict_keys=["name"])
```

## Тесты: по одному, с таймаутом

```bash
python tests/run_tests.py                # таймаут 20 с на тест
python tests/run_tests.py --timeout 5    # свой лимит
PGKIT_TEST_DSN="postgresql://..." python tests/run_tests.py   # + интеграционные
```

Каждый тест запускается отдельным процессом с жёстким таймаутом. Тест,
который завис (заблокированный lock, бесконечный цикл), убивается вместе
со своей группой процессов — прогон всегда завершается за ограниченное
время (N × таймаут).

Демо: `PGKIT_DEMO_HANG=1 python tests/run_tests.py --timeout 5` — увидите,
как зависший тест ловится по таймауту.

## Запуск без переменных окружения

Переменные `PGKIT_HOST`, `PGKIT_PORT`, `PGKIT_DBNAME`, `PGKIT_USER`,
`PGKIT_PASSWORD`, `PGKIT_STATEMENT_TIMEOUT_MS` читаются автоматически.

## Требования

Python 3.10+, psycopg2-binary 2.9+, PostgreSQL 12+ (для интеграционных тестов).
