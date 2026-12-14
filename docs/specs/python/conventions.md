# python conventions

<!-- Harness scaffold: STRUCTURE only. Team-owned; `harness generate` never rewrites it. -->
<!-- Fill every CORE section below. Under OPTIONAL, keep only the sections that apply to -->
<!-- this stack and DELETE the heading+slot of the rest BEFORE filling. -->
<!-- Deletion is safe: OPTIONAL slots use the word OPTIONAL (not TODO) so the lint does not -->
<!-- nag for them; CORE TODO slots are nagged until filled — that is intentional. -->
<!-- A section that outgrows this file can move to its own file under docs/specs/ — add -->
<!-- a docs/specs/specs.json entry for it. -->

## Idioms

- [project-specific] No `*.py` source exists yet (0 files outside `.venv`); Python appears only in `.claude/rules/*.md` examples. Target is Python 3.12 (`harness.yaml`, stacks[python]).
- [proposed] Develop scripts, skill helpers, hooks and MCP tools in Jupytext `.py` notebooks under `dev/notebooks/` first; promote to committed code before merge. Rules: `python/dev-workflow.md`.
- [proposed] Notebook cells: imports and config in the first cell; no cell depends on a hidden earlier state; no outputs committed.
- [generic] Type-hint public functions; use `X | None` over `Optional[X]` (PEP 604, native in 3.12).
- [generic] Use `pathlib.Path` for filesystem paths; use `dataclasses` or `typing.NamedTuple` for plain data holders.
- [generic] Keep modules free of import-time side effects; put entry-point logic under `if __name__ == "__main__":`.

## Error handling

- [project-specific] Caller-scoped lookups return `None` for a foreign owner and the handler maps it to 404, not 403 (see .claude/rules/security-baseline.md:71).
- [generic] Raise specific exception classes; never bare `except:` and never `except Exception: pass`.
- [generic] Wrap lower-level errors with `raise NewError(...) from exc` to keep the cause chain.
- [generic] Use stable error codes in responses (e.g. `"not_found"`); keep stack traces and internal detail in logs only.

## Anti-patterns

- [project-specific] Do not log tokens, emails, or raw user input; log opaque ids only (see .claude/rules/security-baseline.md:19).
- [generic] No mutable default arguments (`def f(x=[])`).
- [generic] No `print()` for diagnostics in library code; use `logging.getLogger(__name__)`.
- [generic] No `import *`; no unpinned dependency installs.
- [proposed] No `print()` to stdout in MCP servers or hooks: stdout carries the protocol or the JSON decision. Log to stderr.
- [proposed] Package or service code never imports from `dev/notebooks/`, `scripts/`, or `.claude/`.
- [proposed] No `subprocess` with `shell=True` on interpolated input; pass an argument list.
- [proposed] No `.ipynb` with outputs in git.

## Examples

BAD (logs PII and a token; see .claude/rules/security-baseline.md:44):

```python
log.info(f"User {user.email} logged in with token {token}")
```

GOOD (opaque id only; see .claude/rules/security-baseline.md:56):

```python
log.info("User logged in", extra={"user_id": user.id})
```

BAD (generic `except` swallows the error) [generic]:

```python
try:
    load_model(path)
except Exception:
    pass
```

GOOD (specific type, cause preserved) [generic]:

```python
try:
    load_model(path)
except FileNotFoundError as exc:
    raise ModelLoadError(path) from exc
```

## References

- `.claude/rules/security-baseline.md` — cross-cutting logging and input-validation rules; Python examples at lines 41-71.
- `.claude/rules/project-standards.md` — read `ruff.toml` / `pyproject.toml [tool.ruff]` / `.pre-commit-config.yaml` before writing code; none exist yet.
- `harness.yaml` — declares the `python` 3.12 stack with paths `**`.

## Security (stack-specific)

- [project-specific] Validate untrusted input at trust boundaries and re-validate in the service layer (see .claude/rules/security-baseline.md:20).
- [generic] Use `secrets`, not `random`, for tokens; reference secrets by env-var name, never literal values.
- [generic] Parameterise SQL through driver bindings; never build queries with f-strings.

## Logging, config & observability

- [project-specific] Log opaque identifiers only (`user_id`, `resource_id`) (see .claude/rules/security-baseline.md:19).
- [generic] Use `logging` with module-level loggers; configure handlers only in the entry point.
- [generic] Read config from environment variables at startup; fail fast when a required variable is missing.
- [proposed] Scripts, notebooks and MCP servers log to stderr; hook stdout is reserved for the JSON decision.

## Dependency, build & CI

- [project-specific] Package manager: uv. `pyproject.toml` is the single manifest; `uv.lock` is the lockfile. CI uses `uv sync --locked`.
- [project-specific] Interpreter: Python 3.12 (`.venv` on 3.12.16). `requires-python` is `>=3.12,<3.13`, matching Databricks Runtime 3.12.
- [project-specific] Lint and format: `ruff` (line length 100, rules E/F/I/UP/B/SIM). Typecheck: `mypy --strict`. Tests: `pytest`. Commands: `docs/config/project-commands.yaml`.
- [proposed] Dev-tool deps for the notebook/MCP workflow: jupytext, ipykernel, mcp. Add them to the `dev` group when the first notebook or MCP server needs them.
- [generic] Pin dependencies in a lockfile; run formatter and linter in CI on every PR (`ci: github-actions` in `harness.yaml`).
- [generic] Run tests with `pytest`; name test files `test_*.py` under `tests/`.
