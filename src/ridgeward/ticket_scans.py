"""Gate scans: the accept/refuse verdict at the lift.

Every scan is recorded, accepted or refused, with a stable reason.
Checks run in a fixed order so the reason names the first thing
wrong: a closed gate, the pass status, the validity window, a
product blackout date, the zone scope, a duplicate scan inside the
gate window, and finally the points balance. An accepted points
scan deducts the gate cost in the same transaction; a refused scan
never deducts. A duplicate is flagged on the record as well as
refused, so pass-back attempts stay visible in reports.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import (
    records,
    snowmaking_common,
    terrain_common,
    ticket_gates,
    ticket_passes,
    ticket_products,
    ticketing_common,
    timeutil,
    validation,
)
from ridgeward import vocab_ticketing as vocab
from ridgeward.store import Store

_SCAN_SELECT = (
    "SELECT sc.*, pa.code AS pass_code, pa.holder_name AS holder_name, "
    "g.code AS gate_code, z.code AS zone_code FROM ticket_scans sc "
    "JOIN ticket_passes pa ON pa.id = sc.pass_id "
    "JOIN ticket_gates g ON g.id = sc.gate_id JOIN zones z ON z.id = g.zone_id "
)
_SCAN_FIELDS_TEXT = (
    "id pass_code holder_name gate_code zone_code scanned_at result reason "
    "points_deducted duplicate minutes_since_last notes"
)
_SCAN_FIELDS: tuple[str, ...] = tuple(_SCAN_FIELDS_TEXT.split())
_STATUS_REASONS = {"suspended": "suspended", "lost": "lost", "refunded": "refunded"}


def _scan_dict(row: sqlite3.Row) -> dict[str, object]:
    scan = records.row_dict(row, _SCAN_FIELDS)
    scan["duplicate"] = bool(ticketing_common.num(scan, "duplicate"))
    return scan


def _last_accepted_minutes(
    conn: sqlite3.Connection, pass_pk: int, gate_pk: int, scanned: datetime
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


def _verdict(
    conn: sqlite3.Connection,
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
    if ticket_products.is_blackout(conn, product_pk, scan_day):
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


def _product_pk(conn: sqlite3.Connection, holder_pass: dict[str, object]) -> int:
    row = conn.execute(
        "SELECT product_id FROM ticket_passes WHERE id = ?", (holder_pass["id"],)
    ).fetchone()
    return int(row["product_id"])


def record_scan(
    store: Store,
    actor: str,
    *,
    pass_code: str,
    gate_code: str,
    at: str | None = None,
    notes: str = "",
) -> dict[str, object]:
    scanned = terrain_common.event_datetime(at, "at")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        holder_pass = ticket_passes.get_pass(store.conn, pass_code)
        gate = ticket_gates.get_gate(store.conn, gate_code)
        minutes = _last_accepted_minutes(
            store.conn, records.record_id(holder_pass), records.record_id(gate), scanned
        )
        reason, duplicate = _verdict(store.conn, holder_pass, gate, scanned, minutes)
        accepted = reason == "ok"
        deducted = (
            ticketing_common.num(gate, "points_cost")
            if accepted and holder_pass["product_kind"] == "points"
            else 0
        )
        if deducted:
            store.conn.execute(
                "UPDATE ticket_passes SET points_balance = points_balance - ?, "
                "updated_at = ? WHERE id = ?",
                (deducted, stamp, holder_pass["id"]),
            )
        scan_pk = store.insert_audited(
            actor,
            "record",
            "ticket_scan",
            "INSERT INTO ticket_scans(pass_id, gate_id, scanned_at, result, reason, "
            "points_deducted, duplicate, minutes_since_last, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                holder_pass["id"],
                gate["id"],
                timeutil.format_datetime(scanned),
                "accepted" if accepted else "refused",
                reason,
                deducted,
                1 if duplicate else 0,
                minutes,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {
                "pass": holder_pass["code"],
                "gate": gate["code"],
                "result": "accepted" if accepted else "refused",
                "reason": reason,
            },
        )
        row = store.conn.execute(_SCAN_SELECT + "WHERE sc.id = ?", (scan_pk,)).fetchone()
        balance_after = ticket_passes.get_pass(store.conn, str(holder_pass["code"]))[
            "points_balance"
        ]
    scan = _scan_dict(row)
    scan["points_balance"] = balance_after
    return scan


def list_scans(
    conn: sqlite3.Connection,
    *,
    pass_code: str | None = None,
    gate_code: str | None = None,
    result: str | None = None,
    reason: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_result = validation.optional_choice(result, "result", vocab.SCAN_RESULTS)
    clean_reason = validation.optional_choice(reason, "reason", vocab.SCAN_REASONS)
    start, end = snowmaking_common.date_range(from_on, to_on)
    pass_pk = records.record_id(ticket_passes.get_pass(conn, pass_code)) if pass_code else None
    gate_pk = records.record_id(ticket_gates.get_gate(conn, gate_code)) if gate_code else None
    rows = conn.execute(
        _SCAN_SELECT
        + "WHERE (? IS NULL OR sc.pass_id = ?) AND (? IS NULL OR sc.gate_id = ?) "
        "AND (? IS NULL OR sc.result = ?) AND (? IS NULL OR sc.reason = ?) "
        "AND (? IS NULL OR date(sc.scanned_at) >= ?) "
        "AND (? IS NULL OR date(sc.scanned_at) <= ?) "
        "ORDER BY sc.scanned_at, sc.id",
        (pass_pk,) * 2
        + (gate_pk,) * 2
        + (clean_result,) * 2
        + (clean_reason,) * 2
        + (timeutil.format_date(start) if start else None,) * 2
        + (timeutil.format_date(end) if end else None,) * 2,
    ).fetchall()
    return [_scan_dict(row) for row in rows]
