"""Lodge rate seasons: dated multiplier windows per room type.

Split from lodge_catalog, which keeps properties and room
types. A season states its inclusive date window and basis-
point multiplier for one room type; overlapping seasons for
the same room type are refused, touching windows allowed,
so nightly pricing always finds at most one multiplier.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.lodge_catalog import get_room_type, require_active_room_type
from ridgeward.lodge_common import creator
from ridgeward.store import Store
from ridgeward.vocab_lodge import MAX_MULTIPLIER_BPS, MAX_SEASON_DAYS, MIN_MULTIPLIER_BPS

_SEASON_SELECT = (
    "SELECT s.*, t.code AS room_type_code, "
    "CAST(julianday(s.ends_on) - julianday(s.starts_on) + 1 AS INTEGER) AS days "
    "FROM lodge_rate_seasons s JOIN lodge_room_types t ON t.id = s.room_type_id "
)
_SEASON_FIELDS = records.field_tuple(
    "id code room_type_code name starts_on ends_on days multiplier_bps notes"
)


def _season_dict(row: records.Row) -> dict[str, object]:
    season = records.row_dict(row, _SEASON_FIELDS)
    bps = int(str(season["multiplier_bps"]))
    season["multiplier_pct_x10"] = bps // 10
    return season


get_season = dc.mapped_getter(
    _SEASON_SELECT + "WHERE s.code = ?", "lodge rate season", "season_not_found", _season_dict
)


def _season_midcheck(cleaned: dict[str, object]) -> None:
    starts = timeutil.parse_date(str(cleaned["starts_on"]), "starts_on")
    ends = timeutil.parse_date(str(cleaned["ends_on"]), "ends_on")
    if ends < starts:
        raise ValidationError("ends_on must not be before starts_on", code="invalid_interval")
    if (ends - starts).days + 1 > MAX_SEASON_DAYS:
        raise ValidationError(
            f"a season spans at most {MAX_SEASON_DAYS} days", code="interval_too_long"
        )


def _season_prepare(store: Store, cleaned: dict[str, object]) -> None:
    room_type = require_active_room_type(store.conn, str(cleaned["room_type_code"]))
    clash = store.conn.execute(
        "SELECT code, starts_on, ends_on FROM lodge_rate_seasons "
        "WHERE room_type_id = ? AND starts_on <= ? AND ends_on >= ? ORDER BY starts_on",
        (records.record_id(room_type), cleaned["ends_on"], cleaned["starts_on"]),
    ).fetchone()
    if clash is not None:
        raise ConflictError(
            f"season {clash['code']} already covers {clash['starts_on']} to "
            f"{clash['ends_on']} for room type {cleaned['room_type_code']}",
            code="season_overlap",
        )
    cleaned["room_type_id"] = records.record_id(room_type)
    cleaned["_base_rate_cents"] = room_type["base_rate_cents"]


def _season_view(store: Store, cleaned: dict[str, object]) -> dict[str, object]:
    season = get_season(store.conn, str(cleaned["code"]))
    season["example_night_cents"] = (
        int(str(cleaned["_base_rate_cents"])) * int(str(cleaned["multiplier_bps"])) + 5_000
    ) // 10_000
    return season


create_season = creator(
    "season",
    get_season,
    (
        ("code", validation.code_field("season code")),
        ("starts_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "starts_on"))),
        ("ends_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "ends_on"))),
        (
            "multiplier_bps",
            validation.bounded("multiplier_bps", MAX_MULTIPLIER_BPS, MIN_MULTIPLIER_BPS),
        ),
        ("room_type_code", None),
        ("name", dc.clean_name),
        ("notes", dc.clean_notes, ""),
    ),
    "code room_type_id name starts_on ends_on multiplier_bps notes",
    midcheck=("ends_on", _season_midcheck),
    prepare=_season_prepare,
    view=_season_view,
)


def list_seasons(
    conn: records.Connection,
    *,
    room_type_code: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    """Seasons overlapping an optional window, earliest first."""
    type_pk = records.record_id(get_room_type(conn, room_type_code)) if room_type_code else None
    first = timeutil.parse_date(from_on, "from_on") if from_on else None
    last = timeutil.parse_date(to_on, "to_on") if to_on else None
    if first is not None and last is not None and last < first:
        raise ValidationError("to_on must not be before from_on", code="invalid_interval")
    rows = conn.execute(
        _SEASON_SELECT + "WHERE (? IS NULL OR s.room_type_id = ?) "
        "AND (? IS NULL OR s.ends_on >= ?) AND (? IS NULL OR s.starts_on <= ?) "
        "ORDER BY s.starts_on, s.code",
        (
            type_pk,
            type_pk,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(first) if first else None,
            timeutil.format_date(last) if last else None,
            timeutil.format_date(last) if last else None,
        ),
    ).fetchall()
    return [_season_dict(row) for row in rows]
