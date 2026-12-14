# python dev workflow: notebooks, scripts, skills, hooks, MCP

<!-- Team-owned spec. No prior convention exists in this repo, so every rule is [proposed] -->
<!-- and follows framework practice. Change a rule here, then the code follows. -->

## Default: notebook first

- [proposed] Every new script, skill helper, hook, or MCP tool starts as a notebook in `dev/notebooks/`.
- [proposed] Format: Jupytext percent `.py` (`# %%` cells). It opens as a notebook in VS Code, diffs cleanly, lints with ruff, and stores no outputs.
- [proposed] Pair to `.ipynb` only for a shared render. Strip outputs before commit.
- [proposed] Kernel: project `.venv`. "Run All" from a fresh kernel must succeed top to bottom.
- [proposed] A notebook is a prototype. Nothing imports it: not `src/`, `tests/`, `scripts/`, `.claude/hooks/`, or the MCP server.
- [proposed] `dev/notebooks/` not `notebooks/`: `databricks.md` reserves `notebooks/` for Databricks entry points.

## Promotion: notebook to committed code

Promote when anything other than the notebook needs the logic.

| target | promote to | must have |
|---|---|---|
| script | `scripts/<name>.py` | `main() -> int`, argparse, `if __name__ == "__main__"` guard, pytest on the pure function |
| skill helper | `.claude/skills/<skill>/scripts/<name>.py` if stdlib-only, else `src/context_layer/skills/<name>.py` | same as script |
| Python hook | `.claude/hooks/<name>.py` | stdlib-only single file; pure `decide(event) -> dict` plus `main()`; test by path |
| MCP tool | `src/context_layer/mcp/<server>.py` | typed signature; tool body calls a service; tool-level test |

- [proposed] Keep function names through promotion. The notebook then imports from the installed package (`pip install -e .`).
- [proposed] Promote on the first non-notebook caller, not the third. Tests exist before merge.

BAD:
```python
# src/context_layer/services/x.py
from dev.notebooks.explore_rx import parse_rx  # package imports a notebook
```

GOOD:
```python
# dev/notebooks/explore_rx.py  (notebook imports the package)
from context_layer.services.rx import parse_rx
```

## Scripts

- [proposed] `scripts/` holds dev and ops scripts. Nothing in `src/` imports them.
- [proposed] Exit codes: `0` success, `1` failure, `2` usage error.
- [proposed] Results to stdout; logs to stderr.
- [proposed] Run from repo root with the project venv interpreter: `python scripts/<name>.py`.

## Skills

- [project-specific] A skill is `.claude/skills/<name>/SKILL.md`: markdown instructions only.
- [proposed] Code never lives inline in `SKILL.md`. It lives in a helper script, and the SKILL names the script by path.
- [proposed] Helper scripts follow the Scripts rules above.

## Hooks (Claude Code)

- [project-specific] Existing hooks in `.claude/hooks/` are Node `.mjs` files wired in `.claude/settings.json`. Do not port them. Python hooks coexist with them.
- [proposed] Python hook: stdlib-only, one file, no `context_layer` imports. It runs without the venv's packages.
- [proposed] Command form in settings: `python -I "${CLAUDE_PROJECT_DIR}/.claude/hooks/<name>.py"`. `-I` ignores env vars and the working directory on `sys.path`.
- [proposed] Input: JSON event on stdin. Output: JSON decision on stdout only.
- [proposed] Timeouts: PreToolUse hooks ≤ 10 s, since they sit on the Bash critical path. Existing blocking hooks use 5–10 s.
- [proposed] Blocking hooks deny by exit code 2 with the reason on stderr. Security checks fail closed: an internal exception denies.
- [proposed] Advisory hooks (format, dedup) fail open and log to stderr.
- [proposed] No network calls in hooks. If one is needed: explicit timeout and bounded retries (`performance-baseline`).
- [proposed] Interpreter: the hook command uses whichever `python` is on PATH. Stack is 3.12; check `python --version` before relying on it. Do not hard-code a machine path in settings.

## MCP servers

- [proposed] SDK: official Python `mcp` (FastMCP). Not in `.venv` yet. Add it with the first server (`reusability-baseline`: no dependency before a current requirement).
- [proposed] One server per module under `src/context_layer/mcp/`. Each server is a composition root for its process.
- [proposed] Tool body is thin: validate args, call a service, map domain errors to stable error codes.
- [proposed] Transport: stdio for local Claude Code. Register in `.mcp.json` as `python -m context_layer.mcp.<server>`.
- [proposed] Stdout is the protocol stream. Log to stderr only. Never `print` in a server.
- [proposed] Every tool: typed parameters, docstring as the description, explicit timeout on each outbound call, no secret values in results.
- [project-specific] `.mcp.json` lists one server today: `github` (remote HTTP). Leave it unchanged.

## Notebook hygiene

- [proposed] No secrets in notebooks. Read env vars by name in one config cell. The secret-scan hooks cover writes.
- [proposed] Sample data comes from `data/` only. The Commercial workbook is synthetic.
- [proposed] Lint notebooks with ruff like any `.py` file.
- [proposed] Notebooks are not tests. Tests for promoted code live in `tests/`.

## Open decisions

- [project-specific] Resolved: uv manages the environment (`pyproject.toml`, `uv.lock`). Interpreter is 3.12.
- [proposed] Still open: jupytext, ipykernel and mcp are not yet in the `dev` group. Add them with the first notebook or MCP server.
- [proposed] Record the notebook format and hook policy as ADRs once the team confirms them (`decide` skill).
