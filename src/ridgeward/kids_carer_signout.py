"""Signing a kids club carer out without breaking cover.

Split from ``kids_carers``, which keeps assigning carers
to rooms. Presence is what ratio cover counts: signing
out is refused while it would leave children present in
the room below ratio or without a lead.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import members, timeutil
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.kids_carers import _get_carer
from ridgeward.kids_common import carer_counts, clean_day, present_children, required_carers
from ridgeward.kids_rooms import get_room
from ridgeward.store import Store


def sign_out_carer(
    store: Store,
    actor: str,
    *,
    room_code: str,
    member_code: str,
    duty_date: str | None = None,
    at: str | None = None,
) -> dict[str, object]:
    """Sign a carer out, unless the room still needs their cover.

    With children present, the carers remaining must still
    ratio-cover them with a lead among them; the last lead
    cannot leave a room of children to assistants alone.
    """
    signed_out = dc.moment(at, "at")
    duty = clean_day(duty_date, "duty_date") if duty_date else signed_out.date()
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        member = members.get_member(store.conn, member_code)
        row = store.conn.execute(
            "SELECT * FROM kids_carers WHERE room_id = ? AND member_id = ? "
            "AND duty_date = ? AND status = 'present' ORDER BY id DESC",
            (room["id"], member["id"], timeutil.format_date(duty)),
        ).fetchone()
        if row is None:
            raise ConflictError(
                f"carer {member['code']} is not present in room {room['code']} "
                f"on {timeutil.format_date(duty)}",
                code="carer_not_present",
            )
        if signed_out < timeutil.parse_stored_datetime(str(row["signed_in_at"])):
            raise ValidationError(
                "sign-out time is before the sign-in time", code="sign_out_before_sign_in"
            )
        children = present_children(store.conn, int(str(room["id"])))
        if children > 0:
            present, leads = carer_counts(
                store.conn, int(str(room["id"])), timeutil.format_date(duty)
            )
            remaining = present - 1
            leads_left = leads - (1 if row["role"] == "lead" else 0)
            needed = required_carers(children, str(room["age_band"]))
            if remaining < needed or leads_left < 1:
                raise ConflictError(
                    f"carer {member['code']} cannot sign out: {children} children "
                    f"present in room {room['code']} need {needed} carers including "
                    f"a lead, leaving would leave {remaining} and {leads_left} leads",
                    code="ratio_not_met",
                )
        store.execute_audited(
            actor,
            "status",
            "kids_carer",
            int(row["id"]),
            "UPDATE kids_carers SET status = 'signed_out', signed_out_at = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_datetime(signed_out), timeutil.now_stamp(), row["id"]),
            {
                "room": room["code"],
                "member": member["code"],
                "from": "present",
                "to": "signed_out",
            },
        )
        carer_pk = int(row["id"])
    return _get_carer(store.conn, carer_pk)
