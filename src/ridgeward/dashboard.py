"""One-screen operational dashboard for the morning briefing.

The counts live as data beside their areas -- patrol, mountain,
visitor, stay -- each ``dashboard_*`` module stating the rules
its counts read by. This module runs the groups in that order
and merges them, preserving the key order the single statement
produced; the windowed operational reports stay in ``reports``.
"""

from __future__ import annotations

import sqlite3

from ridgeward import timeutil
from ridgeward.dashboard_mountain import MOUNTAIN_COUNTS
from ridgeward.dashboard_patrol import PATROL_COUNTS
from ridgeward.dashboard_stay import STAY_COUNTS
from ridgeward.dashboard_visitor import VISITOR_COUNTS


def _count_group(
    conn: sqlite3.Connection, fragments: tuple[str, ...], params: dict[str, str]
) -> dict[str, object]:
    """Run one area's aliased count fragments as a single-row select."""
    row = conn.execute("SELECT " + ", ".join(fragments), params).fetchone()
    return dict(row)


def dashboard(conn: sqlite3.Connection) -> dict[str, object]:
    """One-screen operational snapshot for the morning briefing.

    The counts live as data beside their areas -- patrol, mountain,
    visitor, stay -- each module stating the rules its counts read
    by. Groups run in that order and merge, preserving the key
    order the single statement produced.
    """
    params = {
        "today": timeutil.format_date(timeutil.today_utc()),
        "moment": timeutil.now_stamp(),
    }
    board: dict[str, object] = {}
    for fragments in (PATROL_COUNTS, MOUNTAIN_COUNTS, VISITOR_COUNTS, STAY_COUNTS):
        board.update(_count_group(conn, fragments, params))
    return board
