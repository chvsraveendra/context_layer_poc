"""Deploy: settings, identifiers, table list, DDL, retry and orchestration (DBX-01 TC-01..10)."""

from __future__ import annotations

import dataclasses
import io
import json
import logging
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from databricks.sdk import errors as sdk_errors
from databricks.sdk.service.sql import State, StatementState

from context_layer.commercial import deploy, ontology
from context_layer.commercial.gold_types import GOLD_TYPES

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
DEPLOY_SOURCE = ROOT / "src" / "context_layer" / "commercial" / "deploy.py"

BASE_ENV = {"DATABRICKS_CONFIG_PROFILE": "lifesciences", "CONTEXT_LAYER_WAREHOUSE_ID": "wh-1"}


class TableListTests(unittest.TestCase):
    def test_real_ontology_yields_twelve_tables(self) -> None:  # TC-01
        onto = ontology.load(CONFIG)
        names = deploy.table_names(onto)
        self.assertEqual(len(names), 12)
        kinds = [e.kind for e in deploy.gold_entities(onto)]
        self.assertEqual((kinds.count("dim"), kinds.count("fact")), (7, 5))
        self.assertNotIn("AllFacts", names)
        self.assertEqual(names, list(GOLD_TYPES))

    def test_extra_entity_adds_a_table_without_code_change(self) -> None:  # TC-02
        with tempfile.TemporaryDirectory() as tmp:
            config = Path(tmp) / "commercial"
            shutil.copytree(CONFIG, config)
            path = config / "entities.json"
            before = (CONFIG / "entities.json").read_bytes()
            raw = json.loads(path.read_text(encoding="utf-8"))
            entities = raw["entities"] if isinstance(raw, dict) else raw
            template = next(e for e in entities if e.get("gold_table"))
            entities.append({**template, "name": "ExtraProbe", "gold_table": "dim_extra_probe"})
            path.write_text(json.dumps(raw), encoding="utf-8")
            names = deploy.table_names(ontology.load(config))
            self.assertEqual(len(names), 13)
            self.assertIn("dim_extra_probe", names)
            entities.append({**template, "name": "NoTable", "gold_table": None})
            path.write_text(json.dumps(raw), encoding="utf-8")
            self.assertEqual(len(deploy.table_names(ontology.load(config))), 13)
        self.assertEqual((CONFIG / "entities.json").read_bytes(), before)


class DdlTests(unittest.TestCase):
    def setUp(self) -> None:
        self.onto = ontology.load(CONFIG)
        self.settings = deploy.resolve_settings([], BASE_ENV)

    def test_missing_type_column_is_a_hard_error(self) -> None:  # TC-05
        rebate = next(
            e for e in deploy.gold_entities(self.onto) if e.gold_table == "commercial_rebate_fact"
        )
        types = {t: dict(c) for t, c in GOLD_TYPES.items()}
        del types["commercial_rebate_fact"]["rebate_amount_usd"]
        with self.assertRaises(deploy.ConfigError) as ctx:
            deploy.create_table_sql(rebate, "pharma", "commercial", types)
        self.assertIn("commercial_rebate_fact", str(ctx.exception))
        self.assertIn("rebate_amount_usd", str(ctx.exception))

    def test_missing_type_table_is_a_hard_error(self) -> None:
        entity = deploy.gold_entities(self.onto)[0]
        with self.assertRaises(deploy.ConfigError):
            deploy.create_table_sql(entity, "pharma", "commercial", {})

    def test_ddl_shape_and_column_order_follow_the_map(self) -> None:
        for entity in deploy.gold_entities(self.onto):
            sql = deploy.create_table_sql(entity, "pharma", "commercial")
            table = entity.gold_table
            assert table is not None
            self.assertTrue(
                sql.startswith(f"CREATE TABLE IF NOT EXISTS `pharma`.`commercial`.`{table}` (")
            )
            self.assertTrue(sql.endswith(") USING DELTA"))
            lines = sql.splitlines()[1:-1]
            expected = [f"  `{c}` {t}" for c, t in GOLD_TYPES[table].items()]
            self.assertEqual([line.rstrip(",") for line in lines], expected)

    def test_statements_are_fourteen_create_if_not_exists_only(self) -> None:  # TC-10
        statements = deploy.build_statements(self.settings, self.onto)
        self.assertEqual(len(statements), 14)
        self.assertTrue(statements[0].sql.startswith("CREATE CATALOG IF NOT EXISTS `pharma`"))
        self.assertTrue(
            statements[1].sql.startswith("CREATE SCHEMA IF NOT EXISTS `pharma`.`commercial`")
        )
        for st in statements:
            self.assertTrue(st.sql.startswith("CREATE "))
            self.assertIn("IF NOT EXISTS", st.sql)
            for word in ("GRANT", "DROP", "ALTER", "INSERT", "DELETE", "REVOKE"):
                self.assertNotIn(word, st.sql.upper().split())

    def test_no_hardcoded_warehouse_id(self) -> None:  # TC-07
        self.assertNotIn("cef56055e0d1f730", DEPLOY_SOURCE.read_text(encoding="utf-8"))


class SettingsTests(unittest.TestCase):
    def test_defaults(self) -> None:
        s = deploy.resolve_settings([], BASE_ENV)
        self.assertEqual((s.catalog, s.schema), ("pharma", "commercial"))
        self.assertEqual((s.startup_timeout_s, s.statement_timeout_s), (300, 60))
        self.assertEqual(s.config_dir, Path("ontology") / "commercial")

    def test_flag_beats_env_beats_default(self) -> None:
        env = {**BASE_ENV, "CONTEXT_LAYER_CATALOG": "from_env", "CONTEXT_LAYER_SCHEMA": "env_s"}
        s = deploy.resolve_settings(["--catalog", "from_flag", "--warehouse-id", "wh-2"], env)
        self.assertEqual((s.catalog, s.schema, s.warehouse_id), ("from_flag", "env_s", "wh-2"))

    def test_timeouts_from_flag_and_env(self) -> None:
        env = {**BASE_ENV, "CONTEXT_LAYER_STARTUP_TIMEOUT_S": "120"}
        s = deploy.resolve_settings(["--statement-timeout", "30"], env)
        self.assertEqual((s.startup_timeout_s, s.statement_timeout_s), (120, 30))

    def test_missing_profile_names_the_variable(self) -> None:  # TC-06
        with self.assertRaises(deploy.ConfigError) as ctx:
            deploy.resolve_settings([], {"CONTEXT_LAYER_WAREHOUSE_ID": "wh-1"})
        self.assertIn("DATABRICKS_CONFIG_PROFILE", str(ctx.exception))

    def test_missing_warehouse_id_names_the_variable(self) -> None:  # TC-07
        with self.assertRaises(deploy.ConfigError) as ctx:
            deploy.resolve_settings([], {"DATABRICKS_CONFIG_PROFILE": "lifesciences"})
        self.assertIn("CONTEXT_LAYER_WAREHOUSE_ID", str(ctx.exception))

    def test_bad_timeouts_are_config_errors(self) -> None:
        for flag, value in (("--startup-timeout", "abc"), ("--statement-timeout", "0")):
            with self.assertRaises(deploy.ConfigError):
                deploy.resolve_settings([flag, value], BASE_ENV)

    def test_unknown_flag_is_a_config_error(self) -> None:
        with self.assertRaises(deploy.ConfigError):
            deploy.resolve_settings(["--nope"], BASE_ENV)

    def test_unsafe_identifiers_rejected(self) -> None:
        for bad in ("a-b", "a b", "1abc", "x`; DROP", ""):
            with self.assertRaises(deploy.ConfigError, msg=bad):
                deploy.validate_identifier("catalog", bad)
        for flag in ("--catalog", "--schema"):
            with self.assertRaises(deploy.ConfigError):
                deploy.resolve_settings([flag, "bad name"], BASE_ENV)

    def test_error_text_carries_no_credentials(self) -> None:  # TC-09 (settings part)
        env = {"DATABRICKS_TOKEN": "sentinel-token-123", "DATABRICKS_HOST": "192.0.2.1"}
        with self.assertRaises(deploy.ConfigError) as ctx:
            deploy.resolve_settings([], env)
        text = str(ctx.exception)
        self.assertNotIn("sentinel-token-123", text)
        self.assertNotIn("192.0.2.1", text)

    def test_settings_is_frozen(self) -> None:
        s = deploy.resolve_settings([], BASE_ENV)
        with self.assertRaises(dataclasses.FrozenInstanceError):
            s.catalog = "x"  # type: ignore[misc]


class FakeWarehouse:
    """Scripted Warehouse: `fail` maps a SQL prefix to a list of exceptions raised in turn."""

    def __init__(
        self,
        fail: dict[str, list[Exception]] | None = None,
        start_errors: list[Exception] | None = None,
        existing: list[str] | None = None,
    ) -> None:
        self.fail = fail or {}
        self.start_errors = list(start_errors or [])
        self.existing = existing or []
        self.sql: list[str] = []
        self.starts = 0
        self.timeouts: list[int] = []

    def ensure_running(self, timeout_s: int) -> None:
        self.starts += 1
        self.timeouts.append(timeout_s)
        if self.start_errors:
            raise self.start_errors.pop(0)

    def execute(self, sql: str, timeout_s: int) -> None:
        self.sql.append(sql)
        for prefix, errors in self.fail.items():
            if sql.startswith(prefix) and errors:
                raise errors.pop(0)

    def list_tables(self, catalog: str, schema: str) -> list[str]:
        return list(self.existing)


def run_main(
    warehouse: FakeWarehouse, argv: list[str] | None = None, env: dict[str, str] | None = None
) -> tuple[int, list[float], str]:
    sleeps: list[float] = []
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    deploy.log.addHandler(handler)
    try:
        code = deploy.main(
            argv or [],
            BASE_ENV if env is None else env,
            connect=lambda _s: warehouse,
            sleep=sleeps.append,
            rng=lambda _lo, hi: hi,
        )
    finally:
        deploy.log.removeHandler(handler)
    return code, sleeps, stream.getvalue()


class RetryTests(unittest.TestCase):
    def test_backoff_is_bounded_full_jitter(self) -> None:
        self.assertEqual(deploy.backoff_delay(1, lambda lo, hi: hi), 1.0)
        self.assertEqual(deploy.backoff_delay(2, lambda lo, hi: hi), 2.0)
        self.assertEqual(deploy.backoff_delay(10, lambda lo, hi: hi), 8.0)
        self.assertEqual(deploy.backoff_delay(3, lambda lo, hi: lo), 0.0)

    def test_transient_retried_up_to_three_attempts(self) -> None:
        calls: list[int] = []
        sleeps: list[float] = []

        def op() -> str:
            calls.append(1)
            if len(calls) < 3:
                raise deploy.TransientError("blip")
            return "ok"

        self.assertEqual(deploy.with_retry(op, sleeps.append, lambda lo, hi: hi), "ok")
        self.assertEqual((len(calls), sleeps), (3, [1.0, 2.0]))

    def test_exhausted_after_three_attempts(self) -> None:
        calls: list[int] = []

        def op() -> None:
            calls.append(1)
            raise deploy.TransientError("down")

        with self.assertRaises(deploy.TransientError):
            deploy.with_retry(op, lambda _s: None)
        self.assertEqual(len(calls), 3)

    def test_permanent_not_retried(self) -> None:
        calls: list[int] = []

        def op() -> None:
            calls.append(1)
            raise deploy.PermanentError("syntax")

        with self.assertRaises(deploy.PermanentError):
            deploy.with_retry(op, lambda _s: None)
        self.assertEqual(len(calls), 1)


class RunTests(unittest.TestCase):
    def test_happy_path_order_and_counts(self) -> None:
        wh = FakeWarehouse(existing=["dim_hcp"])
        code, sleeps, out = run_main(wh)
        self.assertEqual(code, deploy.EXIT_OK)
        self.assertEqual(len(wh.sql), 14)
        self.assertTrue(wh.sql[0].startswith("CREATE CATALOG"))
        self.assertTrue(wh.sql[1].startswith("CREATE SCHEMA"))
        self.assertTrue(all(q.startswith("CREATE TABLE") for q in wh.sql[2:]))
        self.assertEqual((wh.timeouts, sleeps), ([300], []))
        self.assertIn("object=pharma.commercial.commercial_hcp", out)
        self.assertIn("duration_ms=", out)
        self.assertIn("created=", out)

    def test_existing_tables_counted_not_recreated_differently(self) -> None:
        names = deploy.table_names(ontology.load(CONFIG))
        code, _, out = run_main(FakeWarehouse(existing=names))
        self.assertEqual(code, deploy.EXIT_OK)
        self.assertIn("created=0 existing=12", out)

    def test_statement_failure_stops_and_exits_3(self) -> None:  # TC-08 (statement part)
        wh = FakeWarehouse(fail={"CREATE SCHEMA": [deploy.PermanentError("PERMISSION_DENIED")]})
        code, _, out = run_main(wh)
        self.assertEqual(code, deploy.EXIT_STATEMENT)
        self.assertEqual(len(wh.sql), 2)
        self.assertIn("object=pharma.commercial", out)
        self.assertIn("PERMISSION_DENIED", out)

    def test_transient_statement_retried_then_succeeds(self) -> None:
        wh = FakeWarehouse(fail={"CREATE CATALOG": [deploy.TransientError("t")] * 2})
        code, sleeps, _ = run_main(wh)
        self.assertEqual(code, deploy.EXIT_OK)
        self.assertEqual(sleeps, [1.0, 2.0])
        self.assertEqual(len(wh.sql), 16)

    def test_transient_exhaustion_exits_3(self) -> None:
        wh = FakeWarehouse(fail={"CREATE CATALOG": [deploy.TransientError("t")] * 3})
        code, _, _ = run_main(wh)
        self.assertEqual(code, deploy.EXIT_STATEMENT)
        self.assertEqual(len(wh.sql), 3)

    def test_startup_failure_exits_2_names_catalog(self) -> None:  # TC-08
        wh = FakeWarehouse(start_errors=[deploy.StartupError("timed out")])
        code, _, out = run_main(wh)
        self.assertEqual(code, deploy.EXIT_WAREHOUSE)
        self.assertEqual(wh.sql, [])
        self.assertIn("pharma", out)

    def test_startup_connection_error_retried(self) -> None:
        wh = FakeWarehouse(start_errors=[deploy.TransientError("conn")])
        code, sleeps, _ = run_main(wh)
        self.assertEqual((code, wh.starts, sleeps), (deploy.EXIT_OK, 2, [1.0]))

    def test_startup_exhaustion_exits_2(self) -> None:
        wh = FakeWarehouse(start_errors=[deploy.TransientError("conn")] * 3)
        code, _, _ = run_main(wh)
        self.assertEqual((code, wh.starts), (deploy.EXIT_WAREHOUSE, 3))

    def test_config_error_exits_1_before_any_call(self) -> None:  # AF-08
        wh = FakeWarehouse()
        code, _, out = run_main(wh, env={})
        self.assertEqual((code, wh.starts, wh.sql), (deploy.EXIT_CONFIG, 0, []))
        self.assertIn("DATABRICKS_CONFIG_PROFILE", out)

    def test_bad_ontology_dir_exits_1(self) -> None:
        wh = FakeWarehouse()
        code, _, _ = run_main(wh, ["--config", str(ROOT / "no_such_dir")])
        self.assertEqual((code, wh.starts), (deploy.EXIT_CONFIG, 0))

    def test_logs_carry_no_credentials(self) -> None:  # TC-09
        env = {**BASE_ENV, "DATABRICKS_TOKEN": "sentinel-token-123", "DATABRICKS_HOST": "192.0.2.1"}
        boom = RuntimeError("token sentinel-token-123 at 192.0.2.1")
        for wh in (
            FakeWarehouse(fail={"CREATE SCHEMA": [deploy.PermanentError("denied")]}),
            FakeWarehouse(start_errors=[deploy.StartupError("timeout")]),
            FakeWarehouse(fail={"CREATE CATALOG": [boom]}),
        ):
            _, _, out = run_main(wh, env=env)
            self.assertNotIn("sentinel-token-123", out)
            self.assertNotIn("192.0.2.1", out)
            self.assertIn("lifesciences", out)


def _resp(state: StatementState, statement_id: str = "s1", code: str | None = None) -> MagicMock:
    error = MagicMock(error_code=code) if code else None
    return MagicMock(statement_id=statement_id, status=MagicMock(state=state, error=error))


LEAK = (
    "sentinel-9 at 192.0.2.7"  # SECURITY-OK: fake marker the tests assert never reaches a message
)


class SdkWarehouseTests(unittest.TestCase):
    """Adapter against a mocked WorkspaceClient; no workspace is contacted (ADR-0003)."""

    def setUp(self) -> None:
        self.client = MagicMock()
        self.now = 0.0
        self.sleeps: list[float] = []
        self.wh = deploy.SdkWarehouse(self.client, "wh-1", self._sleep, lambda: self.now)

    def _sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds

    def _states(self, *states: State) -> None:
        self.client.warehouses.get.side_effect = [MagicMock(state=s) for s in states]

    def test_running_warehouse_is_not_started(self) -> None:
        self._states(State.RUNNING)
        self.wh.ensure_running(60)
        self.client.warehouses.start.assert_not_called()

    def test_stopped_warehouse_is_started_once_and_polled(self) -> None:
        self._states(State.STOPPED, State.STARTING, State.STARTING, State.RUNNING)
        self.wh.ensure_running(60)
        self.client.warehouses.start.assert_called_once_with("wh-1")
        self.assertEqual(len(self.sleeps), 3)

    def test_startup_timeout_raises_startup_error(self) -> None:
        self.client.warehouses.get.return_value = MagicMock(state=State.STARTING)
        with self.assertRaises(deploy.StartupError):
            self.wh.ensure_running(5)

    def test_deleted_warehouse_raises_startup_error(self) -> None:
        self._states(State.DELETED)
        with self.assertRaises(deploy.StartupError):
            self.wh.ensure_running(60)

    def test_startup_error_hides_sdk_text(self) -> None:
        self.client.warehouses.get.side_effect = RuntimeError(LEAK)
        with self.assertRaises(deploy.StartupError) as ctx:
            self.wh.ensure_running(60)
        self.assertNotIn("sentinel-9", str(ctx.exception))
        self.assertNotIn("192.0.2.7", str(ctx.exception))

    def test_execute_submits_without_waiting_and_returns_on_success(self) -> None:
        api = self.client.statement_execution
        api.execute_statement.return_value = _resp(StatementState.PENDING)
        api.get_statement.side_effect = [
            _resp(StatementState.RUNNING),
            _resp(StatementState.SUCCEEDED),
        ]
        self.wh.execute("CREATE SCHEMA x", 60)
        kwargs = api.execute_statement.call_args.kwargs
        self.assertEqual(
            (kwargs["statement"], kwargs["warehouse_id"], kwargs["wait_timeout"]),
            ("CREATE SCHEMA x", "wh-1", "0s"),
        )

    def test_failed_statement_is_permanent_with_code_only(self) -> None:
        self.client.statement_execution.execute_statement.return_value = _resp(
            StatementState.FAILED, code="PARSE_SYNTAX_ERROR"
        )
        with self.assertRaises(deploy.PermanentError) as ctx:
            self.wh.execute("bad", 60)
        self.assertIn("PARSE_SYNTAX_ERROR", str(ctx.exception))

    def test_statement_timeout_cancels_and_is_transient(self) -> None:
        api = self.client.statement_execution
        api.execute_statement.return_value = _resp(StatementState.PENDING)
        api.get_statement.return_value = _resp(StatementState.RUNNING)
        with self.assertRaises(deploy.TransientError):
            self.wh.execute("slow", 5)
        api.cancel_execution.assert_called_once_with("s1")

    def test_sdk_errors_are_classified_without_their_text(self) -> None:
        cases: list[tuple[Exception, type[Exception]]] = [
            (sdk_errors.TooManyRequests(LEAK), deploy.TransientError),
            (sdk_errors.TemporarilyUnavailable(LEAK), deploy.TransientError),
            (sdk_errors.InternalError(LEAK), deploy.TransientError),
            (ConnectionError(LEAK), deploy.TransientError),
            (TimeoutError(LEAK), deploy.TransientError),
            (sdk_errors.PermissionDenied(LEAK), deploy.PermanentError),
            (sdk_errors.NotFound(LEAK), deploy.PermanentError),
            (sdk_errors.BadRequest(LEAK), deploy.PermanentError),
            (ValueError(LEAK), deploy.PermanentError),
        ]
        for exc, expected in cases:
            self.client.statement_execution.execute_statement.side_effect = exc
            with self.assertRaises(expected) as ctx:
                self.wh.execute("x", 60)
            self.assertIs(type(ctx.exception), expected, type(exc).__name__)
            self.assertNotIn("sentinel-9", str(ctx.exception))
            self.assertNotIn("192.0.2.7", str(ctx.exception))

    def test_query_returns_rows_as_lists(self) -> None:
        api = self.client.statement_execution
        done = _resp(StatementState.SUCCEEDED)
        done.result = MagicMock(data_array=[["a", "1"], ["b", None]])
        api.execute_statement.return_value = _resp(StatementState.PENDING)
        api.get_statement.return_value = done
        rows = self.wh.query("SELECT 1", 60)
        self.assertEqual(rows, [["a", "1"], ["b", None]])
        self.assertEqual(api.execute_statement.call_args.kwargs["wait_timeout"], "0s")

    def test_query_without_rows_returns_empty_list(self) -> None:
        for result in (None, MagicMock(data_array=None), MagicMock(data_array=[])):
            done = _resp(StatementState.SUCCEEDED)
            done.result = result
            self.client.statement_execution.execute_statement.return_value = done
            self.assertEqual(self.wh.query("DESCRIBE t", 60), [])

    def test_query_failed_is_permanent_with_code_only(self) -> None:
        self.client.statement_execution.execute_statement.return_value = _resp(
            StatementState.FAILED, code="TABLE_OR_VIEW_NOT_FOUND"
        )
        with self.assertRaises(deploy.PermanentError) as ctx:
            self.wh.query("DESCRIBE t", 60)
        self.assertIn("TABLE_OR_VIEW_NOT_FOUND", str(ctx.exception))

    def test_query_timeout_cancels_and_is_transient(self) -> None:
        api = self.client.statement_execution
        api.execute_statement.return_value = _resp(StatementState.PENDING)
        api.get_statement.return_value = _resp(StatementState.RUNNING)
        with self.assertRaises(deploy.TransientError):
            self.wh.query("SELECT COUNT(*) FROM t", 5)
        api.cancel_execution.assert_called_once_with("s1")

    def test_query_sdk_error_hides_text(self) -> None:
        self.client.statement_execution.execute_statement.side_effect = sdk_errors.PermissionDenied(
            LEAK
        )
        with self.assertRaises(deploy.PermanentError) as ctx:
            self.wh.query("SELECT 1", 60)
        self.assertNotIn("sentinel-9", str(ctx.exception))
        self.assertNotIn("192.0.2.7", str(ctx.exception))

    def test_list_tables_returns_names(self) -> None:
        first, second = MagicMock(), MagicMock()
        first.name, second.name = "a", "b"
        self.client.tables.list.return_value = [first, second]
        self.assertEqual(self.wh.list_tables("pharma", "commercial"), ["a", "b"])
        self.client.tables.list.assert_called_once_with("pharma", "commercial")

    def test_list_tables_error_is_classified(self) -> None:
        self.client.tables.list.side_effect = sdk_errors.PermissionDenied(LEAK)
        with self.assertRaises(deploy.PermanentError) as ctx:
            self.wh.list_tables("pharma", "commercial")
        self.assertNotIn("sentinel-9", str(ctx.exception))


class DefaultConnectTests(unittest.TestCase):
    def setUp(self) -> None:
        self.settings = deploy.resolve_settings([], BASE_ENV)

    def test_builds_client_from_profile_only(self) -> None:
        with (
            patch("databricks.sdk.WorkspaceClient") as client_cls,
            patch("truststore.inject_into_ssl") as inject,
        ):
            wh = deploy._default_connect(self.settings)
        inject.assert_called_once_with()
        client_cls.assert_called_once_with(profile="lifesciences")
        self.assertIsInstance(wh, deploy.SdkWarehouse)

    def test_client_failure_is_config_error_without_sdk_text(self) -> None:
        with (
            patch("databricks.sdk.WorkspaceClient", side_effect=ValueError(LEAK)),
            self.assertRaises(deploy.ConfigError) as ctx,
        ):
            deploy._default_connect(self.settings)
        self.assertNotIn("192.0.2.7", str(ctx.exception))
        self.assertIn("lifesciences", str(ctx.exception))

    def test_importing_deploy_does_not_import_the_sdk(self) -> None:
        code = "import sys, context_layer.commercial.deploy; sys.exit('databricks' in sys.modules)"
        result = subprocess.run([sys.executable, "-c", code], cwd=ROOT, check=False)
        self.assertEqual(result.returncode, 0)


if __name__ == "__main__":
    unittest.main()
