"""Parking permit refunds: returning unused permit value.

Split from parking_permits: issuing and listing stay
there; a refund ends the permit so entry scans no longer
match it, without rewriting stays already bound to it.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil
from ridgeward.errors import ConflictError, StateTransitionError
from ridgeward.parking_common import refund_cents
from ridgeward.parking_permits import get_permit
from ridgeward.store import Store


def refund_permit(
    store: Store,
    actor: str,
    code: str,
    *,
    refund_on: str | None = None,
    reason: str | None = None,
) -> dict[str, object]:
    """Refund the unused validity and end the permit.

    The refund day itself is spent: what returns is the pro-rata
    share of the days after it, or every cent before the window
    opens. A vehicle inside on this permit stays inside -- the
    refund ends future entries, it does not tow the car -- but its
    exit still settles under the permit it entered on.
    """
    clean_reason = dc.require_reason(reason, "refund a permit")
    refund_day = timeutil.parse_date(refund_on, "refund_on") if refund_on else timeutil.today_utc()
    with store.write_transaction():
        permit = get_permit(store.conn, code, as_of=timeutil.format_date(refund_day))
        if permit["status"] != "active":
            raise StateTransitionError(
                f"parking permit {permit['code']} is already {permit['status']}"
            )
        valid_from = timeutil.parse_stored_date(str(permit["valid_from"]))
        valid_until = timeutil.parse_stored_date(str(permit["valid_until"]))
        if refund_day > valid_until:
            raise ConflictError(
                f"permit {permit['code']} expired {permit['valid_until']}; "
                "no validity is left to refund",
                code="permit_no_refund_value",
            )
        cents = refund_cents(dc.num(permit, "price_cents"), valid_from, valid_until, refund_day)
        store.execute_audited(
            actor,
            "refund",
            "parking_permit",
            records.record_id(permit),
            "UPDATE parking_permits SET status = 'refunded', refund_cents = ?, "
            "refunded_on = ?, refund_reason = ?, updated_at = ? WHERE id = ?",
            (
                cents,
                timeutil.format_date(refund_day),
                clean_reason,
                timeutil.now_stamp(),
                permit["id"],
            ),
            {"code": permit["code"], "refund_cents": cents, "reason": clean_reason},
        )
    return get_permit(store.conn, code, as_of=timeutil.format_date(refund_day))
