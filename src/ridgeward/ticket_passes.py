"""Passes sold to named holders: register, lifecycle, expiry sweep.

A pass snapshots its validity window and points balance at sale, so
later product edits never rewrite a sold pass. Staff move a pass by
hand between active, suspended, and lost; expired is earned by the
calendar through the sweep and refunded only through a refund.
Used days are distinct calendar days with an accepted scan, which
is what refund pro-rating counts.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, terrain_common, ticketing_common, timeutil, validation
from ridgeward import vocab_ticketing as vocab
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_PASS_SELECT = (
    "SELECT pa.*, p.code AS product_code, p.kind AS product_kind, "
    "p.age_band AS age_band, z.code AS zone_code, "
    "s.channel AS channel, s.sold_on AS sold_on, s.paid_cents AS paid_cents, "
    "s.refund_cents AS refund_cents, "
    "(SELECT COUNT(*) FROM ticket_scans sc WHERE sc.pass_id = pa.id) AS scans_total, "
    "(SELECT COUNT(*) FROM ticket_scans sc WHERE sc.pass_id = pa.id "
    "AND sc.result = 'accepted') AS accepted_scans, "
    "(SELECT COUNT(*) FROM ticket_scans sc WHERE sc.pass_id = pa.id "
    "AND sc.result = 'refused') AS refused_scans, "
    "(SELECT COUNT(DISTINCT date(sc.scanned_at)) FROM ticket_scans sc "
    "WHERE sc.pass_id = pa.id AND sc.result = 'accepted') AS used_days, "
    "(SELECT MAX(sc.scanned_at) FROM ticket_scans sc WHERE sc.pass_id = pa.id) "
    "AS last_scan_at, "
    "(SELECT MAX(sc.scanned_at) FROM ticket_scans sc WHERE sc.pass_id = pa.id "
    "AND sc.result = 'accepted') AS last_accepted_scan_at "
    "FROM ticket_passes pa JOIN ticket_products p ON p.id = pa.product_id "
    "LEFT JOIN zones z ON z.id = p.zone_id "
    "LEFT JOIN ticket_sales s ON s.pass_id = pa.id "
)
_PASS_FIELDS_TEXT = (
    "id code product_code product_kind age_band zone_code holder_name birth_date "
    "age_at_sale valid_from valid_until status points_initial points_balance channel "
    "sold_on paid_cents refund_cents scans_total accepted_scans refused_scans used_days "
    "last_scan_at last_accepted_scan_at notes"
)
_PASS_FIELDS: tuple[str, ...] = tuple(_PASS_FIELDS_TEXT.split())


def _pass_dict(row: sqlite3.Row) -> dict[str, object]:
    holder_pass = records.row_dict(row, _PASS_FIELDS)
    holder_pass["zone_scope"] = holder_pass["zone_code"] or "all"
    holder_pass["validity_days"] = ticketing_common.day_span(
        str(holder_pass["valid_from"]), str(holder_pass["valid_until"])
    )
    initial = holder_pass["points_initial"]
    balance = holder_pass["points_balance"]
    holder_pass["points_used"] = (
        int(str(initial)) - int(str(balance)) if initial is not None else None
    )
    return holder_pass


def get_pass(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PASS_SELECT + "WHERE pa.code = ?", code, "ticket pass", "pass_not_found"
    )
    return _pass_dict(row)


def list_passes(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    product_code: str | None = None,
    kind: str | None = None,
    age_band: str | None = None,
    channel: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.PASS_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.PRODUCT_KINDS)
    clean_band = validation.optional_choice(age_band, "age_band", vocab.AGE_BANDS)
    clean_channel = validation.optional_choice(channel, "channel", vocab.CHANNELS)
    pattern = validation.search_pattern(search)
    product_filter = (
        validation.require_code(product_code, "product code") if product_code else None
    )
    rows = conn.execute(
        _PASS_SELECT
        + "WHERE (? IS NULL OR pa.status = ?) AND (? IS NULL OR p.code = ?) "
        "AND (? IS NULL OR p.kind = ?) AND (? IS NULL OR p.age_band = ?) "
        "AND (? IS NULL OR s.channel = ?) "
        "AND (? IS NULL OR pa.code LIKE ? ESCAPE '\\' OR pa.holder_name LIKE ? ESCAPE '\\') "
        "ORDER BY pa.valid_from, pa.code",
        (clean_status,) * 2
        + (product_filter,) * 2
        + (clean_kind,) * 2
        + (clean_band,) * 2
        + (clean_channel,) * 2
        + (pattern,) * 3,
    ).fetchall()
    return [_pass_dict(row) for row in rows]


def audit_status(
    store: Store,
    actor: str,
    holder_pass: dict[str, object],
    to_status: str,
    *,
    on: str | None = None,
) -> None:
    """Audit one pass status move, however it was earned."""
    detail: dict[str, object] = {
        "code": holder_pass["code"],
        "from": holder_pass["status"],
        "to": to_status,
    }
    if on is not None:
        detail["on"] = on
    store.audit(actor, "status", "ticket_pass", records.record_id(holder_pass), detail)


def set_pass_status(
    store: Store, actor: str, code: str, status: str, *, on: str | None = None
) -> dict[str, object]:
    """Suspend, report lost, or reinstate a pass by hand.

    Reinstating after the validity window has closed is refused:
    that pass belongs to the expiry sweep, not back in circulation.
    """
    clean_status = validation.require_choice(status, "status", vocab.PASS_MANUAL_STATUSES)
    effective = terrain_common.as_of_date(on)
    with store.write_transaction():
        holder_pass = get_pass(store.conn, code)
        records.require_transition(
            vocab.PASS_TRANSITIONS,
            str(holder_pass["status"]),
            clean_status,
            "ticket pass",
            str(holder_pass["code"]),
        )
        if clean_status == "active" and effective > timeutil.parse_stored_date(
            str(holder_pass["valid_until"])
        ):
            raise ConflictError(
                f"ticket pass {holder_pass['code']} ended "
                f"{holder_pass['valid_until']} and cannot be reinstated",
                code="pass_expired",
            )
        store.conn.execute(
            "UPDATE ticket_passes SET status = ?, updated_at = ? WHERE id = ?",
            (clean_status, timeutil.now_stamp(), holder_pass["id"]),
        )
        audit_status(
            store, actor, holder_pass, clean_status, on=timeutil.format_date(effective)
        )
    return get_pass(store.conn, code)


def expire_passes(store: Store, actor: str, *, as_of: str | None = None) -> dict[str, object]:
    """Mark active passes whose validity ended before ``as_of`` expired.

    Suspended and lost passes keep their status: their holders are
    already known to the desk, and the scan gate refuses them by
    date either way.
    """
    day = terrain_common.as_of_date(as_of)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        rows = store.conn.execute(
            "SELECT id, code FROM ticket_passes WHERE status = 'active' "
            "AND valid_until < ? ORDER BY code",
            (timeutil.format_date(day),),
        ).fetchall()
        codes = [str(row["code"]) for row in rows]
        for row in rows:
            store.conn.execute(
                "UPDATE ticket_passes SET status = 'expired', updated_at = ? WHERE id = ?",
                (stamp, row["id"]),
            )
            store.audit(
                actor,
                "expire",
                "ticket_pass",
                int(row["id"]),
                {"code": row["code"], "as_of": timeutil.format_date(day)},
            )
    return {
        "as_of": timeutil.format_date(day),
        "expired_count": len(codes),
        "expired": codes,
    }
