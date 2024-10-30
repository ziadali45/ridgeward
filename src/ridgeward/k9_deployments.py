"""K9 deployments to open incidents.

A deployment sends an operational, currently certified, injury-free
dog to an open incident with its own handler, or a recorded
substitute with a reason. Deployments for one dog may not overlap,
and a deployment stays open until the dog returns with an outcome
and the area it searched.
"""

from __future__ import annotations

from datetime import datetime

from ridgeward import records, timeutil, validation, vocab_k9
from ridgeward.errors import ValidationError

_DEPLOY_SELECT = (
    "SELECT p.*, d.code AS dog_code, d.handler_id AS dog_handler_id, "
    "i.code AS incident_code, i.status AS incident_status, "
    "h.code AS handler_code FROM k9_deployments p "
    "JOIN k9_dogs d ON d.id = p.dog_id "
    "JOIN incidents i ON i.id = p.incident_id "
    "JOIN members h ON h.id = p.handler_id "
)
_DEPLOY_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code dog_code incident_code incident_status handler_code "
    "substitute_reason deployed_at returned_at outcome area_searched_m2 notes"
)


def _deploy_dict(row: records.Row) -> dict[str, object]:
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


def get_deployment(conn: records.Connection, code: str) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _DEPLOY_SELECT + "WHERE p.code = ?", code, "deployment", "deployment_not_found"
    )
    return _deploy_dict(row)


def checked_return(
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
