"""Error-journal schema.

Migration 22 adds the local error journal: every typed domain error
the CLI reports is recorded with its stable code, command, and exit
code, so recurring refusals (a misconfigured roster rule, a stale
client script) are visible in aggregate instead of only in the
terminal that happened to run the command. Messages are the same
operator-facing text the CLI prints; no record contents are stored.
"""

from __future__ import annotations

JOURNAL_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        22,
        """
        CREATE TABLE error_events (
            id INTEGER PRIMARY KEY,
            at TEXT NOT NULL,
            code TEXT NOT NULL,
            exit_code INTEGER NOT NULL,
            command TEXT NOT NULL DEFAULT '',
            actor TEXT NOT NULL DEFAULT '',
            message TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX idx_error_events_code_at ON error_events(code, at);
        CREATE INDEX idx_error_events_at ON error_events(at);
        """,
    ),
)
