"""Общие фикстуры тестов.

Интеграционные тесты живут в test_integration.py и требуют живой
PostgreSQL: задайте переменную окружения PGKIT_TEST_DSN, например

    PGKIT_TEST_DSN="postgresql://postgres:postgres@localhost:5432/postgres"

Без DSN они помечаются как skipped и не мешают юнит-тестам.
"""

import os

import psycopg2
import pytest


@pytest.fixture(scope="session")
def pg_dsn():
    dsn = os.getenv("PGKIT_TEST_DSN")
    if not dsn:
        pytest.skip("PGKIT_TEST_DSN не задан — интеграционные тесты пропущены")
    try:
        psycopg2.connect(dsn, connect_timeout=2).close()
    except psycopg2.Error as exc:
        pytest.skip(f"PostgreSQL недоступен: {str(exc).strip()}")
    return dsn
