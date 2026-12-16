"""CLI and I/O tests for `pages.main` (CDM-03 T-05).

Covers TC-10, 11, 13, 22..26 against real tmp directories and real file bytes. Only
`pages.os.replace` is patched (the filesystem-edge fault); sheets, `out_dir` and the definition
path are injected through `main()` keyword arguments.
"""

from __future__ import annotations

import contextlib
import gc
import hashlib
import io
import json
import os
import re
import tempfile
import tomllib
import unittest
import zipfile
from collections.abc import Callable, Mapping
from pathlib import Path
from unittest import mock

import openpyxl

from context_layer.commercial import pages
from context_layer.commercial.build import DEFAULT_WORKBOOK
from context_layer.commercial.workbook import Row
from tests.commercial.pages_fakes import (
    SENTINEL,
    fake_definition,
    make_row,
    make_sheet,
    snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
IDS = [f"R{n:02d}" for n in range(1, 13)]
LOGGER = pages.log.name


def sheets_of(rows: list[Row]) -> Callable[[Path], Mapping[str, list[Row]]]:
    def read(_path: Path) -> Mapping[str, list[Row]]:
        return {pages.SHEET_NAME: rows}

    return read


class CliCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "pages"
        self.out.mkdir()
        self.workbook = self.tmp / "fixture.xlsx"
        self.workbook.write_bytes(b"synthetic workbook bytes")
        self.definition = fake_definition(self.tmp)

    def run_main(
        self,
        rows: list[Row] | None = None,
        argv: list[str] | None = None,
        definition: Path | None = None,
    ) -> tuple[int, str, list[str]]:
        """Run main(); return (exit code, stdout, ERROR log messages)."""
        args = ["--workbook", str(self.workbook)] if argv is None else argv
        stdout = io.StringIO()
        with (
            self.assertLogs(LOGGER, level="INFO") as logs,
            contextlib.redirect_stdout(stdout),
        ):
            code = pages.main(
                args,
                out_dir=self.out,
                definition_path=definition or self.definition,
                config_dir=CONFIG,
                read_sheets=sheets_of(make_sheet() if rows is None else rows),
            )
            # assertLogs needs at least one record; the report path logs nothing.
            pages.log.info("run finished")
        errors = [r.getMessage() for r in logs.records if r.levelname == "ERROR"]
        return code, stdout.getvalue(), errors

    def load(self, page_id: str) -> dict[str, object]:
        data = json.loads((self.out / f"{page_id}.json").read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        return data


class DefaultAndFlagTests(CliCase):
    def test_tc10_default_workbook_path_is_read(self) -> None:
        """CDM-03-TC-10: no flag reads the default workbook under data/ (AC-8)."""
        default = ROOT / DEFAULT_WORKBOOK
        self.assertTrue(default.is_file())
        stdout = io.StringIO()
        with (
            mock.patch.object(pages, "DEFAULT_WORKBOOK", default),
            contextlib.redirect_stdout(stdout),
        ):
            code = pages.main(
                [], out_dir=self.out, definition_path=self.definition, config_dir=CONFIG
            )
        self.assertEqual(code, 0)
        self.assertIn(f"workbook: {default}", stdout.getvalue())
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [f"{i}.json" for i in IDS])

    def test_tc11_flag_overrides_default(self) -> None:
        """CDM-03-TC-11: the --workbook path is read, not the default (AC-8)."""
        rows = [make_row(n, **{pages.COL_RULE: f"Fixture-only rule {n}"}) for n in range(1, 13)]
        code, stdout, _ = self.run_main(rows)
        self.assertEqual(code, 0)
        self.assertIn(f"workbook: {self.workbook}", stdout)
        self.assertNotIn(str(DEFAULT_WORKBOOK), stdout)
        self.assertEqual(self.load("R03")["rule"], "Fixture-only rule 3")


class RealReaderTests(CliCase):
    def test_af11_real_workbook_reader_writes_12_pages(self) -> None:
        """AF-11: a real .xlsx through workbook.read_all (no injected reader) writes 12 pages."""
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = pages.SHEET_NAME
        ws.append(list(pages.REQUIRED_HEADERS))
        for n in range(1, 41):
            row = make_row(n)
            ws.append([row[h] for h in pages.REQUIRED_HEADERS])
        wb.save(self.workbook)
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            code = pages.main(
                ["--workbook", str(self.workbook)],
                out_dir=self.out,
                definition_path=self.definition,
                config_dir=CONFIG,
            )
        self.assertEqual(code, 0)
        self.assertEqual(sorted(p.name for p in self.out.iterdir()), [f"{i}.json" for i in IDS])
        self.assertIn("total: 12", stdout.getvalue())


class ReportTests(CliCase):
    def certify_and_delete(self) -> None:
        self.assertEqual(self.run_main()[0], 0)
        page = self.load("R05")
        page["status"] = "certified"
        (self.out / "R05.json").write_text(json.dumps(page), encoding="utf-8")
        (self.out / "R09.json").unlink()

    def test_tc13_report_lists_skipped_with_reason_and_total(self) -> None:
        """CDM-03-TC-13: report lists written, skipped (id and reason) and total 12 (AC-10)."""
        self.assertEqual(self.run_main()[0], 0)
        page = self.load("R05")
        page["status"] = "certified"
        (self.out / "R05.json").write_text(json.dumps(page), encoding="utf-8")
        code, stdout, _ = self.run_main()
        self.assertEqual(code, 0)
        self.assertIn("written: 0", stdout)
        self.assertIn("skipped: 1", stdout)
        self.assertIn("  R05: status:certified", stdout)
        self.assertIn("total: 12", stdout)

    def test_tc23_report_items_and_sum_invariant(self) -> None:
        """CDM-03-TC-23: path, 12-hex sha256 prefix, counts, reasons; sum is 12 (FR-6)."""
        self.certify_and_delete()
        code, stdout, _ = self.run_main()
        self.assertEqual(code, 0)
        digest = hashlib.sha256(self.workbook.read_bytes()).hexdigest()
        self.assertIn(f"workbook: {self.workbook}", stdout)
        self.assertIn(f"workbook sha256: {digest[:12]}", stdout)
        counts = {
            name: int(n)
            for name, n in re.findall(r"^(written|unchanged|skipped|total): (\d+)", stdout, re.M)
        }
        self.assertEqual(counts, {"written": 1, "unchanged": 10, "skipped": 1, "total": 12})
        self.assertEqual(counts["written"] + counts["unchanged"] + counts["skipped"], 12)
        self.assertIn("written: 1 R09", stdout)
        self.assertIn("  R05: status:certified", stdout)


class FailureTests(CliCase):
    def test_tc22_write_failure_exits_3_and_lists_written(self) -> None:
        """CDM-03-TC-22: OSError on the 5th os.replace -> exit 3, 4 pages logged, no *.tmp."""
        real_replace = os.replace
        calls = 0

        def flaky(src: object, dst: object) -> None:
            nonlocal calls
            calls += 1
            if calls == 5:
                raise OSError("injected")
            real_replace(src, dst)  # type: ignore[arg-type]

        with mock.patch("context_layer.commercial.pages.os.replace", side_effect=flaky):
            code, stdout, errors = self.run_main()
        self.assertEqual(code, 3)
        self.assertEqual(stdout, "")
        self.assertEqual(len(errors), 1)
        self.assertIn("R05", errors[0])
        self.assertIn("R01, R02, R03, R04", errors[0])
        self.assertEqual(
            sorted(p.name for p in self.out.iterdir()),
            ["R01.json", "R02.json", "R03.json", "R04.json"],
        )
        self.assertEqual(list(self.out.glob("*.tmp")), [])

    def test_tc24_missing_workbook_exits_1_and_entry_point_registered(self) -> None:
        """CDM-03-TC-24: nonexistent workbook -> exit 1, no pages; pyproject registers the CLI."""
        code, _, errors = self.run_main(argv=["--workbook", str(self.tmp / "does-not-exist.xlsx")])
        self.assertEqual(code, 1)
        self.assertEqual(len(errors), 1)
        self.assertEqual(list(self.out.iterdir()), [])
        scripts = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        self.assertEqual(
            scripts["project"]["scripts"]["context-layer-pages"],
            "context_layer.commercial.pages:main",
        )

    def test_af07_non_workbook_file_exits_1_without_cell_values(self) -> None:
        """AF-07: non-workbook file via the real reader -> exit 1, class name only."""
        self.workbook.write_text(SENTINEL, encoding="utf-8")
        stdout = io.StringIO()
        with (
            self.assertLogs(LOGGER, level="INFO") as logs,
            contextlib.redirect_stdout(stdout),
        ):
            code = pages.main(
                ["--workbook", str(self.workbook)],
                out_dir=self.out,
                definition_path=self.definition,
                config_dir=CONFIG,
            )
        self.assertEqual(code, 1)
        messages = [r.getMessage() for r in logs.records if r.levelname == "ERROR"]
        self.assertEqual(len(messages), 1)
        self.assertIn("cannot read workbook", messages[0])
        self.assertNotIn(SENTINEL, messages[0])
        self.assertEqual(list(self.out.iterdir()), [])

    def xlsx_bytes(self, compression: int) -> bytes:
        """A real workbook (SENTINEL in a cell) re-zipped with the given member codec."""
        wb = openpyxl.Workbook()
        ws = wb.active
        assert ws is not None
        ws.title = pages.SHEET_NAME
        ws.append([SENTINEL])
        raw = io.BytesIO()
        wb.save(raw)
        out = io.BytesIO()
        with zipfile.ZipFile(raw) as src, zipfile.ZipFile(out, "w", compression) as dst:
            for info in src.infolist():
                dst.writestr(info.filename, src.read(info.filename))
        return out.getvalue()

    def corrupt_member(self, data: bytes, member: str) -> bytes:
        """Flip bytes inside one member's compressed payload, leaving every header valid."""
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            info = zf.getinfo(member)
        start = info.header_offset + 30 + len(info.filename.encode()) + len(info.extra)
        out = bytearray(data)
        for i in range(start + 8, start + 20):
            out[i] ^= 0xFF
        return bytes(out)

    def patch_headers(self, data: bytes, field_offsets: tuple[int, int], value: int) -> bytes:
        """OR `value` into a 2-byte field of every local (offset 0) / central (offset 1) header."""
        out = bytearray(data)
        for sig, off in ((b"PK\x03\x04", field_offsets[0]), (b"PK\x01\x02", field_offsets[1])):
            pos = out.find(sig)
            while pos != -1:
                cur = int.from_bytes(out[pos + off : pos + off + 2], "little")
                out[pos + off : pos + off + 2] = (cur | value).to_bytes(2, "little")
                pos = out.find(sig, pos + 4)
        return bytes(out)

    def assertReadFailureExit1(self, data: bytes, error_name: str) -> None:
        """Real reader on `data` -> exit 1, one ERROR line naming the class, no traceback."""
        self.workbook.write_bytes(data)
        stdout = io.StringIO()
        with (
            self.assertLogs(LOGGER, level="INFO") as logs,
            contextlib.redirect_stdout(stdout),
        ):
            code = pages.main(
                ["--workbook", str(self.workbook)],
                out_dir=self.out,
                definition_path=self.definition,
                config_dir=CONFIG,
            )
        self.assertEqual(code, 1)
        errors = [r for r in logs.records if r.levelname == "ERROR"]
        messages = [r.getMessage() for r in errors]
        exc_infos = [r.exc_info for r in errors]
        # The record's args hold the exception, whose traceback keeps openpyxl's ZipFile open;
        # drop it so Windows can delete the temp file.
        logs.records.clear()
        del errors
        gc.collect()
        self.assertEqual(len(messages), 1)
        self.assertEqual(exc_infos, [None])
        message = messages[0]
        self.assertIn(f"cannot read workbook: {error_name}", message)
        self.assertNotIn("Traceback", message)
        self.assertNotIn("\n", message)
        self.assertNotIn(SENTINEL, message)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_f1_corrupt_deflate_member_exits_1(self) -> None:
        """F-1: valid zip, corrupt deflate member (zlib.error) -> exit 1, no traceback."""
        data = self.corrupt_member(self.xlsx_bytes(zipfile.ZIP_DEFLATED), "xl/workbook.xml")
        self.assertReadFailureExit1(data, "error")

    def test_f1_corrupt_lzma_member_exits_1(self) -> None:
        """F-1: valid zip, corrupt lzma member (lzma.LZMAError) -> exit 1, no traceback."""
        data = self.corrupt_member(self.xlsx_bytes(zipfile.ZIP_LZMA), "xl/workbook.xml")
        self.assertReadFailureExit1(data, "LZMAError")

    def test_f1_unsupported_compression_method_exits_1(self) -> None:
        """F-1: member with unknown compression method (NotImplementedError) -> exit 1."""
        data = self.patch_headers(self.xlsx_bytes(zipfile.ZIP_STORED), (8, 10), 99)
        self.assertReadFailureExit1(data, "NotImplementedError")

    def test_f1_encrypted_member_exits_1(self) -> None:
        """F-1: member flagged encrypted (RuntimeError) -> exit 1, no traceback."""
        data = self.patch_headers(self.xlsx_bytes(zipfile.ZIP_STORED), (6, 8), 1)
        self.assertReadFailureExit1(data, "RuntimeError")

    # EOFError is intentionally untested: zipfile raises it only when the file is cut short
    # mid-read, and an oversized member is rejected as BadZipFile (overlap check) first.

    def test_tc25_failure_run_leaves_existing_pages_byte_identical(self) -> None:
        """CDM-03-TC-25: duplicate R07 after a first run -> exit 1, bytes and mtimes unchanged."""
        self.assertEqual(self.run_main()[0], 0)
        before = snapshot(self.out)
        rows = make_sheet() + [make_row(7, **{pages.COL_RULE: "changed"})]
        code, _, _ = self.run_main(rows)
        self.assertEqual(code, 1)
        self.assertEqual(snapshot(self.out), before)

    def test_tc25_exit_1_fixtures_write_nothing(self) -> None:
        """CDM-03-TC-25: each exit-1 fixture leaves the pages directory byte-identical."""
        self.assertEqual(self.run_main()[0], 0)
        before = snapshot(self.out)
        broken = {
            "eleven rows": make_sheet(skip=(12,)),
            "blank id": make_sheet() + [make_row("  ")],
            "blank cell": [make_row(1, **{pages.COL_AREA: ""})] + make_sheet(first=2),
        }
        for name, rows in broken.items():
            with self.subTest(name):
                self.assertEqual(self.run_main(rows)[0], 1)
                self.assertEqual(snapshot(self.out), before)


class LogHygieneTests(CliCase):
    def sentinel_rows(self, **row_overrides: object) -> list[Row]:
        return [make_row(n, **row_overrides) for n in range(1, 13)]

    def assertOneReason(self, rows: list[Row], definition: Path | None = None) -> None:
        code, _, errors = self.run_main(rows, definition=definition)
        self.assertEqual(code, 1)
        self.assertEqual(len(errors), 1)
        self.assertNotIn(SENTINEL, errors[0])
        self.assertNotIn("\n", errors[0])

    def test_tc26_missing_header(self) -> None:
        """CDM-03-TC-26: missing header logs one reason line, no cell values."""
        rows = [
            {k: SENTINEL for k in (pages.COL_ID, pages.COL_AREA, pages.COL_RULE)} for _ in range(12)
        ]
        self.assertOneReason(rows)

    def test_tc26_blank_id(self) -> None:
        """CDM-03-TC-26: blank Rule ID logs one reason line, no cell values."""
        self.assertOneReason(
            self.sentinel_rows(**{pages.COL_AREA: SENTINEL, pages.COL_RULE: SENTINEL})
            + [make_row(" ", **{pages.COL_AREA: SENTINEL})]
        )

    def test_tc26_duplicate_and_malformed_ids(self) -> None:
        """CDM-03-TC-26: duplicate and malformed ids log one reason line, no cell values."""
        cells = {pages.COL_AREA: SENTINEL, pages.COL_RULE: SENTINEL, pages.COL_RATIONALE: SENTINEL}
        self.assertOneReason(self.sentinel_rows(**cells) + [make_row(7, **cells)])
        self.assertOneReason(self.sentinel_rows(**cells) + [make_row(SENTINEL, **cells)])

    def test_tc26_bad_definition(self) -> None:
        """CDM-03-TC-26: unreadable definition logs one reason line, no cell values."""
        bad = self.tmp / "bad-definition.json"
        bad.write_text(SENTINEL, encoding="utf-8")
        self.assertOneReason(self.sentinel_rows(), definition=bad)


if __name__ == "__main__":
    unittest.main()
