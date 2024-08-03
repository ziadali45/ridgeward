"""Core command definitions: setup, overview, audit, transfer, backup.

Split from parser_ops: incident, equipment, condition, and
report command groups stay there; the core group that
creates and inspects the database itself lives here.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_ops, handlers_transfer
from ridgeward.exports import EXPORT_KINDS
from ridgeward.transfer import IMPORT_KINDS


def add_core_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    """Setup, overview, audit, transfer, and backup command definitions."""
    init = sub.add_parser("init", help="create or migrate the database")
    init.set_defaults(handler=handlers_ops.cmd_init, creates_db=True)

    dashboard = sub.add_parser("dashboard", help="operational snapshot counts")
    dashboard.set_defaults(handler=handlers_ops.cmd_dashboard)

    health = sub.add_parser("health", help="database health checks with evidence")
    health.set_defaults(handler=handlers_ops.cmd_health)

    metrics = sub.add_parser("metrics", help="table counts and open-work gauges")
    metrics.add_argument("--format", choices=("text", "prometheus"), default="text")
    metrics.set_defaults(handler=handlers_ops.cmd_metrics)

    errors_parser = sub.add_parser("errors", help="inspect the local error journal")
    errors_sub = errors_parser.add_subparsers(dest="errors_command", required=True)
    errors_list = errors_sub.add_parser("list", help="list recent error events")
    errors_list.add_argument("--code")
    errors_list.add_argument("--command", dest="command_filter")
    errors_list.add_argument("--actor", dest="actor_filter")
    errors_list.add_argument("--exit-code", dest="exit_code_filter", type=int)
    errors_list.add_argument("--since")
    errors_list.add_argument("--until")
    errors_list.add_argument("--limit", type=int, default=50)
    errors_list.set_defaults(handler=handlers_ops.cmd_errors_list)
    errors_summary = errors_sub.add_parser("summary", help="error counts by code and command")
    errors_summary.add_argument("--days", type=int, default=30)
    errors_summary.set_defaults(handler=handlers_ops.cmd_errors_summary)
    errors_trend = errors_sub.add_parser("trend", help="daily error counts, quiet days included")
    errors_trend.add_argument("--days", type=int, default=14)
    errors_trend.set_defaults(handler=handlers_ops.cmd_errors_trend)
    errors_prune = errors_sub.add_parser("prune", help="delete old error events")
    errors_prune.add_argument("--older-than-days", type=int, required=True)
    errors_prune.set_defaults(handler=handlers_ops.cmd_errors_prune)

    audit_parser = sub.add_parser("audit", help="inspect the audit trail")
    audit_sub = audit_parser.add_subparsers(dest="audit_command", required=True)
    audit_list = audit_sub.add_parser("list", help="list recent audit entries")
    audit_list.add_argument("--entity")
    audit_list.add_argument("--limit", type=int, default=50)
    audit_list.set_defaults(handler=handlers_ops.cmd_audit_list)

    export = sub.add_parser("export", help="export records as JSON or CSV")
    export.add_argument("kind", choices=EXPORT_KINDS)
    export.add_argument("--format", choices=("json", "csv"), default="json")
    export.add_argument("--output", help="write to this file instead of stdout")
    export.set_defaults(handler=handlers_transfer.cmd_export)

    import_parser = sub.add_parser("import", help="import records from JSON or CSV")
    import_parser.add_argument("kind", choices=IMPORT_KINDS)
    import_parser.add_argument("file")
    import_parser.add_argument("--format", choices=("json", "csv"))
    import_parser.set_defaults(handler=handlers_transfer.cmd_import)

    backup_parser = sub.add_parser("backup", help="back up the database file")
    backup_parser.add_argument("destination")
    backup_parser.add_argument("--force", action="store_true")
    backup_parser.set_defaults(handler=handlers_transfer.cmd_backup)

    restore = sub.add_parser("restore", help="restore the database from a backup")
    restore.add_argument("source")
    restore.add_argument("--force", action="store_true")
    restore.set_defaults(handler=None, restore=True)
