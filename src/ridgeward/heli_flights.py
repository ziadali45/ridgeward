"""Helicopter flight advancement and summary.

Advancing a flight earns each status against weather minima,
landing-zone usability, and payload weight. Landing zones and
flight creation stay in heli."""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.heli import _check_minima, _check_weight, get_flight
from ridgeward.store import Store


def advance_flight(
    store: Store, actor: str, *, code: str, status: str, reason: str = ""
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.FLIGHT_STATUSES)
    clean_reason = validation.optional_text(reason, "reason", max_length=300)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        flight = get_flight(store.conn, code)
        records.require_transition(vocab.FLIGHT_TRANSITIONS, flight, clean_status, "flight request")
        if clean_status == "approved":
            _check_minima(flight)
            _check_weight(store.conn, flight)
        if clean_status == "declined" and not clean_reason:
            raise ValidationError(
                "declining a flight requires a reason", code="decision_reason_required"
            )
        if clean_status == "completed" and flight["kind"] in ("rescue", "medevac"):
            legs = store.conn.execute(
                "SELECT COUNT(*) AS n FROM flight_legs WHERE request_id = ?", (flight["id"],)
            ).fetchone()
            if int(legs["n"]) == 0:
                raise ConflictError(
                    f"{flight['kind']} flight {flight['code']} has no recorded leg; "
                    "record the hoist, short-haul, or landing first",
                    code="flight_leg_required",
                )
        launched_at = stamp if clean_status == "launched" else flight["launched_at"]
        completed_at = stamp if clean_status == "completed" else flight["completed_at"]
        decision = clean_reason or str(flight["decision_reason"])
        store.update_stamped(
            actor,
            "status",
            "flight_request",
            records.record_id(flight),
            "UPDATE flight_requests SET status = ?, launched_at = ?, completed_at = ?, "
            "decision_reason = ?, updated_at = ? WHERE id = ?",
            (clean_status, launched_at, completed_at, decision),
            {"code": flight["code"], "from": flight["status"], "to": clean_status},
            stamp=stamp,
        )
    return get_flight(store.conn, code)


def heli_summary(conn: records.Connection) -> dict[str, object]:
    flights = conn.execute(
        "SELECT status, COUNT(*) AS n FROM flight_requests GROUP BY status"
    ).fetchall()
    legs = conn.execute(
        "SELECT kind, COUNT(*) AS n, COALESCE(SUM(load_kg), 0) AS load "
        "FROM flight_legs GROUP BY kind"
    ).fetchall()
    zones_row = conn.execute(
        "SELECT status, COUNT(*) AS n FROM landing_zones GROUP BY status"
    ).fetchall()
    return {
        "flights_by_status": {row["status"]: row["n"] for row in flights},
        "legs_by_kind": {row["kind"]: {"count": row["n"], "load_kg": row["load"]} for row in legs},
        "landing_zones_by_status": {row["status"]: row["n"] for row in zones_row},
    }
