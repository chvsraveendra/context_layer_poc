"""Apply Data Dictionary column definitions as Delta column comments (CDM-01).

Part 1: the pure plan. No warehouse, no I/O beyond reading `column_comments.json`.

Plan rules (docs/features/CDM-01/DECISIONS.md D-02, D-05, D-08):
- targets per table are the GOLD_TYPES columns plus the ontology offline columns;
- a dictionary row maps to every table of its dataset (`dataset_tables`) that has a target
  column of the same lowercased name, or of the name the ontology gives that source column
  (a measure such as `ESI Ascent Sample.Illustrative_Rebate_USD` -> `rebate_amount_usd`);
- a dictionary row wins over a draft; drafts get DRAFT_PREFIX in code, never in the file;
- dictionary rows named in qa.PATIENT_COLUMNS are skipped and reported, never commented;
- a comment over MAX_COMMENT_CHARS is rejected before any write. Databricks accepted 64,000
  chars and rejected 128,000 in the spike; the true limit lies between them, 64,000 is the
  proven-safe value.

Part 2: warehouse steps over the LoadWarehouse seam (DECISIONS.md D-02..D-04, D-06, D-08).
One `ALTER ... ALTER COLUMN ... COMMENT` per column (multi-clause ALTER is unsupported; if
Databricks adds it, batch per table: 12 statements instead of 74). Every statement goes through
deploy.with_retry. Query failures propagate to the caller, which maps them to an exit code;
statement failures come back in the result. Logs carry table names, counts and error classes,
never definition text.
"""

from __future__ import annotations

import json
import logging
import os
import random
import sys
import time
import zipfile
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from context_layer.commercial import ontology, workbook
from context_layer.commercial.deploy import (
    EXIT_CONFIG,
    EXIT_OK,
    EXIT_STATEMENT,
    EXIT_WAREHOUSE,
    ConfigError,
    Settings,
    _default_connect,
    _describe,
    resolve_settings,
    validate_identifier,
    with_retry,
)
from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.load import (
    LoadWarehouse,
    _execute,
    _query,
    _quote,
    _quote_literal,
    _workbook_arg,
    sql_literal,
)
from context_layer.commercial.ontology import Ontology
from context_layer.commercial.qa import PATIENT_COLUMNS
from context_layer.commercial.workbook import Sheets

COMMENTS_CONFIG = "column_comments.json"
DICTIONARY_SHEET = "Data Dictionary"
DRAFT_PREFIX = "[DRAFT - needs review] "
MAX_COMMENT_CHARS = 64_000
SOURCE_DICTIONARY = "dictionary"
SOURCE_DRAFT = "draft"
APPLY_BUDGET_S = 120
PREFLIGHT_FLAG = "--preflight-only"

log = logging.getLogger("context_layer.comments")


@dataclass(frozen=True)
class Draft:
    table: str
    column: str
    text: str  # without DRAFT_PREFIX


@dataclass(frozen=True)
class CommentsConfig:
    dataset_tables: Mapping[str, tuple[str, ...]]
    drafts: tuple[Draft, ...]


@dataclass(frozen=True)
class ColumnComment:
    table: str
    column: str
    text: str  # final text, prefix included for drafts
    source: str  # SOURCE_DICTIONARY | SOURCE_DRAFT
    dataset: str = ""  # dictionary dataset for SOURCE_DICTIONARY; "" for drafts


@dataclass(frozen=True)
class CommentPlan:
    comments: tuple[ColumnComment, ...]
    skipped_patient: tuple[tuple[str, str], ...]  # (dataset, dictionary column)
    unmapped: tuple[tuple[str, str], ...]  # (table, column) with no dictionary row or draft
    unmatched: tuple[tuple[str, str], ...]  # (dataset, dictionary column) with no target column
    too_long: tuple[tuple[str, str, int], ...]  # (table, column, length)

    @property
    def ok(self) -> bool:
        return not (self.unmapped or self.unmatched or self.too_long)


def read_config(config_dir: Path) -> CommentsConfig:
    """Named read of column_comments.json; keys other than dataset_tables and drafts are ignored."""
    path = config_dir / COMMENTS_CONFIG
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        dataset_tables = {
            str(dataset): tuple(str(t) for t in tables)
            for dataset, tables in raw["dataset_tables"].items()
        }
        drafts = tuple(
            Draft(str(d["table"]), str(d["column"]), str(d["text"])) for d in raw["drafts"]
        )
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise ConfigError(
            f"{COMMENTS_CONFIG}: unreadable or malformed ({type(exc).__name__})"
        ) from exc
    return CommentsConfig(dataset_tables=dataset_tables, drafts=drafts)


def target_columns(onto: Ontology) -> dict[str, list[str]]:
    """{table: columns}: GOLD_TYPES columns, then the offline-added columns of that table."""
    targets = {table: list(columns) for table, columns in GOLD_TYPES.items()}
    for offline in onto.offline_columns:
        targets.setdefault(offline.table, []).append(offline.column)
    return targets


def _measure_names(onto: Ontology) -> dict[tuple[str, str], str]:
    """{(sheet, lowercased source column): gold column} where the ontology renames the column."""
    names: dict[tuple[str, str], str] = {}
    for entity in onto.entities.values():
        for measure, source in entity.measures:
            sheet, _, column = source.partition(".")
            names[(sheet, column.lower())] = measure
    return names


def _definition(row: Mapping[str, Any]) -> str | None:
    value = row.get("Business Definition")
    if value is None or not str(value).strip():
        return None
    return str(value)


def build_plan(onto: Ontology, sheets: Sheets, config: CommentsConfig) -> CommentPlan:
    """Pure plan over the Data Dictionary sheet; raises ConfigError only for a bad config."""
    targets = target_columns(onto)
    for dataset, tables in config.dataset_tables.items():
        for table in tables:
            if table not in targets:
                raise ConfigError(
                    f"{COMMENTS_CONFIG}: dataset {dataset!r} maps to unknown table {table}"
                )
    for draft in config.drafts:
        if draft.column not in targets.get(draft.table, ()):
            raise ConfigError(
                f"{COMMENTS_CONFIG}: draft names unknown column {draft.table}.{draft.column}"
            )

    renamed = _measure_names(onto)
    dictionary: dict[tuple[str, str], tuple[str, str]] = {}  # (table, gold) -> (text, dataset)
    skipped: list[tuple[str, str]] = []
    unmatched: list[tuple[str, str]] = []
    for row in sheets.get(DICTIONARY_SHEET, []):
        dataset, column = str(row.get("Dataset")), str(row.get("Column"))
        lowered = column.lower()
        if lowered in PATIENT_COLUMNS:
            skipped.append((dataset, column))
            continue
        gold = renamed.get((dataset, lowered), lowered)
        text = _definition(row)
        matched = [t for t in config.dataset_tables.get(dataset, ()) if gold in targets[t]]
        if text is None or not matched:
            unmatched.append((dataset, column))
            continue
        for table in matched:
            dictionary.setdefault((table, gold), (text, dataset))

    drafts = {(d.table, d.column): DRAFT_PREFIX + d.text for d in config.drafts}
    comments: list[ColumnComment] = []
    unmapped: list[tuple[str, str]] = []
    for table, columns in targets.items():
        for column in columns:
            if (table, column) in dictionary:
                text, dataset = dictionary[(table, column)]
                comments.append(ColumnComment(table, column, text, SOURCE_DICTIONARY, dataset))
            elif (table, column) in drafts:
                comments.append(ColumnComment(table, column, drafts[(table, column)], SOURCE_DRAFT))
            else:
                unmapped.append((table, column))

    too_long = tuple(
        (c.table, c.column, len(c.text)) for c in comments if len(c.text) > MAX_COMMENT_CHARS
    )
    return CommentPlan(
        comments=tuple(comments),
        skipped_patient=tuple(skipped),
        unmapped=tuple(unmapped),
        unmatched=tuple(unmatched),
        too_long=too_long,
    )


def _section(title: str, lines: list[str]) -> list[str]:
    return [f"{title} ({len(lines)})", *(f"  {line}" for line in lines), ""]


def render_report(plan: CommentPlan) -> str:
    """Plain-text report; dictionary-sourced and drafted entries are separate sections."""
    by_source = {SOURCE_DICTIONARY: [], SOURCE_DRAFT: []}  # type: dict[str, list[str]]
    for c in plan.comments:
        by_source[c.source].append(f"{c.table}.{c.column}: {c.text}")
    lines: list[str] = []
    lines += _section("Dictionary-sourced comments", by_source[SOURCE_DICTIONARY])
    lines += _section("Drafted comments (needs steward review)", by_source[SOURCE_DRAFT])
    lines += _section(
        "Skipped patient columns",
        [f"{dataset}.{column}" for dataset, column in plan.skipped_patient],
    )
    lines += _section("Unmapped columns", [f"{table}.{column}" for table, column in plan.unmapped])
    lines += _section(
        "Unmatched dictionary rows", [f"{dataset}.{column}" for dataset, column in plan.unmatched]
    )
    lines += _section(
        "Comments over the length limit",
        [
            f"{table}.{column}: {size} chars (max {MAX_COMMENT_CHARS})"
            for table, column, size in plan.too_long
        ],
    )
    return "\n".join(lines)


@dataclass(frozen=True)
class Denial:
    table: str
    error: str  # exception class name only


@dataclass(frozen=True)
class Mismatch:
    table: str
    column: str
    expected: str
    stored: str | None


@dataclass(frozen=True)
class ApplyResult:
    applied: int
    failed: str | None  # "table.column: <log-safe error>" for the first failure, else None
    elapsed_s: float

    @property
    def ok(self) -> bool:
        return self.failed is None


Stored = dict[tuple[str, str], str | None]  # (lowercased table, lowercased column) -> comment


def alter_sql(catalog: str, schema: str, comment: ColumnComment) -> str:
    """One ALTER COLUMN COMMENT statement; identifiers validated, text only as a SQL literal."""
    validate_identifier("catalog", catalog)
    validate_identifier("schema", schema)
    validate_identifier("table", comment.table)
    validate_identifier("column", comment.column)
    return (
        f"ALTER TABLE {_quote(catalog, schema, comment.table)} "
        f"ALTER COLUMN {_quote(comment.column)} COMMENT {sql_literal(comment.text, 'STRING')}"
    )


def _tables(plan: CommentPlan) -> list[str]:
    return list(dict.fromkeys(c.table for c in plan.comments))


def columns_query(settings: Settings, plan: CommentPlan) -> str:
    """One information_schema.columns SELECT of table, column and comment for the plan's tables."""
    catalog = _quote(validate_identifier("catalog", settings.catalog))
    tables = ", ".join(_quote_literal(t.lower()) for t in _tables(plan))
    return (
        f"SELECT table_name, column_name, comment FROM {catalog}.information_schema.columns "
        f"WHERE table_schema = {_quote_literal(settings.schema.lower())} "
        f"AND table_name IN ({tables})"
    )


def read_stored(
    settings: Settings,
    plan: CommentPlan,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> Stored:
    """Current comments of every column of the plan's tables; a query failure propagates."""
    rows = with_retry(
        _query(warehouse, columns_query(settings, plan), settings.statement_timeout_s), sleep, rng
    )
    return {
        (row[0].lower(), row[1].lower()): (row[2] if len(row) > 2 else None)
        for row in rows
        if len(row) > 1 and row[0] and row[1]
    }


def missing_columns(plan: CommentPlan, stored: Stored) -> list[ColumnComment]:
    """Planned comments whose (table, column) the warehouse does not have."""
    return [c for c in plan.comments if (c.table.lower(), c.column.lower()) not in stored]


def run_probes(
    settings: Settings,
    plan: CommentPlan,
    stored: Stored,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> list[Denial]:
    """Per-table no-op ALTER (D-04): re-set the first planned column to its current comment.

    Every table is probed; a failure after retries marks that table denied. The statement text
    cannot tell a privilege denial from another permanent rejection, so only the class is kept.
    A column with no comment is re-set to '' (may store '' instead of NULL; checked live, T-09).
    """
    denied: list[Denial] = []
    for table in _tables(plan):
        first = next(c for c in plan.comments if c.table == table)
        current = stored.get((table.lower(), first.column.lower())) or ""
        sql = alter_sql(
            settings.catalog,
            settings.schema,
            ColumnComment(table, first.column, current, first.source),
        )
        try:
            with_retry(_execute(warehouse, sql, settings.statement_timeout_s), sleep, rng)
        except Exception as exc:  # class name only (may carry host/token)
            denied.append(Denial(table, type(exc).__name__))
            log.error("preflight table=%s denied error=%s", table, type(exc).__name__)
        else:
            log.info("preflight table=%s modifiable", table)
    return denied


def apply_comments(
    settings: Settings,
    plan: CommentPlan,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
    clock: Callable[[], float] = time.monotonic,
) -> ApplyResult:
    """Issue every planned ALTER in table order, stopping at the first failure after retries.

    Never aborts for time: a partial apply is worse than a slow one (D-03). Elapsed time is
    logged, with a warning when it exceeds APPLY_BUDGET_S.
    """
    began = clock()
    applied = 0
    for table in _tables(plan):
        done = drafted = 0
        for c in (c for c in plan.comments if c.table == table):
            sql = alter_sql(settings.catalog, settings.schema, c)
            try:
                with_retry(_execute(warehouse, sql, settings.statement_timeout_s), sleep, rng)
            except Exception as exc:  # unknown errors: class name only (may carry host/token)
                reason = _describe(exc)
                log.error(
                    "comments table=%s commented=%d drafted=%d failed=1 error=%s",
                    table,
                    done,
                    drafted,
                    reason,
                )
                return ApplyResult(applied + done, f"{table}.{c.column}: {reason}", clock() - began)
            done += 1
            if c.source == SOURCE_DRAFT:
                drafted += 1
        applied += done
        log.info("comments table=%s commented=%d drafted=%d failed=0", table, done, drafted)
    elapsed = clock() - began
    log.info(
        "apply complete statements=%d elapsed_s=%.1f budget_s=%d", applied, elapsed, APPLY_BUDGET_S
    )
    if elapsed > APPLY_BUDGET_S:
        log.warning("apply exceeded budget elapsed_s=%.1f budget_s=%d", elapsed, APPLY_BUDGET_S)
    return ApplyResult(applied, None, elapsed)


def read_back(
    settings: Settings,
    plan: CommentPlan,
    warehouse: LoadWarehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> list[Mismatch]:
    """The apply gate (D-06): every planned comment stored verbatim, and no draft marker on a
    dictionary-sourced one. Empty list means pass; a query failure propagates."""
    stored = read_stored(settings, plan, warehouse, sleep, rng)
    mismatches: list[Mismatch] = []
    for c in plan.comments:
        found = stored.get((c.table.lower(), c.column.lower()))
        drafted_dictionary = (
            c.source == SOURCE_DICTIONARY and found is not None and found.startswith(DRAFT_PREFIX)
        )
        if found != c.text or drafted_dictionary:
            mismatches.append(Mismatch(c.table, c.column, c.text, found))
    return mismatches


def _gate_report(
    missing: Sequence[ColumnComment],
    denied: Sequence[Denial],
    mismatches: Sequence[Mismatch],
) -> str:
    """Report sections for the warehouse gates (D-08); empty sections still print."""
    lines = _section(
        "Missing columns",
        [
            f"{c.table}.{c.column} (dataset {c.dataset})" if c.dataset else f"{c.table}.{c.column}"
            for c in missing
        ],
    )
    lines += _section(
        "Privilege denials",
        [f"{d.table}: MODIFY (or ownership) required ({d.error})" for d in denied],
    )
    lines += _section(
        "Read-back mismatches",
        [f"{m.table}.{m.column}: expected {m.expected!r}, stored {m.stored!r}" for m in mismatches],
    )
    return "\n".join(lines)


def _setup_logging() -> None:
    log.setLevel(logging.INFO)
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(handler)


def _prepare(
    argv: Sequence[str], env: Mapping[str, str]
) -> tuple[Settings, CommentPlan, bool] | int:
    """Settings, workbook, config and plan with no connection; an exit code on a failed gate."""
    preflight_only = PREFLIGHT_FLAG in argv
    try:
        workbook_path, rest = _workbook_arg([a for a in argv if a != PREFLIGHT_FLAG])
        settings = resolve_settings(rest, env)
        if not workbook_path.is_file():
            raise ConfigError("workbook not found")
        try:
            sheets = workbook.read_all(workbook_path)
            onto = ontology.load(settings.config_dir)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile) as exc:
            raise ConfigError(
                f"cannot read workbook or ontology config: {type(exc).__name__}"
            ) from None
        plan = build_plan(onto, sheets, read_config(settings.config_dir))
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    return settings, plan, preflight_only


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    connect: Callable[[Settings], LoadWarehouse] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
    clock: Callable[[], float] = time.monotonic,
) -> int:
    """CLI entry (D-08): plan, connect, column check, probes, apply, read-back, report.

    Exit 0 ok; 1 config (unmapped, unmatched, missing or too-long column); 3 statement,
    privilege or read-back failure; 4 warehouse start-up. Every failure before the first
    planned ALTER writes nothing. `--preflight-only` stops after the probes (D-07).
    """
    _setup_logging()
    prepared = _prepare(sys.argv[1:] if argv is None else argv, os.environ if env is None else env)
    if isinstance(prepared, int):
        return prepared
    settings, plan, preflight_only = prepared
    report = render_report(plan)
    if not plan.ok:
        print(report)
        log.error("plan rejected; nothing written")
        return EXIT_CONFIG
    try:
        # Resolved at call time so the lazy SDK import stays behind the gates.
        warehouse = (connect or _default_connect)(settings)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    log.info("commenting %s.%s", settings.catalog, settings.schema)

    try:
        with_retry(lambda: warehouse.ensure_running(settings.startup_timeout_s), sleep, rng)
    except Exception as exc:  # reported by class only, never its text
        log.error("warehouse start-up failed: %s", _describe(exc))
        return EXIT_WAREHOUSE

    try:
        stored = read_stored(settings, plan, warehouse, sleep, rng)
    except Exception as exc:
        log.error("column check failed: %s", _describe(exc))
        print(report)
        return EXIT_STATEMENT
    missing = missing_columns(plan, stored)
    if missing:
        print(report + "\n" + _gate_report(missing, [], []))
        log.error("missing columns=%d; nothing written", len(missing))
        return EXIT_CONFIG

    denied = run_probes(settings, plan, stored, warehouse, sleep, rng)
    if denied:
        print(report + "\n" + _gate_report([], denied, []))
        log.error("privilege check failed tables=%d; nothing written", len(denied))
        return EXIT_STATEMENT
    if preflight_only:
        print(report + "\n" + _gate_report([], [], []))
        log.info("preflight only: every table modifiable; nothing applied")
        return EXIT_OK

    result = apply_comments(settings, plan, warehouse, sleep, rng, clock)
    if not result.ok:
        print(report + "\n" + "\n".join(_section("Apply failure", [str(result.failed)])))
        log.error("apply failed after %d statements: %s", result.applied, result.failed)
        return EXIT_STATEMENT
    try:
        mismatches = read_back(settings, plan, warehouse, sleep, rng)
    except Exception as exc:
        log.error("read-back failed: %s", _describe(exc))
        print(report)
        return EXIT_STATEMENT
    print(report + "\n" + _gate_report([], [], mismatches))
    if mismatches:
        log.error("read-back mismatches=%d", len(mismatches))
        return EXIT_STATEMENT
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
