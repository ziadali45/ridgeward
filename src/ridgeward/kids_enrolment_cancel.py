"""Kids enrolment cancellation and its refund terms.

Split from ``kids_enrolments``: cancelling an enrolment
settles sibling and refund rules in one transaction;
creating and listing enrolments stay there."""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import timeutil
from ridgeward.errors import ConflictError
from ridgeward.kids_common import require_enrolled
from ridgeward.kids_enrolments import get_enrolment
from ridgeward.kids_money import cancellation_terms
from ridgeward.store import Store


def cancel_enrolment(
    store: Store,
    actor: str,
    enrolment_code: str,
    *,
    reason: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Cancel on the exact day tier, reason required.

    Free at least a day ahead, half the total kept on the session
    day; a child already checked in cannot be cancelled out from
    under the room, and a past session cannot be cancelled at all.
    """
    clean_reason = dc.require_reason(reason, "cancel an enrolment")
    cancelled_at = dc.moment(at, "at")
    with store.write_transaction():
        enrolment = get_enrolment(store.conn, enrolment_code)
        require_enrolled(enrolment, "already {status}")
        if enrolment["attendance_status"] is not None:
            raise ConflictError(
                f"enrolment {enrolment['code']} has checked in and cannot cancel",
                code="enrolment_checked_in",
            )
        session = timeutil.parse_stored_date(str(enrolment["session_date"]))
        if cancelled_at.date() > session:
            raise ConflictError(
                f"session {enrolment['session_date']} has passed; enrolment "
                f"{enrolment['code']} cannot cancel",
                code="cancellation_after_session",
            )
        terms = cancellation_terms(int(str(enrolment["total_cents"])), session, cancelled_at.date())
        store.execute_audited(
            actor,
            "status",
            "kids_enrolment",
            int(str(enrolment["id"])),
            "UPDATE kids_enrolments SET status = 'cancelled', "
            "cancellation_fee_cents = ?, refund_cents = ?, cancel_reason = ?, "
            "cancelled_at = ?, updated_at = ? WHERE id = ?",
            (
                terms["cancellation_fee_cents"],
                terms["refund_cents"],
                clean_reason,
                timeutil.format_datetime(cancelled_at),
                timeutil.now_stamp(),
                enrolment["id"],
            ),
            {
                "code": enrolment["code"],
                "from": "enrolled",
                "to": "cancelled",
                "reason": clean_reason,
                **terms,
            },
        )
    return get_enrolment(store.conn, enrolment_code)
