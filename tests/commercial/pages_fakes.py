"""In-memory Integration Rules sheets and tmp page-dir helpers for the page tests (CDM-03 F-03).

Sheets are lists of row dicts, the shape `workbook.read_all` returns. `plan_and_write` is a
minimal stand-in for the I/O step (decide, then write real bytes with no atomicity), so the plan
step is exercised end to end against real files without depending on `write_pages`.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from context_layer.commercial import pages
from context_layer.commercial.workbook import Row

__all__ = [
    "SENTINEL",
    "fake_definition",
    "make_row",
    "make_sheet",
    "plan_and_write",
    "snapshot",
]

SENTINEL = "SENTINEL-CELL-TEXT"
HEADERS = (pages.COL_ID, pages.COL_AREA, pages.COL_RULE, pages.COL_RATIONALE)


def make_row(number: int | str, **overrides: Any) -> Row:
    """One synthetic row; `number` 3 gives id R03 with text unique to the row."""
    rule_id = f"R{number:02d}" if isinstance(number, int) else number
    row: Row = {
        pages.COL_ID: rule_id,
        pages.COL_AREA: f"Area-{rule_id} synthetic",
        pages.COL_RULE: f"Rule text {rule_id} synthetic",
        pages.COL_RATIONALE: f"Rationale {rule_id} synthetic",
    }
    row.update(overrides)
    return row


def make_sheet(first: int = 1, last: int = 40, skip: tuple[int, ...] = ()) -> list[Row]:
    """Rows R<first>..R<last> minus `skip`: 40-row, 12-row (last=12) or 11-row (skip=(12,))."""
    return [make_row(n) for n in range(first, last + 1) if n not in skip]


def fake_definition(directory: Path, name: str = "Commercial") -> Path:
    """Copy of domains/commercial.json under `directory` with `name` replaced."""
    root = Path(__file__).resolve().parents[2]
    raw = json.loads((root / "domains" / "commercial.json").read_text(encoding="utf-8"))
    raw["name"] = name
    path = directory / "definition.json"
    path.write_text(json.dumps(raw), encoding="utf-8")
    return path


def plan_and_write(
    rows: list[Row], out_dir: Path, domain_name: str = "Commercial"
) -> dict[str, str]:
    """Plan all 12 pages, then write those the plan says to write; returns {page_id: action}.

    Every ConfigError is raised before the first write, as in the real run.
    """
    selected = pages.select_rows(rows)
    plan: list[tuple[str, str, pages.Action]] = []
    for row in selected:
        page = pages.build_page(row, domain_name)
        text = pages.render(page)
        path = out_dir / f"{page['page_id']}.json"
        existing = path.read_bytes() if path.exists() else None
        plan.append((page["page_id"], text, pages.decide(page["page_id"], text, existing)))
    for page_id, text, action in plan:
        if action.kind == "write":
            (out_dir / f"{page_id}.json").write_bytes(text.encode("utf-8"))
    return {page_id: action.kind for page_id, _, action in plan}


def snapshot(directory: Path) -> dict[str, tuple[bytes, int]]:
    """File name to (bytes, mtime_ns) for every entry in `directory`."""
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in sorted(directory.iterdir())}
