"""Structured logging, health checks, and operational metrics.

Logs are single-line JSON on stderr so stdout stays clean for command
output and ``--json`` payloads. Log records carry an event name and small
structured fields only: never database contents, patient details, or
credentials. The default level is WARNING; ``--log-level info`` (or
``RIDGEWARD_LOG_LEVEL``) turns on per-command lifecycle events.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import sys
from pathlib import Path

from ridgeward import __version__, timeutil
from ridgeward.config import LOG_LEVELS
from ridgeward.errors import ValidationError
from ridgeward.migrations import SCHEMA_VERSION


class JsonLogFormatter(logging.Formatter):
    """Render each record as one JSON object with its structured fields."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "at": timeutil.now_stamp(),
            "level": record.levelname.lower(),
            "logger": record.name,
            "event": record.getMessage(),
        }
        fields = record.__dict__.get("fields")
        if isinstance(fields, dict):
            payload.update(fields)
        if record.exc_info and record.exc_info[0] is not None:
            payload["exception"] = record.exc_info[0].__name__
        return json.dumps(payload, sort_keys=True)


def configure_logging(level_name: str) -> logging.Logger:
    """Configure the ridgeward logger once per process invocation."""
    clean = level_name.strip().lower()
    if clean not in LOG_LEVELS:
        raise ValidationError(
            f"log level must be one of {', '.join(LOG_LEVELS)}, got {level_name!r}",
            code="invalid_choice",
        )
    logger = logging.getLogger("ridgeward")
    logger.setLevel(getattr(logging, clean.upper()))
    logger.propagate = False
    for handler in list(logger.handlers):
        logger.removeHandler(handler)
        handler.close()
    handler = logging.StreamHandler(sys.stderr)
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    return logger


def log_event(logger: logging.Logger, level: int, event: str, **fields: object) -> None:
    logger.log(level, event, extra={"fields": fields})


def health(conn: sqlite3.Connection, db_path: Path) -> dict[str, object]:
    """Answer whether the database is usable, with the evidence attached."""
    integrity_rows = conn.execute("PRAGMA integrity_check").fetchall()
    integrity = [str(row[0]) for row in integrity_rows]
    fk_violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    version_row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
    schema_version = int(version_row["value"]) if version_row is not None else 0
    checks = {
        "database_exists": db_path.exists(),
        "integrity_ok": integrity == ["ok"],
        "foreign_keys_ok": len(fk_violations) == 0,
        "schema_current": schema_version == SCHEMA_VERSION,
    }
    healthy = all(checks.values())
    return {
        "error_tracking": _error_tracking(conn),
        "status": "ok" if healthy else "degraded",
        "version": __version__,
        "database": str(db_path),
        "schema_version": schema_version,
        "supported_schema_version": SCHEMA_VERSION,
        "integrity": integrity,
        "foreign_key_violations": len(fk_violations),
        "checks": checks,
    }


def _error_tracking(conn: sqlite3.Connection) -> dict[str, object]:
    """Recent journal evidence for the health answer.

    Status stays about database usability; a spike of internal errors
    is evidence an operator or scraper can alert on without turning
    the container healthcheck into a bug detector. A database too
    damaged to hold the journal still answers, with zeroes.
    """
    present = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'error_events'"
    ).fetchone()
    if present is None:
        return {
            "journal_present": False,
            "events_7d": 0,
            "internal_errors_24h": 0,
            "last_internal_error_at": None,
        }
    row = conn.execute(
        "SELECT (SELECT COUNT(*) FROM error_events "
        "  WHERE at >= datetime('now', '-7 days')) AS events_7d, "
        "(SELECT COUNT(*) FROM error_events WHERE code = 'internal_error' "
        "  AND at >= datetime('now', '-1 day')) AS internal_24h, "
        "(SELECT MAX(at) FROM error_events WHERE code = 'internal_error') AS last_internal"
    ).fetchone()
    return {
        "journal_present": True,
        "events_7d": int(row["events_7d"]),
        "internal_errors_24h": int(row["internal_24h"]),
        "last_internal_error_at": row["last_internal"],
    }
