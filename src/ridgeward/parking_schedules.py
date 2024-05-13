"""Shuttle headway schedules for one route and day kind.

Split from ``parking_shuttle``: schedule windows that could both
govern the same morning may not overlap, and departure counts
derive from the headway. Routes and stops stay there.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.declared_creates import creator
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.parking_common import departures
from ridgeward.parking_shuttle import get_route
from ridgeward.store import Store
from ridgeward.vocab_parking import (
    DAY_KINDS,
    MAX_HEADWAY_MINUTES,
    MAX_MINUTE_OF_DAY,
    MIN_HEADWAY_MINUTES,
)

_SCHEDULE_SELECT = (
    "SELECT sc.*, r.code AS route_code FROM shuttle_schedules sc "
    "JOIN shuttle_routes r ON r.id = sc.route_id "
)


_SCHEDULE_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code route_code day_kind first_minute last_minute headway_minutes notes"
)


def _schedule_dict(row: records.Row) -> dict[str, object]:
    schedule = records.row_dict(row, _SCHEDULE_FIELDS)
    count, last_departure = departures(
        dc.num(schedule, "first_minute"),
        dc.num(schedule, "last_minute"),
        dc.num(schedule, "headway_minutes"),
    )
    schedule["departures"] = count
    schedule["last_departure_minute"] = last_departure
    schedule["window_minutes"] = dc.num(schedule, "last_minute") - dc.num(schedule, "first_minute")
    return schedule


def get_schedule(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SCHEDULE_SELECT + "WHERE sc.code = ?", code, "shuttle schedule", "schedule_not_found"
    )
    return _schedule_dict(row)


def list_schedules(
    conn: records.Connection, *, route_code: str | None = None
) -> list[dict[str, object]]:
    """Schedules for the shuttle report and route detail composition."""
    route_pk = records.record_id(get_route(conn, route_code)) if route_code else None
    rows = conn.execute(
        _SCHEDULE_SELECT
        + "WHERE (? IS NULL OR sc.route_id = ?) ORDER BY r.code, sc.day_kind, sc.first_minute",
        (route_pk, route_pk),
    ).fetchall()
    return [_schedule_dict(row) for row in rows]


def _day_kinds_clash(first: str, second: str) -> bool:
    return first == second or "daily" in (first, second)


def _schedule_midcheck(cleaned: dict[str, object]) -> None:
    if int(str(cleaned["last_minute"])) <= int(str(cleaned["first_minute"])):
        raise ValidationError(
            f"last_minute {cleaned['last_minute']} must be after "
            f"first_minute {cleaned['first_minute']}",
            code="invalid_schedule_window",
        )


def _schedule_prepare(store: Store, cleaned: dict[str, object]) -> None:
    route = get_route(store.conn, str(cleaned["route_code"]))
    first = int(str(cleaned["first_minute"]))
    last = int(str(cleaned["last_minute"]))
    existing = store.conn.execute(
        "SELECT code, day_kind, first_minute, last_minute FROM shuttle_schedules "
        "WHERE route_id = ? AND first_minute < ? AND last_minute > ? ORDER BY code",
        (records.record_id(route), last, first),
    ).fetchall()
    for other in existing:
        if _day_kinds_clash(str(cleaned["day_kind"]), str(other["day_kind"])):
            raise ConflictError(
                f"schedule window {first}-{last} overlaps {other['code']} "
                f"({other['day_kind']} {other['first_minute']}-{other['last_minute']})",
                code="schedule_overlap",
            )
    cleaned["route_id"] = records.record_id(route)


create_schedule = creator(
    "shuttle_schedules",
    "shuttle_schedule",
    "shuttle schedule",
    "duplicate_schedule_code",
    get_schedule,
    (
        ("code", validation.code_field("schedule code")),
        ("day_kind", validation.choice("day_kind", DAY_KINDS)),
        ("first_minute", validation.bounded("first_minute", MAX_MINUTE_OF_DAY)),
        ("last_minute", validation.bounded("last_minute", MAX_MINUTE_OF_DAY)),
        (
            "headway_minutes",
            validation.bounded("headway_minutes", MAX_HEADWAY_MINUTES, MIN_HEADWAY_MINUTES),
        ),
        ("route_code", None),
        ("notes", dc.clean_notes, ""),
    ),
    "code route_id day_kind first_minute last_minute headway_minutes notes",
    midcheck=("headway_minutes", _schedule_midcheck),
    prepare=_schedule_prepare,
)
