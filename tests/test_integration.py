"""Интеграционные тесты: требуют живой PostgreSQL (PGKIT_TEST_DSN).

Здесь проверяется то, что фейки не умеют: реальный пул, реальный
statement_timeout (pg_sleep снимается сервером), транзакции и savepoint-ы
на настоящем движке.
"""

import uuid

import pytest

from pgkit import ConnectionPool, Database, DatabaseConfig, Repository
from pgkit.exceptions import QueryTimeoutError


@pytest.fixture(scope="module")
def pool(pg_dsn):
    cfg = DatabaseConfig.from_dsn(pg_dsn, pool_min=1, pool_max=4, statement_timeout_ms=10_000)
    with ConnectionPool(cfg) as p:
        yield p


@pytest.fixture()
def db(pool):
    return Database(pool)


@pytest.fixture()
def table(db):
    name = f"pgkit_test_{uuid.uuid4().hex[:8]}"
    db.execute(f'CREATE TABLE "{name}" (id serial PRIMARY KEY, name text, age int)')
    yield name
    db.execute(f'DROP TABLE IF EXISTS "{name}"')


def make_repo(db, table):
    """Репозиторий под временную таблицу с заданными колонками."""
    repo_cls = type("TempRepo", (Repository,), {"table": table, "columns": ("id", "name", "age")})
    return repo_cls(db)


def test_full_crud_cycle(db, table):
    repo = make_repo(db, table)

    row = repo.add({"name": "Аня", "age": 30})
    assert row["id"] > 0 and row["name"] == "Аня"

    fetched = repo.get(row["id"])
    assert fetched == row

    assert repo.update(row["id"], {"age": 31}) is True
    assert repo.get(row["id"])["age"] == 31

    repo.upsert({"name": "Аня", "age": 32}, conflict_keys=["name"])
    assert repo.get(row["id"])["age"] == 32

    assert repo.count() == 1
    assert repo.exists({"name__ilike": "ан%"}) is True
    assert repo.delete(row["id"]) is True
    assert repo.get(row["id"]) is None


def test_transaction_rollback(db, table):
    db.insert(table, {"name": "до сбоя", "age": 1})
    with pytest.raises(RuntimeError):
        with db.transaction() as tx:
            tx.insert(table, {"name": "в транзакции", "age": 2})
            raise RuntimeError("откат")
    assert db.scalar(f'SELECT COUNT(*) FROM "{table}"') == 1


def test_transaction_commit(db, table):
    with db.transaction() as tx:
        tx.insert(table, {"name": "ок", "age": 3})
    assert db.scalar(f'SELECT COUNT(*) FROM "{table}"') == 1


def test_savepoint_partial_rollback(db, table):
    db.insert(table, {"name": "сохранено", "age": 1})
    with pytest.raises(ValueError):
        with db.transaction() as tx:
            with tx.savepoint("sp"):
                tx.insert(table, {"name": "сломалось", "age": 2})
                raise ValueError("откат только до savepoint")
            tx.insert(table, {"name": "должно закоммититься", "age": 3})
    names = {row["name"] for row in db.fetch_all(f'SELECT name FROM "{table}"')}
    assert names == {"сохранено", "должно закоммититься"}


def test_batch_insert(db, table):
    rows = [{"name": f"user{i}", "age": i} for i in range(500)]
    inserted = db.insert_many(table, rows)
    assert inserted >= 500
    assert db.scalar(f'SELECT COUNT(*) FROM "{table}"') == 500


def test_statement_timeout_kills_long_query(pg_dsn):
    cfg = DatabaseConfig.from_dsn(pg_dsn, statement_timeout_ms=500)
    with ConnectionPool(cfg) as pool:
        db = Database(pool)
        with pytest.raises(QueryTimeoutError):
            db.execute("SELECT pg_sleep(3)")


def test_ping_and_pool_roundtrip(pool):
    assert pool.ping() is True
