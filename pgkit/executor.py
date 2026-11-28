"""Выполнение запросов: повторы, таймауты, батчи, транзакции и savepoint-ы."""

from __future__ import annotations

import logging
import time
from contextlib import contextmanager
from typing import Any, Callable, Mapping, Sequence

import psycopg2
from psycopg2.extras import RealDictCursor, execute_values

from .config import DatabaseConfig
from .connection import ConnectionPool
from .exceptions import ConfigError, QueryTimeoutError, RetryExhaustedError
from .query import QueryBuilder, quote_ident

log = logging.getLogger("pgkit.executor")


class Database:
    """Фасад над пулом или одним соединением.

    Database(pool) — каждая операция берёт соединение из пула;
    Database(conn) — работа поверх готового соединения (для транзакций).

    Повторы применяются только к сетевым сбоям (InterfaceError,
    OperationalError) и только когда соединение берётся из пула: повтор
    безопасен лишь на новом соединении. Явная отмена по statement_timeout
    (QueryCanceled) повтором не считается — это ошибка запроса, а не связи.
    """

    def __init__(
        self,
        source: ConnectionPool | Any,
        *,
        retries: int = 2,
        retry_delay: float = 0.3,
        slow_query_ms: int = 1000,
        query_builder: QueryBuilder | None = None,
    ) -> None:
        if hasattr(source, "cursor"):
            self._pool, self._conn = None, source
        elif hasattr(source, "acquire"):
            self._pool, self._conn = source, None
        else:
            raise ConfigError(f"Неожиданный источник: {type(source).__name__}")
        self._retries = retries
        self._retry_delay = retry_delay
        self._slow_query_ms = slow_query_ms
        self.query = query_builder or QueryBuilder()

    # ---------- внутренняя механика ----------

    def _on_cursor(self, conn, operation: Callable, dict_rows: bool):
        factory = RealDictCursor if dict_rows else None
        with conn.cursor(cursor_factory=factory) as cur:
            return operation(cur)

    def _run(self, operation: Callable, *, dict_rows: bool = True):
        """Выполнить операцию с повторами; operation получает курсор."""
        started = time.monotonic()
        last_exc: Exception | None = None
        attempts = self._retries + 1
        for attempt in range(1, attempts + 1):
            try:
                if self._pool is not None:
                    with self._pool.acquire() as conn:
                        result = self._on_cursor(conn, operation, dict_rows)
                else:
                    result = self._on_cursor(self._conn, operation, dict_rows)
                elapsed_ms = (time.monotonic() - started) * 1000
                if elapsed_ms > self._slow_query_ms:
                    log.warning("Медленная операция: %.0f мс", elapsed_ms)
                return result
            except psycopg2.errors.QueryCanceled as exc:
                raise QueryTimeoutError("Запрос превысил statement_timeout и снят сервером") from exc
            except (psycopg2.InterfaceError, psycopg2.OperationalError) as exc:
                last_exc = exc
                if self._conn is not None or attempt >= attempts:
                    break
                delay = self._retry_delay * (2 ** (attempt - 1))
                log.warning("Сбой соединения (%s); повтор %d/%d через %.1f с", exc, attempt, self._retries, delay)
                time.sleep(delay)
        raise RetryExhaustedError(f"Операция не выполнена после {attempts} попытки(ок)") from last_exc

    # ---------- чтение ----------

    def fetch_all(self, sql: str, params: Sequence = ()) -> list[dict]:
        def op(cur):
            cur.execute(sql, params)
            return [dict(row) for row in cur.fetchall()]

        return self._run(op)

    def fetch_one(self, sql: str, params: Sequence = ()) -> dict | None:
        def op(cur):
            cur.execute(sql, params)
            return cur.fetchone()

        return self._run(op)

    def scalar(self, sql: str, params: Sequence = (), default: Any = None) -> Any:
        """Одно значение первой колонки первой строки (обычный курсор)."""

        def op(cur):
            cur.execute(sql, params)
            row = cur.fetchone()
            return row[0] if row else default

        return self._run(op, dict_rows=False)

    # ---------- запись ----------

    def execute(self, sql: str, params: Sequence = ()) -> int:
        def op(cur):
            cur.execute(sql, params)
            return cur.rowcount

        return self._run(op)

    def executemany(self, sql: str, rows: Sequence[Sequence]) -> int:
        def op(cur):
            cur.executemany(sql, rows)
            return cur.rowcount

        return self._run(op)

    def execute_values(self, sql: str, rows: Sequence[Sequence], *, page_size: int = 1000) -> int:
        """Батч-вставка: один сетевой обмен на страницу вместо одного на строку."""

        def op(cur):
            execute_values(cur, sql, list(rows), page_size=page_size)
            return cur.rowcount

        return self._run(op)

    # ---------- удобные операции через QueryBuilder ----------

    def insert(self, table: str, values: Mapping[str, Any], returning: Sequence[str] | None = None) -> dict | None:
        sql, params = self.query.insert(table, values, returning=returning)
        return self.fetch_one(sql, params) if returning else None

    def insert_many(self, table: str, rows: Sequence[Mapping[str, Any]]) -> int:
        sql, params = self.query.insert_many(table, rows)
        return self.execute_values(sql, params)

    def update(self, table: str, values: Mapping[str, Any], where: Mapping[str, Any]) -> int:
        return self.execute(*self.query.update(table, values, where))

    def delete(self, table: str, where: Mapping[str, Any]) -> int:
        return self.execute(*self.query.delete(table, where))

    def upsert(
        self,
        table: str,
        values: Mapping[str, Any],
        conflict_keys: Sequence[str],
        update_keys: Sequence[str] | None = None,
        returning: Sequence[str] | None = None,
    ) -> dict | None:
        sql, params = self.query.upsert(table, values, conflict_keys, update_keys, returning)
        return self.fetch_one(sql, params) if returning else self.execute(sql, params)

    # ---------- транзакции ----------

    @contextmanager
    def transaction(self):
        """with db.transaction() as tx: ... — COMMIT при успехе, ROLLBACK при исключении."""
        if self._pool is not None:
            with self._pool.acquire() as conn:
                try:
                    yield Database(conn)
                except BaseException:
                    conn.rollback()
                    raise
                conn.commit()
        else:
            try:
                yield self
            except BaseException:
                self._conn.rollback()
                raise
            self._conn.commit()

    @contextmanager
    def savepoint(self, name: str):
        """Вложенная точка отката: частичный rollback без потери всей транзакции."""
        ident = quote_ident(name)
        if self._conn is None:
            raise ConfigError("savepoint доступен только внутри transaction() на прямом соединении")

        def op(cur):
            cur.execute(f"SAVEPOINT {ident}")

        self._run(op)
        try:
            yield self
        except BaseException:
            self.execute(f"ROLLBACK TO SAVEPOINT {ident}")
            raise
        else:
            self.execute(f"RELEASE SAVEPOINT {ident}")
