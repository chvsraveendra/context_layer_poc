"""Security tests for the comment apply, TC-22 and TC-23 (CDM-01 T-07)."""

from __future__ import annotations

import contextlib
import io
import re
import unittest
from pathlib import Path

from context_layer.commercial.comments import DICTIONARY_SHEET
from tests.commercial.test_comments import (
    CONFIG,
    DICTIONARY,
    SHEETS,
    Run,
    _fake,
)

ROOT = Path(__file__).resolve().parents[2]
MARKER = "marker-value-0f3a9c-not-a-credential"
PAYLOAD = "x'; DROP TABLE pharma.commercial.commercial_rx_fact; --"
SCANNED = [
    ROOT / "src" / "context_layer" / "commercial" / "comments.py",
    CONFIG / "column_comments.json",
]
# Token-shaped literals: Databricks personal access token prefix, bearer header, inline password.
CREDENTIAL_SHAPES = re.compile(r"dapi[0-9a-f]{8,}|Bearer\s+\S+|password\s*=\s*['\"]?\S", re.I)


class CredentialAndLogScanTest(unittest.TestCase):
    """TC-22: the token is resolved by name only; logs carry counts, not definition text."""

    stdout: str
    stderr: str
    logs: list[str]

    @classmethod
    def setUpClass(cls) -> None:
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            run = Run(_fake(), env={"DATABRICKS_TOKEN": MARKER})
        cls.stdout, cls.stderr, cls.logs = run.stdout, err.getvalue(), run.logs

    def test_tc22_token_absent_from_stdout_stderr_and_logs(self) -> None:
        for name, text in (
            ("stdout", self.stdout),
            ("stderr", self.stderr),
            ("logs", "\n".join(self.logs)),
        ):
            self.assertNotIn(MARKER, text, name)

    def test_tc22_no_credential_shaped_literal_in_code_or_config(self) -> None:
        for path in SCANNED:
            found = CREDENTIAL_SHAPES.findall(path.read_text(encoding="utf-8"))
            self.assertEqual(found, [], path.name)

    def test_tc22_logs_carry_no_definition_text(self) -> None:
        joined = "\n".join(self.logs)
        definitions = [str(r["Business Definition"]) for r in SHEETS[DICTIONARY_SHEET]]
        self.assertTrue(definitions)
        for text in definitions:
            self.assertNotIn(text, joined)
        per_table = [m for m in self.logs if "comments table=" in m]
        self.assertEqual(len(per_table), 12)
        shape = re.compile(r"comments table=\w+ commented=\d+ drafted=\d+ failed=\d+$")
        self.assertTrue(all(shape.search(m) for m in per_table))


class InjectionPayloadTest(unittest.TestCase):
    """TC-23: a single-quote injection payload in a definition stays one inert literal."""

    run_: Run

    @classmethod
    def setUpClass(cls) -> None:
        sheets = {name: list(rows) for name, rows in SHEETS.items()}
        sheets[DICTIONARY] = [
            {**row, "Business Definition": PAYLOAD}
            if row["Dataset"] == "IQVIA Rx Sample" and row["Column"] == "Record_ID"
            else row
            for row in SHEETS[DICTIONARY]
        ]
        cls.run_ = Run(_fake(), sheets=sheets)

    def _statements(self) -> list[str]:
        return [
            s
            for s in self.run_.fake.alters()
            if "`commercial_rx_fact` ALTER COLUMN `record_id` COMMENT" in s and "DROP" in s
        ]

    def test_tc23_payload_is_one_statement_and_one_escaped_literal(self) -> None:
        self.assertEqual(self.run_.code, 0)
        statements = self._statements()
        self.assertEqual(len(statements), 1)
        literal = statements[0].split(" COMMENT ", 1)[1]
        # With escaped pairs removed, the only quotes left are the literal's own two.
        bare = re.sub(r"\\.", "", literal, flags=re.DOTALL)
        self.assertEqual((bare[0], bare[-1], bare.count("'")), ("'", "'", 2))

    def test_tc23_no_second_statement_and_readback_verbatim(self) -> None:
        self.assertEqual(len([s for s in self.run_.fake.sql if "DROP" in s]), 1)
        self.assertFalse(any(s.startswith("DROP") for s in self.run_.fake.sql))
        self.assertEqual(self.run_.fake.comments[("commercial_rx_fact", "record_id")], PAYLOAD)
