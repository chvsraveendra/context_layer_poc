"""Stateful recording fake warehouse shared by the load test files (DBX-02 F-12)."""

from __future__ import annotations

import re

_TABLE = re.compile(r"`[^`]+`\.`[^`]+`\.`([^`]+)`")
_COUNT_TABLE = re.compile(r"SELECT '([^']+)' AS table_name")


class FakeLoadWarehouse:
    """In-memory LoadWarehouse. `tables` maps table name to its column names.

    The information_schema query returns (table, column) rows for the tables it names; TRUNCATE
    empties the table; INSERT adds one row per VALUES tuple line; the UNION ALL COUNT returns
    (table, stored row count) per branch. `fail` maps a SQL prefix to exceptions
    raised in turn, before the statement takes effect.
    """

    def __init__(
        self,
        tables: dict[str, list[str]] | None = None,
        fail: dict[str, list[Exception]] | None = None,
        start_errors: list[Exception] | None = None,
    ) -> None:
        self.tables = tables or {}
        self.fail = fail or {}
        self.start_errors = list(start_errors or [])
        self.rows: dict[str, int] = {name: 0 for name in self.tables}
        self.sql: list[str] = []
        self.starts = 0
        self.timeouts: list[int] = []

    def ensure_running(self, timeout_s: int) -> None:
        self.starts += 1
        self.timeouts.append(timeout_s)
        if self.start_errors:
            raise self.start_errors.pop(0)

    def execute(self, sql: str, timeout_s: int) -> None:
        self._record(sql)
        table = self._table(sql)
        if sql.startswith("TRUNCATE"):
            self.rows[table] = 0
        elif sql.startswith("INSERT"):
            self.rows[table] += sql.count("\n")  # header line, then one line per row

    def query(self, sql: str, timeout_s: int) -> list[list[str | None]]:
        self._record(sql)
        if "information_schema.columns" in sql:
            named = re.search(r"table_name IN \((.*)\)", sql)
            wanted = set(re.findall(r"'([^']+)'", named.group(1) if named else ""))
            return [
                [table, column]
                for table, columns in self.tables.items()
                if table.lower() in wanted
                for column in columns
            ]
        return [[t, str(self.rows[t])] for t in _COUNT_TABLE.findall(sql)]

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        return list(self.tables)

    def writes(self) -> list[str]:
        """Every recorded statement that changes data."""
        return [s for s in self.sql if s.startswith(("TRUNCATE", "INSERT"))]

    def _record(self, sql: str) -> None:
        self.sql.append(sql)
        for prefix, errors in self.fail.items():
            if sql.startswith(prefix) and errors:
                raise errors.pop(0)

    @staticmethod
    def _table(sql: str) -> str:
        match = _TABLE.search(sql)
        return match.group(1) if match else ""
