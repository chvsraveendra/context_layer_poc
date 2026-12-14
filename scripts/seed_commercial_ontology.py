"""Seed ontology/commercial/{rules,qa_checks}.json from the Commercial workbook.

entities.json and relations.json are authored, not seeded. Re-run this when the workbook changes.

Usage: python scripts/seed_commercial_ontology.py [WORKBOOK_PATH]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from context_layer.commercial import workbook  # noqa: E402

DEFAULT_WORKBOOK = ROOT / "data" / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
CONFIG_DIR = ROOT / "ontology" / "commercial"


def _write(path: Path, payload: object) -> None:
    path.write_text(
        json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("workbook", nargs="?", type=Path, default=DEFAULT_WORKBOOK)
    args = parser.parse_args(argv)

    if not args.workbook.is_file():
        print(f"workbook not found: {args.workbook}", file=sys.stderr)
        return 1

    sheets = workbook.read_all(args.workbook)
    rules = [
        {
            "id": r["Rule ID"],
            "area": r["Area"],
            "rule": r["Business / technical rule"],
            "rationale": r["Rationale"],
        }
        for r in sheets["Integration Rules"]
    ]
    qa_checks = [
        {
            "id": r["Check"],
            "dataset": r["Dataset"],
            "test": r["Test"],
            "scope": r["Scope"],
            "expected": r["Expected"],
        }
        for r in sheets["QA Checks"]
    ]
    _write(
        CONFIG_DIR / "rules.json",
        {"source": f"{args.workbook.name}:Integration Rules", "rules": rules},
    )
    _write(
        CONFIG_DIR / "qa_checks.json",
        {"source": f"{args.workbook.name}:QA Checks", "checks": qa_checks},
    )
    print(f"seeded {len(rules)} rules, {len(qa_checks)} QA checks into {CONFIG_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
