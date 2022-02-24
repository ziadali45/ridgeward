"""Backup and restore of the SQLite database file.

Backups use SQLite's online backup API so a live database copies
consistently, land with 0600 permissions, and refuse to overwrite an
existing file unless explicitly forced. Restore validates the candidate
(integrity check plus schema version) before it replaces anything.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import sqlite3
from pathlib import Path

from ridgeward.errors import ConflictError, EnvironmentError_, ValidationError
from ridgeward.migrations import SCHEMA_VERSION
from ridgeward.store import Store


def _check_destination(path: Path, force: bool, what: str) -> None:
    if path.exists() and not force:
        raise ConflictError(
            f"{what} {path} already exists; pass --force to overwrite it",
            code="destination_exists",
        )
    if path.is_dir():
        raise ValidationError(f"{what} path {path} is a directory", code="invalid_path")


def backup_database(store: Store, destination: Path, *, force: bool = False) -> dict[str, object]:
    _check_destination(destination, force, "backup")
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists():
        destination.unlink()
    fd = os.open(destination, os.O_CREAT | os.O_WRONLY, 0o600)
    os.close(fd)
    target = sqlite3.connect(destination)
    try:
        store.conn.backup(target)
    finally:
        target.close()
    with contextlib.suppress(OSError):
        destination.chmod(0o600)
    return {
        "backup": str(destination),
        "bytes": destination.stat().st_size,
        "schema_version": store.schema_version(),
    }


def validate_backup(path: Path) -> int:
    if not path.exists():
        raise EnvironmentError_(f"backup file {path} does not exist", code="backup_not_found")
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        integrity = conn.execute("PRAGMA integrity_check").fetchone()
        if integrity is None or integrity[0] != "ok":
            raise ValidationError(
                f"backup {path} failed its integrity check", code="backup_corrupt"
            )
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'"
            ).fetchall()
        }
        if "meta" not in tables or "members" not in tables:
            raise ValidationError(
                f"backup {path} is not a Ridgeward database", code="backup_invalid"
            )
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        version = int(row[0]) if row else 0
    except sqlite3.DatabaseError as exc:
        raise ValidationError(
            f"backup {path} is not a readable SQLite database: {exc}",
            code="backup_invalid",
        ) from None
    finally:
        conn.close()
    if version > SCHEMA_VERSION:
        raise ValidationError(
            f"backup schema version {version} is newer than this tool supports ({SCHEMA_VERSION})",
            code="backup_too_new",
        )
    if version == 0:
        raise ValidationError(f"backup {path} has no schema version", code="backup_invalid")
    return version


def restore_database(db_path: Path, source: Path, *, force: bool = False) -> dict[str, object]:
    version = validate_backup(source)
    if db_path.exists() and not force:
        raise ConflictError(
            f"database {db_path} already exists; pass --force to replace it",
            code="destination_exists",
        )
    db_path.parent.mkdir(parents=True, exist_ok=True)
    staging = db_path.with_suffix(db_path.suffix + ".restore-tmp")
    shutil.copyfile(source, staging)
    with contextlib.suppress(OSError):
        staging.chmod(0o600)
    staging.replace(db_path)
    for suffix in ("-wal", "-shm", "-journal"):
        sidecar = Path(str(db_path) + suffix)
        if sidecar.exists():
            sidecar.unlink()
    return {
        "restored_from": str(source),
        "database": str(db_path),
        "schema_version": version,
        "bytes": db_path.stat().st_size,
    }
