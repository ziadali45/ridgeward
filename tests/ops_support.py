"""Seed builders for the operations-analytics suites.

Analytics are read-only reports over registers other suites already
exercise through the CLI, so these seeds insert register rows
directly with exact values and let each test assert the derived
numbers to the unit. ``put`` fills the audit stamps every register
carries; everything else is stated by the test.
"""

import sqlite3

from conftest import Cli

STAMP = "2026-01-01T00:00:00"


def put(cli: Cli, table: str, **columns: object) -> int:
    """Insert one register row; returns its id."""
    conn = sqlite3.connect(cli.db_path)
    try:
        present = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
        for stamp_column in ("created_at", "updated_at"):
            if stamp_column in present:
                columns.setdefault(stamp_column, STAMP)
        names = ", ".join(columns)
        marks = ", ".join("?" for _ in columns)
        cursor = conn.execute(
            f"INSERT INTO {table} ({names}) VALUES ({marks})", tuple(columns.values())
        )
        conn.commit()
        return int(cursor.lastrowid or 0)
    finally:
        conn.close()


def zone(cli: Cli, code: str = "T-01", kind: str = "trail") -> int:
    return put(cli, "zones", code=code, name=f"Zone {code}", kind=kind)


def member(cli: Cli, code: str = "M-01", role: str = "lead", status: str = "active") -> int:
    return put(
        cli,
        "members",
        code=code,
        name=f"Member {code}",
        role=role,
        status=status,
        joined_on="2024-01-01",
    )
