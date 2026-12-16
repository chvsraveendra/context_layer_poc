"""Performance budget for the page generator (CDM-03 T-06, TC-31).

One full run of main() on the real workbook into a temp directory. Not CI-gating: it skips when
the workbook file is absent.
"""

from __future__ import annotations

import contextlib
import io
import tempfile
import time
import unittest
from pathlib import Path

from context_layer.commercial import pages

ROOT = Path(__file__).resolve().parents[2]
WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
BUDGET_SECONDS = 10


class PagesPerfTest(unittest.TestCase):
    def test_full_run_on_real_workbook_under_budget(self) -> None:
        if not WORKBOOK.is_file():
            self.skipTest(f"real workbook not present: {WORKBOOK.name}")
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            start = time.perf_counter()
            with contextlib.redirect_stdout(io.StringIO()):
                code = pages.main(["--workbook", str(WORKBOOK)], out_dir=out_dir)
            elapsed = time.perf_counter() - start
            written = sorted(p.name for p in out_dir.glob("*.json"))
        self.assertEqual(code, pages.EXIT_OK)
        self.assertEqual(len(written), pages.EXPECTED_PAGES)
        self.assertLess(elapsed, BUDGET_SECONDS, f"run took {elapsed:.2f}s")


if __name__ == "__main__":
    unittest.main()
