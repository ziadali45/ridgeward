"""Forecast weather windows and their snowmaking suitability.

A window is a forecast period with a wet-bulb temperature and wind.
Its verdict is derived, never stored: suitable at -3.0 C or colder
with wind at most 30 km/h, marginal while the air still freezes
(-2.0 C or colder) and wind stays at most 50 km/h, unsuitable
otherwise. Planned runs may only attach to a window that is not
unsuitable, and must sit inside it.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import records, snowmaking_common, timeutil, validation, vocab_snowmaking
from ridgeward.errors import ConflictError
from ridgeward.store import Store

_WINDOW_SELECT = (
    "SELECT w.*, "
    "(SELECT COUNT(*) FROM snow_runs r WHERE r.window_id = w.id "
    "AND r.status IN ('planned', 'started')) AS open_planned_runs, "
    "(SELECT COUNT(*) FROM snow_runs r WHERE r.window_id = w.id "
    "AND r.status = 'completed') AS completed_runs, "
    "(SELECT COUNT(DISTINCT r.gun_id) FROM snow_runs r WHERE r.window_id = w.id "
    "AND r.status != 'cancelled') AS guns_planned "
    "FROM snow_windows w "
)
_WINDOW_FIELDS_TEXT = (
    "id code starts_at ends_at wet_bulb_c_x10 wind_kmh open_planned_runs "
    "completed_runs guns_planned notes"
)
_WINDOW_FIELDS: tuple[str, ...] = tuple(_WINDOW_FIELDS_TEXT.split())


def _window_dict(row: sqlite3.Row) -> dict[str, object]:
    window = records.row_dict(row, _WINDOW_FIELDS)
    start = timeutil.parse_stored_datetime(str(window["starts_at"]))
    end = timeutil.parse_stored_datetime(str(window["ends_at"]))
    window["duration_minutes"] = int((end - start).total_seconds()) // 60
    judged = snowmaking_common.verdict(
        int(str(window["wet_bulb_c_x10"])), int(str(window["wind_kmh"]))
    )
    window["verdict"] = judged
    window["suitable"] = judged == "suitable"
    return window


def get_window(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _WINDOW_SELECT + "WHERE w.code = ?", code, "weather window", "window_not_found"
    )
    return _window_dict(row)


def create_window(
    store: Store,
    actor: str,
    *,
    code: str,
    starts_at: str,
    ends_at: str,
    wet_bulb_c_x10: int,
    wind_kmh: int,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "window code")
    start, end, _minutes = snowmaking_common.interval(
        starts_at, ends_at, max_hours=vocab_snowmaking.MAX_WINDOW_HOURS
    )
    wet_bulb = snowmaking_common.require_wet_bulb(wet_bulb_c_x10)
    wind = validation.require_int(
        wind_kmh, "wind_kmh", minimum=0, maximum=vocab_snowmaking.MAX_WIND_KMH
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        records.ensure_code_available(
            store.conn, "snow_windows", clean_code, "weather window", "duplicate_window_code"
        )
        store.insert_audited(
            actor,
            "create",
            "snow_window",
            "INSERT INTO snow_windows(code, starts_at, ends_at, wet_bulb_c_x10, "
            "wind_kmh, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                timeutil.format_datetime(start),
                timeutil.format_datetime(end),
                wet_bulb,
                wind,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "verdict": snowmaking_common.verdict(wet_bulb, wind)},
        )
    return get_window(store.conn, clean_code)


def list_windows(
    conn: sqlite3.Connection,
    *,
    verdict: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    clean_verdict = validation.optional_choice(verdict, "verdict", vocab_snowmaking.WINDOW_VERDICTS)
    start_day, end_day = snowmaking_common.date_range(from_on, to_on)
    rows = conn.execute(
        _WINDOW_SELECT + "WHERE (? IS NULL OR date(w.ends_at) >= ?) "
        "AND (? IS NULL OR date(w.starts_at) <= ?) ORDER BY w.starts_at, w.code",
        (timeutil.format_date(start_day) if start_day else None,) * 2
        + (timeutil.format_date(end_day) if end_day else None,) * 2,
    ).fetchall()
    found = [_window_dict(row) for row in rows]
    if clean_verdict is not None:
        found = [window for window in found if window["verdict"] == clean_verdict]
    return found


def require_plannable(window: dict[str, object], start: datetime, end: datetime) -> None:
    """A planned run must sit inside a window that can freeze snow."""
    if window["verdict"] == "unsuitable":
        raise ConflictError(
            f"weather window {window['code']} is unsuitable "
            f"(wet bulb {window['wet_bulb_c_x10']} tenths C, "
            f"wind {window['wind_kmh']} km/h)",
            code="window_unsuitable",
        )
    window_start = timeutil.parse_stored_datetime(str(window["starts_at"]))
    window_end = timeutil.parse_stored_datetime(str(window["ends_at"]))
    if start < window_start or end > window_end:
        raise ConflictError(
            f"run {timeutil.format_datetime(start)} to {timeutil.format_datetime(end)} "
            f"sits outside weather window {window['code']} "
            f"({window['starts_at']} to {window['ends_at']})",
            code="run_outside_window",
        )


def window_report(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    """Upcoming suitability: verdict counts and the next good window.

    Windows ending on or after the as-of day count as upcoming. The
    answer is negative (exit 1) when no suitable window is coming.
    """
    when = snowmaking_common.as_of_date(as_of)
    upcoming = list_windows(conn, from_on=timeutil.format_date(when))
    by_verdict = dict.fromkeys(vocab_snowmaking.WINDOW_VERDICTS, 0)
    minutes_by_verdict = dict.fromkeys(vocab_snowmaking.WINDOW_VERDICTS, 0)
    for window in upcoming:
        name = str(window["verdict"])
        by_verdict[name] += 1
        minutes_by_verdict[name] += int(str(window["duration_minutes"]))
    suitable = [window for window in upcoming if window["verdict"] == "suitable"]
    marginal = [window for window in upcoming if window["verdict"] == "marginal"]
    return {
        "as_of": timeutil.format_date(when),
        "windows_upcoming": len(upcoming),
        "by_verdict": by_verdict,
        "minutes_by_verdict": minutes_by_verdict,
        "suitable_minutes": minutes_by_verdict["suitable"],
        "next_suitable_code": suitable[0]["code"] if suitable else None,
        "next_suitable_starts_at": suitable[0]["starts_at"] if suitable else None,
        "next_marginal_code": marginal[0]["code"] if marginal else None,
        "open_planned_runs": sum(int(str(w["open_planned_runs"])) for w in upcoming),
        "attention": 0 if suitable else 1,
    }
