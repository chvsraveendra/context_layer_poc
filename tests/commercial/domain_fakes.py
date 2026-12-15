"""Recording fake LoadWarehouse for the domain-tag tests (CDM-02 F-04).

Stores tags set by `ALTER SCHEMA|TABLE ... SET TAGS`, serves the schema_tags and table_tags
views, denies SET TAGS on chosen objects, answers the pre-flight owner, current_user and
SHOW GRANTS reads, and advances a virtual clock per call.
"""

from __future__ import annotations

import re
from collections.abc import Collection

from context_layer.commercial.deploy import PermanentError
from tests.commercial.comments_fakes import VirtualClock

__all__ = ["FakeDomainWarehouse", "VirtualClock"]

_SET_TAGS = re.compile(
    r"^ALTER (SCHEMA|TABLE) `([^`]+)`\.`([^`]+)`(?:\.`([^`]+)`)? "
    r"SET TAGS \('([^']+)' = '([^']*)'\)$"
)
_SHOW_GRANTS = re.compile(
    r"^SHOW GRANTS ON (?:SCHEMA `[^`]+`\.`[^`]+`|TABLE `[^`]+`\.`[^`]+`\.`([^`]+)`)$"
)
SCHEMA_OBJECT = ""  # table component of a schema-level tag key
DEFAULT_USER = "tester@example.com"


class FakeDomainWarehouse:
    """In-memory LoadWarehouse. `tables` are the schema's table names.

    `tags` maps (table, tag name) to its value; the schema is the table `SCHEMA_OBJECT`.
    `deny` holds objects (table name, or SCHEMA_OBJECT) whose SET TAGS raises PermanentError.
    `fail` maps a SQL prefix to exceptions raised in turn, before the statement takes effect.
    `user` is current_user(); `owner` owns the schema and every table (default: `user`) except
    those in `table_owners`. `grants` maps an object (table name, or SCHEMA_OBJECT) to explicit
    (principal, privilege) grants, as SHOW GRANTS lists them; there is no inheritance.
    `drop` holds objects whose SET TAGS succeeds without storing the tag.
    """

    def __init__(
        self,
        tables: list[str],
        tags: dict[tuple[str, str], str] | None = None,
        deny: Collection[str] = (),
        fail: dict[str, list[Exception]] | None = None,
        clock: VirtualClock | None = None,
        latency_s: float = 0.0,
        user: str = DEFAULT_USER,
        owner: str | None = None,
        table_owners: dict[str, str] | None = None,
        grants: dict[str, list[tuple[str, str]]] | None = None,
        drop: Collection[str] = (),
    ) -> None:
        self.tables = tables
        self.tags = dict(tags or {})
        self.deny = set(deny)
        self.fail = fail or {}
        self.clock = clock or VirtualClock()
        self.latency_s = latency_s
        self.user = user
        self.owner = owner or user
        self.table_owners = table_owners or {}
        self.grants = grants or {}
        self.drop = set(drop)
        self.sql: list[str] = []
        self.timeouts: list[int] = []

    def ensure_running(self, timeout_s: int) -> None:
        return None

    def execute(self, sql: str, timeout_s: int) -> None:
        self._record(sql, timeout_s)
        match = _SET_TAGS.match(sql)
        if match is None:
            return
        _, _, _, table, key, value = match.groups()
        obj = table or SCHEMA_OBJECT
        if obj in self.deny:
            raise PermanentError("statement FAILED (PERMISSION_DENIED)")
        if obj in self.drop:
            return None  # accepted but never stored: only the read-back can tell
        self.tags[(obj, key)] = value

    def query(self, sql: str, timeout_s: int) -> list[list[str | None]]:
        """Rows `[table_name, tag_name, tag_value]` for table_tags, `[tag_name, tag_value]`
        for schema_tags (columns as read in the spike); `[principal, action_type, object_type,
        object_key]` for SHOW GRANTS."""
        self._record(sql, timeout_s)
        if sql == "SELECT current_user()":
            return [[self.user]]
        if "information_schema.schemata" in sql:
            return [[self.owner]]
        if "information_schema.tables" in sql:
            return [[t, self.table_owners.get(t, self.owner)] for t in self.tables]
        grants = _SHOW_GRANTS.match(sql)
        if grants is not None:
            obj = grants.group(1) or SCHEMA_OBJECT
            return [[who, priv, "TABLE", obj] for who, priv in self.grants.get(obj, [])]
        if "schema_tags" in sql:
            return [[k, v] for (obj, k), v in self.tags.items() if obj == SCHEMA_OBJECT]
        if "table_tags" in sql:
            return [[obj, k, v] for (obj, k), v in self.tags.items() if obj != SCHEMA_OBJECT]
        return []

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        return list(self.tables)

    def tag_statements(self) -> list[str]:
        """Every recorded SET TAGS statement."""
        return [s for s in self.sql if "SET TAGS" in s]

    def _record(self, sql: str, timeout_s: int) -> None:
        self.sql.append(sql)
        self.timeouts.append(timeout_s)
        self.clock.advance(self.latency_s)
        for prefix, errors in self.fail.items():
            if sql.startswith(prefix) and errors:
                raise errors.pop(0)
