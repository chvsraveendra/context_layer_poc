"""The local batch build writes gold tables only when config and QA both pass."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path

import openpyxl

from context_layer.commercial import build

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG = ROOT / "ontology" / "commercial"


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class BuildTest(unittest.TestCase):
    def test_build_writes_gold_tables_with_expected_row_counts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            self.assertEqual(build.build(WORKBOOK, CONFIG, out), build.EXIT_OK)
            gold = out / "gold"
            self.assertEqual(len(_rows(gold / "commercial_rx_fact.csv")), 100)
            self.assertEqual(len(_rows(gold / "commercial_rebate_fact.csv")), 80)
            self.assertEqual(len(_rows(gold / "commercial_claims_fact.csv")), 100)
            self.assertEqual(len(_rows(gold / "commercial_coverage_fact.csv")), 100)
            self.assertEqual(len(_rows(gold / "commercial_utilization_fact.csv")), 100)
            self.assertEqual(len(_rows(gold / "commercial_product.csv")), 5)
            self.assertEqual(len(_rows(gold / "commercial_plan.csv")), 4)
            self.assertEqual(len(_rows(gold / "commercial_formulary.csv")), 4)
            summary = json.loads((out / "build_report.json").read_text(encoding="utf-8"))
            self.assertEqual(summary["qa_failures"], 0)

    def test_facts_keep_provenance_and_dimensions_do_not(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            build.build(WORKBOOK, CONFIG, out)
            rx = _rows(out / "gold" / "commercial_rx_fact.csv")
            product = _rows(out / "gold" / "commercial_product.csv")
            self.assertEqual(rx[0]["source_sheet"], "IQVIA Rx Sample")
            self.assertNotIn("source_sheet", product[0])

    def test_qa_failure_exits_with_gate_code_and_writes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bad = tmp_path / "bad.xlsx"
            wb = openpyxl.load_workbook(WORKBOOK)
            ws = wb["Optum Claims Sample"]
            header = [cell.value for cell in ws[1]]
            col = header.index("Paid_Claims") + 1
            current = ws.cell(row=2, column=col).value
            assert isinstance(current, int)
            ws.cell(row=2, column=col, value=current + 1)  # breaks Q02
            wb.save(bad)

            out = tmp_path / "out"
            self.assertEqual(build.build(bad, CONFIG, out), build.EXIT_QA)
            self.assertFalse((out / "gold").exists())
            self.assertFalse((out / "build_report.json").exists())


if __name__ == "__main__":
    unittest.main()
