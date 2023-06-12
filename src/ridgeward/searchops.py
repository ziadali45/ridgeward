"""Search operations: areas, assignments, clues, and coverage tracking.

Each area carries a probability-of-area estimate and a coverage
percentage; the operation summary weights coverage by probability so a
cleared low-probability area cannot masquerade as a thorough search.
An operation completes only when every area is cleared or excluded.
"""

from __future__ import annotations

from ridgeward import incidents, members, records, timeutil, validation, vocab
from ridgeward.errors import CertificationError, ConflictError, ValidationError
from ridgeward.register_lists import listing
from ridgeward.store import Store

_OP_SELECT = (
    "SELECT o.*, lead.code AS lead_member_code, i.code AS incident_code, "
    "(SELECT COUNT(*) FROM search_areas a WHERE a.operation_id = o.id) AS area_count, "
    "(SELECT COUNT(*) FROM search_areas a WHERE a.operation_id = o.id "
    " AND a.status IN ('cleared', 'excluded')) AS areas_done "
    "FROM search_operations o JOIN members lead ON lead.id = o.lead_member_id "
    "LEFT JOIN incidents i ON i.id = o.incident_id "
)
_OP_FIELDS_TEXT = (
    "id code incident_code lead_member_code status subject_description "
    "started_at ended_at area_count areas_done notes"
)
_OP_FIELDS: tuple[str, ...] = tuple(_OP_FIELDS_TEXT.split())


get_operation = records.code_getter(
    _OP_SELECT + "WHERE o.code = ?", _OP_FIELDS, "search operation", "search_op_not_found"
)


def open_operation(conn: records.Connection, operation_code: str) -> dict[str, object]:
    """Fetch a search operation that still accepts areas and clues."""
    operation = get_operation(conn, operation_code)
    if operation["status"] in ("completed", "cancelled"):
        raise ConflictError(
            f"search operation {operation['code']} is {operation['status']}",
            code="search_closed",
        )
    return operation


def create_operation(
    store: Store,
    actor: str,
    *,
    code: str,
    lead_member_code: str,
    incident_code: str | None = None,
    subject_description: str = "",
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "search operation code")
    clean_subject = validation.optional_text(
        subject_description, "subject_description", max_length=1000
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        lead = members.active_member(store.conn, lead_member_code, "member")
        held = members.valid_certification_kinds(
            store.conn, records.record_id(lead), timeutil.now_utc().date()
        )
        if "patrol" not in held:
            raise CertificationError(f"search lead {lead['code']} lacks valid patrol certification")
        incident_pk = incidents.incident_id(store.conn, incident_code)
        records.ensure_code_available(
            store.conn,
            "search_operations",
            clean_code,
            "search operation",
            "duplicate_search_op_code",
        )
        store.insert_audited(
            actor,
            "create",
            "search_operation",
            "INSERT INTO search_operations(code, incident_id, lead_member_id, status, "
            "subject_description, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, 'planning', ?, ?, ?, ?)",
            (
                clean_code,
                incident_pk,
                records.record_id(lead),
                clean_subject,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "lead": lead["code"]},
        )
    return get_operation(store.conn, clean_code)


def advance_operation(
    store: Store, actor: str, code: str, new_status: str, *, at: str | None = None, note: str = ""
) -> dict[str, object]:
    clean_status = validation.require_choice(new_status, "status", vocab.SEARCH_STATUSES)
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_datetime(at, "at") if at else timeutil.now_utc()
    with store.write_transaction():
        operation = get_operation(store.conn, code)
        current = str(operation["status"])
        records.require_transition(
            vocab.SEARCH_TRANSITIONS,
            current,
            clean_status,
            "search operation",
            str(operation["code"]),
        )
        if clean_status == "active" and int(str(operation["area_count"])) == 0:
            raise ConflictError(
                f"search operation {operation['code']} has no areas to search",
                code="no_search_areas",
            )
        if clean_status == "completed":
            open_areas = int(str(operation["area_count"])) - int(str(operation["areas_done"]))
            if open_areas > 0:
                raise ConflictError(
                    f"search operation {operation['code']} still has {open_areas} "
                    "area(s) neither cleared nor excluded",
                    code="areas_open",
                )
        if clean_status == "cancelled" and not clean_note:
            raise ValidationError(
                "cancelling a search operation requires --note", code="missing_field"
            )
        started_at = operation["started_at"]
        if clean_status == "active" and started_at is None:
            started_at = timeutil.format_datetime(when)
        ended_at = (
            timeutil.format_datetime(when)
            if clean_status in ("completed", "cancelled")
            else operation["ended_at"]
        )
        notes = operation["notes"]
        if clean_note:
            notes = f"{notes}\n{clean_note}".strip() if notes else clean_note
        store.execute_audited(
            actor,
            "status",
            "search_operation",
            records.record_id(operation),
            "UPDATE search_operations SET status = ?, started_at = ?, ended_at = ?, "
            "notes = ?, updated_at = ? WHERE id = ?",
            (
                clean_status,
                started_at,
                ended_at,
                notes,
                timeutil.now_stamp(),
                records.record_id(operation),
            ),
            {"code": operation["code"], "from": current, "to": clean_status},
        )
    return get_operation(store.conn, code)


list_operations = listing(
    _OP_SELECT,
    _OP_FIELDS,
    (("status", "o.status", vocab.SEARCH_STATUSES),),
    search_columns=(),
)


def operation_summary(conn: records.Connection, operation_code: str) -> dict[str, object]:
    operation = get_operation(conn, operation_code)
    weighted = conn.execute(
        "SELECT COALESCE(SUM(probability_percent), 0) AS probability, "
        "COALESCE(SUM(probability_percent * coverage_percent), 0) AS weighted "
        "FROM search_areas WHERE operation_id = ? AND status != 'excluded'",
        (records.record_id(operation),),
    ).fetchone()
    probability = int(weighted["probability"])
    weighted_coverage = round(int(weighted["weighted"]) / probability, 1) if probability else 0.0
    by_status = conn.execute(
        "SELECT status, COUNT(*) AS n FROM search_areas WHERE operation_id = ? "
        "GROUP BY status ORDER BY status",
        (records.record_id(operation),),
    ).fetchall()
    clues = conn.execute(
        "SELECT significance, COUNT(*) AS n FROM search_clues WHERE operation_id = ? "
        "GROUP BY significance ORDER BY significance",
        (records.record_id(operation),),
    ).fetchall()
    return {
        "operation_code": operation["code"],
        "status": operation["status"],
        "areas_by_status": {row["status"]: row["n"] for row in by_status},
        "probability_total_percent": probability,
        "weighted_coverage_percent": weighted_coverage,
        "clues_by_significance": {row["significance"]: row["n"] for row in clues},
    }


def operation_gaps(conn: records.Connection, operation_code: str) -> dict[str, object]:
    """Where the remaining probability still sits, worst first.

    Remaining probability for an area is
    ``probability * (100 - coverage)`` in hundredths of a percent
    point, exact integer arithmetic: a 60% area half covered still
    holds 3000 (30.00 points). Excluded areas hold none -- the
    decision to exclude is recorded, not a gap. Attention items
    are unassigned priority-1/2 areas and unverified high
    significance clues; the report answers negative while any
    exist on an operation that is not completed or cancelled.
    """
    operation = get_operation(conn, operation_code)
    area_rows = conn.execute(
        "SELECT a.code, a.name, a.status, a.priority, a.probability_percent, "
        "a.coverage_percent, t.code AS assigned_team_code FROM search_areas a "
        "LEFT JOIN teams t ON t.id = a.assigned_team_id WHERE a.operation_id = ? "
        "ORDER BY a.priority, a.code",
        (records.record_id(operation),),
    ).fetchall()
    gaps: list[dict[str, object]] = []
    allocated = 0
    for row in area_rows:
        probability = int(row["probability_percent"])
        coverage = int(row["coverage_percent"])
        excluded = row["status"] == "excluded"
        allocated += 0 if excluded else probability
        remaining = 0 if excluded else probability * (100 - coverage)
        gaps.append(
            {
                "area_code": row["code"],
                "name": row["name"],
                "status": row["status"],
                "priority": int(row["priority"]),
                "probability_percent": probability,
                "coverage_percent": coverage,
                "remaining_probability_x100": remaining,
                "assigned_team_code": row["assigned_team_code"],
                "unassigned_high_priority": (
                    row["assigned_team_code"] is None
                    and int(row["priority"]) <= 2
                    and row["status"] not in ("cleared", "excluded")
                ),
            }
        )
    gaps.sort(
        key=lambda item: (
            -int(str(item["remaining_probability_x100"])),
            int(str(item["priority"])),
            str(item["area_code"]),
        )
    )
    clue_rows = conn.execute(
        "SELECT id, kind, significance, found_at, description FROM search_clues "
        "WHERE operation_id = ? AND verified = 0 AND significance = 'high' "
        "ORDER BY found_at, id",
        (records.record_id(operation),),
    ).fetchall()
    unverified_high = [dict(row) for row in clue_rows]
    attention = sum(1 for gap in gaps if gap["unassigned_high_priority"]) + len(unverified_high)
    if operation["status"] in ("completed", "cancelled"):
        attention = 0
    return {
        "operation_code": operation["code"],
        "status": operation["status"],
        "probability_allocated_percent": allocated,
        "probability_unallocated_percent": 100 - allocated,
        "remaining_probability_x100": sum(
            int(str(gap["remaining_probability_x100"])) for gap in gaps
        ),
        "areas": gaps,
        "unverified_high_clues": unverified_high,
        "attention_count": attention,
    }
