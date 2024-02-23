"""K9 deployment listing and statistics.

Split from k9_deployments, which keeps creating and closing
deployments. Listing filters the deployment register by dog,
incident, handler, outcome, and open state; the statistics
roll the same rows into counts and searched area per dog
and outcome, reading only what the register states.
"""

from __future__ import annotations

from ridgeward import incidents, k9_common, members, records, timeutil, validation, vocab_k9
from ridgeward.errors import ValidationError
from ridgeward.k9_deployments import _DEPLOY_SELECT, _deploy_dict


def list_deployments(
    conn: records.Connection,
    *,
    dog_code: str | None = None,
    incident_code: str | None = None,
    handler_code: str | None = None,
    outcome: str | None = None,
    open_only: bool = False,
) -> list[dict[str, object]]:
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab_k9.DEPLOYMENT_OUTCOMES)
    dog_pk = records.record_id(k9_common.get_dog(conn, dog_code)) if dog_code else None
    incident_pk = incidents.incident_id(conn, incident_code)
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
    conn: records.Connection,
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
        k9_common.window_params(start, end),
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
