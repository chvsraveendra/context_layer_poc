"""TC-21: apply time fits the 120 s budget on a virtual clock (CDM-01 NFR performance).

Latencies come from SPIKE.md: 1.16 s per statement (SDK mean), 4.4 s warehouse cold start.
No real sleeps and no live calls: the fake warehouse advances an injected clock per call.
"""

from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from context_layer.commercial.comments import (
    APPLY_BUDGET_S,
    SOURCE_DICTIONARY,
    ColumnComment,
    CommentPlan,
    apply_comments,
    main,
    run_probes,
)
from context_layer.commercial.deploy import EXIT_OK, Settings
from tests.commercial.comments_fakes import FakeCommentsWarehouse, VirtualClock

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"

STATEMENT_S = 1.16
COLD_START_S = 4.4
TABLES = 12
COLUMNS = 74

SETTINGS = Settings(
    profile="p",
    warehouse_id="w",
    catalog="pharma",
    schema="commercial",
    startup_timeout_s=300,
    statement_timeout_s=60,
    config_dir=CONFIG,
)


def _no_sleep(_: float) -> None:
    return None


def _max_rng(_low: float, high: float) -> float:
    return high


def _shape() -> dict[str, list[str]]:
    """12 tables, 74 columns: ten tables of 6 and two of 7."""
    sizes = [7, 7] + [6] * 10
    return {f"t{i:02d}": [f"c{j}" for j in range(n)] for i, n in enumerate(sizes)}


def _plan(tables: dict[str, list[str]]) -> CommentPlan:
    comments = tuple(
        ColumnComment(t, c, f"definition {t}.{c}", SOURCE_DICTIONARY)
        for t, columns in tables.items()
        for c in columns
    )
    return CommentPlan(comments, (), (), (), ())


class _ColdStart(FakeCommentsWarehouse):
    def ensure_running(self, timeout_s: int) -> None:
        self.clock.advance(COLD_START_S)


class TestCommentsPerformance(unittest.TestCase):
    def test_shape_is_74_columns_over_12_tables(self) -> None:
        tables = _shape()
        self.assertEqual(len(tables), TABLES)
        self.assertEqual(sum(len(c) for c in tables.values()), COLUMNS)

    def test_apply_alone_within_budget_on_virtual_clock(self) -> None:
        tables = _shape()
        clock = VirtualClock()
        warehouse = FakeCommentsWarehouse(tables, clock=clock, latency_s=STATEMENT_S)
        result = apply_comments(SETTINGS, _plan(tables), warehouse, _no_sleep, _max_rng, clock)
        self.assertTrue(result.ok)
        self.assertEqual(result.applied, COLUMNS)
        self.assertEqual(len(warehouse.alters()), COLUMNS)
        self.assertAlmostEqual(result.elapsed_s, COLUMNS * STATEMENT_S, places=6)
        self.assertLessEqual(result.elapsed_s, APPLY_BUDGET_S)

    def test_probes_issue_one_alter_per_table_without_retries(self) -> None:
        tables = _shape()
        warehouse = FakeCommentsWarehouse(tables, latency_s=STATEMENT_S)
        denied = run_probes(SETTINGS, _plan(tables), {}, warehouse, _no_sleep, _max_rng)
        self.assertEqual(denied, [])
        self.assertEqual(len(warehouse.alters()), TABLES)

    def test_full_run_statement_count_and_budget(self) -> None:
        """Cold start + column check + 12 probes + 74 applies + read-back, no retries."""
        tables = _shape()
        clock = VirtualClock()
        warehouse = _ColdStart(tables, clock=clock, latency_s=STATEMENT_S)
        plan = _plan(tables)
        # main() builds its plan from the workbook, so drive its steps in the same order.
        from context_layer.commercial.comments import (
            missing_columns,
            read_back,
            read_stored,
        )

        warehouse.ensure_running(SETTINGS.startup_timeout_s)
        stored = read_stored(SETTINGS, plan, warehouse, _no_sleep, _max_rng)
        self.assertEqual(missing_columns(plan, stored), [])
        self.assertEqual(run_probes(SETTINGS, plan, stored, warehouse, _no_sleep, _max_rng), [])
        result = apply_comments(SETTINGS, plan, warehouse, _no_sleep, _max_rng, clock)
        self.assertTrue(result.ok)
        self.assertEqual(read_back(SETTINGS, plan, warehouse, _no_sleep, _max_rng), [])

        self.assertEqual(len(warehouse.alters()), TABLES + COLUMNS)  # 12 probes + 74 applies
        self.assertEqual(len(warehouse.sql), 2 + TABLES + COLUMNS)  # + 2 information_schema reads
        self.assertAlmostEqual(
            clock.now, COLD_START_S + (2 + TABLES + COLUMNS) * STATEMENT_S, places=6
        )
        self.assertLessEqual(clock.now, APPLY_BUDGET_S)

    @unittest.skipUnless(WORKBOOK.is_file(), "synthetic workbook not present")
    def test_main_on_real_plan_within_budget(self) -> None:
        tables: dict[str, list[str]] = {}
        clock = VirtualClock()
        warehouse = _ColdStart(tables, clock=clock, latency_s=STATEMENT_S)

        from context_layer.commercial import ontology, workbook
        from context_layer.commercial.comments import build_plan, read_config

        onto = ontology.load(CONFIG)
        plan = build_plan(onto, workbook.read_all(WORKBOOK), read_config(CONFIG))
        self.assertTrue(plan.ok)
        for c in plan.comments:
            tables.setdefault(c.table, []).append(c.column)
        self.assertEqual(len(plan.comments), COLUMNS)
        self.assertEqual(len(tables), TABLES)

        argv = [
            "--workbook",
            str(WORKBOOK),
            "--profile",
            "p",
            "--warehouse-id",
            "w",
            "--config",
            str(CONFIG),
        ]
        with redirect_stdout(io.StringIO()):
            code = main(
                argv,
                env={},
                connect=lambda _settings: warehouse,
                sleep=_no_sleep,
                rng=_max_rng,
                clock=clock,
            )
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(len(warehouse.alters()), TABLES + COLUMNS)
        self.assertLessEqual(clock.now, APPLY_BUDGET_S)


if __name__ == "__main__":
    unittest.main()
