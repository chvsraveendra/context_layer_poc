"""Commercial ontology: load authored config and validate it against the workbook.

Pure: takes a config directory and a {sheet: rows} mapping. No I/O beyond reading config.
"""

from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from context_layer.commercial.workbook import Sheets

# Sheets holding feed or master data. Every column here must be mapped or reported.
DATA_SHEETS = frozenset(
    {
        "IQVIA Rx Sample",
        "ESI Ascent Sample",
        "Optum Claims Sample",
        "Caremark Sample",
        "Product Master",
        "Territory Master",
        "Plan Master",
    }
)


@dataclass(frozen=True)
class Entity:
    name: str
    kind: str  # dim | fact | meta
    gold_table: str | None
    key: str | None
    grain: str | None
    sources: tuple[str, ...]  # "Sheet.Column"
    measures: tuple[tuple[str, str], ...]  # (measure name, "Sheet.Column")


@dataclass(frozen=True)
class Relation:
    subject: str
    predicate: str
    obj: str


@dataclass(frozen=True)
class OfflineColumn:
    """A gold column added by hand in the workspace, loaded from a workbook column.

    Workspace types are authoritative (all STRING); these never enter build.project() or
    gold_types.py (ADR-0006, docs/requirements/data.md#offline-added-columns).
    """

    sheet: str
    source_column: str
    table: str
    column: str
    type: str
    join_key: str  # workbook key column that attaches the value to a gold row


@dataclass(frozen=True)
class Ontology:
    entities: Mapping[str, Entity]
    relations: tuple[Relation, ...]
    offline_columns: tuple[OfflineColumn, ...] = ()


@dataclass(frozen=True)
class Report:
    errors: tuple[str, ...]
    unmapped: tuple[str, ...]  # data columns no entity covers

    @property
    def ok(self) -> bool:
        return not self.errors


def load(config_dir: Path) -> Ontology:
    entities_raw = json.loads((config_dir / "entities.json").read_text(encoding="utf-8"))
    relations_raw = json.loads((config_dir / "relations.json").read_text(encoding="utf-8"))
    entities = {
        e["name"]: Entity(
            name=e["name"],
            kind=e["kind"],
            gold_table=e.get("gold_table"),
            key=e.get("key"),
            grain=e.get("grain"),
            sources=tuple(e.get("sources", ())),
            measures=tuple((m["name"], m["source"]) for m in e.get("measures", ())),
        )
        for e in entities_raw["entities"]
    }
    relations = tuple(
        Relation(r["subject"], r["predicate"], r["object"]) for r in relations_raw["relations"]
    )
    # Named read, never a glob: offline_columns.json is not an entity file (ADR-0006).
    offline_raw = json.loads((config_dir / "offline_columns.json").read_text(encoding="utf-8"))
    offline = tuple(
        OfflineColumn(
            sheet=o["sheet"],
            source_column=o["source_column"],
            table=o["table"],
            column=o["column"],
            type=o["type"],
            join_key=o["join_key"],
        )
        for o in offline_raw["offline_columns"]
    )
    return Ontology(entities=entities, relations=relations, offline_columns=offline)


def validate(onto: Ontology, sheets: Sheets) -> Report:
    errors: list[str] = []

    for r in onto.relations:
        for end in (r.subject, r.obj):
            if end not in onto.entities:
                errors.append(f"relation endpoint is not an entity: {end}")

    headers = {name: set(rows[0]) for name, rows in sheets.items() if rows}
    covered: set[str] = set()
    for e in onto.entities.values():
        refs = [*e.sources, *(src for _, src in e.measures)]
        for ref in refs:
            sheet, _, column = ref.partition(".")
            if column not in headers.get(sheet, set()):
                errors.append(f"{e.name}: unknown source column {ref}")
            covered.add(ref)

    relation_keys = {(r.subject, r.predicate, r.obj) for r in onto.relations}
    for t in sheets.get("Ontology Triples", []):
        key = (t["Subject Class"], t["Predicate"], t["Object Class"])
        if key not in relation_keys:
            errors.append(f"workbook triple not in relations.json: {key}")

    for m in sheets.get("Source Mapping", []):
        tab, field = m["Source Tab"], m["Source Field"]
        if tab == "ALL":  # cross-feed rows; covered per feed
            continue
        ref = f"{tab}.{field}"
        if ref not in covered:
            errors.append(f"workbook Source Mapping row has no entity: {ref}")

    unmapped = tuple(
        f"{sheet}.{col}"
        for sheet in sorted(DATA_SHEETS & sheets.keys())
        for col in (sheets[sheet][0] if sheets[sheet] else {})
        if f"{sheet}.{col}" not in covered
    )
    return Report(errors=tuple(errors), unmapped=unmapped)
