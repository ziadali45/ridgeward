"""Handlers for export, import, and backup commands.

Split from ``handlers_ops``, which keeps incident,
equipment, condition, and report handlers. These three move
records or the whole database file across the tool's edge,
so their file and format handling lives together.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from ridgeward import backup, exports_render, transfer
from ridgeward.config import Settings
from ridgeward.errors import ValidationError
from ridgeward.handlers_common import Result, actor
from ridgeward.store import Store


def cmd_export(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    if args.format == "csv":
        text = exports_render.export_csv(store.conn, args.kind)
    else:
        text = exports_render.export_json(store.conn, args.kind)
    if args.output:
        exports_render.write_export(Path(args.output), text)
        return {"written": args.output, "kind": args.kind, "format": args.format}, 0
    return text, 0

def cmd_import(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    actor_name = actor(settings)
    source = Path(args.file)
    if not source.exists():
        raise ValidationError(f"import file {source} does not exist", code="file_not_found")
    fmt = args.format or source.suffix.lstrip(".").lower()
    if fmt not in ("json", "csv"):
        raise ValidationError(
            "import format must be json or csv; pass --format", code="invalid_choice"
        )
    records = transfer.parse_import_payload(source.read_text(encoding="utf-8"), args.kind, fmt)
    result = transfer.import_records(store, actor_name, args.kind, records)
    return result, 1 if int(str(result["failed_count"])) else 0

def cmd_backup(store: Store, settings: Settings, args: argparse.Namespace) -> Result:
    return backup.backup_database(store, Path(args.destination), force=args.force), 0
