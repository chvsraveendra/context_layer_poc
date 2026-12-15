"""Tag `pharma.commercial` and its gold tables with the Commercial domain (CDM-02).

Part 1: constants, the definition read and validation against the ontology, the tag SQL
builder and the plan report. No warehouse, no I/O beyond reading the definition file.

Tag syntax is the one the live spike verified (docs/features/CDM-02/SPIKE.md):
`ALTER SCHEMA|TABLE <x> SET TAGS ('domain' = '<name>')`. Only string literals are accepted
(`'a' || 'b'` is a parse error), so the value is validated, then inlined as a literal.
`SET TAGS` is an upsert, so reissuing a statement is safe. Upgrade path if the SQL syntax ever
proves unusable: the SDK tag API behind the same apply step (DECISIONS.md D-01).

Pre-flight (part 2, D-03, D-08): read-only and fail-closed. It lists the schema's tables, reads
the existing `domain` tags in two queries, and checks privileges per object without writing:
`current_user()` must be the object's owner, or `SHOW GRANTS` must list APPLY TAG on each object
and USE SCHEMA on the schema for that user. A user whose rights come only from a group is denied
(fails closed; group-inherited grants are unverified until T-10). Missing tables, conflicts and
denials exit 3 with nothing written; there is no override.

Apply and gate (part 3, D-04, D-06): one SET TAGS per object, the schema then the tables in
definition order, each with bounded retry; the first failed statement stops the run (exit 3). The
exit gate is one read of each tag view after the last statement: exit 0 only if all objects show the
definition name. The 60 s budget is measured from the pre-flight start and only logs a warning.

Definition rules (DECISIONS.md D-05): exactly the four fields in DEFINITION_FIELDS; `name` is
the tag value and must match NAME_PATTERN; `member_tables` must equal `deploy.table_names`
as sets; `owner` is governance metadata and never reaches SQL. Any violation raises
ConfigError (exit 1) before a connection is made. Messages name the field, never its value.
"""

from __future__ import annotations

import json
import logging
import os
import random
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context_layer.commercial import ontology
from context_layer.commercial.deploy import (
    EXIT_CONFIG,
    EXIT_OK,
    EXIT_STATEMENT,
    EXIT_WAREHOUSE,
    ConfigError,
    Settings,
    _default_connect,
    _describe,
    _execute,
    _Parser,
    resolve_settings,
    table_names,
    validate_identifier,
    with_retry,
)
from context_layer.commercial.load import LoadWarehouse, _query, _quote, _quote_literal
from context_layer.commercial.ontology import Ontology

__all__ = [
    "DEFINITION_PATH",
    "EXIT_CONFIG",
    "EXIT_OK",
    "EXIT_STATEMENT",
    "EXIT_WAREHOUSE",
    "TAG_KEY",
    "TOTAL_BUDGET_S",
    "Definition",
    "main",
    "preflight",
    "read_back",
    "read_definition",
    "render_report",
    "tag_sql",
]

DEFINITION_PATH = Path("domains") / "commercial.json"
TAG_KEY = "domain"
TOTAL_BUDGET_S = 60
DEFINITION_FIELDS = ("name", "description", "owner", "member_tables")
# Two or more characters: the single-letter name "C" is rejected (TC-17). fullmatch only, so a
# trailing newline cannot slip past `$`.
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9_]{1,63}")

log = logging.getLogger(__name__)

# Privileges that satisfy the grant check (D-08).

KIND_SCHEMA = "schema"
KIND_TABLE = "table"


@dataclass(frozen=True)
class Definition:
    name: str
    description: str
    owner: str
    member_tables: tuple[str, ...]


def _text(raw: dict[str, Any], field: str) -> str:
    value = raw[field]
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"definition: field {field!r} must be a non-empty string")
    return value


def _check_name(value: str) -> str:
    if not NAME_PATTERN.fullmatch(value):
        raise ConfigError(
            "definition: field 'name' must match [A-Za-z][A-Za-z0-9_]{1,63} (value not shown)"
        )
    return value


def _members(raw: dict[str, Any], onto: Ontology) -> tuple[str, ...]:
    members = raw["member_tables"]
    if not isinstance(members, list) or not all(isinstance(t, str) for t in members):
        raise ConfigError("definition: field 'member_tables' must be a list of strings")
    if len(set(members)) != len(members):
        raise ConfigError("definition: field 'member_tables' has duplicate entries")
    expected = table_names(onto)
    extra = sorted(set(members) - set(expected))
    missing = sorted(set(expected) - set(members))
    if extra or missing:
        raise ConfigError(
            "definition: member_tables differs from the ontology; "
            f"extra: {', '.join(map(repr, extra)) or 'none'}; "
            f"missing: {', '.join(map(repr, missing)) or 'none'}"
        )
    return tuple(members)


def read_definition(path: Path, onto: Ontology) -> Definition:
    """Read and validate the definition file; ConfigError on any violation."""
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"definition: unreadable or malformed ({type(exc).__name__})") from None
    if not isinstance(raw, dict):
        raise ConfigError("definition: must be a JSON object")
    unknown = sorted(set(raw) - set(DEFINITION_FIELDS))
    missing = [f for f in DEFINITION_FIELDS if f not in raw]
    if unknown or missing:
        raise ConfigError(
            "definition: fields must be exactly "
            f"{', '.join(DEFINITION_FIELDS)}; unknown: {', '.join(map(repr, unknown)) or 'none'}; "
            f"missing: {', '.join(missing) or 'none'}"
        )
    return Definition(
        name=_check_name(_text(raw, "name")),
        description=_text(raw, "description"),
        owner=_text(raw, "owner"),
        member_tables=_members(raw, onto),
    )


def tag_sql(catalog: str, schema: str, kind: str, table: str | None, value: str) -> str:
    """One SET TAGS statement for the schema or one table; identifiers and value validated."""
    validate_identifier("catalog", catalog)
    validate_identifier("schema", schema)
    _check_name(value)
    if kind == KIND_SCHEMA:
        target = f"SCHEMA {_quote(catalog, schema)}"
    elif kind == KIND_TABLE and table is not None:
        target = f"TABLE {_quote(catalog, schema, validate_identifier('table', table))}"
    else:
        raise ConfigError(f"unknown tag target kind {kind!r}")
    return f"ALTER {target} SET TAGS ('{TAG_KEY}' = '{value}')"


def render_report(definition: Definition, catalog: str, schema: str) -> str:
    """Plain-text plan: the tag and the objects that will carry it, schema first."""
    objects: Sequence[str] = [
        f"schema {catalog}.{schema}",
        *(f"table {catalog}.{schema}.{t}" for t in definition.member_tables),
    ]
    return "\n".join(
        [
            f"Domain tag {TAG_KEY}={definition.name} (owner: {definition.owner})",
            f"Objects to tag ({len(objects)})",
            *(f"  {o}" for o in objects),
            "",
        ]
    )


def _scope(settings: Settings) -> tuple[str, str, str]:
    """Quoted catalog, schema literal, and `catalog.schema` text, all identifier-validated."""
    catalog = validate_identifier("catalog", settings.catalog)
    schema = validate_identifier("schema", settings.schema)
    return _quote(catalog), _quote_literal(schema.lower()), f"{catalog}.{schema}"


def _holds_grant(rows: Sequence[Sequence[str | None]], user: str, privilege: str) -> bool:
    """True if SHOW GRANTS rows (principal, action_type, ...) give `user` `privilege`."""
    return any(
        len(row) > 1
        and row[0] is not None
        and row[1] is not None
        and row[0].casefold() == user
        and row[1].upper() == privilege
        for row in rows
    )


def _preflight(
    settings: Settings,
    definition: Definition,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None],
    rng: Callable[[float, float], float],
) -> int:
    catalog, schema_lit, where = _scope(settings)

    def read(sql: str) -> list[list[str | None]]:
        return with_retry(_query(warehouse, sql, settings.statement_timeout_s), sleep, rng)

    existing = set(
        with_retry(lambda: warehouse.list_tables(settings.catalog, settings.schema), sleep, rng)
    )
    missing = [t for t in definition.member_tables if t not in existing]
    if missing:
        for table in missing:
            log.error("pre-flight: table missing: %s.%s", where, table)
        log.error("pre-flight failed: %d table(s) missing; nothing written", len(missing))
        return EXIT_STATEMENT

    problems: list[str] = []
    members = set(definition.member_tables)
    # Two conflict reads: one per tag view, both filtered to the tag key (D-03).
    schema_tags = read(
        f"SELECT tag_name, tag_value FROM {catalog}.information_schema.schema_tags "
        f"WHERE schema_name = {schema_lit} AND tag_name = {_quote_literal(TAG_KEY)}"
    )
    for row in schema_tags:
        if len(row) > 1 and row[0] == TAG_KEY and row[1] != definition.name:
            problems.append(f"conflict: schema {where} has {TAG_KEY}={row[1]!r}")
    table_tags = read(
        f"SELECT table_name, tag_name, tag_value FROM {catalog}.information_schema.table_tags "
        f"WHERE schema_name = {schema_lit} AND tag_name = {_quote_literal(TAG_KEY)}"
    )
    for row in table_tags:
        if len(row) > 2 and row[0] in members and row[1] == TAG_KEY and row[2] != definition.name:
            problems.append(f"conflict: table {where}.{row[0]} has {TAG_KEY}={row[2]!r}")

    # Privilege check, read-only (D-08): owner, else an explicit grant.
    users = read("SELECT current_user()")
    if not users or not users[0] or not users[0][0]:
        log.error("pre-flight failed: current user unknown; nothing written")
        return EXIT_STATEMENT
    user = users[0][0].casefold()
    schema_owner = read(
        f"SELECT schema_owner FROM {catalog}.information_schema.schemata "
        f"WHERE schema_name = {schema_lit}"
    )
    table_owner = read(
        f"SELECT table_name, table_owner FROM {catalog}.information_schema.tables "
        f"WHERE table_schema = {schema_lit}"
    )
    owners = {r[0]: r[1] for r in table_owner if len(r) > 1 and r[0]}
    targets: list[tuple[str, str | None, str]] = [
        (
            f"schema {where}",
            schema_owner[0][0] if schema_owner and schema_owner[0] else None,
            f"SCHEMA {_quote(settings.catalog, settings.schema)}",
        ),
        *(
            (
                f"table {where}.{t}",
                owners.get(t),
                "TABLE "
                + _quote(settings.catalog, settings.schema, validate_identifier("table", t)),
            )
            for t in definition.member_tables
        ),
    ]
    schema_owner_name = targets[0][1]
    schema_owned = schema_owner_name is not None and schema_owner_name.casefold() == user
    if not schema_owned and not _holds_grant(
        read(f"SHOW GRANTS ON SCHEMA {_quote(settings.catalog, settings.schema)}"),
        user,
        "USE SCHEMA",
    ):
        problems.append(f"denied: schema {where}: USE SCHEMA denied")
    for label, owner, securable in targets:
        if owner is not None and owner.casefold() == user:
            continue
        if not _holds_grant(read(f"SHOW GRANTS ON {securable}"), user, "APPLY TAG"):
            problems.append(f"denied: {label}: APPLY TAG denied")

    if problems:
        for problem in problems:
            log.error("pre-flight: %s", problem)
        log.error("pre-flight failed: %d problem(s); nothing written", len(problems))
        return EXIT_STATEMENT
    log.info("pre-flight passed objects=%d", len(targets))
    return EXIT_OK


def preflight(
    settings: Settings,
    definition: Definition,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """Start the warehouse, then run the read-only checks; EXIT_OK means writes may begin.

    Start-up failure exits 4; a missing table, conflict, denial or failed read exits 3. Every
    problem is reported together; unknown errors by class name only (may carry host/token).
    """
    try:
        with_retry(lambda: warehouse.ensure_running(settings.startup_timeout_s), sleep, rng)
    except Exception as exc:
        log.error("warehouse start-up failed before pre-flight: %s", _describe(exc))
        return EXIT_WAREHOUSE
    try:
        return _preflight(settings, definition, warehouse, sleep, rng)
    except Exception as exc:
        log.error("pre-flight read failed; nothing written: %s", _describe(exc))
        return EXIT_STATEMENT


def _objects(settings: Settings, definition: Definition) -> list[tuple[str, str]]:
    """(label, SET TAGS statement) per object: the schema first, then tables in definition order."""
    where = _scope(settings)[2]
    return [
        (
            f"schema {where}",
            tag_sql(settings.catalog, settings.schema, KIND_SCHEMA, None, definition.name),
        ),
        *(
            (
                f"table {where}.{t}",
                tag_sql(settings.catalog, settings.schema, KIND_TABLE, t, definition.name),
            )
            for t in definition.member_tables
        ),
    ]


def _apply(
    settings: Settings,
    objects: Sequence[tuple[str, str]],
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None],
    rng: Callable[[float, float], float],
    clock: Callable[[], float],
) -> bool:
    """Issue each statement in order, stopping at the first failure after retries."""
    for done, (label, sql) in enumerate(objects):
        began = clock()
        try:
            with_retry(_execute(warehouse, sql, settings.statement_timeout_s), sleep, rng)
        except Exception as exc:  # unknown errors: class name only (may carry host/token)
            log.error(
                "tag object=%s outcome=failed duration_ms=%d error=%s",
                label,
                int((clock() - began) * 1000),
                _describe(exc),
            )
            log.error("tagging stopped after %d of %d", done, len(objects))
            return False
        log.info("tag object=%s outcome=set duration_ms=%d", label, int((clock() - began) * 1000))
    return True


def read_back(
    settings: Settings,
    definition: Definition,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> list[tuple[str, str | None]]:
    """The apply gate (D-06): (label, stored tag value or None) per object, in apply order.

    Two reads, one per tag view, filtered to the target schema and the tag key. A query failure
    propagates.
    """
    catalog, schema_lit, where = _scope(settings)

    def read(sql: str) -> list[list[str | None]]:
        return with_retry(_query(warehouse, sql, settings.statement_timeout_s), sleep, rng)

    schema_rows = read(
        f"SELECT tag_name, tag_value FROM {catalog}.information_schema.schema_tags "
        f"WHERE schema_name = {schema_lit} AND tag_name = {_quote_literal(TAG_KEY)}"
    )
    table_rows = read(
        f"SELECT table_name, tag_name, tag_value FROM {catalog}.information_schema.table_tags "
        f"WHERE schema_name = {schema_lit} AND tag_name = {_quote_literal(TAG_KEY)}"
    )
    stored_schema = next((r[1] for r in schema_rows if len(r) > 1 and r[0] == TAG_KEY), None)
    stored_tables = {
        r[0].casefold(): r[2] for r in table_rows if len(r) > 2 and r[0] and r[1] == TAG_KEY
    }
    return [
        (f"schema {where}", stored_schema),
        *(
            (f"table {where}.{t}", stored_tables.get(t.casefold()))
            for t in definition.member_tables
        ),
    ]


def _result_report(definition: Definition, rows: Sequence[tuple[str, str | None]]) -> str:
    """Per-object read-back result and the `tagged N of M` summary."""
    lines = ["Read-back"]
    for label, stored in rows:
        if stored == definition.name:
            lines.append(f"  ok         {label}")
        elif stored is None:
            lines.append(f"  MISSING    {label}")
        else:
            lines.append(f"  DIFFERENT  {label} (stored {stored!r})")
    tagged = sum(1 for _, stored in rows if stored == definition.name)
    lines.append(f"tagged {tagged} of {len(rows)}")
    return "\n".join(lines)


def _setup_logging() -> None:
    log.setLevel(logging.INFO)
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(handler)


def _definition_arg(argv: Sequence[str]) -> tuple[Path, list[str]]:
    """Own `--definition`; the remainder goes to deploy.resolve_settings unchanged."""
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--definition", type=Path, default=DEFINITION_PATH)
    args, rest = parser.parse_known_args(argv)
    return args.definition, rest


def _prepare(argv: Sequence[str], env: Mapping[str, str]) -> tuple[Settings, Definition] | int:
    """Settings and the validated definition with no connection; an exit code on a failed gate."""
    try:
        path, rest = _definition_arg(argv)
        settings = resolve_settings(rest, env)
        try:
            onto = ontology.load(settings.config_dir)
        except (OSError, ValueError, KeyError) as exc:
            raise ConfigError(f"cannot read ontology config: {type(exc).__name__}") from None
        definition = read_definition(path, onto)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    return settings, definition


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    connect: Callable[[Settings], LoadWarehouse] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """CLI entry: config, warehouse start, pre-flight, apply, read-back, report.

    Exit 0 ok; 1 config (definition, name, member mismatch; nothing connected); 3 missing table,
    conflict, denial, statement or read-back failure; 4 warehouse start-up. Every failure before
    the first SET TAGS writes nothing. Over the 60 s budget only logs a warning (D-04).
    """
    _setup_logging()
    prepared = _prepare(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
    if isinstance(prepared, int):
        return prepared
    settings, definition = prepared
    print(render_report(definition, settings.catalog, settings.schema))
    try:
        # Resolved at call time so the lazy SDK import stays behind the gates.
        warehouse = (connect or _default_connect)(settings)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    log.info(
        "tagging %s.%s with %s=%s", settings.catalog, settings.schema, TAG_KEY, definition.name
    )

    began = clock()
    code = preflight(settings, definition, warehouse, sleep, rng)
    if code != EXIT_OK:
        return code
    objects = _objects(settings, definition)
    if not _apply(settings, objects, warehouse, sleep, rng, clock):
        return EXIT_STATEMENT
    try:
        rows = read_back(settings, definition, warehouse, sleep, rng)
    except Exception as exc:  # class name only (may carry host/token)
        log.error("read-back failed: %s", _describe(exc))
        return EXIT_STATEMENT
    print(_result_report(definition, rows))
    bad = [(label, stored) for label, stored in rows if stored != definition.name]
    for label, stored in bad:
        log.error("read-back: %s %s", "missing" if stored is None else "different", label)
    log.info("tagged %d of %d", len(rows) - len(bad), len(rows))
    elapsed = clock() - began
    log.info("run complete elapsed_s=%.1f budget_s=%d", elapsed, TOTAL_BUDGET_S)
    if elapsed > TOTAL_BUDGET_S:
        log.warning("run exceeded budget elapsed_s=%.1f budget_s=%d", elapsed, TOTAL_BUDGET_S)
    return EXIT_STATEMENT if bad else EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
