"""Patient follow-up report.

Follow-ups list patients whose care still owes a stated next
step, by how long it has waited. The patient register,
outcomes, and summary stay in patients."""

from __future__ import annotations

from ridgeward import records, timeutil, validation


def patient_followups(
    conn: records.Connection,
    *,
    as_of: str | None = None,
    stale_after_minutes: int = 120,
) -> dict[str, object]:
    """Open patients whose care record has gone quiet.

    Last contact is the later of the newest assessment and newest
    treatment; a patient with neither is measured from the incident
    report and flagged ``never_assessed``. Stale means minutes
    since last contact at or over the threshold (default 2h).
    Handed-over, released, and deceased patients never appear:
    their episode is closed, not overdue. Patients whose incident
    was reported after ``as_of`` are not part of that day either.
    """
    threshold = validation.require_int(
        stale_after_minutes, "stale_after_minutes", minimum=1, maximum=10080
    )
    moment = timeutil.parse_datetime(as_of, "as_of") if as_of else timeutil.now_utc()
    rows = conn.execute(
        "SELECT p.code AS patient_code, p.triage, p.status, i.code AS incident_code, "
        "i.reported_at, "
        "(SELECT MAX(a.assessed_at) FROM assessments a WHERE a.patient_id = p.id) "
        "AS last_assessment_at, "
        "(SELECT COUNT(*) FROM assessments a WHERE a.patient_id = p.id) AS assessments, "
        "(SELECT MAX(t.treated_at) FROM treatments t WHERE t.patient_id = p.id) "
        "AS last_treatment_at, "
        "(SELECT COUNT(*) FROM treatments t WHERE t.patient_id = p.id) AS treatments "
        "FROM patients p JOIN incidents i ON i.id = p.incident_id "
        "WHERE p.status IN ('under_care', 'transported') ORDER BY p.code"
    ).fetchall()
    followups: list[dict[str, object]] = []
    for row in rows:
        stamps = [row["last_assessment_at"], row["last_treatment_at"]]
        contact = max((str(s) for s in stamps if s), default=str(row["reported_at"]))
        since = int((moment - timeutil.parse_stored_datetime(contact)).total_seconds() // 60)
        if since < 0:
            continue  # not yet reported at as_of; not part of that day
        followups.append(
            {
                "patient_code": row["patient_code"],
                "incident_code": row["incident_code"],
                "triage": row["triage"],
                "status": row["status"],
                "assessments": int(row["assessments"]),
                "treatments": int(row["treatments"]),
                "last_assessment_at": row["last_assessment_at"],
                "last_treatment_at": row["last_treatment_at"],
                "last_contact_at": contact,
                "minutes_since_contact": since,
                "never_assessed": int(row["assessments"]) == 0,
                "stale": since >= threshold,
            }
        )
    followups.sort(
        key=lambda item: (-int(str(item["minutes_since_contact"])), str(item["patient_code"]))
    )
    return {
        "as_of": timeutil.format_datetime(moment),
        "stale_after_minutes": threshold,
        "open_patients": len(followups),
        "stale_count": sum(1 for item in followups if item["stale"]),
        "never_assessed_count": sum(1 for item in followups if item["never_assessed"]),
        "patients": followups,
    }
