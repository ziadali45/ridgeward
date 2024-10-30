"""Gate scan verdict: the accept/refuse decision at the lift.

Recording a scan stays in ``ticket_scans``; whether it is
accepted is decided here, checks in a fixed order so the
reason names the first thing wrong -- closed gate, pass
status, validity window, blackout date, zone scope, duplicate
inside the gate window, and finally the points balance.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, ticket_blackouts, ticketing_common, timeutil

_STATUS_REASONS = {"suspended": "suspended", "lost": "lost", "refunded": "refunded"}


def last_accepted_minutes(
    conn: records.Connection, pass_pk: int, gate_pk: int, scanned: datetime
) -> int | None:
    """Whole minutes since the previous accepted scan at this gate."""
    row = conn.execute(
        "SELECT MAX(scanned_at) AS last_at FROM ticket_scans WHERE pass_id = ? "
        "AND gate_id = ? AND result = 'accepted' AND scanned_at <= ?",
        (pass_pk, gate_pk, timeutil.format_datetime(scanned)),
    ).fetchone()
    if row is None or row["last_at"] is None:
        return None
    previous = timeutil.parse_stored_datetime(str(row["last_at"]))
    return int((scanned - previous).total_seconds()) // 60


def verdict(
    conn: records.Connection,
    holder_pass: dict[str, object],
    gate: dict[str, object],
    scanned: datetime,
    minutes_since_last: int | None,
) -> tuple[str, bool]:
    """The refusal reason for a scan, or ok; plus the duplicate flag."""
    if gate["status"] != "open":
        return "gate_closed", False
    status = str(holder_pass["status"])
    if status in _STATUS_REASONS:
        return _STATUS_REASONS[status], False
    scan_day = scanned.date()
    if status == "expired" or scan_day > timeutil.parse_stored_date(
        str(holder_pass["valid_until"])
    ):
        return "expired", False
    if scan_day < timeutil.parse_stored_date(str(holder_pass["valid_from"])):
        return "not_yet_valid", False
    product_pk = _product_pk(conn, holder_pass)
    if ticket_blackouts.is_blackout(conn, product_pk, scan_day):
        return "blackout", False
    scope = holder_pass["zone_code"]
    if scope is not None and scope != gate["zone_code"]:
        return "wrong_zone", False
    window = ticketing_common.num(gate, "duplicate_window_minutes")
    if minutes_since_last is not None and window > 0 and minutes_since_last <= window:
        return "duplicate_scan", True
    if holder_pass["product_kind"] == "points" and ticketing_common.num(
        holder_pass, "points_balance"
    ) < ticketing_common.num(gate, "points_cost"):
        return "points_exhausted", False
    return "ok", False


def _product_pk(conn: records.Connection, holder_pass: dict[str, object]) -> int:
    row = conn.execute(
        "SELECT product_id FROM ticket_passes WHERE id = ?", (holder_pass["id"],)
    ).fetchone()
    return int(row["product_id"])
