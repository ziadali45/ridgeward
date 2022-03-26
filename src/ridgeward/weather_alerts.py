"""Weather threshold alerts: lifecycle and the telemetry summary.

Readings raise alerts inside their own transaction (see telemetry);
this module owns what happens after: acknowledgement, resolution, and
the morning-board summary. A resolved alert is terminal.
"""

from __future__ import annotations

import sqlite3

from ridgeward import records, telemetry, vocab
from ridgeward.errors import NotFoundError, ValidationError
from ridgeward.store import Store
from ridgeward.timeutil import format_datetime, now_stamp, now_utc, parse_datetime
from ridgeward.validation import optional_choice, require_choice, require_int

_ALERT_FIELDS = (
    "id",
    "station_code",
    "reading_id",
    "kind",
    "severity",
    "status",
    "detail",
    "acknowledged_by",
    "acknowledged_at",
    "resolved_at",
    "created_at",
)

_ALERT_SELECT = (
    "SELECT a.*, s.code AS station_code FROM weather_alerts a "
    "JOIN weather_stations s ON s.id = a.station_id "
)


def list_alerts(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    severity: str | None = None,
    station_code: str | None = None,
) -> list[dict[str, object]]:
    clean_status = optional_choice(status, "status", vocab.ALERT_STATUSES)
    clean_severity = optional_choice(severity, "severity", vocab.ALERT_SEVERITIES)
    station_pk = (
        records.record_id(telemetry.get_station(conn, station_code)) if station_code else None
    )
    return records.list_rows(
        conn,
        _ALERT_SELECT + "WHERE (? IS NULL OR a.status = ?) AND (? IS NULL OR a.severity = ?) "
        "AND (? IS NULL OR a.station_id = ?) ORDER BY a.id DESC",
        (clean_status, clean_status, clean_severity, clean_severity, station_pk, station_pk),
        _ALERT_FIELDS,
    )


def advance_alert(
    store: Store, actor: str, alert_id: int, status: str, *, at: str | None = None
) -> dict[str, object]:
    clean_id = require_int(alert_id, "alert_id", minimum=1)
    clean_status = require_choice(status, "status", vocab.ALERT_STATUSES)
    when = parse_datetime(at, "at") if at else now_utc()
    if when > now_utc():
        raise ValidationError("at must not be in the future", code="date_in_future")
    with store.write_transaction():
        row = store.conn.execute(_ALERT_SELECT + "WHERE a.id = ?", (clean_id,)).fetchone()
        if row is None:
            raise NotFoundError(f"no weather alert with id {clean_id}", code="alert_not_found")
        alert = records.row_dict(row, _ALERT_FIELDS)
        records.require_transition(
            vocab.ALERT_TRANSITIONS, str(alert["status"]), clean_status, "alert", str(clean_id)
        )
        if clean_status == "acknowledged":
            store.conn.execute(
                "UPDATE weather_alerts SET status = ?, acknowledged_by = ?, "
                "acknowledged_at = ?, updated_at = ? WHERE id = ?",
                (clean_status, actor, format_datetime(when), now_stamp(), clean_id),
            )
        else:
            store.conn.execute(
                "UPDATE weather_alerts SET status = ?, resolved_at = ?, updated_at = ? "
                "WHERE id = ?",
                (clean_status, format_datetime(when), now_stamp(), clean_id),
            )
        store.audit(
            actor,
            "alert_status",
            "weather_alert",
            clean_id,
            {"from": alert["status"], "to": clean_status, "kind": alert["kind"]},
        )
    row = store.conn.execute(_ALERT_SELECT + "WHERE a.id = ?", (clean_id,)).fetchone()
    return records.row_dict(row, _ALERT_FIELDS)


def telemetry_summary(conn: sqlite3.Connection) -> dict[str, object]:
    """Station counts, open alerts by severity, and silent stations."""
    stations = conn.execute(
        "SELECT status, COUNT(*) AS n FROM weather_stations GROUP BY status"
    ).fetchall()
    alerts = conn.execute(
        "SELECT severity, COUNT(*) AS n FROM weather_alerts WHERE status != 'resolved' "
        "GROUP BY severity"
    ).fetchall()
    silent = conn.execute(
        "SELECT s.code FROM weather_stations s WHERE s.status = 'active' AND NOT EXISTS "
        "(SELECT 1 FROM weather_readings r WHERE r.station_id = s.id "
        "AND r.recorded_at >= datetime('now', '-1 day')) ORDER BY s.code"
    ).fetchall()
    return {
        "stations_by_status": {row["status"]: row["n"] for row in stations},
        "open_alerts_by_severity": {row["severity"]: row["n"] for row in alerts},
        "silent_stations_24h": [row["code"] for row in silent],
    }
