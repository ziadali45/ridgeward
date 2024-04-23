"""Backcountry permit status moves and partial returns.

Split from permits: a permit closes as returned only when
every member is accounted for, and partial returns are
recorded as counts; issuing and overdue sweeps stay in
permits.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.permits import get_permit
from ridgeward.store import Store


def advance_permit(
    store: Store,
    actor: str,
    *,
    code: str,
    status: str,
    members_returned: int | None = None,
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.PERMIT_STATUSES)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        permit = get_permit(store.conn, code)
        records.require_transition(vocab.PERMIT_TRANSITIONS, permit, clean_status, "permit")
        returned = int(str(permit["members_returned"]))
        checked_in = permit["checked_in_at"]
        returned_at = permit["returned_at"]
        if clean_status == "active":
            checked_in = stamp
        if clean_status == "returned":
            if members_returned is not None:
                returned = validation.require_int(
                    members_returned,
                    "members_returned",
                    minimum=0,
                    maximum=int(str(permit["party_size"])),
                )
            else:
                returned = int(str(permit["party_size"]))
            if returned < int(str(permit["party_size"])):
                raise ConflictError(
                    f"permit {permit['code']} accounts for {returned} of "
                    f"{permit['party_size']} members; the party is not fully returned",
                    code="party_not_accounted",
                )
            returned_at = stamp
        store.execute_audited(
            actor,
            "status",
            "permit",
            records.record_id(permit),
            "UPDATE backcountry_permits SET status = ?, members_returned = ?, "
            "checked_in_at = ?, returned_at = ?, updated_at = ? WHERE id = ?",
            (clean_status, returned, checked_in, returned_at, stamp, permit["id"]),
            {
                "code": permit["code"],
                "from": permit["status"],
                "to": clean_status,
                "members_returned": returned,
            },
        )
    return get_permit(store.conn, code)


def record_partial_return(
    store: Store, actor: str, *, code: str, members_returned: int
) -> dict[str, object]:
    """Record some members back without closing the permit."""
    with store.write_transaction():
        permit = get_permit(store.conn, code)
        if permit["status"] not in ("active", "overdue"):
            raise ConflictError(
                f"permit {permit['code']} is {permit['status']}; partial returns "
                "need an active party",
                code="permit_not_active",
            )
        returned = validation.require_int(
            members_returned, "members_returned", minimum=0, maximum=int(str(permit["party_size"]))
        )
        if returned < int(str(permit["members_returned"])):
            raise ValidationError(
                "members_returned cannot go backwards", code="returned_count_regressed"
            )
        store.execute_audited(
            actor,
            "partial_return",
            "permit",
            records.record_id(permit),
            "UPDATE backcountry_permits SET members_returned = ?, updated_at = ? WHERE id = ?",
            (returned, timeutil.now_stamp(), permit["id"]),
            {"code": permit["code"], "members_returned": returned},
        )
    return get_permit(store.conn, code)
