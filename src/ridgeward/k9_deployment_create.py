"""K9 deployment creation, split from ``k9_deployments``.

The register and return checks stay there; sending an
operational, certified, injury-free dog to an open incident
-- own handler, or a recorded substitute with a reason,
never overlapping another deployment -- reads on its own.
"""

from __future__ import annotations

from ridgeward import incidents, k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.k9_deployments import checked_return, get_deployment
from ridgeward.store import Store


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
    returned_stamp, clean_outcome = checked_return(deployed, returned_at, outcome, area)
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
            members.active_member(store.conn, handler_code, "handler")
            if handler_code
            else members.active_member(store.conn, str(dog["handler_code"]), "handler")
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
        detail = {
            "code": clean_code,
            "dog": dog["code"],
            "incident": incident["code"],
            "handler": handler["code"],
            "substitute": substitute,
        }
        store.insert_stamped(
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
            ),
            detail,
        )
    return get_deployment(store.conn, clean_code)
