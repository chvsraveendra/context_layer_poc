"""Local batch build: validate the ontology, run the QA gate, write gold CSVs.

Runtime: local Python 3.12 CLI (ADR-0002). Writes nothing unless validation and QA both pass.
The Databricks pipeline reads the same ontology config; it is not built yet.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from context_layer.commercial import ontology, qa, workbook
from context_layer.commercial.ontology import Entity
from context_layer.commercial.workbook import Row, Sheets

DEFAULT_WORKBOOK = Path("data") / "Pharma_Commercial_Synthetic_Vendor_Data_Option_C.xlsx"
DEFAULT_CONFIG = Path("ontology") / "commercial"
EXIT_OK = 0
EXIT_CONFIG = 1
EXIT_QA = 2

# Columns that keep the source's own provenance on facts (rule R08).
PROVENANCE_COLUMN = "source_sheet"


@dataclass(frozen=True)
class Table:
    name: str
    rows: list[dict[str, Any]]


def _cell(value: Any) -> Any:
    """Dates as ISO strings so CSV output is stable across platforms."""
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return value


def project(entity: Entity, sheets: Sheets) -> Table:
    """Project one entity's sources and measures to gold rows, deduplicated on content.

    Facts keep `source_sheet` as provenance. Dimensions are conformed across feeds and
    carry no provenance column.
    """
    fields: dict[str, list[tuple[str, str]]] = {}  # sheet -> [(source column, output name)]
    for ref in entity.sources:
        sheet, _, column = ref.partition(".")
        fields.setdefault(sheet, []).append((column, column.lower()))
    for name, ref in entity.measures:
        sheet, _, column = ref.partition(".")
        fields.setdefault(sheet, []).append((column, name))

    rows: list[dict[str, Any]] = []
    seen: set[tuple[tuple[str, Any], ...]] = set()
    for sheet, columns in fields.items():
        for source_row in sheets[sheet]:
            record: dict[str, Any] = {out: _cell(source_row[col]) for col, out in columns}
            key = tuple(sorted(record.items()))
            if key in seen:
                continue
            seen.add(key)
            if entity.kind == "fact":
                record[PROVENANCE_COLUMN] = sheet
            rows.append(record)
    return Table(name=entity.gold_table or entity.name, rows=rows)


def _write_csv(path: Path, rows: list[dict[str, Any]]) -> None:
    fieldnames: list[str] = []
    for row in rows:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def build(workbook_path: Path, config_dir: Path, out_dir: Path) -> int:
    sheets: dict[str, list[Row]] = workbook.read_all(workbook_path)
    onto = ontology.load(config_dir)

    report = ontology.validate(onto, sheets)
    if not report.ok:
        for error in report.errors:
            print(f"config error: {error}", file=sys.stderr)
        return EXIT_CONFIG

    failures = qa.run_all(sheets)
    if failures:
        for f in failures[:20]:
            print(f"{f.check} {f.sheet} {f.row}: {f.detail}", file=sys.stderr)
        print(f"QA gate failed: {len(failures)} failure(s); nothing written", file=sys.stderr)
        return EXIT_QA

    gold_dir = out_dir / "gold"
    gold_dir.mkdir(parents=True, exist_ok=True)
    counts: dict[str, int] = {}
    for entity in onto.entities.values():
        if entity.gold_table is None:
            continue
        table = project(entity, sheets)
        _write_csv(gold_dir / f"{table.name}.csv", table.rows)
        counts[table.name] = len(table.rows)

    summary = {
        "workbook": workbook_path.name,
        "tables": counts,
        "unmapped_columns": list(report.unmapped),
        "qa_failures": 0,
    }
    (out_dir / "build_report.json").write_text(
        json.dumps(summary, indent=2) + "\n", encoding="utf-8"
    )
    for name, count in counts.items():
        print(f"{name}: {count} rows")
    print(f"unmapped columns: {len(report.unmapped)} (see build_report.json)")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="context-layer-build", description=__doc__)
    parser.add_argument("workbook", nargs="?", type=Path, default=DEFAULT_WORKBOOK)
    parser.add_argument(
        "--config", type=Path, default=DEFAULT_CONFIG, help="ontology config directory"
    )
    parser.add_argument("--out", type=Path, default=Path("out"), help="output directory")
    args = parser.parse_args(argv)
    if not args.workbook.is_file():
        print(f"workbook not found: {args.workbook}", file=sys.stderr)
        return EXIT_CONFIG
    return build(args.workbook, args.config, args.out)


if __name__ == "__main__":
    raise SystemExit(main())
