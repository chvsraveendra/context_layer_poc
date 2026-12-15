"""Comment warehouse steps: probes, apply loop, retry, read-back gate, log lines (CDM-01 T-03)."""

from __future__ import annotations

import unittest
from pathlib import Path

from context_layer.commercial import ontology, workbook
from context_layer.commercial.comments import (
    APPLY_BUDGET_S,
    DRAFT_PREFIX,
    SOURCE_DICTIONARY,
    SOURCE_DRAFT,
    ColumnComment,
    CommentPlan,
    alter_sql,
    apply_comments,
    build_plan,
    columns_query,
    missing_columns,
    read_back,
    read_config,
    read_stored,
    run_probes,
)
from context_layer.commercial.deploy import (
    ConfigError,
    PermanentError,
    Settings,
    TransientError,
)
from tests.commercial.comments_fakes import FakeCommentsWarehouse, VirtualClock

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"

SETTINGS = Settings(
    profile="p",
    warehouse_id="w",
    catalog="pharma",
    schema="commercial",
    startup_timeout_s=300,
    statement_timeout_s=60,
    config_dir=CONFIG,
)
MARKER = "SENTINEL-DEFINITION-TEXT"


def _no_sleep(_: float) -> None:
    return None


def _max_rng(_low: float, high: float) -> float:
    return high


def _plan(*items: ColumnComment) -> CommentPlan:
    return CommentPlan(items, (), (), (), ())


def _small() -> tuple[CommentPlan, dict[str, list[str]]]:
    plan = _plan(
        ColumnComment("t_a", "c1", f"{MARKER} one", SOURCE_DICTIONARY),
        ColumnComment("t_a", "c2", DRAFT_PREFIX + "draft two", SOURCE_DRAFT),
        ColumnComment("t_b", "c1", "three", SOURCE_DICTIONARY),
    )
    return plan, {"t_a": ["c1", "c2", "c3"], "t_b": ["c1"]}


class AlterSqlTest(unittest.TestCase):
    def test_statement_shape(self) -> None:
        sql = alter_sql("pharma", "commercial", ColumnComment("t_a", "c1", "text", SOURCE_DRAFT))
        self.assertEqual(
            sql,
            "ALTER TABLE `pharma`.`commercial`.`t_a` ALTER COLUMN `c1` COMMENT 'text'",
        )

    def test_injection_payload_stays_one_literal(self) -> None:
        payload = "x'; DROP TABLE t_a; --\\"
        sql = alter_sql("pharma", "commercial", ColumnComment("t_a", "c1", payload, SOURCE_DRAFT))
        self.assertTrue(sql.endswith("COMMENT 'x\\'; DROP TABLE t_a; --\\\\'"))

    def test_bad_identifier_is_a_config_error(self) -> None:
        with self.assertRaises(ConfigError):
            alter_sql("pharma", "commercial", ColumnComment("t`a", "c1", "x", SOURCE_DRAFT))


class ColumnsQueryTest(unittest.TestCase):
    def test_query_names_plan_tables_and_reads_stored(self) -> None:
        plan, tables = _small()
        sql = columns_query(SETTINGS, plan)
        self.assertIn("`pharma`.information_schema.columns", sql)
        self.assertIn("table_name IN ('t_a', 't_b')", sql)
        fake = FakeCommentsWarehouse(tables, {("t_a", "c1"): "old"})
        stored = read_stored(SETTINGS, plan, fake, _no_sleep)
        self.assertEqual(stored[("t_a", "c1")], "old")
        self.assertIsNone(stored[("t_a", "c2")])
        self.assertEqual(fake.timeouts, [60])

    def test_missing_columns_are_named(self) -> None:
        plan, tables = _small()
        del tables["t_a"][1]
        stored = read_stored(SETTINGS, plan, FakeCommentsWarehouse(tables), _no_sleep)
        missing = missing_columns(plan, stored)
        self.assertEqual([(c.table, c.column) for c in missing], [("t_a", "c2")])


class ProbeTest(unittest.TestCase):
    def test_one_noop_alter_per_table_resetting_the_current_comment(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, {("t_a", "c1"): "keep"})
        stored = read_stored(SETTINGS, plan, fake, _no_sleep)
        fake.sql.clear()
        with self.assertLogs("context_layer.comments", "INFO"):
            denied = run_probes(SETTINGS, plan, stored, fake, _no_sleep)
        self.assertEqual(denied, [])
        self.assertEqual(len(fake.alters()), 2)
        self.assertTrue(fake.alters()[0].endswith("`c1` COMMENT 'keep'"))
        self.assertTrue(fake.alters()[1].endswith("`c1` COMMENT ''"))  # no comment yet
        self.assertEqual(fake.comments[("t_a", "c1")], "keep")

    def test_every_denied_table_is_reported_and_all_are_probed(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, deny_tables={"t_a", "t_b"})
        stored = read_stored(SETTINGS, plan, fake, _no_sleep)
        with self.assertLogs("context_layer.comments", "ERROR"):
            denied = run_probes(SETTINGS, plan, stored, fake, _no_sleep)
        self.assertEqual(
            [(d.table, d.error) for d in denied],
            [("t_a", "PermanentError"), ("t_b", "PermanentError")],
        )
        self.assertEqual(fake.comments, {})

    def test_transient_probe_failure_is_retried(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, fail={"ALTER": [TransientError("blip")]})
        sleeps: list[float] = []
        with self.assertLogs("context_layer.comments", "INFO"):
            denied = run_probes(SETTINGS, plan, {}, fake, sleeps.append, _max_rng)
        self.assertEqual(denied, [])
        self.assertEqual(sleeps, [1.0])


class ApplyTest(unittest.TestCase):
    def test_applies_every_planned_comment_and_logs_per_table(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables)
        with self.assertLogs("context_layer.comments", "INFO") as logs:
            result = apply_comments(SETTINGS, plan, fake, _no_sleep)
        self.assertTrue(result.ok)
        self.assertEqual(result.applied, 3)
        self.assertEqual(len(fake.alters()), 3)
        self.assertEqual(set(fake.timeouts), {60})
        self.assertEqual(fake.comments[("t_a", "c2")], DRAFT_PREFIX + "draft two")
        out = "\n".join(logs.output)
        self.assertIn("table=t_a commented=2 drafted=1 failed=0", out)
        self.assertIn("table=t_b commented=1 drafted=0 failed=0", out)
        self.assertNotIn(MARKER, out)

    def test_real_plan_issues_74_statements(self) -> None:
        onto = ontology.load(CONFIG)
        plan = build_plan(onto, workbook.read_all(WORKBOOK), read_config(CONFIG))
        tables: dict[str, list[str]] = {}
        for c in plan.comments:
            tables.setdefault(c.table, []).append(c.column)
        fake = FakeCommentsWarehouse(tables)
        with self.assertLogs("context_layer.comments", "INFO"):
            result = apply_comments(SETTINGS, plan, fake, _no_sleep)
        self.assertEqual((result.applied, len(fake.alters()), len(tables)), (74, 74, 12))
        self.assertEqual(read_back(SETTINGS, plan, fake, _no_sleep), [])

    def test_stops_at_first_permanent_failure(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, deny_tables={"t_a"})
        with self.assertLogs("context_layer.comments", "ERROR") as logs:
            result = apply_comments(SETTINGS, plan, fake, _no_sleep)
        self.assertFalse(result.ok)
        self.assertEqual(result.applied, 0)
        self.assertTrue((result.failed or "").startswith("t_a.c1: PermanentError"))
        self.assertEqual(len(fake.alters()), 1)  # nothing after the failure
        self.assertIn("table=t_a commented=0 drafted=0 failed=1", logs.output[0])

    def test_transient_failure_retries_then_succeeds(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, fail={"ALTER": [TransientError("x")] * 2})
        sleeps: list[float] = []
        with self.assertLogs("context_layer.comments", "INFO"):
            result = apply_comments(SETTINGS, plan, fake, sleeps.append, _max_rng)
        self.assertTrue(result.ok)
        self.assertEqual(sleeps, [1.0, 2.0])  # bounded exponential backoff
        self.assertEqual(len(fake.alters()), 5)

    def test_exhausted_retries_fail_after_three_attempts(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, fail={"ALTER": [TransientError("x")] * 3})
        with self.assertLogs("context_layer.comments", "ERROR"):
            result = apply_comments(SETTINGS, plan, fake, _no_sleep)
        self.assertFalse(result.ok)
        self.assertEqual(len(fake.alters()), 3)
        self.assertIn("TransientError", result.failed or "")

    def test_over_budget_run_warns_and_still_completes(self) -> None:
        plan, tables = _small()
        clock = VirtualClock()
        fake = FakeCommentsWarehouse(tables, clock=clock, latency_s=60.0)
        with self.assertLogs("context_layer.comments", "WARNING") as logs:
            result = apply_comments(SETTINGS, plan, fake, _no_sleep, clock=clock)
        self.assertTrue(result.ok)
        self.assertEqual(result.elapsed_s, 180.0)
        self.assertGreater(result.elapsed_s, APPLY_BUDGET_S)
        self.assertTrue(any("exceeded budget" in line for line in logs.output))

    def test_within_budget_run_does_not_warn(self) -> None:
        plan, tables = _small()
        clock = VirtualClock()
        fake = FakeCommentsWarehouse(tables, clock=clock, latency_s=1.0)
        with self.assertLogs("context_layer.comments", "INFO") as logs:
            apply_comments(SETTINGS, plan, fake, _no_sleep, clock=clock)
        self.assertFalse(any("exceeded budget" in line for line in logs.output))


class ReadBackTest(unittest.TestCase):
    def _apply(self, plan: CommentPlan, fake: FakeCommentsWarehouse) -> None:
        with self.assertLogs("context_layer.comments", "INFO"):
            apply_comments(SETTINGS, plan, fake, _no_sleep)

    def test_passes_when_every_comment_is_stored(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables)
        self._apply(plan, fake)
        self.assertEqual(read_back(SETTINGS, plan, fake, _no_sleep), [])

    def test_mismatch_is_named_with_expected_and_stored(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, dropped={("t_b", "c1")})
        self._apply(plan, fake)
        found = read_back(SETTINGS, plan, fake, _no_sleep)
        self.assertEqual(
            [(m.table, m.column, m.expected, m.stored) for m in found],
            [("t_b", "c1", "three", None)],
        )

    def test_draft_marker_on_a_dictionary_comment_fails_the_gate(self) -> None:
        plan = _plan(ColumnComment("t_a", "c1", DRAFT_PREFIX + "x", SOURCE_DICTIONARY))
        fake = FakeCommentsWarehouse({"t_a": ["c1"]})
        self._apply(plan, fake)
        self.assertEqual(len(read_back(SETTINGS, plan, fake, _no_sleep)), 1)

    def test_draft_marker_on_a_draft_comment_passes(self) -> None:
        plan = _plan(ColumnComment("t_a", "c1", DRAFT_PREFIX + "x", SOURCE_DRAFT))
        fake = FakeCommentsWarehouse({"t_a": ["c1"]})
        self._apply(plan, fake)
        self.assertEqual(read_back(SETTINGS, plan, fake, _no_sleep), [])

    def test_query_failure_propagates(self) -> None:
        plan, tables = _small()
        fake = FakeCommentsWarehouse(tables, fail={"SELECT": [PermanentError("nope")]})
        with self.assertRaises(PermanentError):
            read_back(SETTINGS, plan, fake, _no_sleep)


if __name__ == "__main__":
    unittest.main()
