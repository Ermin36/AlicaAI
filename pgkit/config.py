"""Конфигурация подключения к PostgreSQL."""

from __future__ import annotations

import dataclasses
import os
from dataclasses import dataclass

from .exceptions import ConfigError


@dataclass(frozen=True)
class DatabaseConfig:
    """Неизменяемая конфигурация подключения.

    Смысл значений:
      connect_timeout      — сколько секунд ждать установки TCP-соединения;
      statement_timeout_ms — сервер сам обрывает запрос, если он дольше этого времени;
      pool_min / pool_max  — границы пула соединений;
      max_retries          — сколько раз повторять запрос при сетевом сбое;
      retry_delay          — базовая задержка повтора, растёт геометрически.
    """

    host: str = "localhost"
    port: int = 5432
    dbname: str = "postgres"
    user: str = "postgres"
    password: str = ""
    connect_timeout: int = 10
    statement_timeout_ms: int = 15_000
    pool_min: int = 1
    pool_max: int = 8
    max_retries: int = 2
    retry_delay: float = 0.3
    application_name: str = "pgkit"

    def __post_init__(self) -> None:
        if not (1 <= self.port <= 65535):
            raise ConfigError(f"Некорректный порт: {self.port}")
        if self.pool_min < 0 or self.pool_max < self.pool_min:
            raise ConfigError("Ожидается 0 <= pool_min <= pool_max")
        if self.connect_timeout <= 0 or self.statement_timeout_ms <= 0:
            raise ConfigError("Таймауты должны быть положительными")
        if self.max_retries < 0 or self.retry_delay <= 0:
            raise ConfigError("Некорректные параметры повторов")

    def dsn(self) -> str:
        """DSN для psycopg2.connect; таймауты передаются отдельно через options."""
        return (
            f"host={self.host} port={self.port} dbname={self.dbname} "
            f"user={self.user} password={self.password} "
            f"connect_timeout={self.connect_timeout}"
        )

    @classmethod
    def from_env(cls, prefix: str = "PGKIT_", **overrides) -> "DatabaseConfig":
        """Собрать конфиг из переменных окружения.

        Явные аргументы имеют приоритет над переменными окружения.
        Поддерживаются: PGKIT_HOST, PGKIT_PORT, PGKIT_DBNAME, PGKIT_USER,
        PGKIT_PASSWORD, PGKIT_STATEMENT_TIMEOUT_MS.
        """
        string_fields = {"host": "HOST", "dbname": "DBNAME", "user": "USER", "password": "PASSWORD"}
        values: dict = {}
        for field_name, suffix in string_fields.items():
            env_value = os.getenv(prefix + suffix)
            if env_value is not None:
                values[field_name] = env_value
        if os.getenv(prefix + "PORT"):
            values["port"] = int(os.environ[prefix + "PORT"])
        if os.getenv(prefix + "STATEMENT_TIMEOUT_MS"):
            values["statement_timeout_ms"] = int(os.environ[prefix + "STATEMENT_TIMEOUT_MS"])
        return cls(**{**values, **overrides})

    @classmethod
    def from_dsn(cls, dsn: str, **overrides) -> "DatabaseConfig":
        """Разобрать DSN-строку вида postgresql://user:pass@host:port/db."""
        import psycopg2.extensions

        parts = psycopg2.extensions.parse_dsn(dsn)
        known = {f.name for f in dataclasses.fields(cls)}
        base: dict = {}
        for key, value in parts.items():
            if key in known:
                base[key] = int(value) if key == "port" else value
        return cls(**{**base, **overrides})
