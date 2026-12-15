"""Deploy the commercial gold layer to Unity Catalog: catalog, schema and 12 Delta tables.

Part 1: settings resolution, identifier validation, the ontology-derived table
list and the DDL builder. DDL comes from the committed type map (gold_types.GOLD_TYPES, ADR-0004);
the workbook is never read. Only CREATE ... IF NOT EXISTS statements are produced (DBX-01 D-03,
D-08). Settings are flag > env > default; auth is a profile name only, never a credential.

Part 2: the Warehouse seam, bounded retry with full-jitter backoff (D-05), statement ordering
(catalog, schema, tables; stop at the first failure), one log line per statement, and main()
with exit codes 0/1/3/4 (EXIT_WAREHOUSE = 4; 2 is build's EXIT_QA).
Part 3: SdkWarehouse, the databricks-sdk adapter (ADR-0003), with query() for result rows
(DBX-02 D-05). The SDK is imported lazily so this module loads without it; SDK error text is
never surfaced (class name only).
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import re
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, NoReturn, Protocol

from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.ontology import Entity, Ontology
from context_layer.commercial.ontology import load as load_ontology

if TYPE_CHECKING:
    from databricks.sdk import WorkspaceClient
    from databricks.sdk.service.sql import StatementResponse

DEFAULT_CONFIG = Path("ontology") / "commercial"
DEFAULT_CATALOG = "pharma"
DEFAULT_SCHEMA = "commercial"
DEFAULT_STARTUP_TIMEOUT_S = 300
DEFAULT_STATEMENT_TIMEOUT_S = 60
EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_WAREHOUSE = 4  # 2 is build's EXIT_QA (DBX-02 AC 2); see DECISIONS.md D-03
EXIT_STATEMENT = 3

MAX_ATTEMPTS = 3
BACKOFF_BASE_S = 1.0
BACKOFF_CAP_S = 8.0

ENV_PROFILE = "DATABRICKS_CONFIG_PROFILE"
ENV_WAREHOUSE_ID = "CONTEXT_LAYER_WAREHOUSE_ID"
ENV_CATALOG = "CONTEXT_LAYER_CATALOG"
ENV_SCHEMA = "CONTEXT_LAYER_SCHEMA"
ENV_STARTUP_TIMEOUT = "CONTEXT_LAYER_STARTUP_TIMEOUT_S"
ENV_STATEMENT_TIMEOUT = "CONTEXT_LAYER_STATEMENT_TIMEOUT_S"

# Same provenance column as build.PROVENANCE_COLUMN; facts carry it, dimensions do not.
PROVENANCE_COLUMN = "source_sheet"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")

log = logging.getLogger("context_layer.deploy")


class ConfigError(Exception):
    """Invalid or missing settings, or an unbuildable DDL. Maps to EXIT_CONFIG."""


class TransientError(Exception):
    """Retryable warehouse failure (connection, timeout, 429/5xx). Message must be log-safe."""


class PermanentError(Exception):
    """Non-retryable warehouse failure (syntax, permission, not found). Message must be log-safe."""


class StartupError(Exception):
    """Warehouse did not reach RUNNING within the start-up timeout, or could not be started."""


class Warehouse(Protocol):
    """Seam between orchestration and Databricks: the SDK adapter, or a test fake."""

    def ensure_running(self, timeout_s: int) -> None:
        """Start the warehouse if stopped and wait until RUNNING, or raise StartupError."""
        ...

    def execute(self, sql: str, timeout_s: int) -> None:
        """Run one statement; raise TransientError or PermanentError."""
        ...

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        """Names of the tables already in catalog.schema."""
        ...


@dataclass(frozen=True)
class Settings:
    profile: str
    warehouse_id: str
    catalog: str
    schema: str
    startup_timeout_s: int
    statement_timeout_s: int
    config_dir: Path


@dataclass(frozen=True)
class Statement:
    target: str  # object the statement creates, e.g. "pharma.commercial.commercial_hcp"
    sql: str


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> NoReturn:
        raise ConfigError(message)


def _parser() -> argparse.ArgumentParser:
    p = _Parser(
        prog="context-layer-deploy",
        description="Deploy the commercial gold layer to Unity Catalog.",
    )
    p.add_argument("--profile", help=f"Databricks CLI profile name (env {ENV_PROFILE}); required")
    p.add_argument("--warehouse-id", help=f"SQL warehouse id (env {ENV_WAREHOUSE_ID}); required")
    p.add_argument("--catalog", help=f"catalog (env {ENV_CATALOG}, default {DEFAULT_CATALOG})")
    p.add_argument("--schema", help=f"schema (env {ENV_SCHEMA}, default {DEFAULT_SCHEMA})")
    p.add_argument(
        "--startup-timeout",
        help=f"warehouse start-up timeout, seconds (env {ENV_STARTUP_TIMEOUT}, "
        f"default {DEFAULT_STARTUP_TIMEOUT_S})",
    )
    p.add_argument(
        "--statement-timeout",
        help=f"per-statement timeout, seconds (env {ENV_STATEMENT_TIMEOUT}, "
        f"default {DEFAULT_STATEMENT_TIMEOUT_S})",
    )
    p.add_argument("--config", type=Path, default=DEFAULT_CONFIG, help="ontology config directory")
    return p


def validate_identifier(kind: str, value: str) -> str:
    """Return `value` if it is a safe SQL identifier, else raise ConfigError (D-08)."""
    if not _IDENTIFIER.fullmatch(value):
        raise ConfigError(f"invalid {kind} name {value!r}: must match [A-Za-z_][A-Za-z0-9_]*")
    return value


def _pick(flag: str | None, env: Mapping[str, str], var: str, default: str | None) -> str | None:
    """flag > env > default; an empty value counts as unset."""
    return flag or env.get(var) or default


def _seconds(kind: str, raw: str, var: str) -> int:
    try:
        value = int(raw)
    except ValueError:
        raise ConfigError(f"{kind} timeout must be a whole number of seconds ({var})") from None
    if value <= 0:
        raise ConfigError(f"{kind} timeout must be greater than 0 ({var})")
    return value


def resolve_settings(argv: Sequence[str], env: Mapping[str, str]) -> Settings:
    """Resolve settings from argv and env; raise ConfigError before any network call."""
    args = _parser().parse_args(argv)
    profile = _pick(args.profile, env, ENV_PROFILE, None)
    if profile is None:
        raise ConfigError(f"no profile: pass --profile or set {ENV_PROFILE}")
    warehouse_id = _pick(args.warehouse_id, env, ENV_WAREHOUSE_ID, None)
    if warehouse_id is None:
        raise ConfigError(f"no warehouse id: pass --warehouse-id or set {ENV_WAREHOUSE_ID}")
    catalog = _pick(args.catalog, env, ENV_CATALOG, DEFAULT_CATALOG)
    schema = _pick(args.schema, env, ENV_SCHEMA, DEFAULT_SCHEMA)
    startup = _pick(args.startup_timeout, env, ENV_STARTUP_TIMEOUT, str(DEFAULT_STARTUP_TIMEOUT_S))
    statement = _pick(
        args.statement_timeout, env, ENV_STATEMENT_TIMEOUT, str(DEFAULT_STATEMENT_TIMEOUT_S)
    )
    assert catalog is not None and schema is not None  # defaults are non-empty
    assert startup is not None and statement is not None
    return Settings(
        profile=profile,
        warehouse_id=warehouse_id,
        catalog=validate_identifier("catalog", catalog),
        schema=validate_identifier("schema", schema),
        startup_timeout_s=_seconds("start-up", startup, ENV_STARTUP_TIMEOUT),
        statement_timeout_s=_seconds("statement", statement, ENV_STATEMENT_TIMEOUT),
        config_dir=args.config,
    )


def gold_entities(onto: Ontology) -> list[Entity]:
    """Entities that publish a gold table, in ontology order (AllFacts has none)."""
    return [e for e in onto.entities.values() if e.gold_table is not None]


def table_names(onto: Ontology) -> list[str]:
    """Gold table names derived at run time from the ontology, never hard-coded."""
    return [e.gold_table for e in gold_entities(onto) if e.gold_table is not None]


def _quote(*parts: str) -> str:
    return ".".join(f"`{p}`" for p in parts)


def _expected_columns(entity: Entity) -> set[str]:
    """Column names project() emits for `entity`, without reading the workbook."""
    columns = {ref.partition(".")[2].lower() for ref in entity.sources}
    columns.update(name for name, _ in entity.measures)
    if entity.kind == "fact":
        columns.add(PROVENANCE_COLUMN)
    return columns


def create_table_sql(
    entity: Entity,
    catalog: str,
    schema: str,
    types: Mapping[str, Mapping[str, str]] = GOLD_TYPES,
) -> str:
    """CREATE TABLE IF NOT EXISTS for one gold entity, columns and order from the type map.

    A table or column the ontology needs but the map lacks is a hard error: types are frozen
    on first CREATE, so a guessed or defaulted type would be permanent.
    """
    table = validate_identifier("table", entity.gold_table or "")
    columns = types.get(table)
    if columns is None:
        raise ConfigError(f"type map has no table {table}")
    missing = sorted(_expected_columns(entity) - columns.keys())
    if missing:
        raise ConfigError(f"type map for {table} is missing column(s): {', '.join(missing)}")
    body = ",\n".join(f"  `{name}` {col_type}" for name, col_type in columns.items())
    return f"CREATE TABLE IF NOT EXISTS {_quote(catalog, schema, table)} (\n{body}\n) USING DELTA"


def build_statements(
    settings: Settings,
    onto: Ontology,
    types: Mapping[str, Mapping[str, str]] = GOLD_TYPES,
) -> list[Statement]:
    """Ordered DDL: catalog, schema, then one CREATE TABLE per gold entity. No SQL is sent."""
    catalog, schema = settings.catalog, settings.schema
    statements = [
        Statement(catalog, f"CREATE CATALOG IF NOT EXISTS {_quote(catalog)}"),
        Statement(f"{catalog}.{schema}", f"CREATE SCHEMA IF NOT EXISTS {_quote(catalog, schema)}"),
    ]
    for entity in gold_entities(onto):
        sql = create_table_sql(entity, catalog, schema, types)
        statements.append(Statement(f"{catalog}.{schema}.{entity.gold_table}", sql))
    return statements


def backoff_delay(attempt: int, rng: Callable[[float, float], float] = random.uniform) -> float:
    """Full-jitter delay in seconds before attempt `attempt` + 1 (D-05)."""
    return rng(0.0, min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** (attempt - 1)))


def with_retry[T](
    op: Callable[[], T],
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> T:
    """Run `op` up to MAX_ATTEMPTS times, retrying only TransientError; anything else propagates."""
    attempt = 1
    while True:
        try:
            return op()
        except TransientError:
            if attempt >= MAX_ATTEMPTS:
                raise
            sleep(backoff_delay(attempt, rng))
            attempt += 1


def _describe(exc: Exception) -> str:
    """Log-safe description: our own error types carry safe messages, others only their class."""
    if isinstance(exc, (TransientError, PermanentError, StartupError)):
        return f"{type(exc).__name__}: {exc}"
    return type(exc).__name__


def _log_statement(target: str, outcome: str, started: float) -> None:
    ms = int((time.monotonic() - started) * 1000)
    log.info("object=%s outcome=%s duration_ms=%d", target, outcome, ms)


def _execute(warehouse: Warehouse, sql: str, timeout_s: int) -> Callable[[], None]:
    return lambda: warehouse.execute(sql, timeout_s)


def run_deploy(
    settings: Settings,
    statements: Sequence[Statement],
    warehouse: Warehouse,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """Start the warehouse, then run statements in order, stopping at the first failure."""
    first = statements[0].target
    started = time.monotonic()
    try:
        with_retry(lambda: warehouse.ensure_running(settings.startup_timeout_s), sleep, rng)
    except Exception as exc:  # any failure is reported by class only, never its text
        log.error(
            "warehouse start-up failed before first statement object=%s: %s", first, _describe(exc)
        )
        return EXIT_WAREHOUSE
    log.info("warehouse running startup_ms=%d", int((time.monotonic() - started) * 1000))

    existing: set[str] = set()
    created = already = 0
    for index, st in enumerate(statements):
        began = time.monotonic()
        try:
            with_retry(_execute(warehouse, st.sql, settings.statement_timeout_s), sleep, rng)
        except Exception as exc:  # unknown errors: class name only (may carry host/token)
            _log_statement(st.target, "failed", began)
            log.error("statement failed object=%s: %s", st.target, _describe(exc))
            return EXIT_STATEMENT
        if index < 2:  # catalog, schema
            _log_statement(st.target, "ok", began)
            if index == 1:
                try:
                    existing = set(
                        with_retry(
                            lambda: warehouse.list_tables(settings.catalog, settings.schema),
                            sleep,
                            rng,
                        )
                    )
                except Exception as exc:  # class name only, as above
                    log.error("table listing failed: %s", _describe(exc))
                    return EXIT_STATEMENT
            continue
        if st.target.rsplit(".", 1)[-1] in existing:
            already += 1
            _log_statement(st.target, "exists", began)
        else:
            created += 1
            _log_statement(st.target, "created", began)
    log.info("deploy complete created=%d existing=%d", created, already)
    return EXIT_OK


POLL_INTERVAL_S = 2.0


def _classify(exc: Exception) -> TransientError | PermanentError:
    """Map an SDK or network failure to a log-safe error: class name only, no text (AF-10)."""
    from databricks.sdk import errors as sdk_errors
    from databricks.sdk.errors.base import DatabricksError

    # Retry throttling (429 and subclasses), 5xx and deadline, plus plain network errors.
    sdk_transient = (
        sdk_errors.TooManyRequests,
        sdk_errors.TemporarilyUnavailable,
        sdk_errors.InternalError,
        sdk_errors.DeadlineExceeded,
    )
    transient = isinstance(exc, sdk_transient) or (
        isinstance(exc, OSError) and not isinstance(exc, DatabricksError)
    )
    kind = type(exc).__name__
    if transient:
        return TransientError(f"warehouse call failed ({kind})")
    return PermanentError(f"warehouse call rejected ({kind})")


class SdkWarehouse:
    """Warehouse backed by databricks-sdk (ADR-0003). `client` is a WorkspaceClient or a fake."""

    def __init__(
        self,
        client: WorkspaceClient,
        warehouse_id: str,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._warehouse_id = warehouse_id
        self._sleep = sleep
        self._clock = clock

    def ensure_running(self, timeout_s: int) -> None:
        from databricks.sdk.service.sql import State

        deadline = self._clock() + timeout_s
        started = False
        while True:
            try:
                state = self._client.warehouses.get(self._warehouse_id).state
                if state == State.RUNNING:
                    return
                if state in (State.DELETING, State.DELETED):
                    raise StartupError("warehouse is deleted or being deleted")
                if state == State.STOPPED and not started:
                    self._client.warehouses.start(self._warehouse_id)
                    started = True
            except StartupError:
                raise
            except Exception as exc:  # SDK/network text may carry host or token: class only
                raise StartupError(f"warehouse start failed ({type(exc).__name__})") from None
            if self._clock() >= deadline:
                raise StartupError(f"warehouse not RUNNING within {timeout_s}s")
            self._sleep(POLL_INTERVAL_S)

    def execute(self, sql: str, timeout_s: int) -> None:
        self._run(sql, timeout_s)

    def query(self, sql: str, timeout_s: int) -> list[list[str | None]]:
        """Run one statement and return its result rows (empty list when it returns none)."""
        resp = self._run(sql, timeout_s)
        result = resp.result
        rows = result.data_array if result is not None else None
        return [list(row) for row in rows] if rows else []

    def _run(self, sql: str, timeout_s: int) -> StatementResponse:
        """Submit, poll to SUCCEEDED and return the final response; else raise a log-safe error."""
        from databricks.sdk.service.sql import StatementState

        # Client-side timeout (ADR-0003): submit without waiting, poll, cancel on expiry.
        deadline = self._clock() + timeout_s
        try:
            resp = self._client.statement_execution.execute_statement(
                statement=sql,
                warehouse_id=self._warehouse_id,
                wait_timeout="0s",
            )
            statement_id = resp.statement_id
            while True:
                status = resp.status
                state = status.state if status is not None else None
                if state == StatementState.SUCCEEDED:
                    return resp
                if state in (StatementState.FAILED, StatementState.CANCELED, StatementState.CLOSED):
                    code = status.error.error_code if status and status.error else None
                    raise PermanentError(f"statement {state.value} ({code or 'no error code'})")
                if statement_id is None or self._clock() >= deadline:
                    break
                self._sleep(POLL_INTERVAL_S)
                resp = self._client.statement_execution.get_statement(statement_id)
            if statement_id is not None:
                self._client.statement_execution.cancel_execution(statement_id)
        except PermanentError:
            raise
        except Exception as exc:
            raise _classify(exc) from None
        raise TransientError(f"statement exceeded {timeout_s}s and was cancelled")

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        try:
            return [t.name for t in self._client.tables.list(catalog, schema) if t.name]
        except Exception as exc:
            raise _classify(exc) from None


def _default_connect(settings: Settings) -> SdkWarehouse:
    """Build the SDK adapter. Imported lazily so the module loads without the SDK (ADR-0003)."""
    try:
        import truststore
        from databricks.sdk import WorkspaceClient
    except ImportError:
        raise ConfigError("databricks-sdk is not installed") from None
    # The SDK's requests client uses certifi, which lacks the corporate TLS-inspection root
    # present in the OS store. Without it every SDK call fails TLS and retries until timeout.
    truststore.inject_into_ssl()
    try:
        client = WorkspaceClient(profile=settings.profile)
    except Exception as exc:  # profile not found / bad config: message may carry host or path
        raise ConfigError(
            f"cannot create Databricks client for profile {settings.profile!r} "
            f"({type(exc).__name__})"
        ) from None
    return SdkWarehouse(client, settings.warehouse_id)


def main(
    argv: Sequence[str] | None = None,
    env: Mapping[str, str] | None = None,
    connect: Callable[[Settings], Warehouse] = _default_connect,
    sleep: Callable[[float], None] = time.sleep,
    rng: Callable[[float, float], float] = random.uniform,
) -> int:
    """CLI entry: returns EXIT_OK / EXIT_CONFIG / EXIT_WAREHOUSE / EXIT_STATEMENT."""
    log.setLevel(logging.INFO)
    if not log.handlers:
        handler = logging.StreamHandler(sys.stderr)
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        log.addHandler(handler)
    try:
        settings = resolve_settings(
            sys.argv[1:] if argv is None else argv, os.environ if env is None else env
        )
        try:
            onto = load_ontology(settings.config_dir)
        except (OSError, ValueError) as exc:
            raise ConfigError(f"cannot load ontology config: {type(exc).__name__}") from None
        statements = build_statements(settings, onto)
        warehouse = connect(settings)
    except ConfigError as exc:
        log.error("configuration error: %s", exc)
        return EXIT_CONFIG
    log.info(
        "deploying to %s.%s using profile %s", settings.catalog, settings.schema, settings.profile
    )
    return run_deploy(settings, statements, warehouse, sleep, rng)


if __name__ == "__main__":
    sys.exit(main())
