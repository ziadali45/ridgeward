"""K9 deployments to open incidents.

A deployment sends an operational, currently certified, injury-free
dog to an open incident with its own handler, or a recorded
substitute with a reason. Deployments for one dog may not overlap,
and a deployment stays open until the dog returns with an outcome
and the area it searched.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime

from ridgeward import incidents, k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_DEPLOY_SELECT = (
    "SELECT p.*, d.code AS dog_code, d.handler_id AS dog_handler_id, "
    "i.code AS incident_code, i.status AS incident_status, "
    "h.code AS handler_code FROM k9_deployments p "
    "JOIN k9_dogs d ON d.id = p.dog_id "
    "JOIN incidents i ON i.id = p.incident_id "
    "JOIN members h ON h.id = p.handler_id "
)
_DEPLOY_FIELDS = (
    "id",
    "code",
    "dog_code",
    "incident_code",
    "incident_status",
    "handler_code",
    "substitute_reason",
    "deployed_at",
    "returned_at",
    "outcome",
    "area_searched_m2",
    "notes",
)


def _deploy_dict(row: sqlite3.Row) -> dict[str, object]:
    deployment = records.row_dict(row, _DEPLOY_FIELDS)
    deployment["substitute"] = row["handler_id"] != row["dog_handler_id"]
    returned = deployment["returned_at"]
    if returned is None:
        deployment["duration_minutes"] = None
        deployment["open"] = True
    else:
        start = timeutil.parse_stored_datetime(str(deployment["deployed_at"]))
        end = timeutil.parse_stored_datetime(str(returned))
        deployment["duration_minutes"] = int((end - start).total_seconds()) // 60
        deployment["open"] = False
    return deployment


def _get_deployment(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DEPLOY_SELECT + "WHERE p.code = ?", code, "deployment", "deployment_not_found"
    )
    return _deploy_dict(row)


def _checked_return(
    deployed: datetime, returned_at: str | None, outcome: str | None, area: int
) -> tuple[str | None, str | None]:
    """Validate the return triple shared by create and close."""
    clean_outcome = (
        validation.require_choice(outcome, "outcome", vocab_k9.DEPLOYMENT_OUTCOMES)
        if outcome
        else None
    )
    if (returned_at is None) != (clean_outcome is None):
        raise ValidationError(
            "returned_at and outcome must be given together", code="deployment_return_incomplete"
        )
    if returned_at is None:
        if area:
            raise ValidationError(
                "area_searched_m2 is recorded when the dog returns",
                code="deployment_return_incomplete",
            )
        return None, None
    returned = timeutil.parse_datetime(returned_at, "returned_at")
    if returned <= deployed:
        raise ValidationError(
            "returned_at must be after deployed_at", code="deployment_window_invalid"
        )
    if clean_outcome in ("find", "no_find") and area <= 0:
        raise ValidationError(
            "a find or cleared search must record area_searched_m2",
            code="area_searched_required",
        )
    return timeutil.format_datetime(returned), clean_outcome


def create_deployment(
    store: Store,
    actor: str,
    *,
    code: str,
    dog_code: str,
    incident_code: str,
    deployed_at: str,
    handler_code: str | None = None,
    substitute_reason: str = "",
    returned_at: str | None = None,
    outcome: str | None = None,
    area_searched_m2: int = 0,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "deployment code")
    deployed = timeutil.parse_datetime(deployed_at, "deployed_at")
    if deployed > timeutil.now_utc():
        raise ValidationError("deployed_at must not be in the future", code="date_in_future")
    area = validation.require_int(area_searched_m2, "area_searched_m2", minimum=0, maximum=10**9)
    clean_reason = validation.optional_text(substitute_reason, "substitute_reason", max_length=500)
    clean_notes = validation.optional_text(notes, "notes")
    returned_stamp, clean_outcome = _checked_return(deployed, returned_at, outcome, area)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        dog = k9_common.get_dog(store.conn, dog_code, deployed.date())
        if dog["status"] != "operational":
            raise ConflictError(
                f"dog {dog['code']} is {dog['status']}; only operational dogs deploy",
                code="dog_not_operational",
            )
        k9_common.require_operational_cert(store.conn, dog, deployed.date())
        if k9_common.injury_blocked_on(store.conn, records.record_id(dog), deployed.date()):
            raise ConflictError(
                f"dog {dog['code']} has an uncleared injury and cannot deploy",
                code="dog_injury_blocked",
            )
        incident = incidents.get_incident(store.conn, incident_code)
        if incident["status"] not in vocab_k9.DEPLOYABLE_INCIDENT_STATUSES:
            raise ConflictError(
                f"incident {incident['code']} is {incident['status']}; "
                "dogs deploy only to open incidents",
                code="incident_not_open",
            )
        handler = (
            k9_common.active_member(store.conn, handler_code, "handler")
            if handler_code
            else k9_common.active_member(store.conn, str(dog["handler_code"]), "handler")
        )
        substitute = handler["code"] != dog["handler_code"]
        if substitute and not clean_reason:
            raise ValidationError(
                "a substitute handler requires --substitute-reason",
                code="substitute_reason_required",
            )
        if not substitute and clean_reason:
            raise ValidationError(
                "substitute_reason given but the handler is the dog's own",
                code="substitute_reason_unexpected",
            )
        records.ensure_code_available(
            store.conn, "k9_deployments", clean_code, "deployment", "duplicate_deployment_code"
        )
        clash = store.conn.execute(
            "SELECT code FROM k9_deployments WHERE dog_id = ? "
            "AND deployed_at < COALESCE(?, '9999-12-31T23:59:59') "
            "AND (returned_at IS NULL OR returned_at > ?)",
            (dog["id"], returned_stamp, timeutil.format_datetime(deployed)),
        ).fetchone()
        if clash is not None:
            raise ConflictError(
                f"dog {dog['code']} already has deployment {clash['code']} overlapping that window",
                code="deployment_overlap",
            )
        store.insert_audited(
            actor,
            "create",
            "k9_deployment",
            "INSERT INTO k9_deployments(code, dog_id, incident_id, handler_id, "
            "substitute_reason, deployed_at, returned_at, outcome, "
            "area_searched_m2, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                dog["id"],
                incident["id"],
                handler["id"],
                clean_reason,
                timeutil.format_datetime(deployed),
                returned_stamp,
                clean_outcome,
                area,
                clean_notes,
                stamp,
                stamp,
            ),
            {
                "code": clean_code,
                "dog": dog["code"],
                "incident": incident["code"],
                "handler": handler["code"],
                "substitute": substitute,
            },
        )
    return _get_deployment(store.conn, clean_code)


def close_deployment(
    store: Store,
    actor: str,
    code: str,
    *,
    returned_at: str,
    outcome: str,
    area_searched_m2: int = 0,
) -> dict[str, object]:
    area = validation.require_int(area_searched_m2, "area_searched_m2", minimum=0, maximum=10**9)
    with store.write_transaction():
        deployment = _get_deployment(store.conn, code)
        if not deployment["open"]:
            raise ConflictError(
                f"deployment {deployment['code']} already returned with "
                f"outcome {deployment['outcome']}",
                code="deployment_already_closed",
            )
        returned_stamp, clean_outcome = _checked_return(
            timeutil.parse_stored_datetime(str(deployment["deployed_at"])),
            returned_at,
            outcome,
            area,
        )
        store.conn.execute(
            "UPDATE k9_deployments SET returned_at = ?, outcome = ?, "
            "area_searched_m2 = ?, updated_at = ? WHERE id = ?",
            (returned_stamp, clean_outcome, area, timeutil.now_stamp(), deployment["id"]),
        )
        store.audit(
            actor,
            "close",
            "k9_deployment",
            records.record_id(deployment),
            {"code": deployment["code"], "outcome": clean_outcome, "area_m2": area},
        )
    return _get_deployment(store.conn, code)


def list_deployments(
    conn: sqlite3.Connection,
    *,
    dog_code: str | None = None,
    incident_code: str | None = None,
    handler_code: str | None = None,
    outcome: str | None = None,
    open_only: bool = False,
) -> list[dict[str, object]]:
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab_k9.DEPLOYMENT_OUTCOMES)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    incident_pk = (
        records.record_id(incidents.get_incident(conn, incident_code)) if incident_code else None
    )
    handler_pk = members.member_id(conn, handler_code) if handler_code else None
    rows = conn.execute(
        _DEPLOY_SELECT + "WHERE (? IS NULL OR p.dog_id = ?) AND (? IS NULL OR p.incident_id = ?) "
        "AND (? IS NULL OR p.handler_id = ?) AND (? IS NULL OR p.outcome = ?) "
        "AND (? = 0 OR p.returned_at IS NULL) ORDER BY p.deployed_at, p.code",
        (
            dog_pk,
            dog_pk,
            incident_pk,
            incident_pk,
            handler_pk,
            handler_pk,
            clean_outcome,
            clean_outcome,
            1 if open_only else 0,
        ),
    ).fetchall()
    return [_deploy_dict(row) for row in rows]


def deployment_stats(
    conn: sqlite3.Connection,
    *,
    from_on: str | None = None,
    to_on: str | None = None,
) -> dict[str, object]:
    """Outcome counts, exact deployed minutes, and searched area."""
    start = timeutil.parse_date(from_on, "from_on") if from_on else None
    end = timeutil.parse_date(to_on, "to_on") if to_on else None
    if start is not None and end is not None and end < start:
        raise ValidationError("to_on must not precede from_on", code="date_window_invalid")
    rows = conn.execute(
        "SELECT outcome, deployed_at, returned_at, area_searched_m2 "
        "FROM k9_deployments WHERE (? IS NULL OR date(deployed_at) >= ?) "
        "AND (? IS NULL OR date(deployed_at) <= ?) ORDER BY deployed_at, id",
        (
            timeutil.format_date(start) if start else None,
            timeutil.format_date(start) if start else None,
            timeutil.format_date(end) if end else None,
            timeutil.format_date(end) if end else None,
        ),
    ).fetchall()
    by_outcome = dict.fromkeys(vocab_k9.DEPLOYMENT_OUTCOMES, 0)
    minutes = 0
    area_total = 0
    open_count = 0
    for row in rows:
        area_total += int(row["area_searched_m2"])
        if row["returned_at"] is None:
            open_count += 1
            continue
        by_outcome[str(row["outcome"])] += 1
        span = timeutil.parse_stored_datetime(str(row["returned_at"])) - (
            timeutil.parse_stored_datetime(str(row["deployed_at"]))
        )
        minutes += int(span.total_seconds()) // 60
    return {
        "deployments": len(rows),
        "open": open_count,
        "closed": len(rows) - open_count,
        "by_outcome": by_outcome,
        "deployment_minutes": minutes,
        "deployment_hours_x100": minutes * 100 // 60,
        "area_searched_m2": area_total,
        "from_on": timeutil.format_date(start) if start else None,
        "to_on": timeutil.format_date(end) if end else None,
    }
