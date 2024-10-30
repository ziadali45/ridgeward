"""Kids club room status transitions, split from ``kids_rooms``.

The register stays there; earning ``open`` -- carers signed
in ratio-covering the day's enrolled children with a lead
among them -- and refusing to close under children still
present read on their own.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.kids_common import audit_status, enrolled_children, present_children, require_ratio
from ridgeward.kids_rooms import get_room
from ridgeward.store import Store
from ridgeward.vocab_kids import ROOM_STATUSES, ROOM_TRANSITIONS


def set_room_status(
    store: Store,
    actor: str,
    room_code: str,
    status: str,
    *,
    reason: str | None = None,
    on: str | None = None,
) -> dict[str, object]:
    """Open earned, close or maintain only over an empty room.

    Opening checks the duty day (``on``, default today): carers
    present must ratio-cover that day's enrolled children with a
    lead among them, and at least one carer must be present even
    with nobody enrolled yet, because an open room is a staffed
    room. Maintenance states its reason.
    """
    clean_status = validation.require_choice(status, "status", ROOM_STATUSES)
    day = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    clean_reason = (
        dc.require_reason(reason, "put a room into maintenance")
        if clean_status == "maintenance"
        else validation.optional_text(reason, "reason", max_length=300)
    )
    with store.write_transaction():
        room = get_room(store.conn, room_code)
        records.require_status_change(room, clean_status, "kids room")
        records.require_transition(ROOM_TRANSITIONS, room, clean_status, "kids room")
        if clean_status == "open":
            day_text = timeutil.format_date(day)
            children = enrolled_children(store.conn, int(str(room["id"])), day_text)
            require_ratio(
                store.conn, room=room, day_text=day_text, children=children, action="open"
            )
        elif present_children(store.conn, int(str(room["id"]))) > 0:
            raise ConflictError(
                f"room {room['code']} still has children present and cannot move to {clean_status}",
                code="room_occupied",
            )
        audit_status(
            store,
            actor,
            record=room,
            table="kids_rooms",
            entity="kids_room",
            status=clean_status,
            reason=clean_reason,
            extra={"on": timeutil.format_date(day)} if clean_status == "open" else None,
        )
    return get_room(store.conn, room_code)
