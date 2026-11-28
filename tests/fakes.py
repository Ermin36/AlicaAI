"""Фейки вместо живой БД для юнит-тестов."""

from __future__ import annotations

from contextlib import contextmanager


class FakeCursor:
    """Курсор со сценарием: шаги ("rows", rows, rowcount) или ("raise", exc)."""

    def __init__(self, steps):
        self._steps = list(steps)
        self.executed: list[tuple] = []
        self.rowcount = -1
        self._rows: list = []

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        return False

    def execute(self, sql, params=None):
        self.executed.append((sql, params))
        if not self._steps:
            raise AssertionError(f"Неожиданный запрос: {sql}")
        action = self._steps.pop(0)
        if action[0] == "raise":
            raise action[1]
        _, rows, rowcount = action
        self._rows = rows
        self.rowcount = rowcount

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._rows[0] if self._rows else None


class FakeConnection:
    def __init__(self, steps):
        self.cursor_obj = FakeCursor(steps)
        self.commits = 0
        self.rollbacks = 0
        self.closed = 0

    def cursor(self, cursor_factory=None):
        self.used_factory = cursor_factory
        return self.cursor_obj

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


class FakePool:
    """Пул-имитация: выдаёт новое соединение по фабрике на каждый acquire()."""

    def __init__(self, conn_factory):
        self._factory = conn_factory
        self.conns: list[FakeConnection] = []
        self.returns = 0

    @contextmanager
    def acquire(self):
        conn = self._factory()
        self.conns.append(conn)
        try:
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            self.returns += 1

    def close(self):
        pass
