"""Юнит-тесты конструктора запросов и защиты от SQL-инъекций."""

import pytest

from pgkit import QueryBuilder
from pgkit.exceptions import QueryError
from pgkit.query import quote_ident


def test_select_all():
    sql, params = QueryBuilder().select("users")
    assert sql == 'SELECT * FROM "users"'
    assert params == ()


def test_select_with_operators():
    sql, params = QueryBuilder().select(
        "users",
        ["id", "name"],
        where={"age__gte": 18, "status__in": [1, 2], "name__ilike": "%ан%"},
        order_by=["-created_at", "name"],
        limit=10,
        offset=20,
    )
    assert sql == (
        'SELECT "id", "name" FROM "users" '
        'WHERE "age" >= %s AND "status" IN (%s, %s) AND "name" ILIKE %s '
        'ORDER BY "created_at" DESC, "name" ASC LIMIT %s OFFSET %s'
    )
    assert params == (18, 1, 2, "%ан%", 10, 20)


def test_none_value_means_is_null():
    sql, params = QueryBuilder().select("t", where={"deleted_at": None})
    assert '"deleted_at" IS NULL' in sql
    assert params == ()


def test_not_null_operator():
    sql, _ = QueryBuilder().select("t", where={"email__ne": None})
    assert '"email" IS NOT NULL' in sql


def test_empty_in_becomes_false():
    sql, params = QueryBuilder().select("t", where={"id__in": []})
    assert "FALSE" in sql
    assert params == ()


def test_in_with_wrong_type_rejected():
    with pytest.raises(QueryError):
        QueryBuilder().select("t", where={"id__in": 5})


def test_unknown_operator_rejected():
    with pytest.raises(QueryError):
        QueryBuilder().select("t", where={"id__hack": 1})


def test_insert_with_returning():
    sql, params = QueryBuilder().insert("users", {"name": "Аня", "age": 30}, returning=["id"])
    assert sql == 'INSERT INTO "users" ("name", "age") VALUES (%s, %s) RETURNING "id"'
    assert params == ("Аня", 30)


def test_insert_rejects_empty():
    with pytest.raises(QueryError):
        QueryBuilder().insert("users", {})


def test_insert_many_requires_same_keys():
    with pytest.raises(QueryError):
        QueryBuilder().insert_many("t", [{"a": 1}, {"b": 2}])


def test_update_and_delete():
    sql, params = QueryBuilder().update("users", {"age": 31}, where={"id": 7})
    assert sql == 'UPDATE "users" SET "age" = %s WHERE "id" = %s'
    assert params == (31, 7)

    sql, params = QueryBuilder().delete("users", where={"id": 7})
    assert sql == 'DELETE FROM "users" WHERE "id" = %s'


def test_update_rejects_empty_values():
    with pytest.raises(QueryError):
        QueryBuilder().update("users", {}, where={"id": 1})


def test_upsert_do_update():
    sql, params = QueryBuilder().upsert(
        "stats", {"key": "day", "views": 10}, conflict_keys=["key"]
    )
    assert sql == (
        'INSERT INTO "stats" ("key", "views") VALUES (%s, %s) '
        'ON CONFLICT ("key") DO UPDATE SET "views" = EXCLUDED."views"'
    )
    assert params == ("day", 10)


def test_upsert_do_nothing():
    sql, _ = QueryBuilder().upsert("stats", {"key": "x"}, conflict_keys=["key"], update_keys=[])
    assert "DO NOTHING" in sql


def test_quote_ident_rejects_injection():
    for bad in ["users; DROP TABLE users; --", "1; --", "", "a b", " Age"]:
        with pytest.raises(QueryError):
            quote_ident(bad)


def test_order_by_directions():
    sql, _ = QueryBuilder().select("t", order_by=[("a", "desc"), "-b", "c"])
    assert 'ORDER BY "a" DESC, "b" DESC, "c" ASC' in sql
    with pytest.raises(QueryError):
        QueryBuilder().select("t", order_by=[("a", "sideways")])
