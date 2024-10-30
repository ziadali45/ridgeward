"""Fleet service schedule listing, filtered and state-derived.

Creating a schedule and its baseline meters stay in
``fleet_service``; this module lists schedules by vehicle,
kind, and status, deriving each schedule's due state from the
vehicle's current meters and filtering on it when asked.
"""

from __future__ import annotations

from ridgeward import fleet_common as fc
from ridgeward import records, validation, vocab_fleet
from ridgeward.fleet_service import _SELECT, _view


def list_schedules(
    conn: records.Connection,
    *,
    vehicle_code: str | None = None,
    kind: str | None = None,
    status: str | None = None,
    state: str | None = None,
) -> list[dict[str, object]]:
    clean_kind = validation.optional_choice(kind, "kind", vocab_fleet.SERVICE_KINDS)
    clean_status = validation.optional_choice(status, "status", vocab_fleet.SERVICE_STATUSES)
    clean_state = validation.optional_choice(state, "state", ("ok", "due_soon", "overdue"))
    vehicle_pk = None
    if vehicle_code:
        from ridgeward import fleet

        vehicle_pk = fc.num(fleet.get_vehicle(conn, vehicle_code), "id")
    rows = conn.execute(
        _SELECT + "WHERE (? IS NULL OR s.vehicle_id = ?) AND (? IS NULL OR s.kind = ?) "
        "AND (? IS NULL OR s.status = ?) ORDER BY v.code, s.kind, s.code",
        (vehicle_pk, vehicle_pk, clean_kind, clean_kind, clean_status, clean_status),
    ).fetchall()
    views = [_view(row) for row in rows]
    if clean_state is not None:
        views = [view for view in views if view["state"] == clean_state]
    return views
