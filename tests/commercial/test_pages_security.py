"""Security tests for the page generator: path traversal and log hygiene (CDM-03 T-06).

Covers TC-29 and TC-30 against real tmp files; the workbook sheets are in-memory fakes.
"""

from __future__ import annotations

import contextlib
import io
import logging
import tempfile
import unittest
from collections.abc import Mapping
from pathlib import Path

from context_layer.commercial import pages
from context_layer.commercial.qa import PATIENT_COLUMNS
from context_layer.commercial.workbook import Row
from tests.commercial.pages_fakes import fake_definition, make_row, make_sheet

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
TRAVERSAL_IDS = [
    "../R01",
    "R01/../../x",
    "..\\R02",
    "R01.json",
    "R0\u0000",
    "C:\\temp\\R03",
    "R13/../R01",
    "/etc/R04",
    "R01\\..",
    "R01\n",
]
CELL_VALUES = ("CELLVAL-ALPHA-9f3a", "CELLVAL-BETA-71c2", "CELLVAL-GAMMA-d04e")
# Built by concatenation so this file does not itself contain the literals.
CREDENTIAL_PATTERNS = ("password" + "=", "token" + "=", "AK" + "IA", "BEGIN " + "PRIVATE KEY")


def _tree(root: Path) -> dict[str, bytes | None]:
    """Every path under `root` (relative) to its bytes, or None for a directory."""
    return {
        p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None)
        for p in sorted(root.rglob("*"))
    }


class _Records(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.messages: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.messages.append(record.getMessage())


class SecurityCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.pages_dir = self.root / "pages"
        self.pages_dir.mkdir()
        (self.root / "sibling").mkdir()
        self.workbook = self.root / "wb.xlsx"
        self.workbook.write_bytes(b"placeholder")
        self.definition = fake_definition(self.root)

    def run_main(self, rows: list[Row], out_dir: Path | None = None) -> tuple[int, list[str], str]:
        """Run main(); returns (exit code, captured log messages, captured stdout)."""

        def read_sheets(_: Path) -> Mapping[str, list[Row]]:
            return {pages.SHEET_NAME: rows}

        records = _Records()
        pages.log.addHandler(records)
        self.addCleanup(pages.log.removeHandler, records)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            code = pages.main(
                ["--workbook", str(self.workbook)],
                out_dir=out_dir or self.pages_dir,
                definition_path=self.definition,
                config_dir=CONFIG,
                read_sheets=read_sheets,
            )
        return code, records.messages, out.getvalue()


class PathTraversalTest(SecurityCase):
    """TC-29: traversal ids are rejected by the ID pattern before any path is built."""

    def test_traversal_ids_rejected_and_no_file_created(self) -> None:
        for bad_id in TRAVERSAL_IDS:
            with self.subTest(page_id=bad_id):
                before = _tree(self.root)
                rows = [*make_sheet(1, 12), make_row(bad_id)]
                code, _, _ = self.run_main(rows)
                self.assertEqual(code, pages.EXIT_CONFIG)
                self.assertEqual(_tree(self.root), before)

    def test_page_id_pattern_rejects_traversal_ids(self) -> None:
        for bad_id in TRAVERSAL_IDS:
            with self.subTest(page_id=bad_id):
                self.assertIsNone(pages.ID_PATTERN.fullmatch(bad_id))
                self.assertIsNone(pages.PAGE_ID_PATTERN.fullmatch(bad_id))

    def test_only_expected_files_written_on_valid_run(self) -> None:
        code, _, _ = self.run_main(make_sheet(1, 12))
        self.assertEqual(code, pages.EXIT_OK)
        after = _tree(self.root)
        written = {k for k in after if k.startswith("pages/")}
        self.assertEqual(written, {f"pages/R{n:02d}.json" for n in range(1, 13)})
        self.assertEqual(set(after) - written, {"pages", "sibling", "wb.xlsx", "definition.json"})


class LogHygieneTest(SecurityCase):
    """TC-30: no credential literal, patient column name or cell value in logs or output."""

    def _rows(self, **overrides: str) -> list[Row]:
        rows = make_sheet(1, 12)
        rows[0] = make_row(
            1,
            **{
                pages.COL_AREA: CELL_VALUES[0],
                pages.COL_RULE: CELL_VALUES[1],
                pages.COL_RATIONALE: CELL_VALUES[2],
            },
        )
        rows[1] = make_row(2, **overrides)
        return rows

    def _assert_clean(self, messages: list[str], stdout: str) -> None:
        text = "\n".join(messages) + "\n" + stdout
        for cell in CELL_VALUES:
            self.assertNotIn(cell, text)
        for pattern in CREDENTIAL_PATTERNS:
            self.assertNotIn(pattern.lower(), text.lower())
        for column in PATIENT_COLUMNS:
            self.assertNotIn(column, text.lower())

    def test_successful_run_logs_no_cell_values(self) -> None:
        code, messages, stdout = self.run_main(self._rows())
        self.assertEqual(code, pages.EXIT_OK)
        self.assertIn("written: 12", stdout)
        self._assert_clean(messages, stdout)

    def test_validation_failure_logs_no_cell_values(self) -> None:
        for override in (
            {pages.COL_ID: CELL_VALUES[0]},
            {pages.COL_RATIONALE: "   "},
        ):
            with self.subTest(override=list(override)):
                code, messages, stdout = self.run_main(self._rows(**override))
                self.assertEqual(code, pages.EXIT_CONFIG)
                self.assertTrue(messages)
                self._assert_clean(messages, stdout)

    def test_existing_page_failure_logs_no_file_content(self) -> None:
        (self.pages_dir / "R05.json").write_text(CELL_VALUES[0] + " {not json", encoding="utf-8")
        code, messages, stdout = self.run_main(self._rows())
        self.assertEqual(code, pages.EXIT_CONFIG)
        self._assert_clean(messages, stdout)

    def test_write_failure_logs_no_cell_values(self) -> None:
        blocker = self.root / "not-a-dir"
        blocker.write_text("x", encoding="utf-8")
        code, messages, stdout = self.run_main(self._rows(), out_dir=blocker / "pages")
        self.assertEqual(code, pages.EXIT_WRITE)
        self.assertTrue(messages)
        self._assert_clean(messages, stdout)

    def test_pages_source_has_no_credential_or_patient_names(self) -> None:
        source = (ROOT / "src" / "context_layer" / "commercial" / "pages.py").read_text(
            encoding="utf-8"
        )
        lowered = source.lower()
        for pattern in CREDENTIAL_PATTERNS:
            self.assertNotIn(pattern.lower(), lowered)
        for column in PATIENT_COLUMNS:
            self.assertNotIn(column, lowered)

    def test_page_keys_are_the_ten_contract_keys(self) -> None:
        page = pages.build_page(make_row(1), "Commercial")
        self.assertEqual(
            set(page),
            {
                "schema_version",
                "page_id",
                "rule_id",
                "area",
                "rule",
                "rationale",
                "applies_to",
                "domain",
                "status",
                "certification",
            },
        )
        self.assertFalse({k.lower() for k in page} & PATIENT_COLUMNS)


if __name__ == "__main__":
    unittest.main()
