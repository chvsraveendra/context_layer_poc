# python architecture

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->

## Layering & dependency rules

- [project-specific] No Python source exists outside `.venv/` yet. Planned entry points and their workflow: `python/dev-workflow.md`.
- [generic] Dependency direction: entry points (CLI, jobs, API handlers) → services → domain; infrastructure (Databricks/Genie clients, file/IO) implements interfaces the services define.
- [generic] Domain modules import only the standard library and other domain modules; no imports from entry-point, infrastructure, or Databricks SDK modules.
- [generic] Forbidden: domain → infrastructure, infrastructure → entry point, and any import cycle between top-level packages.
- [proposed] Entry points are thin: CLI scripts (`scripts/`), MCP servers (`src/context_layer/mcp/`), Python hooks (`.claude/hooks/`), Databricks jobs. Each calls services and holds no business logic.
- [proposed] Dev notebooks (`dev/notebooks/`) sit outside the package. They may import the package. Nothing imports them, and `src/` never reads from `dev/`.
- [proposed] Python hooks are self-contained, stdlib-only entry points. They import no `context_layer` module, so they run without the venv's packages.
- [proposed] Forbidden: any package code importing `scripts/`, `dev/`, or `.claude/`.
- [generic] Enforce boundaries with an import-boundary check in CI (github-actions), failing the build on a forbidden import.
- [generic] SDK and network I/O stay at the edge: construct clients once in an composition root, pass them in by parameter.
- [generic] Config is read at the entry point and passed down as typed values, not read from environment inside domain code.

BAD/GOOD (illustrative; no project code exists yet):

```python
# BAD: domain module reaches into the entry-point layer
# context_layer/domain/ontology.py
from context_layer.api.routes import router  # forbidden: domain -> api
```

```python
# GOOD: entry point depends on the service; service depends on domain only
# context_layer/api/routes.py
from context_layer.services.ontology_service import OntologyService
```

## Module ownership

- [generic] One package per concern under `context_layer/` (domain, services, infrastructure, entry points); a module that needs "and" in its name is split.
- [generic] Public API is exposed via each package's `__init__.py` `__all__`; underscore-prefixed modules are private to their package.

## Error & I/O boundaries

- [generic] Validate external input (files, Genie responses, Databricks API payloads) at the infrastructure boundary and convert to domain types before it reaches services.
- [generic] Every network call has an explicit timeout and bounded retries with exponential backoff and jitter, owned by the infrastructure layer.
