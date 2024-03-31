"""Command path naming and best-effort error journaling for the CLI.

Split from ``cli``: naming the leaf command from the parsed
namespace, and recording one error event without ever masking
the original error. Argument parsing and the entry point stay
in ``cli``.
"""

from __future__ import annotations

import argparse
import logging

from ridgeward import error_journal
from ridgeward.observability import log_event
from ridgeward.store import Store


def command_path(args: argparse.Namespace) -> str:
    """The full leaf command, e.g. ``member show`` rather than ``member``.

    Error tracking and structured logs name the leaf so a refusal can
    be traced to the exact command that produced it. The top-level
    dest is ``command`` and each group adds one ``<group>_command``
    dest; both are read from the parsed namespace, never from raw
    argv, so flag values cannot leak into the recorded path.
    """
    parts = [str(args.command)] if args.command else []
    parts.extend(
        str(value)
        for key, value in vars(args).items()
        if key.endswith("_command") and isinstance(value, str) and value
    )
    return " ".join(parts)


def journal_best_effort(
    store: Store | None, logger: logging.Logger, event: error_journal.ErrorEvent
) -> None:
    """Record one error event, never masking the original error.

    The journal is best-effort evidence: if the write itself fails
    -- a locked or damaged database is exactly when errors matter
    -- the failure is logged by exception type only and the
    original error still renders with its own code and exit.
    """
    if store is None:
        return
    try:
        error_journal.record(store.conn, event)
    except Exception as journal_exc:
        log_event(
            logger,
            logging.WARNING,
            "error_journal_failed",
            error=type(journal_exc).__name__,
        )
