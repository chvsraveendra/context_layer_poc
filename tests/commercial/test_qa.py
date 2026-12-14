"""Q01-Q08 pass on the synthetic workbook and fail on seeded bad rows."""

from __future__ import annotations

import copy
import unittest
from pathlib import Path

from context_layer.commercial import qa, workbook
from context_layer.commercial.workbook import Row, Sheets

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"


class QaOnWorkbookTest(unittest.TestCase):
    def test_all_checks_pass_on_synthetic_data(self) -> None:
        failures = qa.run_all(workbook.read_all(WORKBOOK))
        self.assertEqual(
            failures, [], "\n".join(f"{f.check} {f.sheet} {f.row}: {f.detail}" for f in failures)
        )


class QaSeededFailuresTest(unittest.TestCase):
    base: Sheets

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = workbook.read_all(WORKBOOK)

    def _sheets(self) -> dict[str, list[Row]]:
        return copy.deepcopy(dict(self.base))

    def test_q01_trx_below_nrx(self) -> None:
        s = self._sheets()
        s["IQVIA Rx Sample"][0]["TRx_Est"] = 0
        s["IQVIA Rx Sample"][0]["NRx_Est"] = 5
        self.assertEqual([f.check for f in qa.q01_trx_ge_nrx(s)], ["Q01"])

    def test_q02_claims_unbalanced(self) -> None:
        s = self._sheets()
        s["Optum Claims Sample"][0]["Paid_Claims"] += 1
        self.assertEqual([f.check for f in qa.q02_claims_balance(s)], ["Q02"])

    def test_q03_paid_rate_out_of_range(self) -> None:
        s = self._sheets()
        s["Optum Claims Sample"][0]["Paid_Rate"] = 1.5
        self.assertEqual([f.check for f in qa.q03_paid_rate_bounds(s)], ["Q03"])

    def test_q04_rebate_mismatch(self) -> None:
        s = self._sheets()
        s["ESI Ascent Sample"][0]["Illustrative_Rebate_USD"] += 100
        self.assertEqual([f.check for f in qa.q04_rebate_arithmetic(s)], ["Q04"])

    def test_q05_unknown_product(self) -> None:
        s = self._sheets()
        s["Caremark Sample"][0]["Product_ID"] = "PRD999"
        self.assertEqual([f.check for f in qa.q05_product_fk(s)], ["Q05"])

    def test_q06_unknown_plan(self) -> None:
        s = self._sheets()
        s["Optum Claims Sample"][0]["Plan_ID"] = "PL999"
        self.assertEqual([f.check for f in qa.q06_plan_fk(s)], ["Q06"])

    def test_q07_tier_out_of_range(self) -> None:
        s = self._sheets()
        s["Caremark Sample"][0]["Formulary_Tier"] = 5
        self.assertEqual([f.check for f in qa.q07_tier_range(s)], ["Q07"])

    def test_q08_patient_column_detected(self) -> None:
        s = self._sheets()
        for row in s["Caremark Sample"]:
            row["patient_id"] = None
        self.assertEqual({f.check for f in qa.q08_no_patient_columns(s)}, {"Q08"})


if __name__ == "__main__":
    unittest.main()
