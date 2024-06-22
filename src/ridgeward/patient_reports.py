"""Patient summary and outcome reporting.

Split from patients: the register (create, status, list) stays
there; aggregate triage/status counts and the outcome matrix
live here and are re-exported by patients."""

from __future__ import annotations

from ridgeward import records, timeutil, vocab


def patient_summary(conn: records.Connection) -> dict[str, object]:
    by_triage = conn.execute(
        "SELECT triage, COUNT(*) AS n FROM patients GROUP BY triage ORDER BY triage"
    ).fetchall()
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM patients GROUP BY status ORDER BY status"
    ).fetchall()
    care = conn.execute(
        "SELECT (SELECT COUNT(*) FROM assessments) AS assessments, "
        "(SELECT COUNT(*) FROM treatments) AS treatments, "
        "(SELECT COUNT(*) FROM handovers) AS handovers, "
        "(SELECT COUNT(*) FROM patients WHERE status = 'under_care') AS under_care"
    ).fetchone()
    return {
        "by_triage": {row["triage"]: row["n"] for row in by_triage},
        "by_status": {row["status"]: row["n"] for row in by_status},
        "assessments": care["assessments"],
        "treatments": care["treatments"],
        "handovers": care["handovers"],
        "under_care": care["under_care"],
    }


def patient_outcomes(
    conn: records.Connection,
    *,
    from_at: str | None = None,
    to_at: str | None = None,
) -> dict[str, object]:
    """Outcome matrix for patients of incidents reported in a window.

    The window keys on the incident's ``reported_at`` (the moment
    the case entered the system), half-open ``[from, to)``. Every
    triage-by-status cell is present, zero-filled, and shares are
    hundredths of a percent (``6667`` is 66.67%) so no float
    rounding hides a patient. Handovers break down by destination
    and transport mode; still-open patients are named by count,
    never folded into an outcome they have not reached.
    """
    bounds = timeutil.window_bounds(from_at, to_at)
    window = (
        "JOIN incidents i ON i.id = p.incident_id "
        "WHERE (? IS NULL OR i.reported_at >= ?) AND (? IS NULL OR i.reported_at < ?) "
    )
    params = (bounds[0], bounds[0], bounds[1], bounds[1])
    matrix: dict[str, dict[str, int]] = {
        triage: dict.fromkeys(vocab.PATIENT_STATUSES, 0) for triage in vocab.TRIAGE_CATEGORIES
    }
    total = 0
    for row in conn.execute(
        f"SELECT p.triage AS triage, p.status AS status, COUNT(*) AS n FROM patients p {window}"
        "GROUP BY p.triage, p.status",
        params,
    ).fetchall():
        matrix[str(row["triage"])][str(row["status"])] = int(row["n"])
        total += int(row["n"])
    by_status = {
        status: sum(matrix[triage][status] for triage in vocab.TRIAGE_CATEGORIES)
        for status in vocab.PATIENT_STATUSES
    }
    destinations = conn.execute(
        "SELECT h.destination AS bucket, COUNT(*) AS n FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id " + window + "GROUP BY h.destination",
        params,
    ).fetchall()
    modes = conn.execute(
        "SELECT h.transport_mode AS bucket, COUNT(*) AS n FROM handovers h "
        "JOIN patients p ON p.id = h.patient_id " + window + "GROUP BY h.transport_mode",
        params,
    ).fetchall()
    closed = by_status["handed_over"] + by_status["released"] + by_status["deceased"]
    return {
        "from_at": bounds[0],
        "to_at": bounds[1],
        "patients": total,
        "by_triage_status": matrix,
        "by_status": by_status,
        "still_open": by_status["under_care"] + by_status["transported"],
        "closed": closed,
        "closed_pct_x100": round(10000 * closed / total) if total else 0,
        "handed_over_pct_x100": round(10000 * by_status["handed_over"] / total) if total else 0,
        "handover_destinations": {
            kind: next((int(r["n"]) for r in destinations if r["bucket"] == kind), 0)
            for kind in vocab.HANDOVER_DESTINATIONS
        },
        "transport_modes": {
            kind: next((int(r["n"]) for r in modes if r["bucket"] == kind), 0)
            for kind in vocab.TRANSPORT_MODES
        },
    }
