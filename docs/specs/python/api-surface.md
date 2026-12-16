# python API surface

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- The inventory of what python ALREADY exposes — check it before adding an endpoint, -->
<!-- command or event. Stack exposes nothing (UI-only)? Delete this file and its -->
<!-- docs/specs/specs.json entry. -->

## Inventory

| kind (http/rpc/cli/event/export) | identifier | handler (see file:line) | contract |
|---|---|---|---|
| cli | `context-layer-load` (`[project.scripts]`) | `src/context_layer/commercial/load.py:main` | — |
| cli | `context-layer-comments` (`[project.scripts]`) | `src/context_layer/commercial/comments.py:main` | — |
| cli | `context-layer-domain` (`[project.scripts]`) | `src/context_layer/commercial/domain.py:main` | — |
| cli | `context-layer-pages` (`[project.scripts]`; exit 0 ok, 1 invalid input, 2 argparse usage, 3 write failure) | `src/context_layer/commercial/pages.py:main` | — |

- [generic] Python surfaces are HTTP routes, CLI entry points (`[project.scripts]`), event handlers, or public module APIs; add one row per surface when it ships.
- [proposed] Add these kinds when they ship: `mcp` (one row per tool, identifier `<server>.<tool>`), `hook` (identifier = settings event + matcher + file), `cli` (`scripts/<name>.py` or `[project.scripts]` name).
- [generic] `contract` holds a `docs/requirements/<kind>.md#<name>` anchor or `—`, never inline contract text.

A story that ships a new surface appends a row here — a pointer only; the contract
itself stays in docs/requirements/.
