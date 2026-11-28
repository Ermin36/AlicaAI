"""Юнит-тесты транзакций и savepoint-ов."""

import psycopg2
import pytest

from pgkit import Database
from pgkit.exceptions import ConfigError

from fakes import FakeConnection, FakePool


def make_tx_db(steps):
    """Database на прямом (не пуле) соединении — как внутри transaction()."""
    conn = FakeConnection(list(steps))
    return Database(conn), conn


def test_transaction_commits():
    db, conn = make_tx_db([("rows", [], 1)])
    with db.transaction() as tx:
        tx.execute("INSERT INTO t VALUES (1)")
    assert conn.commits == 1


def test_transaction_rolls_back_on_error():
    db, conn = make_tx_db([("rows", [], 1)])
    with pytest.raises(RuntimeError):
        with db.transaction() as tx:
            tx.execute("INSERT INTO t VALUES (1)")
            raise RuntimeError("ломаемся")
    assert conn.rollbacks == 1
    assert conn.commits == 0


def test_savepoint_release_on_success():
    db, conn = make_tx_db([("rows", [], 0), ("rows", [], 0)])
    with db.savepoint("sp1"):
        pass
    executed = [sql for sql, _ in conn.cursor_obj.executed]
    assert executed == ["SAVEPOINT \"sp1\"", "RELEASE SAVEPOINT \"sp1\""]


def test_savepoint_rollback_on_error():
    db, conn = make_tx_db([("rows", [], 0), ("rows", [], 0)])
    with pytest.raises(ValueError):
        with db.savepoint("sp1"):
            raise ValueError("частичный сбой")
    executed = [sql for sql, _ in conn.cursor_obj.executed]
    assert executed == ["SAVEPOINT \"sp1\"", "ROLLBACK TO SAVEPOINT \"sp1\""]


def test_savepoint_requires_direct_connection():
    pool = FakePool(lambda: FakeConnection([]))
    db = Database(pool)
    with pytest.raises(ConfigError):
        with db.savepoint("sp"):
            pass
