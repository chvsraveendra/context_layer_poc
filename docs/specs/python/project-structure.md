# python project structure

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->

## Project structure

- [project-specific] Python stack declared as version `'3.12'` with scope `**` (see harness.yaml:13-17).
- [generic] Use a src layout: application code in `src/<pkg>/`, tests in `tests/`. Keeps imports resolved against the installed package, not the working directory.
- [generic] One top-level package per concern. Modules in one package import another package only through its public `__init__.py` exports, never its `_`-prefixed modules.
- [generic] `pyproject.toml` at repo root is the single manifest: PEP 621 metadata plus `[tool.ruff]` and `[tool.pytest.ini_options]`.
- [generic] Re-export public API explicitly from each package `__init__.py` with `__all__`.

BAD / GOOD (generic):
```python
# src/<pkg>/loader.py: network call at import time
import requests

DATA = requests.get(URL, timeout=10).json()
```
```python
# src/<pkg>/loader.py: work happens inside a function
import requests


def load_data(url: str, timeout: float = 10.0) -> dict:
    return requests.get(url, timeout=timeout).json()
```

## Entry points

- [generic] `src/<pkg>/__main__.py` makes `python -m <pkg>` runnable.
- [generic] CLI entry: declare under `[project.scripts]` in `pyproject.toml`, pointing at a `main()` function.
- [generic] Worker or long-running process: `main()` in its own module, started by a console script or `__main__.py`. No work on import.
- [proposed] MCP server: `src/<pkg>/mcp/<server>.py` with `main()`, run as `python -m <pkg>.mcp.<server>`.
- [proposed] Python hook: `.claude/hooks/<name>.py` with `main()`; stdin JSON in, stdout JSON out.
- [generic] No Python entry file exists yet. Add the first one using the pattern above. Workflow: `python/dev-workflow.md`.

BAD / GOOD (generic):
```python
# src/<pkg>/cli.py: starts work on import
run_pipeline(load_config())
```
```python
# src/<pkg>/cli.py: explicit entry point
def main() -> int:
    run_pipeline(load_config())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

## Where things live

| folder | owns | add a new … here |
|---|---|---|
| [generic] `src/<pkg>/` | importable application code | module or subpackage |
| [generic] `tests/` | pytest tests mirroring `src/<pkg>/` | `test_<module>.py` |
| [generic] `scripts/` | one-off dev or ops scripts, never imported by the package | script with `main()` and an `if __name__ == "__main__"` guard |
| [proposed] `dev/notebooks/` | exploratory Jupytext `.py` notebooks; prototyping home for scripts, skills, hooks, MCP tools | `<topic>.py` with `# %%` cells; never imported |
| [proposed] `src/<pkg>/mcp/` | MCP server modules | `<server>.py`: thin typed tools calling services |
| [proposed] `.claude/hooks/` | Python hooks (alongside existing Node `.mjs` hooks) | stdlib-only `<name>.py` with `decide()` and `main()` |
| [proposed] `.claude/skills/<name>/scripts/` | helper code for one skill | stdlib-only `<name>.py`; SKILL.md names it by path |
