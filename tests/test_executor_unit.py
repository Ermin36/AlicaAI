"""Юнит-тесты Database: коммиты, откаты, повторы, таймауты, батчи."""

import psycopg2
import psycopg2.extras
import pytest

import pgkit.executor as executor_module
from pgkit import Database
from pgkit.connection import ConnectionPool
from pgkit.config import DatabaseConfig
from pgkit.exceptions import (
    ConfigError,
    QueryTimeoutError,
    RetryExhaustedError,
)

from fakes import FakeConnection, FakePool


def make_db(steps_list, *, retries=2, retry_delay=0.01):
    """База поверх пула-имитации; фабрика выдаёт соединения по сценарию."""
    pool = FakePool(lambda: FakeConnection(steps_list.pop(0)))
    return Database(pool, retries=retries, retry_delay=retry_delay), pool


def test_execute_commits_on_success():
    steps = [[("rows", [], 1)]]
    db, pool = make_db(steps)
    assert db.execute("INSERT INTO t VALUES (%s)", (1,)) == 1
    assert pool.conns[0].commits == 1
    assert pool.returns == 1


def test_rollback_on_unexpected_error():
    steps = [[("raise", ValueError("плохие данные"))]]
    db, pool = make_db(steps)
    with pytest.raises(ValueError):
        db.execute("INSERT INTO t VALUES (%s)", (1,))
    assert pool.conns[0].rollbacks == 1
    assert pool.conns[0].commits == 0


def test_retry_on_interface_error():
    steps = [
        [("raise", psycopg2.InterfaceError("соединение разорвано"))],
        [("rows", [{"v": 1}], 1)],
    ]
    db, pool = make_db(steps, retries=2)
    assert db.fetch_all("SELECT 1") == [{"v": 1}]
    assert len(pool.conns) == 2  # второй запрос пошёл на новое соединение


def test_timeout_is_not_retried():
    steps = [[("raise", psycopg2.errors.QueryCanceled("statement timeout"))]]
    db, pool = make_db(steps, retries=3)
    with pytest.raises(QueryTimeoutError):
        db.execute("SELECT pg_sleep(100)")
    assert len(pool.conns) == 1  # повторов нет: это не сетевой сбой


def test_retry_exhausted():
    steps = [
        [("raise", psycopg2.OperationalError("нет сети"))],
        [("raise", psycopg2.OperationalError("нет сети"))],
    ]
    db, pool = make_db(steps, retries=1)
    with pytest.raises(RetryExhaustedError):
        db.fetch_all("SELECT 1")
    assert len(pool.conns) == 2  # 1 исходная + 1 повтор


def test_scalar_uses_plain_cursor():
    steps = [[("rows", [(42,)], 1)]]
    db, _ = make_db(steps)
    assert db.scalar("SELECT COUNT(*) FROM t") == 42


def test_scalar_empty_returns_default():
    steps = [[("rows", [], 0)]]
    db, _ = make_db(steps)
    assert db.scalar("SELECT x FROM t", default="нет") == "нет"


def test_execute_values_batch(monkeypatch):
    recorded = {}

    def fake_execute_values(cur, sql, rows, page_size=1000):
        recorded["sql"] = sql
        recorded["rows"] = rows
        cur.rowcount = len(rows)

    monkeypatch.setattr(executor_module, "execute_values", fake_execute_values)
    steps = [[("rows", [], 3)]]
    db, _ = make_db(steps)
    assert db.execute_values("INSERT INTO t VALUES %s", [(1,), (2,), (3,)]) == 3
    assert recorded["rows"] == [(1,), (2,), (3,)]


def test_slow_query_logged(caplog):
    steps = [[("rows", [], 0)]]
    db, _ = make_db(steps)
    db._slow_query_ms = 0  # любое время больше порога
    with caplog.at_level("WARNING", logger="pgkit.executor"):
        db.execute("SELECT 1")
    assert any("Медленная операция" in r.message for r in caplog.records)


def test_pool_options_include_statement_timeout():
    pool = ConnectionPool(DatabaseConfig(statement_timeout_ms=7777))
    assert "statement_timeout=7777" in pool._options()


def test_closed_pool_rejects_use():
    pool = ConnectionPool(DatabaseConfig())
    pool.close()
    with pytest.raises(ConfigError), pool.acquire():
        pass


def test_wrong_source_rejected():
    with pytest.raises(ConfigError):
        Database(42)
