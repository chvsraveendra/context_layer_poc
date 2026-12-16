"""Plan-level tests: selection, validation, schema, serialization, domain, skip rules (CDM-03 T-04).

Covers TC-01..09, 12, 14..21 against real tmp file bytes; no mocked filesystem.
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from context_layer.commercial import pages
from context_layer.commercial.deploy import ConfigError
from tests.commercial.pages_fakes import (
    SENTINEL,
    fake_definition,
    make_row,
    make_sheet,
    plan_and_write,
    snapshot,
)

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "ontology" / "commercial"
IDS = [f"R{n:02d}" for n in range(1, 13)]


class TmpDirCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.out = self.tmp / "pages"
        self.out.mkdir()

    def load(self, page_id: str) -> dict[str, object]:
        data = json.loads((self.out / f"{page_id}.json").read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        return data

    def assertFailsClosed(self, rows: list[dict[str, object]], message: str = "") -> str:
        before = snapshot(self.out)
        with self.assertRaises(ConfigError) as ctx:
            plan_and_write(rows, self.out)
        self.assertEqual(snapshot(self.out), before)
        self.assertIn(message, str(ctx.exception))
        return str(ctx.exception)


class SelectionTests(TmpDirCase):
    def test_tc01_forty_rows_yield_r01_r12_only(self) -> None:
        """CDM-03-TC-01: 40-row sheet yields exactly 12 pages R01-R12."""
        plan_and_write(make_sheet(), self.out)
        self.assertEqual(sorted(p.stem for p in self.out.iterdir()), IDS)
        self.assertEqual([self.load(i)["page_id"] for i in IDS], IDS)

    def test_tc01_selection_is_sorted_even_when_sheet_is_shuffled(self) -> None:
        """CDM-03-TC-01: selection is by explicit id, sorted, not by sheet order."""
        rows = list(reversed(make_sheet()))
        self.assertEqual([r[pages.COL_ID] for r in pages.select_rows(rows)], IDS)

    def test_tc02_fields_equal_cells_verbatim(self) -> None:
        """CDM-03-TC-02: rule_id, area, rule, rationale equal the sheet cells."""
        rows = make_sheet(last=12)
        plan_and_write(rows, self.out)
        for row in rows:
            page = self.load(str(row[pages.COL_ID]))
            self.assertEqual(page["rule_id"], row[pages.COL_ID])
            self.assertEqual(page["area"], row[pages.COL_AREA])
            self.assertEqual(page["rule"], row[pages.COL_RULE])
            self.assertEqual(page["rationale"], row[pages.COL_RATIONALE])

    def test_tc02_altered_cell_appears_in_fresh_output(self) -> None:
        """CDM-03-TC-02: a changed cell changes the regenerated page (not hardcoded)."""
        rows = make_sheet(last=12)
        rows[2][pages.COL_RATIONALE] = "Altered R03 text"
        plan_and_write(rows, self.out)
        self.assertEqual(self.load("R03")["rationale"], "Altered R03 text")

    def test_tc03_domain_and_status(self) -> None:
        """CDM-03-TC-03: domain from definition file, status draft, on every page."""
        name = pages.read_domain_name(CONFIG)
        self.assertEqual(name, "Commercial")
        plan_and_write(make_sheet(last=12), self.out, name)
        for page_id in IDS:
            page = self.load(page_id)
            self.assertEqual(page["domain"], name)
            self.assertEqual(page["status"], "draft")

    def test_tc04_certification_all_null(self) -> None:
        """CDM-03-TC-04: certification has exactly four null keys; never certified."""
        plan_and_write(make_sheet(last=12), self.out)
        for page_id in IDS:
            page = self.load(page_id)
            self.assertEqual(
                page["certification"],
                {"reviewer": None, "date": None, "decision": None, "reason": None},
            )
            self.assertNotEqual(page["status"], "certified")

    def test_tc12_applies_to_empty_list(self) -> None:
        """CDM-03-TC-12: applies_to is [] (a list, not null) on every page."""
        plan_and_write(make_sheet(last=12), self.out)
        for page_id in IDS:
            self.assertEqual(self.load(page_id)["applies_to"], [])

    def test_tc17_serialization_bytes(self) -> None:
        """CDM-03-TC-17: UTF-8, LF, sorted keys, no strip, numeric cell as str."""
        rows = make_sheet(last=12)
        rows[1].update(
            {
                pages.COL_AREA: "  Padded Area  ",
                pages.COL_RATIONALE: "Café – synthetic",
                pages.COL_RULE: 42,
            }
        )
        plan_and_write(rows, self.out)
        raw = (self.out / "R02.json").read_bytes()
        page = json.loads(raw)
        self.assertEqual(
            raw, (json.dumps(page, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
        )
        self.assertNotIn(b"\r", raw)
        self.assertTrue(raw.endswith(b"}\n") and not raw.endswith(b"\n\n"))
        self.assertEqual(page["area"], "  Padded Area  ")
        self.assertEqual(page["rule"], "42")
        self.assertIn("Café –".encode(), raw)
        self.assertNotIn(b"\\u", raw)
        self.assertEqual(sorted(page), list(page))


class ValidationTests(TmpDirCase):
    def test_tc07_eleven_in_scope_rows(self) -> None:
        """CDM-03-TC-07: R12 missing (R13-R40 present) fails with a count mismatch."""
        msg = self.assertFailsClosed(make_sheet(skip=(12,)), "found 11 in-scope rows, expected 12")
        self.assertNotIn(SENTINEL, msg)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_tc08_missing_header_named(self) -> None:
        """CDM-03-TC-08: a missing Rationale header is listed in the error."""
        rows = make_sheet(last=12)
        for row in rows:
            del row[pages.COL_RATIONALE]
        self.assertFailsClosed(rows, "'Rationale'")

    def test_tc09_blank_id_names_row_not_value(self) -> None:
        """CDM-03-TC-09: blank Rule ID fails with the row number, no cell text."""
        rows = make_sheet(last=12)
        rows.append(make_row("", **{pages.COL_AREA: SENTINEL, pages.COL_RULE: SENTINEL}))
        msg = self.assertFailsClosed(rows, "row 14: blank")
        self.assertNotIn(SENTINEL, msg)

    def test_tc09_whitespace_and_none_ids_are_blank(self) -> None:
        """CDM-03-TC-09: whitespace-only and None ids count as blank."""
        for bad in ("   ", None):
            rows = make_sheet(last=12)
            rows[4][pages.COL_ID] = bad
            self.assertFailsClosed(rows, "row 6: blank")

    def test_tc14_malformed_ids_fail_without_value(self) -> None:
        """CDM-03-TC-14: RX1, R1, r05, R100 fail with row number, id value omitted."""
        for bad in ("RX1", "R1", "r05", "R100", "R05\n"):
            with self.subTest(bad=bad):
                rows = make_sheet(last=12)
                rows.append(make_row(bad))
                msg = self.assertFailsClosed(rows, "row 14: Rule ID is malformed")
                self.assertNotIn(repr(bad), msg)
                self.assertNotIn("R100", msg)

    def test_tc15_duplicate_in_scope_id(self) -> None:
        """CDM-03-TC-15: second R07 fails closed (no last-wins)."""
        rows = make_sheet(last=12)
        rows.append(make_row(7, **{pages.COL_RULE: "different"}))
        self.assertFailsClosed(rows, "R07: duplicate in-scope Rule ID")

    def test_tc15_duplicate_out_of_scope_id_is_ignored(self) -> None:
        """CDM-03-TC-15: a repeated R20 is out of scope and does not fail."""
        rows = make_sheet() + [make_row(20)]
        self.assertEqual(len(pages.select_rows(rows)), 12)

    def test_tc16_blank_in_scope_cell_fails(self) -> None:
        """CDM-03-TC-16 case A: blank R04 cell fails, naming the Rule ID."""
        for column in (pages.COL_AREA, pages.COL_RULE, pages.COL_RATIONALE):
            with self.subTest(column=column):
                rows = make_sheet()
                rows[3][column] = "  "
                self.assertFailsClosed(rows, f"R04: blank '{column}'")

    def test_af02_malformed_out_of_scope_id_fails_without_value(self) -> None:
        """AF-02: a malformed id anywhere in the sheet fails; message names the row, no value."""
        for bad in ("R4", "RX01"):
            with self.subTest(bad=bad):
                rows = make_sheet()
                rows[25] = make_row(bad, **{pages.COL_AREA: SENTINEL})
                msg = self.assertFailsClosed(rows, "row 27: Rule ID is malformed")
                self.assertNotIn(bad, msg)
                self.assertNotIn(SENTINEL, msg)

    def test_af03_empty_sheet_is_distinct_from_missing_header(self) -> None:
        """AF-03: a sheet with no data rows says so, not 'missing header(s)'."""
        msg = self.assertFailsClosed([], "sheet has no data rows")
        self.assertNotIn("missing header", msg)

    def test_tc16_blank_out_of_scope_cell_passes(self) -> None:
        """CDM-03-TC-16 case B: blank R20 Rationale does not fail; 12 pages written."""
        rows = make_sheet()
        rows[19][pages.COL_RATIONALE] = None
        plan_and_write(rows, self.out)
        self.assertEqual(len(list(self.out.iterdir())), 12)


class RerunTests(TmpDirCase):
    def test_tc05_rerun_is_byte_identical(self) -> None:
        """CDM-03-TC-05: two runs give identical bytes, 12 files, all unchanged."""
        rows = make_sheet()
        plan_and_write(rows, self.out)
        first = {p.name: p.read_bytes() for p in self.out.iterdir()}
        actions = plan_and_write(rows, self.out)
        second = {p.name: p.read_bytes() for p in self.out.iterdir()}
        self.assertEqual(len(second), 12)
        self.assertEqual(first, second)
        self.assertEqual(set(actions.values()), {"unchanged"})

    def test_tc06_non_draft_page_is_skipped(self) -> None:
        """CDM-03-TC-06: status certified page keeps bytes and mtime; reason status:certified."""
        rows = make_sheet(last=12)
        plan_and_write(rows, self.out)
        page = self.load("R05")
        page.update(
            status="certified",
            certification={
                "reviewer": "reviewer-synthetic",
                "date": None,
                "decision": None,
                "reason": None,
            },
        )
        (self.out / "R05.json").write_text(pages.render(page), encoding="utf-8")
        rows[4][pages.COL_RATIONALE] = "changed after first run"
        before = snapshot(self.out)
        actions = plan_and_write(rows, self.out)
        self.assertEqual(snapshot(self.out), before)
        self.assertEqual(actions["R05"], "skip")
        self.assertEqual({v for k, v in actions.items() if k != "R05"}, {"unchanged"})
        existing = (self.out / "R05.json").read_bytes()
        self.assertEqual(
            pages.decide("R05", "x", existing), pages.Action("skip", "status:certified")
        )

    def test_tc19_draft_with_certification_is_skipped(self) -> None:
        """CDM-03-TC-19: draft page with reviewer set is untouched, certification-present."""
        rows = make_sheet(last=12)
        plan_and_write(rows, self.out)
        page = self.load("R09")
        page["certification"] = {
            "reviewer": "reviewer-synthetic",
            "date": None,
            "decision": None,
            "reason": None,
        }
        (self.out / "R09.json").write_text(pages.render(page), encoding="utf-8")
        rows[8][pages.COL_RULE] = "changed after first run"
        before = snapshot(self.out)
        actions = plan_and_write(rows, self.out)
        self.assertEqual(snapshot(self.out), before)
        self.assertEqual(actions["R09"], "skip")
        action = pages.decide("R09", "x", (self.out / "R09.json").read_bytes())
        self.assertEqual(action, pages.Action("skip", "certification-present"))

    def test_af04_status_in_skip_reason_is_sanitised_and_truncated(self) -> None:
        """AF-04: the echoed status has control characters replaced and is at most 40 chars."""
        for status, expected in (
            ("x" * 100, "status:" + "x" * 40),
            ("ab\ncd\x1b[31me", "status:ab cd [31me"),
            (["not", "a", "string"], "status:['not', 'a', 'string']"),
        ):
            with self.subTest(status=status):
                body = json.dumps(
                    {"status": status, "certification": dict.fromkeys(pages.CERTIFICATION_KEYS)}
                )
                action = pages.decide("R01", "x", body.encode("utf-8"))
                self.assertEqual(action, pages.Action("skip", expected))

    def test_af05_only_named_certification_keys_count(self) -> None:
        """AF-05: an extra non-null key is ignored; a non-null named key marks it present."""
        empty = dict.fromkeys(pages.CERTIFICATION_KEYS)
        rendered = "x"
        extra = json.dumps({"status": "draft", "certification": {**empty, "note": "n"}})
        self.assertEqual(
            pages.decide("R01", rendered, extra.encode("utf-8")), pages.Action("write")
        )
        for key in pages.CERTIFICATION_KEYS:
            with self.subTest(key=key):
                body = json.dumps({"status": "draft", "certification": {**empty, key: "v"}})
                self.assertEqual(
                    pages.decide("R01", rendered, body.encode("utf-8")),
                    pages.Action("skip", "certification-present"),
                )

    def test_tc20_absent_unchanged_and_stale(self) -> None:
        """CDM-03-TC-20: deleted R03 written, changed R06 rewritten, other 10 untouched."""
        rows = make_sheet(last=12)
        plan_and_write(rows, self.out)
        (self.out / "R03.json").unlink()
        rows[5][pages.COL_RATIONALE] = "new R06 text"
        before = snapshot(self.out)
        actions = plan_and_write(rows, self.out)
        after = snapshot(self.out)
        self.assertEqual(actions["R03"], "write")
        self.assertEqual(actions["R06"], "write")
        self.assertEqual(self.load("R06")["rationale"], "new R06 text")
        untouched = [i for i in IDS if i not in ("R03", "R06")]
        self.assertEqual({actions[i] for i in untouched}, {"unchanged"})
        for i in untouched:
            self.assertEqual(after[f"{i}.json"], before[f"{i}.json"])

    def test_tc21_malformed_existing_page_fails_closed(self) -> None:
        """CDM-03-TC-21: invalid JSON, non-object, missing keys fail with no change."""
        rows = make_sheet(last=12)
        plan_and_write(rows, self.out)
        for bad in ("{ not json", "[1,2]", '{"page_id": "R02"}', '{"status": "draft"}'):
            with self.subTest(bad=bad):
                (self.out / "R02.json").write_text(bad, encoding="utf-8")
                before = snapshot(self.out)
                rows[0][pages.COL_RATIONALE] = f"changed {bad}"  # a write would be due elsewhere
                rows[5][pages.COL_RATIONALE] = f"changed {bad}"
                with self.assertRaises(ConfigError) as ctx:
                    plan_and_write(rows, self.out)
                self.assertEqual(snapshot(self.out), before)
                self.assertIn("R02", str(ctx.exception))
                self.assertNotIn("not json", str(ctx.exception))

    def test_tc21_certification_not_object_fails(self) -> None:
        """CDM-03-TC-21: a draft page whose certification is not an object fails."""
        with self.assertRaises(ConfigError):
            pages.decide("R02", "x", b'{"status": "draft", "certification": null}')


class DomainTests(TmpDirCase):
    def test_tc03_real_definition_name_is_commercial(self) -> None:
        """CDM-03-TC-03: read_domain_name returns Commercial from the real definition file."""
        self.assertEqual(pages.read_domain_name(CONFIG), "Commercial")

    def test_tc18_domain_read_at_runtime(self) -> None:
        """CDM-03-TC-18: pages carry the name from the (redirected) definition file."""
        definition = fake_definition(self.tmp, "DomainXTest")
        name = pages.read_domain_name(CONFIG, definition)
        self.assertEqual(name, "DomainXTest")
        plan_and_write(make_sheet(last=12), self.out, name)
        self.assertEqual(self.load("R01")["domain"], "DomainXTest")

    def test_tc18_broken_definition_fails_closed(self) -> None:
        """CDM-03-TC-18: invalid JSON or missing file raises ConfigError; 0 pages."""
        broken = self.tmp / "broken.json"
        broken.write_text("{ not json", encoding="utf-8")
        for path in (broken, self.tmp / "absent.json"):
            with self.subTest(path=path.name), self.assertRaises(ConfigError):
                pages.read_domain_name(CONFIG, path)
        self.assertEqual(list(self.out.iterdir()), [])

    def test_tc18_no_hardcoded_domain_literal(self) -> None:
        """CDM-03-TC-18: pages.py contains no literal "Commercial" (FR-3)."""
        source = (ROOT / "src" / "context_layer" / "commercial" / "pages.py").read_text(
            encoding="utf-8"
        )
        self.assertNotIn('"Commercial"', source)


if __name__ == "__main__":
    unittest.main()
