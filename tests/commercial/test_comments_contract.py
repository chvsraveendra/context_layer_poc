"""Contract tests for the comment apply, TC-24 and TC-25 (CDM-01 T-07)."""

from __future__ import annotations

import contextlib
import io
import re
import unittest
from pathlib import Path

from context_layer.commercial import comments, deploy, load, qa
from tests.commercial.load_fakes import FakeLoadWarehouse
from tests.commercial.test_comments import WORKBOOK

ROOT = Path(__file__).resolve().parents[2]
README = ROOT / "README.md"
LOAD_SOURCE = ROOT / "src" / "context_layer" / "commercial" / "load.py"
COMMENTS_SOURCE = ROOT / "src" / "context_layer" / "commercial" / "comments.py"
LOAD_ARGV = ["--profile", "p", "--warehouse-id", "w", "--workbook", str(WORKBOOK)]
SECTION = re.compile(r"^## Apply column comments\s*$(.*?)(?=^## |\Z)", re.MULTILINE | re.DOTALL)


class SeamReuseTest(unittest.TestCase):
    """TC-24: ALTERs live only in comments.py; the DBX-01/02 seam is imported, not copied."""

    def test_tc24_load_emits_only_truncate_and_insert(self) -> None:
        self.assertNotRegex(LOAD_SOURCE.read_text(encoding="utf-8"), r"\bALTER\b")
        tables = {t: [c for c, _ in cols] for t, cols in self._load_columns().items()}
        fake = FakeLoadWarehouse(tables)
        with contextlib.redirect_stdout(io.StringIO()):
            code = load.main(LOAD_ARGV, {}, lambda _s: fake, lambda _d: None)
        self.assertEqual(code, 0)
        writes = {s.split()[0] for s in fake.sql if not s.startswith("SELECT")}
        self.assertEqual(writes, {"TRUNCATE", "INSERT"})

    @staticmethod
    def _load_columns() -> dict[str, tuple[tuple[str, str], ...]]:
        prepared = load.prepare(LOAD_ARGV, {})
        assert isinstance(prepared, load.Prepared)
        return {p.table: p.columns for p in prepared.plans}

    def test_tc24_imported_names_are_the_same_objects(self) -> None:
        self.assertIs(vars(comments)["with_retry"], deploy.with_retry)
        self.assertIs(vars(comments)["validate_identifier"], deploy.validate_identifier)
        self.assertIs(vars(comments)["resolve_settings"], deploy.resolve_settings)
        self.assertIs(vars(comments)["sql_literal"], load.sql_literal)
        self.assertIs(vars(comments)["LoadWarehouse"], load.LoadWarehouse)
        # Imported names are not re-exported for mypy, so read them via vars (AF-CDM01-03).
        self.assertIs(vars(comments)["PATIENT_COLUMNS"], qa.PATIENT_COLUMNS)

    def test_tc24_warehouse_and_backoff_are_not_redefined(self) -> None:
        # Not imported either (unused imports fail ruff F401); reached through LoadWarehouse
        # and with_retry. Nothing in comments.py may define its own.
        source = COMMENTS_SOURCE.read_text(encoding="utf-8")
        self.assertNotRegex(source, r"^(class Warehouse\b|def backoff_delay\b)")
        self.assertNotIn("Warehouse", vars(comments))
        self.assertNotIn("backoff_delay", vars(comments))

    def test_tc24_no_new_exit_code(self) -> None:
        exits = {n: v for n, v in vars(comments).items() if n.startswith("EXIT_")}
        self.assertEqual(
            exits,
            {n: getattr(deploy, n) for n in exits},
        )
        self.assertEqual(sorted(exits.values()), [0, 1, 3, 4])
        self.assertNotRegex(COMMENTS_SOURCE.read_text(encoding="utf-8"), r"^EXIT_\w+\s*=")


class ReadmeTest(unittest.TestCase):
    """TC-25: the README comment-apply section documents the operational obligations."""

    section: str

    @classmethod
    def setUpClass(cls) -> None:
        match = SECTION.search(README.read_text(encoding="utf-8"))
        assert match is not None, "README has no 'Apply column comments' section"
        cls.section = match.group(1)

    def test_tc25_required_phrases(self) -> None:
        for phrase in ("DROP", "CREATE OR REPLACE", "TRUNCATE", "MODIFY", "--catalog", "--schema"):
            self.assertIn(phrase, self.section)

    def test_tc25_rerun_rule_and_fresh_target(self) -> None:
        self.assertRegex(self.section, r"Rerun apply after any `DROP` or `CREATE OR REPLACE`")
        self.assertRegex(self.section, r"`TRUNCATE`.*does not require a rerun")
        self.assertRegex(self.section, r"fresh\s+`--catalog` or `--schema`.*no\s+comments")

    def test_tc25_exit_codes_documented(self) -> None:
        for code in (0, 1, 3, 4):
            self.assertRegex(self.section, rf"(?m)^\| {code} \|", msg=str(code))
        self.assertNotRegex(self.section, r"(?m)^\| 2 \|")

    def test_tc25_help_omits_workbook_and_preflight_flags(self) -> None:
        # The README states --help does not list them (AF-CDM01-08); hold it to the real output.
        out = io.StringIO()
        with (
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(out),
            self.assertRaises(SystemExit),
        ):
            comments.main(["--help"], {})
        self.assertNotIn(comments.PREFLIGHT_FLAG, out.getvalue())
        self.assertNotIn("--workbook", out.getvalue())
