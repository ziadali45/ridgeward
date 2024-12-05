# Contributing

## Setup

```bash
uv sync --locked --extra dev
```

This is the same locked environment CI and the Dockerfile use; do not
install the dev extra with pip, which would drift from `uv.lock`.

The only runtime dependency is `sentry-sdk`, used solely for opt-in
error tracking; the dev extra pins pytest, ruff, mypy, and coverage.
Editors should honour `.editorconfig`; a guard test enforces its
whitespace contract on the tracked tree.

## Checks

All of these must pass before a change lands:

```bash
.venv/bin/ruff check src tests
.venv/bin/ruff format --check src tests
.venv/bin/mypy
PYTHONPATH=src .venv/bin/python -m pytest
PYTHONPATH=src .venv/bin/coverage run -m pytest && .venv/bin/coverage report
```

## Ground rules

- Domain rules live in the domain modules (`members`, `shifts`,
  `incidents`, and so on). CLI handlers stay thin: map arguments, call
  the domain, pick the exit code.
- Invalid input fails loudly with a typed error and a stable code.
  Never silently clamp, default, or skip.
- Every mutation is audited with a required actor and runs inside one
  write transaction; check-then-write rules re-read inside the lock.
- Schema changes are new append-only migrations in `migrations.py`;
  never edit a released migration.
- Tests go through the real entry point and assert exact values, error
  codes, and exit codes.
- Keep modules focused; split at real seams before a file grows past
  roughly 300 lines.
- Update `CHANGELOG.md` under Unreleased and the docs in the same
  change when behaviour or flags change.
