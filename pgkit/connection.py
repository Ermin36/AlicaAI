"""Пул соединений поверх psycopg2."""

from __future__ import annotations

import logging
import threading
from contextlib import contextmanager

import psycopg2
from psycopg2.pool import ThreadedConnectionPool

from .config import DatabaseConfig
from .exceptions import ConfigError, PoolExhaustedError

log = logging.getLogger("pgkit.connection")


class ConnectionPool:
    """Пул потокобезопасных соединений с statement_timeout на каждом.

    acquire() — контекст-менеджер: при обычном выходе COMMIT, при исключении
    ROLLBACK, после любого исхода соединение возвращается в пул.
    """

    def __init__(self, config: DatabaseConfig) -> None:
        self._config = config
        self._pool: ThreadedConnectionPool | None = None
        self._lock = threading.Lock()
        self._closed = False

    def _options(self) -> str:
        """Серверные настройки на каждое соединение из пула."""
        return f"-c statement_timeout={self._config.statement_timeout_ms}"

    def _new_connection(self):
        return psycopg2.connect(
            self._config.dsn(),
            options=self._options(),
            application_name=self._config.application_name,
        )

    @property
    def pool(self) -> ThreadedConnectionPool:
        """Ленивая инициализация: реальное подключение — при первом acquire()."""
        with self._lock:
            if self._closed:
                raise ConfigError("Пул закрыт, создайте новый ConnectionPool")
            if self._pool is None:
                self._pool = ThreadedConnectionPool(
                    self._config.pool_min,
                    self._config.pool_max,
                    self._config.dsn(),
                    options=self._options(),
                    application_name=self._config.application_name,
                )
            return self._pool

    @contextmanager
    def acquire(self):
        conn = None
        try:
            try:
                conn = self.pool.getconn()
            except psycopg2.pool.PoolError as exc:
                raise PoolExhaustedError("Свободных соединений в пуле нет") from exc
            if conn.closed:
                # соединение умерло в пуле — заменим на живое
                conn = self._new_connection()
            yield conn
            conn.commit()
        except BaseException:
            if conn is not None and not conn.closed:
                try:
                    conn.rollback()
                except psycopg2.Error:
                    log.exception("Не удалось выполнить rollback")
            raise
        finally:
            if conn is not None:
                self.pool.putconn(conn)

    def ping(self) -> bool:
        """Дешёвая проверка доступности сервера."""
        try:
            with self.acquire() as conn, conn.cursor() as cur:
                cur.execute("SELECT 1")
                cur.fetchone()
            return True
        except psycopg2.Error:
            log.exception("Сервер недоступен")
            return False

    def close(self) -> None:
        with self._lock:
            if self._pool is not None:
                self._pool.closeall()
                self._pool = None
            self._closed = True

    def __enter__(self) -> "ConnectionPool":
        return self

    def __exit__(self, *exc_info) -> None:
        self.close()
