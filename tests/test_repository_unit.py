"""Юнит-тесты репозитория на фейковой базе."""

import pytest

from pgkit import Repository
from pgkit.exceptions import RepositoryError


class FakeDatabase:
    """Подмена Database: запоминает вызовы, выдаёт заготовленные ответы."""

    def __init__(self, results=()):
        self.results = list(results)
        self.calls: list[tuple] = []

    def fetch_one(self, sql, params=()):
        self.calls.append(("one", sql, params))
        return self.results.pop(0) if self.results else None

    def fetch_all(self, sql, params=()):
        self.calls.append(("all", sql, params))
        return self.results.pop(0) if self.results else []

    def scalar(self, sql, params=(), default=None):
        self.calls.append(("scalar", sql, params))
        return self.results.pop(0) if self.results else default

    def execute(self, sql, params=()):
        self.calls.append(("exec", sql, params))
        return 1

    @property
    def query(self):
        from pgkit import QueryBuilder

        return QueryBuilder()


class UserRepo(Repository):
    table = "users"
    columns = ("id", "name", "age")


def test_add_strips_unknown_columns_and_returns_row():
    db = FakeDatabase(results=[{"id": 1, "name": "Аня", "age": 30}])
    repo = UserRepo(db)
    row = repo.add({"name": "Аня", "age": 30})
    assert row["id"] == 1
    kind, sql, params = db.calls[-1]
    assert kind == "one"
    assert 'INSERT INTO "users"' in sql
    assert params == ("Аня", 30)


def test_unknown_column_stripped_silently():
    db = FakeDatabase(results=[{"id": 1, "name": "Аня", "age": 30}])
    repo = UserRepo(db)
    row = repo.add({"name": "Аня", "is_admin": True})  # лишняя колонка
    kind, sql, params = db.calls[-1]
    assert "is_admin" not in sql
    assert row["id"] == 1


def test_get_by_pk():
    db = FakeDatabase(results=[{"id": 7, "name": "Борис", "age": 40}])
    repo = UserRepo(db)
    assert repo.get(7)["id"] == 7
    kind, sql, params = db.calls[-1]
    assert 'WHERE "id" = %s LIMIT %s' in sql
    assert params == (7, 1)


def test_list_with_filters():
    db = FakeDatabase(results=[[]])
    repo = UserRepo(db)
    repo.list(where={"age__gte": 21}, order_by=["-age"], limit=5)
    kind, sql, params = db.calls[-1]
    assert '"age" >= %s' in sql
    assert '"age" DESC' in sql
    assert params == (21, 5)


def test_update_and_delete():
    db = FakeDatabase()
    repo = UserRepo(db)
    assert repo.update(7, {"age": 41}) is True
    kind, sql, params = db.calls[-1]
    assert kind == "exec"
    assert sql == 'UPDATE "users" SET "age" = %s WHERE "id" = %s'

    assert repo.delete(7) is True
    kind, sql, params = db.calls[-1]
    assert sql == 'DELETE FROM "users" WHERE "id" = %s'


def test_empty_update_rejected():
    db = FakeDatabase()
    repo = UserRepo(db)
    with pytest.raises(RepositoryError):
        repo.update(7, {})


def test_count_and_exists():
    db = FakeDatabase(results=[5, {"id": 1}])
    repo = UserRepo(db)
    assert repo.count() == 5
    assert repo.exists({"name": "Аня"}) is True


def test_upsert_returns_row():
    db = FakeDatabase(results=[{"id": 2, "name": "Вера", "age": 25}])
    repo = UserRepo(db)
    row = repo.upsert({"name": "Вера", "age": 25}, conflict_keys=["name"])
    assert row["id"] == 2
    kind, sql, params = db.calls[-1]
    assert "ON CONFLICT" in sql


def test_repo_requires_table():
    with pytest.raises(RepositoryError):
        Repository(FakeDatabase())
