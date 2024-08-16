"""Negative-answer rules for declared handlers.

Split from ``handlers_common``: when a payload should exit
non-zero -- rows found, a count non-zero, a flag asking to
surface rows -- lives here, while handler construction and
argument binding stay there. ``handlers_common`` re-exports
these names, so command modules keep one import.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

Negative = Callable[[object, argparse.Namespace], bool]


def rows_negative(payload: object, _args: argparse.Namespace) -> bool:
    """A list answer is negative when it found something to report."""
    return isinstance(payload, list) and bool(payload)

def rows_where(field: str, *values: object) -> Negative:
    """A list answer is negative when a row's field matches.

    With values stated, a row matches when its field holds one of
    them; with none, when the field is truthy -- the overdue and
    open-status list rules every area stated by hand.
    """

    def check(payload: object, _args: argparse.Namespace) -> bool:
        return isinstance(payload, list) and any(
            isinstance(row, dict)
            and (row.get(field) in values if values else bool(row.get(field)))
            for row in payload
        )

    return check

def _record_negative(check: Callable[[dict[str, object]], bool]) -> Negative:
    """A record answer is negative when ``check`` holds for it."""

    def negative(payload: object, _args: argparse.Namespace) -> bool:
        return isinstance(payload, dict) and check(payload)

    return negative

def key_negative(key: str) -> Negative:
    """A record answer is negative when one of its counts is non-zero."""
    return _record_negative(lambda payload: bool(payload.get(key)))

def keys_negative(*keys: str) -> Negative:
    """A record answer is negative when any of its counts is non-zero."""
    return _record_negative(lambda payload: any(payload.get(key) for key in keys))

def value_negative(key: str, value: object) -> Negative:
    """A record answer is negative when one field holds a named value."""
    return _record_negative(lambda payload: payload.get(key) == value)

def flag_rows_negative(flag: str) -> Negative:
    """Rows are negative only when the caller asked to surface them."""

    def check(payload: object, args: argparse.Namespace) -> bool:
        return bool(vars(args)[flag]) and rows_negative(payload, args)

    return check

def always_negative(_payload: object, _args: argparse.Namespace) -> bool:
    """A partial answer: recorded, but never reported as success."""
    return True
