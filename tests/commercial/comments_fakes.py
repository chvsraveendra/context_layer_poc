"""Recording fake LoadWarehouse for the comment-apply tests (CDM-01 F-04).

Stores column comments, serves information_schema.columns, grants or denies MODIFY per table,
and advances a virtual clock per call so budget tests need no real waiting.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from context_layer.commercial.deploy import PermanentError

_ALTER = re.compile(
    r"^ALTER TABLE `[^`]+`\.`[^`]+`\.`([^`]+)` ALTER COLUMN `([^`]+)` COMMENT '(.*)'$", re.DOTALL
)
_ESCAPE = re.compile(r"\\(.)", re.DOTALL)
_UNESCAPE = {"n": "\n", "r": "\r"}


def unescape(literal: str) -> str:
    """Inverse of load.sql_literal's STRING escaping."""
    return _ESCAPE.sub(lambda m: _UNESCAPE.get(m.group(1), m.group(1)), literal)


class VirtualClock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += seconds


class FakeCommentsWarehouse:
    """In-memory LoadWarehouse. `tables` maps table name to its column names.

    `comments` maps (table, column) to the stored comment (absent means none). `deny_tables`
    raises PermanentError on any ALTER to those tables; `dropped` silently ignores the ALTER of
    those (table, column) pairs; `fail` maps a SQL prefix to exceptions raised in turn, before
    the statement takes effect. Each call advances `clock` by `latency_s`.
    """

    def __init__(
        self,
        tables: dict[str, list[str]],
        comments: dict[tuple[str, str], str] | None = None,
        deny_tables: Collection[str] = (),
        dropped: Collection[tuple[str, str]] = (),
        fail: dict[str, list[Exception]] | None = None,
        clock: VirtualClock | None = None,
        latency_s: float = 0.0,
    ) -> None:
        self.tables = tables
        self.comments = dict(comments or {})
        self.deny_tables = set(deny_tables)
        self.dropped = set(dropped)
        self.fail = fail or {}
        self.clock = clock or VirtualClock()
        self.latency_s = latency_s
        self.sql: list[str] = []
        self.timeouts: list[int] = []

    def ensure_running(self, timeout_s: int) -> None:
        return None

    def execute(self, sql: str, timeout_s: int) -> None:
        self._record(sql, timeout_s)
        match = _ALTER.match(sql)
        if match is None:
            return
        table, column, literal = match.groups()
        if table in self.deny_tables:
            raise PermanentError("statement FAILED (PERMISSION_DENIED)")
        if column not in self.tables.get(table, []):
            raise PermanentError("statement FAILED (COLUMN_NOT_FOUND)")
        if (table, column) not in self.dropped:
            self.comments[(table, column)] = unescape(literal)

    def query(self, sql: str, timeout_s: int) -> list[list[str | None]]:
        self._record(sql, timeout_s)
        named = re.search(r"table_name IN \((.*)\)", sql)
        wanted = set(re.findall(r"'([^']+)'", named.group(1) if named else ""))
        return [
            [table, column, self.comments.get((table, column))]
            for table, columns in self.tables.items()
            if table.lower() in wanted
            for column in columns
        ]

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        return list(self.tables)

    def alters(self) -> list[str]:
        """Every recorded ALTER statement."""
        return [s for s in self.sql if s.startswith("ALTER")]

    def _record(self, sql: str, timeout_s: int) -> None:
        self.sql.append(sql)
        self.timeouts.append(timeout_s)
        self.clock.advance(self.latency_s)
        for prefix, errors in self.fail.items():
            if sql.startswith(prefix) and errors:
                raise errors.pop(0)
