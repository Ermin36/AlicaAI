"""pgkit — надстройка над psycopg2-binary.

Идея пакета: psycopg2 остаётся низкоуровневым движком, а pgkit добавляет
то, что в реальных проектах приходится писать каждый раз заново:

* пул соединений с корректным возвратом и откатом при ошибках;
* statement_timeout на уровне соединения (сервер сам обрывает зависшие запросы);
* автоматические повторы при сетевых сбоях с экспоненциальной задержкой;
* безопасный конструктор запросов (идентификаторы экранируются, значения — только плейсхолдеры);
* батч-вставки через execute_values;
* репозитории с ограничением колонок;
* транзакции и savepoint-ы как контекст-менеджеры.
"""

from .config import DatabaseConfig
from .connection import ConnectionPool
from .executor import Database
from .query import QueryBuilder, quote_ident
from .repository import Repository
from .exceptions import (
    PGKitError,
    ConfigError,
    PoolExhaustedError,
    QueryError,
    QueryTimeoutError,
    RetryExhaustedError,
    RepositoryError,
)

__version__ = "0.1.0"

__all__ = [
    "DatabaseConfig",
    "ConnectionPool",
    "Database",
    "QueryBuilder",
    "Repository",
    "quote_ident",
    "PGKitError",
    "ConfigError",
    "PoolExhaustedError",
    "QueryError",
    "QueryTimeoutError",
    "RetryExhaustedError",
    "RepositoryError",
]
