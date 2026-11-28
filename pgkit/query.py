"""Безопасный конструктор параметризованных запросов.

Два железных правила:
  1. Идентификаторы (таблицы, колонки) попадают в SQL только через
     quote_ident, который отвергает всё, что не похоже на имя.
  2. Значения — только через плейсхолдеры %s; их форматирование psycopg2
     делает сам, экранируя кавычки и спецсимволы.
"""

from __future__ import annotations

import re
from typing import Any, Iterable, Mapping, Sequence

from .exceptions import QueryError

_IDENT_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

OPERATORS = {
    "eq": "=",
    "ne": "<>",
    "gt": ">",
    "gte": ">=",
    "lt": "<",
    "lte": "<=",
    "like": "LIKE",
    "ilike": "ILIKE",
}


def quote_ident(name: str) -> str:
    """Экранировать идентификатор или отвергнуть его, если это не имя."""
    if not isinstance(name, str) or not _IDENT_RE.match(name):
        raise QueryError(f"Недопустимый идентификатор: {name!r}")
    return f'"{name}"'


class QueryBuilder:
    """Собирает SELECT / INSERT / UPDATE / DELETE / UPSERT и кортеж параметров."""

    # ---------- внутренние помощники ----------

    def _conditions(self, where: Mapping[str, Any]) -> tuple[str, list]:
        clauses: list[str] = []
        params: list = []
        for key, value in where.items():
            column, sep, op = key.partition("__")
            ident = quote_ident(column)
            if not sep or op == "eq":
                if value is None:
                    clauses.append(f"{ident} IS NULL")
                else:
                    clauses.append(f"{ident} = %s")
                    params.append(value)
            elif op == "ne":
                if value is None:
                    clauses.append(f"{ident} IS NOT NULL")
                else:
                    clauses.append(f"{ident} <> %s")
                    params.append(value)
            elif op == "in":
                if not isinstance(value, (list, tuple, set)):
                    raise QueryError(f"Для __in нужен список, получено: {type(value).__name__}")
                if not value:
                    # пустой IN невалиден в SQL, поэтому честный FALSE
                    clauses.append("FALSE")
                else:
                    placeholders = ", ".join("%s" for _ in value)
                    clauses.append(f"{ident} IN ({placeholders})")
                    params.extend(value)
            elif op == "is":
                rendered = "NULL" if value is None else ("TRUE" if value else "FALSE")
                clauses.append(f"{ident} IS {rendered}")
            elif op in OPERATORS:
                clauses.append(f"{ident} {OPERATORS[op]} %s")
                params.append(value)
            else:
                raise QueryError(f"Неизвестный оператор {op!r} в условии {key!r}")
        return (" AND ".join(clauses) if clauses else "TRUE"), params

    def _order(self, order_by: Iterable) -> str:
        parts = []
        for item in order_by:
            if isinstance(item, str):
                column, direction = (item[1:], "DESC") if item.startswith("-") else (item, "ASC")
            elif isinstance(item, tuple) and len(item) == 2:
                column, direction = item
                direction = str(direction).upper()
            else:
                raise QueryError(f"Неожиданный элемент order_by: {item!r}")
            if direction not in ("ASC", "DESC"):
                raise QueryError(f"Направление сортировки: ASC или DESC, получено {direction!r}")
            parts.append(f"{quote_ident(column)} {direction}")
        return ", ".join(parts)

    # ---------- публичный API ----------

    def select(
        self,
        table: str,
        columns: Sequence[str] | None = None,
        *,
        where: Mapping[str, Any] | None = None,
        order_by: Sequence | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> tuple[str, tuple]:
        cols = ", ".join(quote_ident(c) for c in columns) if columns else "*"
        sql = f"SELECT {cols} FROM {quote_ident(table)}"
        params: list = []
        if where:
            clause, where_params = self._conditions(where)
            sql += f" WHERE {clause}"
            params.extend(where_params)
        if order_by:
            sql += f" ORDER BY {self._order(order_by)}"
        if limit is not None:
            sql += " LIMIT %s"
            params.append(int(limit))
        if offset is not None:
            sql += " OFFSET %s"
            params.append(int(offset))
        return sql, tuple(params)

    def insert(self, table: str, values: Mapping[str, Any], returning: Sequence[str] | None = None) -> tuple[str, tuple]:
        if not values:
            raise QueryError("Пустая вставка: нет колонок")
        cols = ", ".join(quote_ident(c) for c in values)
        placeholders = ", ".join("%s" for _ in values)
        sql = f"INSERT INTO {quote_ident(table)} ({cols}) VALUES ({placeholders})"
        if returning:
            sql += " RETURNING " + ", ".join(quote_ident(c) for c in returning)
        return sql, tuple(values.values())

    def insert_many(self, table: str, rows: Sequence[Mapping[str, Any]], returning: Sequence[str] | None = None) -> tuple[str, list]:
        """Многострочная вставка под execute_values: VALUES %s заполняется пакетом."""
        if not rows:
            raise QueryError("Пустой список строк")
        keys = list(rows[0])
        if any(list(row) != keys for row in rows):
            raise QueryError("Строки имеют разный набор колонок")
        cols = ", ".join(quote_ident(k) for k in keys)
        sql = f"INSERT INTO {quote_ident(table)} ({cols}) VALUES %s"
        if returning:
            sql += " RETURNING " + ", ".join(quote_ident(c) for c in returning)
        return sql, [tuple(row[k] for k in keys) for row in rows]

    def update(self, table: str, values: Mapping[str, Any], where: Mapping[str, Any]) -> tuple[str, tuple]:
        if not values:
            raise QueryError("Пустое обновление: нечего менять")
        assignments = ", ".join(f"{quote_ident(col)} = %s" for col in values)
        sql = f"UPDATE {quote_ident(table)} SET {assignments}"
        params = list(values.values())
        if where:
            clause, where_params = self._conditions(where)
            sql += f" WHERE {clause}"
            params.extend(where_params)
        return sql, tuple(params)

    def delete(self, table: str, where: Mapping[str, Any]) -> tuple[str, tuple]:
        sql = f"DELETE FROM {quote_ident(table)}"
        params: list = []
        if where:
            clause, where_params = self._conditions(where)
            sql += f" WHERE {clause}"
            params.extend(where_params)
        return sql, tuple(params)

    def count(self, table: str, where: Mapping[str, Any] | None = None) -> tuple[str, tuple]:
        sql = f"SELECT COUNT(*) FROM {quote_ident(table)}"
        params: list = []
        if where:
            clause, where_params = self._conditions(where)
            sql += f" WHERE {clause}"
            params.extend(where_params)
        return sql, tuple(params)

    def upsert(
        self,
        table: str,
        values: Mapping[str, Any],
        conflict_keys: Sequence[str],
        update_keys: Sequence[str] | None = None,
        returning: Sequence[str] | None = None,
    ) -> tuple[str, tuple]:
        """INSERT ... ON CONFLICT: при конфликте обновить строки (или ничего не делать)."""
        if not conflict_keys:
            raise QueryError("Для upsert нужны conflict_keys")
        cols = ", ".join(quote_ident(c) for c in values)
        placeholders = ", ".join("%s" for _ in values)
        conflict = ", ".join(quote_ident(k) for k in conflict_keys)
        if update_keys is None:
            update_keys = [k for k in values if k not in conflict_keys]
        action = (
            "DO UPDATE SET "
            + ", ".join(f"{quote_ident(k)} = EXCLUDED.{quote_ident(k)}" for k in update_keys)
            if update_keys
            else "DO NOTHING"
        )
        sql = f"INSERT INTO {quote_ident(table)} ({cols}) VALUES ({placeholders}) ON CONFLICT ({conflict}) {action}"
        if returning:
            sql += " RETURNING " + ", ".join(quote_ident(c) for c in returning)
        return sql, tuple(values.values())
