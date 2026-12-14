# python API surface

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- The inventory of what python ALREADY exposes — check it before adding an endpoint, -->
<!-- command or event. Stack exposes nothing (UI-only)? Delete this file and its -->
<!-- docs/specs/specs.json entry. -->

## Inventory

| kind (http/rpc/cli/event/export) | identifier | handler (see file:line) | contract |
|---|---|---|---|

N/A — no python source files exist yet; `git ls-files` lists no `.py` outside `.venv/`, and `docs/requirements/` is absent.

- [generic] Python surfaces are HTTP routes, CLI entry points (`[project.scripts]`), event handlers, or public module APIs; add one row per surface when it ships.
- [proposed] Add these kinds when they ship: `mcp` (one row per tool, identifier `<server>.<tool>`), `hook` (identifier = settings event + matcher + file), `cli` (`scripts/<name>.py` or `[project.scripts]` name).
- [generic] `contract` holds a `docs/requirements/<kind>.md#<name>` anchor or `—`, never inline contract text.

A story that ships a new surface appends a row here — a pointer only; the contract
itself stays in docs/requirements/.
