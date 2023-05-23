"""Patients attached to incidents, with triage and care status.

Privacy-conscious by design: a patient is a code, an age band, and a
clinical picture — no names or identity documents are stored. The number
of patient records may not exceed the incident's declared patient count,
so the rescue record and the care record cannot silently disagree.
"""

from __future__ import annotations

from ridgeward import incidents, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_PATIENT_SELECT = (
    "SELECT p.*, i.code AS incident_code FROM patients p JOIN incidents i ON i.id = p.incident_id "
)
_PATIENT_FIELDS_TEXT = "id code incident_code age_band triage status complaint allergies notes"
_PATIENT_FIELDS: tuple[str, ...] = tuple(_PATIENT_FIELDS_TEXT.split())


def _patient_dict(row: records.Row) -> dict[str, object]:
    return records.row_dict(row, _PATIENT_FIELDS)


def get_patient(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _PATIENT_SELECT + "WHERE p.code = ?", code, "patient", "patient_not_found"
    )
    return _patient_dict(row)


def create_patient(
    store: Store,
    actor: str,
    *,
    code: str,
    incident_code: str,
    triage: str,
    age_band: str = "unknown",
    complaint: str = "",
    allergies: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "patient code")
    clean_triage = validation.require_choice(triage, "triage", vocab.TRIAGE_CATEGORIES)
    clean_age = validation.require_choice(age_band, "age_band", vocab.AGE_BANDS)
    clean_complaint = validation.optional_text(complaint, "complaint", max_length=500)
    clean_allergies = validation.optional_text(allergies, "allergies", max_length=500)
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        incident = incidents.require_open_incident(store.conn, incident_code, "patients")
        records.ensure_code_available(
            store.conn, "patients", clean_code, "patient", "duplicate_patient_code"
        )
        declared = int(str(incident["patient_count"]))
        existing = store.conn.execute(
            "SELECT COUNT(*) AS n FROM patients WHERE incident_id = ?",
            (records.record_id(incident),),
        ).fetchone()
        if declared > 0 and int(existing["n"]) >= declared:
            raise ConflictError(
                f"incident {incident['code']} declares {declared} patient(s) and "
                f"already has {existing['n']} patient record(s); "
                "correct the incident count first",
                code="patient_count_exceeded",
            )
        store.insert_audited(
            actor,
            "create",
            "patient",
            "INSERT INTO patients(code, incident_id, age_band, triage, status, complaint, "
            "allergies, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'under_care', ?, ?, ?, ?, ?)",
            (
                clean_code,
                records.record_id(incident),
                clean_age,
                clean_triage,
                clean_complaint,
                clean_allergies,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "incident": incident["code"], "triage": clean_triage},
        )
    return get_patient(store.conn, clean_code)


def set_patient_status(
    store: Store, actor: str, code: str, status: str, *, triage: str | None = None
) -> dict[str, object]:
    clean_status = validation.require_choice(status, "status", vocab.PATIENT_STATUSES)
    clean_triage = validation.optional_choice(triage, "triage", vocab.TRIAGE_CATEGORIES)
    with store.write_transaction():
        patient = get_patient(store.conn, code)
        current = str(patient["status"])
        if clean_status != current:
            records.require_transition(
                vocab.PATIENT_TRANSITIONS, current, clean_status, "patient", str(patient["code"])
            )
        elif clean_triage is None or clean_triage == patient["triage"]:
            raise ValidationError(
                f"patient {patient['code']} is already {clean_status}", code="no_changes"
            )
        store.execute_audited(
            actor,
            "status",
            "patient",
            records.record_id(patient),
            "UPDATE patients SET status = ?, triage = COALESCE(?, triage), updated_at = ? "
            "WHERE id = ?",
            (clean_status, clean_triage, timeutil.now_stamp(), records.record_id(patient)),
            {"code": patient["code"], "from": current, "to": clean_status},
        )
    return get_patient(store.conn, code)


def list_patients(
    conn: records.Connection,
    *,
    incident_code: str | None = None,
    status: str | None = None,
    triage: str | None = None,
) -> list[dict[str, object]]:
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    clean_status = validation.optional_choice(status, "status", vocab.PATIENT_STATUSES)
    clean_triage = validation.optional_choice(triage, "triage", vocab.TRIAGE_CATEGORIES)
    rows = conn.execute(
        _PATIENT_SELECT + "WHERE (? IS NULL OR p.incident_id = ?) AND (? IS NULL OR p.status = ?) "
        "AND (? IS NULL OR p.triage = ?) ORDER BY p.triage, p.code",
        (incident_pk, incident_pk, clean_status, clean_status, clean_triage, clean_triage),
    ).fetchall()
    return [_patient_dict(row) for row in rows]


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
    start = timeutil.parse_datetime(from_at, "from") if from_at else None
    finish = timeutil.parse_datetime(to_at, "to") if to_at else None
    if start is not None and finish is not None and finish <= start:
        raise ValidationError("--to must be after --from", code="invalid_window")
    bounds = (
        timeutil.format_datetime(start) if start else None,
        timeutil.format_datetime(finish) if finish else None,
    )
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
    their episode is closed, not overdue.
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
            raise ValidationError(
                f"patient {row['patient_code']} has care recorded after as_of",
                code="date_before_report",
            )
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
