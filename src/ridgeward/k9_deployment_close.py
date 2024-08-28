"""Closing a K9 deployment when the dog returns.

Split from ``k9_deployments``, which keeps sending dogs
out. A deployment stays open until the return is recorded
with its outcome and the area searched; closing an already
returned deployment is refused rather than overwritten.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError
from ridgeward.k9_deployments import checked_return, get_deployment
from ridgeward.store import Store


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
        deployment = get_deployment(store.conn, code)
        if not deployment["open"]:
            raise ConflictError(
                f"deployment {deployment['code']} already returned with "
                f"outcome {deployment['outcome']}",
                code="deployment_already_closed",
            )
        returned_stamp, clean_outcome = checked_return(
            timeutil.parse_stored_datetime(str(deployment["deployed_at"])),
            returned_at,
            outcome,
            area,
        )
        store.update_stamped(
            actor,
            "close",
            "k9_deployment",
            records.record_id(deployment),
            "UPDATE k9_deployments SET returned_at = ?, outcome = ?, "
            "area_searched_m2 = ?, updated_at = ? WHERE id = ?",
            (returned_stamp, clean_outcome, area),
            {"code": deployment["code"], "outcome": clean_outcome, "area_m2": area},
        )
    return get_deployment(store.conn, code)
