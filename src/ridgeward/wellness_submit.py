"""Daily wellness check-in submission.

Split from ``wellness``, which keeps the check-in register
reads and the reporting window. A check-in is one member's
self-report for one date: sleep in exact minutes, fatigue
and soreness on 1-5 scales, and an illness flag.
Resubmitting the same member and date updates the row,
audited as an update and reported as ``updated``, instead
of duplicating it, because a member correcting a morning
report is normal operations.
"""

from __future__ import annotations

from ridgeward import members, timeutil, validation, vocab_wellness
from ridgeward.errors import ValidationError
from ridgeward.store import Store
from ridgeward.wellness import _parse_day, get_checkin


def submit_checkin(
    store: Store,
    actor: str,
    *,
    member_code: str,
    on_date: str | None = None,
    sleep_minutes: int,
    fatigue: int,
    soreness: int,
    illness: bool = False,
    notes: str = "",
) -> dict[str, object]:
    day = _parse_day(on_date, "on_date")
    if day > timeutil.today_utc():
        raise ValidationError("on_date must not be in the future", code="date_in_future")
    clean_sleep = validation.require_int(
        sleep_minutes, "sleep_minutes", minimum=0, maximum=vocab_wellness.MAX_SLEEP_MINUTES
    )
    clean_fatigue = validation.require_int(
        fatigue, "fatigue", minimum=vocab_wellness.SCALE_MIN, maximum=vocab_wellness.SCALE_MAX
    )
    clean_soreness = validation.require_int(
        soreness, "soreness", minimum=vocab_wellness.SCALE_MIN, maximum=vocab_wellness.SCALE_MAX
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    values = (
        timeutil.format_date(day),
        clean_sleep,
        clean_fatigue,
        clean_soreness,
        1 if illness else 0,
        clean_notes,
    )
    with store.write_transaction():
        member = members.get_member(store.conn, member_code)
        existing = store.conn.execute(
            "SELECT id FROM wellness_checkins WHERE member_id = ? AND on_date = ?",
            (member["id"], values[0]),
        ).fetchone()
        if existing is None:
            store.insert_stamped(
                actor,
                "create",
                "wellness_checkin",
                "INSERT INTO wellness_checkins(member_id, on_date, sleep_minutes, fatigue, "
                "soreness, illness, notes, created_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (member["id"], *values),
                {"member": member["code"], "on_date": values[0]},
                stamp=stamp,
            )
            action = "created"
        else:
            store.execute_audited(
                actor,
                "update",
                "wellness_checkin",
                int(existing["id"]),
                "UPDATE wellness_checkins SET sleep_minutes = ?, fatigue = ?, soreness = ?, "
                "illness = ?, notes = ?, updated_at = ? WHERE id = ?",
                (*values[1:], stamp, existing["id"]),
                {"member": member["code"], "on_date": values[0]},
            )
            action = "updated"
    result = get_checkin(store.conn, str(member["code"]), on_date=values[0])
    result["action"] = action
    return result
