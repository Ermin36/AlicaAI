"""Юнит-тесты конфигурации."""

import pytest

from pgkit import DatabaseConfig
from pgkit.exceptions import ConfigError


def test_defaults():
    cfg = DatabaseConfig()
    assert cfg.host == "localhost"
    assert cfg.port == 5432
    assert cfg.statement_timeout_ms == 15_000


def test_dsn_contains_credentials():
    cfg = DatabaseConfig(user="app", dbname="shop", password="secret")
    dsn = cfg.dsn()
    assert "user=app" in dsn
    assert "dbname=shop" in dsn
    assert "password=secret" in dsn


def test_from_env(monkeypatch):
    monkeypatch.setenv("PGKIT_HOST", "db.internal")
    monkeypatch.setenv("PGKIT_PORT", "6543")
    monkeypatch.setenv("PGKIT_DBNAME", "orders")
    monkeypatch.setenv("PGKIT_STATEMENT_TIMEOUT_MS", "5000")
    cfg = DatabaseConfig.from_env()
    assert cfg.host == "db.internal"
    assert cfg.port == 6543
    assert cfg.dbname == "orders"
    assert cfg.statement_timeout_ms == 5000


def test_explicit_overrides_env(monkeypatch):
    monkeypatch.setenv("PGKIT_HOST", "db.internal")
    cfg = DatabaseConfig.from_env(host="override.local")
    assert cfg.host == "override.local"


def test_invalid_port_rejected():
    with pytest.raises(ConfigError):
        DatabaseConfig(port=0)
    with pytest.raises(ConfigError):
        DatabaseConfig(port=70000)


def test_inconsistent_pool_rejected():
    with pytest.raises(ConfigError):
        DatabaseConfig(pool_min=5, pool_max=2)


def test_from_dsn():
    cfg = DatabaseConfig.from_dsn("postgresql://bob:hunter2@db.local:6543/shop")
    assert cfg.user == "bob"
    assert cfg.host == "db.local"
    assert cfg.port == 6543
    assert cfg.dbname == "shop"
