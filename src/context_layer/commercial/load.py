"""Load the workbook's gold rows into the 12 Delta tables (DBX-02).

Part 1 (pure, no warehouse): escaped SQL literals (D-04), INSERT batching, per-table plans
(GOLD_TYPES columns, then the offline columns of ADR-0006), offline attach by join key, the
join-key uniqueness check and the unmapped-column report. Nothing here opens a connection or
reads a file; callers pass the ontology and the workbook rows. The patient-identifier guard
stays in qa.run_all (Q08): no patient column is in GOLD_TYPES or offline_columns.json.
"""

from __future__ import annotations

import argparse
import logging
import math
import os
import random
import sys
import time
import zipfile
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, NoReturn, Protocol

from context_layer.commercial import build, deploy, ontology, qa, workbook
from context_layer.commercial.deploy import (
    ConfigError,
    Settings,
    Warehouse,
    validate_identifier,
)
from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.ontology import OfflineColumn, Ontology
from context_layer.commercial.workbook import Row, Sheets

BATCH_SIZE = 500
PROVENANCE_COLUMN = build.PROVENANCE_COLUMN

# One value, one meaning: every code is the constant its owning module already defines.
EXIT_OK = build.EXIT_OK
EXIT_CONFIG = build.EXIT_CONFIG
EXIT_QA = build.EXIT_QA
EXIT_STATEMENT = deploy.EXIT_STATEMENT
EXIT_WAREHOUSE = deploy.EXIT_WAREHOUSE

log = logging.getLogger("context_layer.load")

Value = str | int | float | None


class LoadWarehouse(Warehouse, Protocol):
    """deploy.Warehouse plus result rows for the column check and COUNT (D-05, D-07)."""

    def query(self, sql: str, timeout_s: int) -> list[list[str | None]]:
        """Run one statement and return its result rows."""
        ...


@dataclass(frozen=True)
class TablePlan:
    table: str
    columns: tuple[tuple[str, str], ...]  # (column name, Delta type), INSERT column order
    rows: tuple[tuple[Value, ...], ...]  # one value per column


def sql_literal(value: Value, col_type: str) -> str:
    """Render one value as a SQL literal for `col_type` (D-04). None is NULL.

    Limit: literals, not bound parameters; switch to binds or a staged file load if one
    statement can no longer carry the row volume.
    """
    if value is None:
        return "NULL"
    if col_type == "BIGINT":
        if isinstance(value, float) and not value.is_integer():
            raise ValueError("BIGINT value is not a whole number")
        return str(int(value))
    if col_type == "DOUBLE":
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("DOUBLE value is not finite")
        return repr(number)
    if col_type == "STRING":
        escaped = (
            str(value)
            .replace("\\", "\\\\")
            .replace("'", "\\'")
            .replace("\n", "\\n")
            .replace("\r", "\\r")
        )
        return f"'{escaped}'"
    raise ValueError(f"unsupported column type {col_type!r}")


def _quote(*parts: str) -> str:
    return ".".join(f"`{p}`" for p in parts)


def insert_statements(catalog: str, schema: str, plan: TablePlan) -> list[str]:
    """INSERT INTO ... VALUES statements of at most BATCH_SIZE rows; none for an empty plan.

    Identifiers are validated, then backtick-quoted; values never reach SQL except as literals.
    """
    validate_identifier("catalog", catalog)
    validate_identifier("schema", schema)
    validate_identifier("table", plan.table)
    for name, _ in plan.columns:
        validate_identifier("column", name)
    target = _quote(catalog, schema, plan.table)
    names = ", ".join(f"`{name}`" for name, _ in plan.columns)
    types = [col_type for _, col_type in plan.columns]
    statements: list[str] = []
    for start in range(0, len(plan.rows), BATCH_SIZE):
        tuples = ",\n".join(
            "(" + ", ".join(sql_literal(v, t) for v, t in zip(row, types, strict=True)) + ")"
            for row in plan.rows[start : start + BATCH_SIZE]
        )
        statements.append(f"INSERT INTO {target} ({names}) VALUES\n{tuples}")
    return statements


def _text(cell: Any) -> str | None:
    """Offline values are STRING: str() of the cell, NULL for an empty cell (ADR-0006)."""
    return None if cell is None else str(cell)


def _offline_index(
    sheets: Sheets, offline: Sequence[OfflineColumn]
) -> dict[tuple[str, str], dict[str, Row]]:
    """{(sheet, join key column): {key value: workbook row}}. Callers run duplicate_keys first."""
    index: dict[tuple[str, str], dict[str, Row]] = {}
    for col in offline:
        slot = (col.sheet, col.join_key)
        if slot in index:
            continue
        by_key: dict[str, Row] = {}
        for row in sheets.get(col.sheet, []):
            key = _text(row.get(col.join_key))
            if key is not None:
                by_key.setdefault(key, row)
        index[slot] = by_key
    return index


def plan_tables(onto: Ontology, sheets: Sheets) -> list[TablePlan]:
    """One plan per gold table: dimensions first, then facts, each in ontology order.

    Columns are GOLD_TYPES[table] then the table's offline targets. Rows come from
    build.project (deduplicated first); an offline value attaches by the row's gold key and
    `source_sheet`, and is NULL when no workbook row matches.
    """
    index = _offline_index(sheets, onto.offline_columns)
    entities = [e for e in onto.entities.values() if e.gold_table is not None]
    entities.sort(key=lambda e: e.kind == "fact")  # stable: config order inside each group
    plans: list[TablePlan] = []
    for entity in entities:
        table = entity.gold_table
        if table is None or table not in GOLD_TYPES:
            raise ConfigError(f"type map has no table {table}")
        targets = [c for c in onto.offline_columns if c.table == table]
        columns = (
            *GOLD_TYPES[table].items(),
            *((c.column, c.type) for c in targets),
        )
        rows: list[tuple[Value, ...]] = []
        for gold in build.project(entity, sheets).rows:
            values: list[Value] = [gold.get(name) for name in GOLD_TYPES[table]]
            for c in targets:
                match = None
                if gold.get(PROVENANCE_COLUMN) == c.sheet:
                    key = _text(gold.get(c.join_key.lower()))
                    match = index[(c.sheet, c.join_key)].get(key) if key is not None else None
                values.append(_text(match.get(c.source_column)) if match is not None else None)
            rows.append(tuple(values))
        plans.append(TablePlan(table=table, columns=tuple(columns), rows=tuple(rows)))
    return plans


def duplicate_keys(sheets: Sheets, offline: Sequence[OfflineColumn]) -> list[tuple[str, str, str]]:
    """(sheet, key column, value) for every join key on more than one row; empty means safe.

    Fails closed upstream (exit 1): a duplicated key would attach an arbitrary row's values.
    """
    found: list[tuple[str, str, str]] = []
    for sheet, key_col in sorted({(c.sheet, c.join_key) for c in offline}):
        counts = Counter(
            key for row in sheets.get(sheet, []) if (key := _text(row.get(key_col))) is not None
        )
        found.extend((sheet, key_col, key) for key, n in sorted(counts.items()) if n > 1)
    return found


def unmapped_columns(unmapped: Sequence[str], offline: Sequence[OfflineColumn]) -> list[str]:
    """`Sheet.Column` names no entity and no offline mapping covers, for the log."""
    covered = {f"{c.sheet}.{c.source_column}" for c in offline}
    return [ref for ref in unmapped if ref not in covered]


def validate_offline(onto: Ontology, sheets: Sheets, offline: Sequence[OfflineColumn]) -> list[str]:
    """Mapping errors for the offline entries; empty means every entry can be loaded.

    Messages carry names only, never cell values. Each entry must be STRING, target a gold fact
    in the type map, join on a column that table carries, not shadow a typed column, not be a
    patient identifier, and read a column the workbook sheet has.
    """
    facts = {e.gold_table for e in onto.entities.values() if e.kind == "fact"}
    errors: list[str] = []
    for c in offline:
        where = f"offline column {c.table}.{c.column}"
        if c.type != "STRING":
            errors.append(f"{where}: type must be STRING, got {c.type}")
        if c.table not in GOLD_TYPES or c.table not in facts:
            errors.append(f"{where}: {c.table} is not a gold fact table")
        else:
            if c.join_key.lower() not in GOLD_TYPES[c.table]:
                errors.append(f"{where}: join key {c.join_key} is not a {c.table} column")
            if c.column in GOLD_TYPES[c.table]:
                errors.append(f"{where}: already in the committed type map")
        if c.column.lower() in qa.PATIENT_COLUMNS:
            errors.append(f"{where}: patient identifier column")
        if c.sheet not in sheets:
            errors.append(f"{where}: sheet {c.sheet} not in workbook")
        elif not any(c.source_column in r and c.join_key in r for r in sheets[c.sheet]):
            errors.append(f"{where}: {c.sheet} has no {c.source_column} / {c.join_key} column")
        try:
            validate_identifier("offline column", c.column)
        except ConfigError as exc:
            errors.append(str(exc))
    return errors


@dataclass(frozen=True)
class Prepared:
    """Everything the gates passed: settings and one plan per gold table."""

    settings: Settings
    plans: tuple[TablePlan, ...]


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ConfigError(message)  # argparse's own exit 2 would collide with EXIT_QA


def _workbook_arg(argv: Sequence[str]) -> tuple[Path, list[str]]:
    """Own `--workbook`; the remainder goes to deploy.resolve_settings unchanged (D-06)."""
    parser = _Parser(add_help=False, allow_abbrev=False)
    parser.add_argument("--workbook", type=Path, default=build.DEFAULT_WORKBOOK)
    args, rest = parser.parse_known_args(argv)
    return args.workbook, rest


def prepare(argv: Sequence[str], env: Mapping[str, str]) -> Prepared | int:
    """Settings and every offline gate, in D-01 order. Returns an exit code on the first failure.

    Opens no connection: nothing here can reach the warehouse, so a failed gate writes nothing.
    """
    try:
        workbook_path, rest = _workbook_arg(argv)
        settings = deploy.resolve_settings(rest, env)
        if not workbook_path.is_file():
            raise ConfigError("workbook not found")
        try:
            sheets = workbook.read_all(workbook_path)
            onto = ontology.load(settings.config_dir)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise ConfigError(
                f"cannot read workbook or ontology config: {type(exc).__name__}"
            ) from None
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG

    report = ontology.validate(onto, sheets)
    if not report.ok:
        for error in report.errors:
            log.error("config error: %s", error)
        return EXIT_CONFIG

    failures = qa.run_all(sheets)
    if failures:
        for f in failures[:20]:
            log.error("%s %s %s: %s", f.check, f.sheet, f.row, f.detail)
        log.error("QA gate failed: %d failure(s); nothing written", len(failures))
        return EXIT_QA

    errors = validate_offline(onto, sheets, onto.offline_columns)
    errors += [
        f"duplicate join key {key_col} in {sheet}: {value}"
        for sheet, key_col, value in duplicate_keys(sheets, onto.offline_columns)
    ]
    if errors:
        for message in errors:
            log.error("config error: %s", message)
        return EXIT_CONFIG
    for ref in unmapped_columns(report.unmapped, onto.offline_columns):
        log.info("unmapped workbook column, not loaded: %s", ref)

    try:
        plans = plan_tables(onto, sheets)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    return Prepared(settings=settings, plans=tuple(plans))


def _quote_literal(value: str) -> str:
    """Single-quoted literal for a validated identifier (no quote or backslash can occur)."""
    return "'" + validate_identifier("name", value) + "'"


def _columns_query(settings: Settings, plans: Sequence[TablePlan]) -> str:
    """One information_schema.columns SELECT covering every target table (D-07)."""
    catalog = _quote(validate_identifier("catalog", settings.catalog))
    tables = ", ".join(_quote_literal(p.table.lower()) for p in plans)
    return (
        f"SELECT table_name, column_name FROM {catalog}.information_schema.columns "
        f"WHERE table_schema = {_quote_literal(settings.schema.lower())} "
        f"AND table_name IN ({tables})"
    )


def _present_columns(rows: Sequence[Sequence[str | None]]) -> set[tuple[str, str]]:
    """Lower-cased (table, column) pairs from information_schema rows."""
    return {(row[0].lower(), row[1].lower()) for row in rows if len(row) > 1 and row[0] and row[1]}


def _query(
    warehouse: LoadWarehouse, sql: str, timeout_s: int
) -> Callable[[], list[list[str | None]]]:
    return lambda: warehouse.query(sql, timeout_s)


def precheck_columns(
    settings: Settings,
    plans: Sequence[TablePlan],
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """One information_schema query; every plan column must exist (C-3, FR-4).

    Read-only. Missing columns exit 1 naming table and column, all tables reported in one run;
    a failed query exits 3. The caller writes nothing before this returns EXIT_OK.
    """
    try:
        rows = deploy.with_retry(
            _query(warehouse, _columns_query(settings, plans), settings.statement_timeout_s),
            sleep,
            rng,
        )
    except Exception as exc:  # unknown errors: class name only (may carry host/token)
        log.error("column check failed: %s", deploy._describe(exc))
        return EXIT_STATEMENT
    present = _present_columns(rows)
    missing = [
        f"{plan.table}.{name}"
        for plan in plans
        for name, _ in plan.columns
        if (plan.table.lower(), name.lower()) not in present
    ]
    if missing:
        for ref in missing:
            log.error("config error: target column missing: %s", ref)
        log.error("target columns missing: %d; nothing written", len(missing))
        return EXIT_CONFIG
    log.info("target columns verified tables=%d", len(plans))
    return EXIT_OK


def _execute(warehouse: LoadWarehouse, sql: str, timeout_s: int) -> Callable[[], None]:
    return lambda: warehouse.execute(sql, timeout_s)


def _counts_query(settings: Settings, plans: Sequence[TablePlan]) -> str:
    """One UNION ALL SELECT returning (table_name, row count) for every plan table (D-07)."""
    return "\nUNION ALL\n".join(
        f"SELECT {_quote_literal(p.table)} AS table_name, COUNT(*) AS row_count "
        f"FROM {_quote(settings.catalog, settings.schema, p.table)}"
        for p in plans
    )


def _counts(rows: Sequence[Sequence[str | None]]) -> dict[str, int]:
    """{table: count} from the reconciliation result; ValueError on an unexpected shape."""
    counts: dict[str, int] = {}
    for row in rows:
        if len(row) < 2 or row[0] is None or row[1] is None:
            raise ValueError("COUNT row has no value")
        counts[row[0]] = int(row[1])
    return counts


def refresh(
    settings: Settings,
    plans: Sequence[TablePlan],
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """Full refresh per table in plan order (TRUNCATE, INSERT batches), then one reconciliation.

    Not atomic (ADR-0005): a failure leaves earlier tables loaded and the failing table
    truncated or partly filled; a re-run converges. Each statement is retried (transient only)
    and the run stops at the first failure with EXIT_STATEMENT. After the last table one
    UNION ALL COUNT compares every table to its projected rows; any mismatch is EXIT_STATEMENT.
    Logs carry table names and counts only.
    """
    done: list[tuple[TablePlan, int, int]] = []  # (plan, batches, duration_ms)
    for plan in plans:
        target = _quote(settings.catalog, settings.schema, plan.table)
        began = time.monotonic()
        try:
            statements = insert_statements(settings.catalog, settings.schema, plan)
            for sql in [f"TRUNCATE TABLE {target}", *statements]:
                deploy.with_retry(
                    _execute(warehouse, sql, settings.statement_timeout_s), sleep, rng
                )
        except Exception as exc:  # unknown errors: class name only (may carry host/token)
            log.error("load failed object=%s: %s", plan.table, deploy._describe(exc))
            return EXIT_STATEMENT
        done.append((plan, len(statements), int((time.monotonic() - began) * 1000)))

    try:
        counts = _counts(
            deploy.with_retry(
                _query(warehouse, _counts_query(settings, plans), settings.statement_timeout_s),
                sleep,
                rng,
            )
        )
    except Exception as exc:  # unknown errors: class name only (may carry host/token)
        log.error("reconciliation failed: %s", deploy._describe(exc))
        return EXIT_STATEMENT

    total = 0
    mismatched = False
    for plan, batches, ms in done:
        loaded = counts.get(plan.table)
        if loaded != len(plan.rows):
            mismatched = True
            log.error(
                "load table=%s rows=%s expected=%d reconciliation=mismatch duration_ms=%d",
                plan.table,
                "missing" if loaded is None else loaded,
                len(plan.rows),
                ms,
            )
            continue
        total += loaded
        log.info(
            "load table=%s rows=%d batches=%d reconciliation=ok duration_ms=%d",
            plan.table,
            loaded,
            batches,
            ms,
        )
    if mismatched:
        return EXIT_STATEMENT
    log.info("load complete tables=%d rows=%d", len(plans), total)
    return EXIT_OK


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    connect: Callable[[Settings], LoadWarehouse] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """CLI entry: gates, connect, start-up, column pre-check, then the full refresh."""
    log.setLevel(logging.INFO)
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(handler)
    prepared = prepare(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
    if isinstance(prepared, int):
        return prepared
    settings = prepared.settings
    try:
        # Resolved at call time so the lazy SDK import stays behind the gates (TC-03, TC-04).
        warehouse = (connect or deploy._default_connect)(settings)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    log.info("loading to %s.%s", settings.catalog, settings.schema)

    started = time.monotonic()
    try:
        deploy.with_retry(lambda: warehouse.ensure_running(settings.startup_timeout_s), sleep, rng)
    except Exception as exc:  # reported by class only, never its text
        log.error("warehouse start-up failed: %s", deploy._describe(exc))
        return EXIT_WAREHOUSE
    log.info("warehouse running startup_ms=%d", int((time.monotonic() - started) * 1000))

    code = precheck_columns(settings, prepared.plans, warehouse, sleep, rng)
    if code != EXIT_OK:
        return code
    return refresh(settings, prepared.plans, warehouse, sleep, rng)


if __name__ == "__main__":
    sys.exit(main())
