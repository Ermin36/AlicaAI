"""Исключения пакета pgkit."""

from __future__ import annotations


class PGKitError(Exception):
    """Базовая ошибка пакета."""


class ConfigError(PGKitError):
    """Ошибка конфигурации: неверные параметры подключения или источник."""


class PoolExhaustedError(PGKitError):
    """Пул исчерпан: свободных соединений нет."""


class QueryError(PGKitError):
    """Ошибка построения запроса: плохой идентификатор или условие."""


class QueryTimeoutError(PGKitError):
    """Запрос не уложился в statement_timeout и был снят сервером."""


class RetryExhaustedError(PGKitError):
    """Повторные попытки после сетевого сбоя исчерпаны."""


class RepositoryError(PGKitError):
    """Ошибка операции репозитория: неизвестная колонка, пустой набор и т.п."""
