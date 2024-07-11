"""Cancelling a loyalty redemption and restoring its lots.

Split from ``loyalty_redemptions``, which keeps earning a
redemption and listing them. Cancellation is terminal: the
allocations recorded at redemption time name exactly which
earn lots the points return to, and a lot that expired in
the meantime stays expired rather than reviving.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward.errors import ConflictError
from ridgeward.loyalty_common import move_status
from ridgeward.loyalty_redemptions import get_redemption
from ridgeward.store import Store


def cancel_redemption(
    store: Store, actor: str, redemption_code: str, *, reason: str | None = None
) -> dict[str, object]:
    """Cancel terminally, restoring the allocated lots."""
    clean_reason = dc.require_reason(reason, "cancel a loyalty redemption")
    with store.write_transaction():
        redemption = get_redemption(store.conn, redemption_code)
        if redemption["status"] != "completed":
            raise ConflictError(
                f"loyalty redemption {redemption['code']} is "
                f"{redemption['status']} and cannot cancel",
                code="redemption_not_completed",
            )
        move_status(
            store,
            actor,
            "redemption",
            redemption,
            "cancelled",
            clean_reason,
            extra={
                "points": redemption["points_cost"],
                "member": redemption["member_code"],
            },
        )
    return get_redemption(store.conn, redemption_code)
