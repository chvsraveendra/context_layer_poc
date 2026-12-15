"""Offline-column tests for load.py part 1: attach, NULL on no match, uniqueness (DBX-02 T-04)."""

from __future__ import annotations

import copy
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from context_layer.commercial import load, ontology, qa, workbook
from context_layer.commercial.ontology import Entity, OfflineColumn, Ontology
from tests.commercial.load_fakes import FakeLoadWarehouse

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"

SHEET = "Feed"
FACT = Entity(
    name="Fact",
    kind="fact",
    gold_table="commercial_rx_fact",
    key="Record_ID",
    grain=None,
    sources=(
        "Feed.Record_ID",
        "Feed.Product_ID",
        "Feed.Territory_ID",
        "Feed.Synthetic_HCP_ID",
        "Feed.Report_Month",
        "Feed.Channel_Scope",
        "Feed.Metric_Basis",
        "Feed.Feed_Archetype",
    ),
    measures=(("nrx_est", "Feed.NRx_Est"), ("trx_est", "Feed.TRx_Est")),
)
BRAND = OfflineColumn(
    SHEET, "Brand_Name", "commercial_rx_fact", "brand_name", "STRING", "Record_ID"
)


def _row(record_id: str, brand: object) -> dict[str, Any]:
    return {
        "Record_ID": record_id,
        "Product_ID": "P1",
        "Territory_ID": "T1",
        "Synthetic_HCP_ID": "H1",
        "Report_Month": "2025-01",
        "Channel_Scope": "retail",
        "Metric_Basis": "est",
        "Feed_Archetype": "iqvia",
        "NRx_Est": 1,
        "TRx_Est": 2,
        "Brand_Name": brand,
    }


def _onto(*offline: OfflineColumn) -> Ontology:
    return Ontology(entities={"Fact": FACT}, relations=(), offline_columns=offline)


def _attached(sheets: dict[str, list[dict[str, Any]]], onto: Ontology) -> dict[str, Any]:
    """{record_id: brand_name} for the single synthetic fact table."""
    (plan,) = load.plan_tables(onto, sheets)
    names = [n for n, _ in plan.columns]
    return {str(r[names.index("record_id")]): r[names.index("brand_name")] for r in plan.rows}


class AttachTests(unittest.TestCase):
    def test_value_attached_by_key(self) -> None:
        sheets = {SHEET: [_row("R1", "Alpha"), _row("R2", "Beta")]}
        self.assertEqual(_attached(sheets, _onto(BRAND)), {"R1": "Alpha", "R2": "Beta"})

    def test_cell_rendered_with_str(self) -> None:
        sheets = {SHEET: [_row("R1", 12.5), _row("R2", 3)]}
        self.assertEqual(_attached(sheets, _onto(BRAND)), {"R1": "12.5", "R2": "3"})

    def test_empty_cell_is_null(self) -> None:
        self.assertEqual(_attached({SHEET: [_row("R1", None)]}, _onto(BRAND)), {"R1": None})

    def test_row_from_other_sheet_gets_null(self) -> None:
        other = OfflineColumn(
            "Other", "Brand_Name", "commercial_rx_fact", "brand_name", "STRING", "Record_ID"
        )
        sheets = {SHEET: [_row("R1", "Alpha")], "Other": [_row("R1", "Zed")]}
        self.assertEqual(_attached(sheets, _onto(other)), {"R1": None})

    def test_no_match_keeps_row_with_null(self) -> None:
        # TC-19: the offline lookup lacks R2's key; the gold row is kept with NULL
        sheets = {SHEET: [_row("R1", "Alpha"), _row("R2", "Beta")]}
        lookup = {(SHEET, "Record_ID"): {"R1": _row("R1", "Alpha")}}
        with mock.patch.object(load, "_offline_index", return_value=lookup):
            self.assertEqual(_attached(sheets, _onto(BRAND)), {"R1": "Alpha", "R2": None})

    def test_no_offline_columns_changes_nothing(self) -> None:
        (plan,) = load.plan_tables(_onto(), {SHEET: [_row("R1", "Alpha")]})
        self.assertNotIn("brand_name", [n for n, _ in plan.columns])


class DuplicateKeyTests(unittest.TestCase):
    def test_duplicate_reported_with_sheet_key_and_value(self) -> None:
        sheets = {SHEET: [_row("R1", "A"), _row("R1", "B"), _row("R2", "C")]}
        self.assertEqual(load.duplicate_keys(sheets, [BRAND]), [(SHEET, "Record_ID", "R1")])

    def test_unique_keys_clean(self) -> None:
        sheets = {SHEET: [_row("R1", "A"), _row("R2", "A")]}
        self.assertEqual(load.duplicate_keys(sheets, [BRAND]), [])

    def test_one_check_per_sheet_key_pair(self) -> None:
        second = OfflineColumn(
            SHEET, "Product_ID", "commercial_rx_fact", "p", "STRING", "Record_ID"
        )
        sheets = {SHEET: [_row("R1", "A"), _row("R1", "B")]}
        self.assertEqual(len(load.duplicate_keys(sheets, [BRAND, second])), 1)


class UnmappedTests(unittest.TestCase):
    def test_offline_sources_are_not_reported(self) -> None:
        unmapped = (f"{SHEET}.Brand_Name", f"{SHEET}.Extra_Metric")
        self.assertEqual(load.unmapped_columns(unmapped, [BRAND]), [f"{SHEET}.Extra_Metric"])


class RealWorkbookTests(unittest.TestCase):
    sheets: dict[str, list[dict[str, Any]]]
    onto: Ontology

    @classmethod
    def setUpClass(cls) -> None:
        cls.sheets = workbook.read_all(WORKBOOK)
        cls.onto = ontology.load(CONFIG)

    def test_real_sheets_have_unique_join_keys(self) -> None:  # TC-26, read-only
        self.assertEqual(load.duplicate_keys(self.sheets, self.onto.offline_columns), [])
        for col in self.onto.offline_columns:
            keys = [r[col.join_key] for r in self.sheets[col.sheet]]
            self.assertNotIn(None, keys)

    def test_real_offline_values_match_workbook_per_key(self) -> None:  # TC-14..17
        plans = {p.table: p for p in load.plan_tables(self.onto, self.sheets)}
        for col in self.onto.offline_columns:
            plan = plans[col.table]
            names = [n for n, _ in plan.columns]
            source = {str(r[col.join_key]): r[col.source_column] for r in self.sheets[col.sheet]}
            for row in plan.rows:
                key = row[names.index(col.join_key.lower())]
                expected = source.get(str(key))
                actual = row[names.index(col.column)]
                with self.subTest(column=f"{col.table}.{col.column}", key=key):
                    self.assertEqual(actual, None if expected is None else str(expected))

    def test_real_unmapped_columns_exclude_offline_sources(self) -> None:
        report = ontology.validate(self.onto, self.sheets)
        remaining = load.unmapped_columns(report.unmapped, self.onto.offline_columns)
        for col in self.onto.offline_columns:
            self.assertNotIn(f"{col.sheet}.{col.source_column}", remaining)


ENV = {"DATABRICKS_CONFIG_PROFILE": "p", "CONTEXT_LAYER_WAREHOUSE_ID": "w"}
CLAIMS = "Optum Claims Sample"


def _main(sheets: dict[str, list[dict[str, Any]]], fake: FakeLoadWarehouse) -> int:
    """load.main over altered in-memory sheets (the temp-workbook cases) and the fake."""
    argv = ["--workbook", str(WORKBOOK)]
    with (
        mock.patch.object(workbook, "read_all", return_value=sheets),
        mock.patch.object(qa, "run_all", return_value=[]),
    ):
        return load.main(argv, ENV, lambda _s: fake, lambda _d: None)


def _fake_for(onto: Ontology, sheets: dict[str, list[dict[str, Any]]]) -> FakeLoadWarehouse:
    return FakeLoadWarehouse(
        {p.table: [n for n, _ in p.columns] for p in load.plan_tables(onto, sheets)}
    )


class OfflineLoadIntegrationTests(unittest.TestCase):
    sheets: dict[str, list[dict[str, Any]]]
    onto: Ontology

    @classmethod
    def setUpClass(cls) -> None:
        cls.sheets = workbook.read_all(WORKBOOK)
        cls.onto = ontology.load(CONFIG)

    def test_unmapped_column_logged_not_inserted(self) -> None:  # TC-18
        sheets = copy.deepcopy(self.sheets)
        for row in sheets[CLAIMS]:
            row["Extra_Metric"] = 1
        fake = _fake_for(self.onto, self.sheets)
        with self.assertLogs("context_layer.load", "INFO") as logs:
            self.assertEqual(_main(sheets, fake), 0)
        self.assertTrue(any(f"{CLAIMS}.Extra_Metric" in line for line in logs.output))
        inserts = [s for s in fake.sql if s.startswith("INSERT")]
        self.assertTrue(inserts)
        self.assertFalse(any("extra_metric" in s.lower() for s in inserts))

    def test_unmatched_key_loads_row_with_null_offline_values(self) -> None:  # TC-19
        col = next(c for c in self.onto.offline_columns if c.table == "commercial_claims_fact")
        full = {p.table: p for p in load.plan_tables(self.onto, self.sheets)}
        lookup = {
            (c.sheet, c.join_key): {str(r[c.join_key]): r for r in self.sheets[c.sheet][1:]}
            for c in self.onto.offline_columns
        }
        with mock.patch.object(load, "_offline_index", return_value=lookup):
            plan = {p.table: p for p in load.plan_tables(self.onto, self.sheets)}[col.table]
        names = [n for n, _ in plan.columns]
        self.assertEqual(len(plan.rows), len(full[col.table].rows))
        offline = [c.column for c in self.onto.offline_columns if c.table == col.table]
        self.assertEqual(len(offline), 4)
        self.assertEqual([plan.rows[0][names.index(c)] for c in offline], [None] * 4)

    def test_load_completes_with_real_workbook_and_row_counts(self) -> None:  # TC-14..17
        fake = _fake_for(self.onto, self.sheets)
        self.assertEqual(_main(self.sheets, fake), 0)
        plans = load.plan_tables(self.onto, self.sheets)
        self.assertEqual(fake.rows, {p.table: len(p.rows) for p in plans})

    def test_duplicate_join_key_fails_closed_per_sheet(self) -> None:  # TC-22..25
        for sheet in sorted({c.sheet for c in self.onto.offline_columns}):
            key_col = next(c.join_key for c in self.onto.offline_columns if c.sheet == sheet)
            with self.subTest(sheet=sheet):
                sheets = copy.deepcopy(self.sheets)
                sheets[sheet][1][key_col] = sheets[sheet][0][key_col]
                fake = _fake_for(self.onto, self.sheets)
                with self.assertLogs("context_layer.load", "ERROR") as logs:
                    self.assertEqual(_main(sheets, fake), 1)
                text = "\n".join(logs.output)
                self.assertIn(sheet, text)
                self.assertIn(key_col, text)
                self.assertIn(str(sheets[sheet][0][key_col]), text)
                self.assertEqual(fake.sql, [])


if __name__ == "__main__":
    unittest.main()
