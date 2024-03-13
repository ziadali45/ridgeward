"""Radio channel checks and summary.

Split from ``radio``: recording channel checks and the
summary roll-up; channels and message log stay there."""

from __future__ import annotations

from ridgeward import (
    members,
    records,
    timeutil,
    validation,
    vocab,
)
from ridgeward.errors import ValidationError
from ridgeward.radio import (
    _CHECK_FIELDS,
    _usable_channel,
)
from ridgeward.store import Store


def record_check(
    store: Store,
    actor: str,
    *,
    channel_code: str,
    member_code: str,
    result: str,
    location: str = "",
    checked_at: str | None = None,
) -> dict[str, object]:
    clean_result = validation.require_choice(result, "result", vocab.RADIO_CHECK_RESULTS)
    clean_location = validation.optional_text(location, "location", max_length=200)
    checked = (
        timeutil.parse_datetime(checked_at, "checked_at") if checked_at else timeutil.now_utc()
    )
    if checked > timeutil.now_utc():
        raise ValidationError("checked_at must not be in the future", code="date_in_future")
    with store.write_transaction():
        channel = _usable_channel(store, channel_code, routine=False)
        member = members.get_member(store.conn, member_code)
        new_id = store.insert_audited(
            actor,
            "radio_check",
            "member",
            "INSERT INTO radio_checks(channel_id, member_id, checked_at, result, location, "
            "created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                channel["id"],
                member["id"],
                timeutil.format_datetime(checked),
                clean_result,
                clean_location,
                timeutil.now_stamp(),
            ),
            {"member": member["code"], "channel": channel["code"], "result": clean_result},
            entity_id=records.record_id(member),
        )
    row = store.conn.execute(
        "SELECT c.*, ch.code AS channel_code, m.code AS member_code FROM radio_checks c "
        "JOIN radio_channels ch ON ch.id = c.channel_id "
        "JOIN members m ON m.id = c.member_id WHERE c.id = ?",
        (new_id,),
    ).fetchone()
    return records.row_dict(row, _CHECK_FIELDS)


def radio_summary(conn: records.Connection, *, stale_hours: int = 12) -> dict[str, object]:
    """Traffic by kind and active members with no recent clear check."""
    clean_hours = validation.require_int(stale_hours, "stale_hours", minimum=1, maximum=168)
    traffic = conn.execute("SELECT kind, COUNT(*) AS n FROM radio_log GROUP BY kind").fetchall()
    stale = conn.execute(
        "SELECT m.code FROM members m WHERE m.status = 'active' AND NOT EXISTS "
        "(SELECT 1 FROM radio_checks c WHERE c.member_id = m.id AND c.result = 'clear' "
        "AND c.checked_at >= datetime('now', ?)) ORDER BY m.code",
        (f"-{clean_hours} hours",),
    ).fetchall()
    unreachable = conn.execute(
        "SELECT m.code, MAX(c.checked_at) AS last_at FROM radio_checks c "
        "JOIN members m ON m.id = c.member_id WHERE c.result = 'unreachable' "
        "GROUP BY m.code ORDER BY last_at DESC"
    ).fetchall()
    return {
        "traffic_by_kind": {row["kind"]: row["n"] for row in traffic},
        "members_without_clear_check": [row["code"] for row in stale],
        "unreachable_members": [
            {"member_code": row["code"], "last_unreachable_at": row["last_at"]}
            for row in unreachable
        ],
    }
