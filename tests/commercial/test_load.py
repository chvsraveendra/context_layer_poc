"""Tests for load.py part 1: literals, batching, table plans (DBX-02 T-04)."""

from __future__ import annotations

import copy
import dataclasses
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from context_layer.commercial import build, deploy, load, ontology, qa, workbook
from context_layer.commercial.deploy import ConfigError
from context_layer.commercial.gold_types import GOLD_TYPES
from context_layer.commercial.workbook import Sheets

from .load_fakes import FakeLoadWarehouse

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"


class SqlLiteralTests(unittest.TestCase):
    def test_null_for_every_type(self) -> None:
        for col_type in ("STRING", "BIGINT", "DOUBLE"):
            self.assertEqual(load.sql_literal(None, col_type), "NULL")

    def test_numbers(self) -> None:
        self.assertEqual(load.sql_literal(7, "BIGINT"), "7")
        self.assertEqual(load.sql_literal(7.0, "BIGINT"), "7")
        self.assertEqual(load.sql_literal(12, "DOUBLE"), "12.0")
        self.assertEqual(load.sql_literal(0.25, "DOUBLE"), "0.25")

    def test_bad_numbers_raise(self) -> None:
        with self.assertRaises(ValueError):
            load.sql_literal(7.5, "BIGINT")
        with self.assertRaises(ValueError):
            load.sql_literal(float("nan"), "DOUBLE")
        with self.assertRaises(ValueError):
            load.sql_literal("x", "BOOLEAN")

    def test_string_escaping_and_hostile_value(self) -> None:
        self.assertEqual(load.sql_literal("O'Neil", "STRING"), "'O\\'Neil'")
        self.assertEqual(load.sql_literal("a\\b", "STRING"), "'a\\\\b'")
        self.assertEqual(load.sql_literal("a\nb\rc", "STRING"), "'a\\nb\\rc'")
        hostile = "x'); DROP TABLE t; --\\"
        self.assertEqual(load.sql_literal(hostile, "STRING"), "'x\\'); DROP TABLE t; --\\\\'")

    def test_backslash_before_quote_cannot_close_literal(self) -> None:
        # value  \'  must become  \\\'  so the quote stays escaped
        self.assertEqual(load.sql_literal("\\'", "STRING"), "'\\\\\\''")

    def test_non_string_in_string_column(self) -> None:
        self.assertEqual(load.sql_literal(12, "STRING"), "'12'")


def _plan(n_rows: int) -> load.TablePlan:
    return load.TablePlan(
        table="commercial_hcp",
        columns=(("synthetic_hcp_id", "STRING"), ("n", "BIGINT")),
        rows=tuple((f"H{i}", i) for i in range(n_rows)),
    )


class InsertStatementTests(unittest.TestCase):
    def test_batch_split(self) -> None:
        for rows, expected in ((0, 0), (1, 1), (500, 1), (501, 2), (1000, 2), (1001, 3)):
            with self.subTest(rows=rows):
                self.assertEqual(len(load.insert_statements("c", "s", _plan(rows))), expected)

    def test_batch_sizes_and_order(self) -> None:
        statements = load.insert_statements("c", "s", _plan(501))
        self.assertEqual(statements[0].count("\n("), 500)  # one tuple per line
        self.assertIn("(`synthetic_hcp_id`, `n`) VALUES\n('H0', 0)", statements[0])
        self.assertIn("('H499', 499)", statements[0])
        self.assertNotIn("H500", statements[0])
        self.assertTrue(statements[1].endswith("('H500', 500)"))

    def test_target_is_quoted(self) -> None:
        sql = load.insert_statements("pharma", "commercial", _plan(1))[0]
        self.assertTrue(sql.startswith("INSERT INTO `pharma`.`commercial`.`commercial_hcp` ("))

    def test_unsafe_identifier_rejected(self) -> None:
        with self.assertRaises(ConfigError):
            load.insert_statements("c; DROP", "s", _plan(1))
        bad = load.TablePlan("t", (("a`b", "STRING"),), (("x",),))
        with self.assertRaises(ConfigError):
            load.insert_statements("c", "s", bad)

    def test_hostile_value_stays_in_one_literal(self) -> None:
        plan = load.TablePlan("t", (("v", "STRING"),), (("'); DROP TABLE t; --",),))
        sql = load.insert_statements("c", "s", plan)[0]
        self.assertTrue(sql.endswith("('\\'); DROP TABLE t; --')"))


class PlanTablesTests(unittest.TestCase):
    sheets: Sheets
    onto: ontology.Ontology
    plans: list[load.TablePlan]

    @classmethod
    def setUpClass(cls) -> None:
        cls.sheets = workbook.read_all(WORKBOOK)
        cls.onto = ontology.load(CONFIG)
        cls.plans = load.plan_tables(cls.onto, cls.sheets)

    def test_twelve_gold_tables_dims_before_facts(self) -> None:
        names = [p.table for p in self.plans]
        self.assertEqual(sorted(names), sorted(GOLD_TYPES))
        self.assertEqual(len(names), 12)
        kinds = [
            e.kind
            for p in self.plans
            for e in self.onto.entities.values()
            if e.gold_table == p.table
        ]
        self.assertEqual(kinds, sorted(kinds, key=lambda k: k == "fact"))

    def test_row_count_equals_projection(self) -> None:
        for plan in self.plans:
            entity = next(e for e in self.onto.entities.values() if e.gold_table == plan.table)
            with self.subTest(table=plan.table):
                self.assertEqual(len(plan.rows), len(build.project(entity, self.sheets).rows))

    def test_columns_are_gold_types_then_offline_targets(self) -> None:
        for plan in self.plans:
            offline = [
                (c.column, c.type) for c in self.onto.offline_columns if c.table == plan.table
            ]
            expected = [*GOLD_TYPES[plan.table].items(), *offline]
            with self.subTest(table=plan.table):
                self.assertEqual(list(plan.columns), expected)
                self.assertTrue(all(len(r) == len(plan.columns) for r in plan.rows))

    def test_project_called_through_module_attribute(self) -> None:
        with mock.patch.object(build, "project", wraps=build.project) as spy:
            load.plan_tables(self.onto, self.sheets)
        self.assertEqual(spy.call_count, 12)

    def test_unknown_table_is_config_error(self) -> None:
        with mock.patch.dict(GOLD_TYPES, clear=True), self.assertRaises(ConfigError):
            load.plan_tables(self.onto, self.sheets)


if __name__ == "__main__":
    unittest.main()


ENV = {"DATABRICKS_CONFIG_PROFILE": "p", "CONTEXT_LAYER_WAREHOUSE_ID": "w"}


def _gate(*argv: str, env: dict[str, str] | None = None) -> load.Prepared | int:
    return load.prepare(["--workbook", str(WORKBOOK), *argv], ENV if env is None else env)


class GateTests(unittest.TestCase):
    """Exit codes and zero warehouse contact before any connect (TC-03, 04, 05, 11, 30, 32)."""

    def test_exit_codes_reference_owning_modules(self) -> None:
        self.assertEqual(
            (
                load.EXIT_OK,
                load.EXIT_CONFIG,
                load.EXIT_QA,
                load.EXIT_STATEMENT,
                load.EXIT_WAREHOUSE,
            ),
            (0, 1, 2, 3, 4),
        )

    def test_real_data_passes_with_twelve_plans(self) -> None:
        prepared = _gate()
        assert isinstance(prepared, load.Prepared)
        self.assertEqual(len(prepared.plans), 12)
        self.assertNotIn("AllFacts", [p.table for p in prepared.plans])

    def test_ontology_failure_exits_like_build(self) -> None:
        report = ontology.Report(errors=("boom",), unmapped=())
        with (
            mock.patch.object(ontology, "validate", return_value=report),
            mock.patch.object(deploy, "_default_connect", side_effect=AssertionError("connected")),
        ):
            self.assertEqual(_gate(), build.EXIT_CONFIG)

    def test_each_qa_check_failure_exits_2(self) -> None:
        for check in ("Q01", "Q02", "Q03", "Q04", "Q05", "Q06", "Q07", "Q08"):
            with self.subTest(check=check):
                failure = qa.Failure(check, "Sheet", "R1", "bad")
                with (
                    mock.patch.object(qa, "run_all", return_value=[failure]),
                    self.assertLogs("context_layer.load", "ERROR") as logs,
                ):
                    self.assertEqual(_gate(), build.EXIT_QA)
                self.assertIn(check, logs.output[0])

    def test_rebate_off_by_one_cent_exits_2(self) -> None:
        sheets = copy.deepcopy(workbook.read_all(WORKBOOK))
        sheets["ESI Ascent Sample"][0]["Illustrative_Rebate_USD"] += 0.01
        with mock.patch.object(workbook, "read_all", return_value=sheets):
            self.assertEqual(_gate(), build.EXIT_QA)

    def test_settings_errors_exit_1(self) -> None:
        self.assertEqual(_gate(env={}), 1)  # no profile or warehouse id
        self.assertEqual(_gate("--catalog", "pharma; DROP TABLE x"), 1)
        self.assertEqual(_gate("--no-such-flag"), 1)
        self.assertEqual(load.prepare(["--workbook", "missing.xlsx"], ENV), 1)

    def test_malformed_offline_config_exits_1(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("entities.json", "relations.json"):
                shutil.copy(CONFIG / name, tmp)
            (Path(tmp) / "offline_columns.json").write_text("{", encoding="utf-8")
            self.assertEqual(_gate("--config", tmp), 1)

    def test_flag_beats_env_beats_default(self) -> None:
        def settings(*argv: str, env: dict[str, str]) -> deploy.Settings:
            result = _gate(*argv, env={**ENV, **env})
            assert isinstance(result, load.Prepared)
            return result.settings

        default = settings(env={})
        self.assertEqual((default.catalog, default.schema), ("pharma", "commercial"))
        via_env = settings(env={"CONTEXT_LAYER_CATALOG": "c1", "CONTEXT_LAYER_SCHEMA": "s1"})
        self.assertEqual((via_env.catalog, via_env.schema), ("c1", "s1"))
        via_flag = settings("--catalog", "c2", env={"CONTEXT_LAYER_CATALOG": "c1"})
        self.assertEqual(via_flag.catalog, "c2")

    def test_main_returns_gate_code_without_connecting(self) -> None:
        with mock.patch.object(deploy, "_default_connect", side_effect=AssertionError("connected")):
            self.assertEqual(load.main(["--workbook", "missing.xlsx"], ENV), 1)

    def test_load_has_no_own_settings_parsing(self) -> None:
        source = (ROOT / "src" / "context_layer" / "commercial" / "load.py").read_text("utf-8")
        self.assertIn("deploy.resolve_settings", source)
        self.assertNotIn("CONTEXT_LAYER_CATALOG", source)


def _onto_with(offline: ontology.OfflineColumn) -> ontology.Ontology:
    onto = ontology.load(CONFIG)
    return ontology.Ontology(onto.entities, onto.relations, (*onto.offline_columns, offline))


class OfflineValidationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.sheets = workbook.read_all(WORKBOOK)
        self.onto = ontology.load(CONFIG)

    def test_real_mapping_is_valid(self) -> None:
        self.assertEqual(
            load.validate_offline(self.onto, self.sheets, self.onto.offline_columns), []
        )

    def test_bad_entries_are_reported_by_name(self) -> None:
        good = self.onto.offline_columns[0]
        cases = {
            "type": dataclasses.replace(good, column="x_type", type="BIGINT"),
            "table": dataclasses.replace(good, column="x_table", table="commercial_hcp"),
            "join": dataclasses.replace(good, column="x_join", join_key="Nope"),
            "sheet": dataclasses.replace(good, column="x_sheet", sheet="Nope"),
            "source": dataclasses.replace(good, column="x_src", source_column="Nope"),
            "shadow": dataclasses.replace(good, column=next(iter(GOLD_TYPES[good.table]))),
            "patient": dataclasses.replace(good, column="ssn"),
            "ident": dataclasses.replace(good, column="bad name"),
        }
        for label, entry in cases.items():
            with self.subTest(label):
                errors = load.validate_offline(self.onto, self.sheets, [entry])
                self.assertTrue(errors)

    def test_invalid_mapping_exits_1(self) -> None:
        bad = dataclasses.replace(self.onto.offline_columns[0], column="x", type="BIGINT")
        with mock.patch.object(ontology, "load", return_value=_onto_with(bad)):
            self.assertEqual(_gate(), 1)

    def test_duplicate_join_key_exits_1_naming_sheet_key_value(self) -> None:
        sheets = copy.deepcopy(self.sheets)
        col = self.onto.offline_columns[0]
        sheets[col.sheet][1][col.join_key] = sheets[col.sheet][0][col.join_key]
        with (
            mock.patch.object(workbook, "read_all", return_value=sheets),
            mock.patch.object(qa, "run_all", return_value=[]),
            self.assertLogs("context_layer.load", "ERROR") as logs,
        ):
            self.assertEqual(_gate(), 1)
        text = "\n".join(logs.output)
        self.assertIn(col.sheet, text)
        self.assertIn(col.join_key, text)
        self.assertIn(str(sheets[col.sheet][0][col.join_key]), text)


def _full_tables() -> dict[str, list[str]]:
    prepared = _gate()
    assert isinstance(prepared, load.Prepared)
    return {p.table: [name for name, _ in p.columns] for p in prepared.plans}


def _run(fake: FakeLoadWarehouse, *, env: dict[str, str] | None = None) -> tuple[int, list[float]]:
    """main() with the fake warehouse; returns the exit code and the recorded backoff sleeps."""
    sleeps: list[float] = []
    argv = ["--workbook", str(WORKBOOK)]
    code = load.main(argv, ENV if env is None else env, lambda _s: fake, sleeps.append)
    return code, sleeps


class StartupAndPrecheckTests(unittest.TestCase):
    """Connect, start-up and column pre-check (TC-02, 07, 27, 28, 34; C-3)."""

    def test_complete_tables_pass_with_describe_before_any_write(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        code, _ = _run(fake)
        self.assertEqual(code, 0)
        self.assertEqual(fake.starts, 1)
        self.assertIn("`pharma`.information_schema.columns", fake.sql[0])
        self.assertIn("table_schema = 'commercial'", fake.sql[0])
        self.assertEqual(
            fake.writes(), [s for s in fake.sql[1:] if s.startswith(("TRUNCATE", "INSERT"))]
        )

    def test_startup_uses_startup_timeout_not_statement_timeout(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        env = {
            **ENV,
            "CONTEXT_LAYER_STARTUP_TIMEOUT_S": "77",
            "CONTEXT_LAYER_STATEMENT_TIMEOUT_S": "9",
        }
        _run(fake, env=env)
        self.assertEqual(fake.timeouts, [77])

    def test_startup_failure_exits_4_with_nothing_sent(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), start_errors=[deploy.StartupError("not RUNNING within 5s")] * 3
        )
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, _ = _run(fake)
        self.assertEqual(code, 4)
        self.assertEqual(fake.sql, [])
        self.assertIn("StartupError", logs.output[0])

    def test_unknown_startup_error_logs_class_only(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), start_errors=[RuntimeError("https://host.example token=abc")] * 3
        )
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, _ = _run(fake)
        self.assertEqual(code, 4)
        self.assertNotIn("host.example", "".join(logs.output))
        self.assertNotIn("token", "".join(logs.output))

    def test_missing_offline_column_exits_1_naming_it_and_writes_nothing(self) -> None:
        tables = _full_tables()
        offline = ontology.load(CONFIG).offline_columns[0]
        tables[offline.table].remove(offline.column)
        fake = FakeLoadWarehouse(tables)
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, _ = _run(fake)
        self.assertEqual(code, 1)
        self.assertEqual(fake.writes(), [])
        self.assertIn(f"{offline.table}.{offline.column}", "\n".join(logs.output))

    def test_missing_project_column_and_all_tables_reported(self) -> None:
        tables = _full_tables()
        first, second = list(tables)[:2]
        dropped = [tables[first].pop(0), tables[second].pop(0)]
        fake = FakeLoadWarehouse(tables)
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, _ = _run(fake)
        self.assertEqual(code, 1)
        text = "\n".join(logs.output)
        self.assertIn(f"{first}.{dropped[0]}", text)
        self.assertIn(f"{second}.{dropped[1]}", text)
        self.assertEqual(len(fake.sql), 1)  # one query covers every table; nothing written

    def test_describe_matches_names_case_insensitively(self) -> None:
        tables = {t: [c.upper() for c in cols] for t, cols in _full_tables().items()}
        code, _ = _run(FakeLoadWarehouse(tables))
        self.assertEqual(code, 0)

    def test_describe_failure_exits_3_class_only(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(),
            fail={"SELECT table_name": [deploy.PermanentError("statement FAILED (X)")]},
        )
        with self.assertLogs("context_layer.load", "ERROR"):
            code, _ = _run(fake)
        self.assertEqual(code, 3)
        self.assertEqual(fake.writes(), [])

    def test_transient_describe_is_retried(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), fail={"SELECT table_name": [deploy.TransientError("blip")]}
        )
        code, sleeps = _run(fake)
        self.assertEqual(code, 0)
        self.assertEqual(len(sleeps), 1)

    def test_connect_config_error_exits_1(self) -> None:
        def boom(_s: deploy.Settings) -> FakeLoadWarehouse:
            raise ConfigError("databricks-sdk is not installed")

        with self.assertLogs("context_layer.load", "ERROR"):
            self.assertEqual(load.main(["--workbook", str(WORKBOOK)], ENV, boom), 1)

    def test_default_connect_resolved_at_call_time(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        with mock.patch.object(deploy, "_default_connect", return_value=fake) as patched:
            self.assertEqual(load.main(["--workbook", str(WORKBOOK)], ENV), 0)
        patched.assert_called_once()

    def test_no_profile_in_output(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        with self.assertLogs("context_layer.load", "INFO") as logs:
            _run(fake, env={**ENV, "DATABRICKS_CONFIG_PROFILE": "sentinel-profile"})
        self.assertNotIn("sentinel-profile", "\n".join(logs.output))


def _plans() -> tuple[load.TablePlan, ...]:
    prepared = _gate()
    assert isinstance(prepared, load.Prepared)
    return prepared.plans


class RefreshTests(unittest.TestCase):
    """Full refresh, retry, reconciliation, observability (AC 1, 3, 5, 8)."""

    def test_each_table_is_truncated_then_inserted_in_plan_order(self) -> None:
        plans = _plans()
        fake = FakeLoadWarehouse(_full_tables())
        code, _ = _run(fake)
        self.assertEqual(code, 0)
        self.assertEqual(
            fake.rows, {p.table: len(p.rows) for p in plans}
        )  # counts equal the projected rows
        order = [s.split("`.`")[-1].split("`")[0] for s in fake.writes()]
        seen = list(dict.fromkeys(order))
        self.assertEqual(seen, [p.table for p in plans])
        for table in seen:
            kinds = [w.split()[0] for w in fake.writes() if f"`{table}`" in w]
            self.assertEqual(kinds[0], "TRUNCATE")
            self.assertEqual(set(kinds[1:]), {"INSERT"})

    def test_total_statements_for_the_12_table_plan_is_26(self) -> None:
        plans = _plans()
        self.assertEqual(len(plans), 12)
        self.assertTrue(all(len(p.rows) <= load.BATCH_SIZE for p in plans))  # one INSERT each
        fake = FakeLoadWarehouse(_full_tables())
        self.assertEqual(_run(fake)[0], 0)
        self.assertEqual(len(fake.sql), 1 + 12 * 2 + 1)  # columns + TRUNCATE/INSERT + counts

    def test_second_run_gives_identical_counts(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        _run(fake)
        first = dict(fake.rows)
        self.assertEqual(_run(fake)[0], 0)
        self.assertEqual(fake.rows, first)

    def test_batches_are_at_most_500_rows(self) -> None:
        plans = _plans()
        fake = FakeLoadWarehouse(_full_tables())
        _run(fake)
        inserts = [w for w in fake.writes() if w.startswith("INSERT")]
        self.assertEqual(len(inserts), sum(-(-len(p.rows) // load.BATCH_SIZE) for p in plans))
        self.assertTrue(all(w.count("\n") <= load.BATCH_SIZE for w in inserts))

    def test_transient_insert_is_retried_with_backoff(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), fail={"INSERT": [deploy.TransientError("blip")] * 2}
        )
        code, sleeps = _run(fake)
        self.assertEqual(code, 0)
        self.assertEqual(len(sleeps), 2)

    def test_exhausted_retries_stop_the_run_with_exit_3(self) -> None:
        plans = _plans()
        fake = FakeLoadWarehouse(
            _full_tables(), fail={"INSERT": [deploy.TransientError("blip")] * 3}
        )
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, sleeps = _run(fake)
        self.assertEqual(code, 3)
        self.assertEqual(len(sleeps), 2)  # 3 attempts, 2 backoffs
        self.assertEqual(sum(1 for w in fake.writes() if w.startswith("TRUNCATE")), 1)
        self.assertIn(plans[0].table, "\n".join(logs.output))

    def test_permanent_failure_is_not_retried_and_stops(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), fail={"TRUNCATE": [deploy.PermanentError("statement FAILED (X)")]}
        )
        with self.assertLogs("context_layer.load", "ERROR"):
            code, sleeps = _run(fake)
        self.assertEqual(code, 3)
        self.assertEqual(sleeps, [])
        self.assertEqual(len(fake.writes()), 1)

    def test_unknown_statement_error_logs_class_only(self) -> None:
        fake = FakeLoadWarehouse(
            _full_tables(), fail={"INSERT": [RuntimeError("https://host.example token=abc")]}
        )
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            self.assertEqual(_run(fake)[0], 3)
        text = "\n".join(logs.output)
        self.assertIn("RuntimeError", text)
        self.assertNotIn("host.example", text)
        self.assertNotIn("token", text)

    def test_count_mismatch_exits_3_and_stops(self) -> None:
        plans = _plans()
        fake = FakeLoadWarehouse(_full_tables())
        real_query = fake.query

        def short(sql: str, timeout_s: int) -> list[list[str | None]]:
            rows = real_query(sql, timeout_s)
            if "UNION ALL" not in sql:
                return rows
            return [[rows[0][0], str(int(rows[0][1] or 0) - 1)], *rows[1:]]

        fake.query = short  # type: ignore[method-assign]
        with self.assertLogs("context_layer.load", "ERROR") as logs:
            code, _ = _run(fake)
        self.assertEqual(code, 3)
        self.assertIn("reconciliation=mismatch", "\n".join(logs.output))
        self.assertIn(f"table={plans[0].table} ", "\n".join(logs.output))
        self.assertEqual(sum("reconciliation=mismatch" in m for m in logs.output), 1)

    def test_one_log_line_per_table_and_summary_without_secrets(self) -> None:
        plans = _plans()
        env = {**ENV, "DATABRICKS_CONFIG_PROFILE": "sentinel-profile"}
        with self.assertLogs("context_layer.load", "INFO") as logs:
            _run(FakeLoadWarehouse(_full_tables()), env=env)
        lines = [m for m in logs.output if "reconciliation=ok" in m]
        self.assertEqual(len(lines), len(plans))
        for plan, line in zip(plans, lines, strict=True):
            self.assertIn(f"table={plan.table} rows={len(plan.rows)}", line)
        self.assertIn(
            f"load complete tables={len(plans)} rows={sum(len(p.rows) for p in plans)}",
            logs.output[-1],
        )
        self.assertNotIn("sentinel-profile", "\n".join(logs.output))
