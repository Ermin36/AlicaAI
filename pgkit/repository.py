"""Репозиторий: CRUD-слой поверх Database и QueryBuilder."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .exceptions import RepositoryError
from .executor import Database


class Repository:
    """Базовый репозиторий для таблицы.

    Подкласс задаёт table, primary_key и columns. columns — белый список
    колонок: всё, что за его пределами, молча отсекается и в базу не попадает.
    """

    table: str | None = None
    primary_key: str = "id"
    columns: tuple[str, ...] = ()

    def __init__(self, db: Database) -> None:
        if not self.table:
            raise RepositoryError("У подкласса Repository должен быть задан table")
        self.db = db

    def _clean(self, data: Mapping[str, Any]) -> dict:
        """Белый список колонок: лишние ключи молча отсекаются."""
        if self.columns:
            return {k: v for k, v in data.items() if k in self.columns}
        return dict(data)

    def _returning(self) -> list[str] | None:
        return list(self.columns) if self.columns else None

    # ---------- чтение ----------

    def get(self, pk: Any) -> dict | None:
        sql, params = self.db.query.select(self.table, where={self.primary_key: pk}, limit=1)
        return self.db.fetch_one(sql, params)

    def list(
        self,
        *,
        where: Mapping[str, Any] | None = None,
        order_by: Sequence | None = None,
        limit: int | None = None,
        offset: int | None = None,
    ) -> list[dict]:
        sql, params = self.db.query.select(self.table, where=where, order_by=order_by, limit=limit, offset=offset)
        return self.db.fetch_all(sql, params)

    def count(self, where: Mapping[str, Any] | None = None) -> int:
        return self.db.scalar(*self.db.query.count(self.table, where), default=0)

    def exists(self, where: Mapping[str, Any]) -> bool:
        sql, params = self.db.query.select(self.table, columns=[self.primary_key], where=where, limit=1)
        return self.db.fetch_one(sql, params) is not None

    # ---------- запись ----------

    def add(self, data: Mapping[str, Any]) -> dict:
        values = self._clean(data)
        if self.primary_key in values and values[self.primary_key] is None:
            values = {k: v for k, v in values.items() if k != self.primary_key}
        sql, params = self.db.query.insert(self.table, values, returning=self._returning())
        row = self.db.fetch_one(sql, params)
        if row is None:
            raise RepositoryError(f"INSERT без RETURNING не вернул строку: {self.table}")
        return row

    def update(self, pk: Any, data: Mapping[str, Any]) -> bool:
        values = self._clean(data)
        if not values:
            raise RepositoryError("Пустое обновление")
        sql, params = self.db.query.update(self.table, values, where={self.primary_key: pk})
        return self.db.execute(sql, params) > 0

    def delete(self, pk: Any) -> bool:
        sql, params = self.db.query.delete(self.table, where={self.primary_key: pk})
        return self.db.execute(sql, params) > 0

    def upsert(self, data: Mapping[str, Any], conflict_keys: Sequence[str] | None = None) -> dict:
        keys = list(conflict_keys or [self.primary_key])
        sql, params = self.db.query.upsert(self.table, self._clean(data), keys, returning=self._returning())
        row = self.db.fetch_one(sql, params)
        if row is None:
            raise RepositoryError(f"UPSERT не вернул строку: {self.table}")
        return row
