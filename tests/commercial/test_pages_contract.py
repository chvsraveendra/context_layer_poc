"""Contract tests: the frozen business-page shape and its documentation (CDM-03 T-07).

Covers TC-27 (build_page key set and types) and TC-28 (data.md#business-page content).
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from context_layer.commercial import pages
from tests.commercial.pages_fakes import make_row

ROOT = Path(__file__).resolve().parents[2]
DATA_MD = ROOT / "docs" / "requirements" / "data.md"

KEYS = {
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
}
CERTIFICATION_KEYS = {"reviewer", "date", "decision", "reason"}


def business_page_section() -> str:
    text = DATA_MD.read_text(encoding="utf-8")
    match = re.search(r"^### business-page\n(.*?)(?=^### |\Z)", text, re.DOTALL | re.MULTILINE)
    assert match, "data.md has no '### business-page' section"
    return match.group(1)


class PageShapeContract(unittest.TestCase):
    """TC-27."""

    def test_keys_and_types(self) -> None:
        page = pages.build_page(make_row("R01"), "Commercial")
        self.assertEqual(set(page), KEYS)
        self.assertIs(type(page["schema_version"]), int)
        self.assertEqual(page["schema_version"], 1)
        for key in ("page_id", "rule_id", "area", "rule", "rationale", "domain", "status"):
            self.assertIsInstance(page[key], str, key)
        self.assertEqual(page["rule_id"], page["page_id"])
        self.assertEqual(page["applies_to"], [])
        self.assertEqual(page["status"], "draft")
        certification = page["certification"]
        self.assertIsInstance(certification, dict)
        self.assertEqual(set(certification), CERTIFICATION_KEYS)
        self.assertTrue(all(value is None for value in certification.values()))


class PageDocContract(unittest.TestCase):
    """TC-28."""

    def test_section_documents_schema_and_skip_rules(self) -> None:
        section = business_page_section()
        for key in sorted(KEYS | CERTIFICATION_KEYS):
            self.assertIn(key, section, key)
        self.assertIn("schema_version", section)
        self.assertIn("business-pages/commercial/<page_id>.json", section)
        self.assertIn("certification-present", section)
        self.assertIn("status:<value>", section)
        self.assertNotIn("sketch", section)


if __name__ == "__main__":
    unittest.main()
