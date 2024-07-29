"""Advancing a snow-gun service task and releasing its hold.

Split from ``snow_service``, which keeps raising tasks and
listing them. A gun under a critical-work hold returns to
ready only when the last open critical task closes, so the
advance that closes it is also the one that frees the gun.
"""

from __future__ import annotations

from ridgeward import records, snow_guns, snowmaking_common, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ValidationError
from ridgeward.snow_service import get_service
from ridgeward.store import Store


def advance_service(
    store: Store, actor: str, code: str, status: str, *, on: str | None = None
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab_snowmaking.SERVICE_STATUSES)
    with store.write_transaction():
        task = get_service(store.conn, code)
        records.require_transition(
            vocab_snowmaking.SERVICE_TRANSITIONS, task, clean_status, "service task"
        )
        completed_on: str | None = None
        if clean_status == "done":
            done_day = snowmaking_common.past_date(on, "on")
            if done_day < timeutil.parse_stored_date(str(task["opened_on"])):
                raise ValidationError(
                    f"on {timeutil.format_date(done_day)} is before the task opened "
                    f"{task['opened_on']}",
                    code="completed_before_opened",
                )
            completed_on = timeutil.format_date(done_day)
        store.conn.execute(
            "UPDATE snow_service_tasks SET status = ?, completed_on = ?, "
            "updated_at = ? WHERE id = ?",
            (clean_status, completed_on, timeutil.now_stamp(), task["id"]),
        )
        gun = snow_guns.get_gun(store.conn, str(task["gun_code"]))
        gun_status = str(gun["status"])
        held = False
        if clean_status in ("done", "cancelled") and gun_status == "maintenance":
            remaining = snow_guns.open_critical_count(store.conn, records.record_id(gun))
            held = remaining > 0
            if not held:
                store.conn.execute(
                    "UPDATE snow_guns SET status = 'ready', updated_at = ? WHERE id = ?",
                    (timeutil.now_stamp(), gun["id"]),
                )
                gun_status = "ready"
        store.audit(
            actor,
            "advance",
            "snow_service_task",
            records.record_id(task),
            {"code": task["code"], "from": task["status"], "to": clean_status},
        )
    advanced = get_service(store.conn, code)
    advanced["gun_status"] = gun_status
    advanced["held_by_critical_service"] = held
    return advanced
