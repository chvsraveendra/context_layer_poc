# databricks API surface

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- The inventory of what databricks ALREADY exposes — check it before adding an endpoint, -->
<!-- command or event. Stack exposes nothing (UI-only)? Delete this file and its -->
<!-- docs/specs/specs.json entry. -->

## Inventory

| kind (http/rpc/cli/event/export) | identifier | handler (see file:line) | contract |
|---|---|---|---|

- [generic] No project-specific exposed surface verified; the table has no rows yet. Add a row only when a story ships a surface.
- [generic] Databricks CLI commands (`databricks <group> <verb>`) are the external surface for jobs, bundles and apps; record each one used by this project as its own row.
- [generic] Unity Catalog objects (tables, volumes, functions) are reached through SQL and the Files API; list a row per object the project writes to or reads from.
- [generic] Keep `handler` pointing at the code that calls the surface, not at Databricks documentation.

BAD:
```
| cli | jobs | somewhere | later |
```
GOOD (illustrative shape, no project file verified):
```
| cli | `databricks bundle deploy -t <target>` | <path>:<line> | docs/requirements/cli.md#bundle-deploy |
```

A story that ships a new surface appends a row here — a pointer only; the contract
itself stays in docs/requirements/.
