"""Security: no credential or host in output, static scan, statement kinds, escaping, patient guard.

DBX-02 TC-36..TC-40. Synthetic data and a fake warehouse only; no workspace call.
"""

from __future__ import annotations

import contextlib
import dataclasses
import io
import json
import logging
import re
import unittest
import uuid
from pathlib import Path
from unittest import mock

from context_layer.commercial import load, ontology, qa

from .load_fakes import FakeLoadWarehouse
from .test_load import ENV, WORKBOOK, _full_tables

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "context_layer" / "commercial"
HOST = "192.0.2.1"
LITERAL = re.compile(r"'(?:[^'\\]|\\.)*'")
BACKTICKED = re.compile(r"`[^`]*`")


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.lines.append(record.getMessage())


def _run_captured(fake: FakeLoadWarehouse, token: str, *, qa_fail: bool = False) -> tuple[int, str]:
    """Run load.main with the sentinel in env; return the exit code and all captured text."""
    env = {**ENV, "DATABRICKS_TOKEN": token, "DATABRICKS_HOST": HOST}
    out, err, records = io.StringIO(), io.StringIO(), _Capture()
    logging.getLogger("context_layer.load").addHandler(records)
    patcher = mock.patch.object(qa, "run_all", return_value=[qa.Failure("Q01", "S", "R1", "bad")])
    if qa_fail:
        patcher.start()
    try:
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = load.main(["--workbook", str(WORKBOOK)], env, lambda _s: fake, lambda _d: None)
    finally:
        if qa_fail:
            patcher.stop()
        logging.getLogger("context_layer.load").removeHandler(records)
    return code, "\n".join([out.getvalue(), err.getvalue(), *records.lines])


class NoSecretOutputTests(unittest.TestCase):  # TC-36
    def setUp(self) -> None:
        self.token = f"sentinel-{uuid.uuid4().hex}"

    def _check(self, code: int, expected: int, text: str) -> None:
        self.assertEqual(code, expected)
        self.assertNotIn(self.token, text)
        self.assertNotIn(HOST, text)

    def test_startup_failure_path(self) -> None:
        leak = RuntimeError(f"https://{HOST} token={self.token}")
        fake = FakeLoadWarehouse(_full_tables(), start_errors=[leak] * 3)
        code, text = _run_captured(fake, self.token)
        self._check(code, 4, text)

    def test_statement_failure_path(self) -> None:
        leak = RuntimeError(f"https://{HOST} token={self.token}")
        fake = FakeLoadWarehouse(_full_tables(), fail={"INSERT": [leak]})
        code, text = _run_captured(fake, self.token)
        self._check(code, 3, text)

    def test_qa_failure_path(self) -> None:
        code, text = _run_captured(FakeLoadWarehouse(_full_tables()), self.token, qa_fail=True)
        self._check(code, 2, text)

    def test_success_path_may_name_the_profile(self) -> None:
        code, text = _run_captured(FakeLoadWarehouse(_full_tables()), self.token)
        self._check(code, 0, text)


class StaticScanTests(unittest.TestCase):  # TC-37
    PATTERNS = {
        "token": re.compile(r"dapi[0-9a-f]{8,}"),
        "host": re.compile(r"https://[a-z0-9-]+\.cloud\.databricks\.com"),
        "warehouse id": re.compile(r"cef56055e0d1f730"),
        "assigned credential": re.compile(
            r"""(?i)\b(token|password|secret)\s*=\s*["'][^"']{8,}["']"""
        ),
    }

    def test_no_credential_literal_in_code_config_or_readme(self) -> None:
        files = [
            SRC / "load.py",
            SRC / "deploy.py",
            ROOT / "ontology" / "commercial" / "offline_columns.json",
            ROOT / "README.md",
        ]
        for path in files:
            text = path.read_text(encoding="utf-8")
            for label, pattern in self.PATTERNS.items():
                with self.subTest(file=path.name, pattern=label):
                    self.assertIsNone(pattern.search(text))


def _strip(sql: str) -> str:
    return BACKTICKED.sub("", LITERAL.sub("''", sql))


class StatementKindTests(unittest.TestCase):  # TC-38
    FORBIDDEN = re.compile(r"\b(DROP|ALTER|GRANT|REVOKE|CREATE|DELETE)\b", re.IGNORECASE)

    def test_only_allowed_statement_kinds_are_issued(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        code, _ = _run_captured(fake, "unused")
        self.assertEqual(code, 0)
        self.assertTrue(fake.sql)
        for sql in fake.sql:
            self.assertTrue(
                sql.startswith(("TRUNCATE", "INSERT"))
                or sql.startswith("SELECT table_name, column_name FROM `")  # column check
                or (sql.startswith("SELECT '") and "UNION ALL" in sql),  # reconciliation
                sql[:40],
            )
            self.assertIsNone(self.FORBIDDEN.search(_strip(sql)), sql[:40])


class EscapingTests(unittest.TestCase):  # TC-39
    HOSTILE = "O'Brien\\'; DROP TABLE x; --"

    def test_hostile_value_is_one_escaped_literal(self) -> None:
        plan = load.TablePlan("t", (("v", "STRING"),), ((self.HOSTILE,),))
        (sql,) = load.insert_statements("c", "s", plan)
        values = sql.split("VALUES\n", 1)[1]
        self.assertEqual(values, "('O\\'Brien\\\\\\'; DROP TABLE x; --')")
        self.assertEqual(LITERAL.sub("", values), "()")  # nothing outside the one literal
        self.assertEqual(sql.count("INSERT"), 1)
        self.assertIsNone(re.search(r"DROP", _strip(sql)))


class PatientGuardTests(unittest.TestCase):  # TC-40
    BASELINE = {"patient_id", "patient_name", "patient_dob", "date_of_birth", "npi", "ssn"}

    def test_patient_columns_unchanged(self) -> None:
        self.assertEqual(set(qa.PATIENT_COLUMNS), self.BASELINE)

    def test_no_insert_or_offline_column_is_a_patient_column(self) -> None:
        fake = FakeLoadWarehouse(_full_tables())
        self.assertEqual(_run_captured(fake, "unused")[0], 0)
        inserted: set[str] = set()
        for sql in fake.sql:
            if sql.startswith("INSERT"):
                header = sql.split(" VALUES", 1)[0]
                inserted.update(
                    c.lower() for c in re.findall(r"`([^`]+)`", header.split("(", 1)[1])
                )
        self.assertTrue(inserted)
        self.assertEqual(inserted & qa.PATIENT_COLUMNS, set())
        raw = json.loads(
            (ROOT / "ontology" / "commercial" / "offline_columns.json").read_text("utf-8")
        )
        entries = (
            raw if isinstance(raw, list) else next(v for v in raw.values() if isinstance(v, list))
        )
        self.assertEqual({e["column"].lower() for e in entries} & qa.PATIENT_COLUMNS, set())

    def test_guard_rejects_a_patient_column_in_an_offline_mapping(self) -> None:
        onto = ontology.load(ROOT / "ontology" / "commercial")
        good = onto.offline_columns[0]
        for name in sorted(qa.PATIENT_COLUMNS):
            with self.subTest(column=name):
                bad = dataclasses.replace(good, column=name)
                errors = load.validate_offline(onto, {}, [bad])
                self.assertTrue(any("patient identifier" in e for e in errors))


if __name__ == "__main__":
    unittest.main()
