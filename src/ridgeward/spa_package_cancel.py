"""Cancelling a spa session package terminally.

Split from ``spa_packages``, which keeps buying packages
and redeeming their sessions. Cancellation states why and
stops future redemptions only: sessions already redeemed
stay redeemed, and live bookings keep their price.
"""

from __future__ import annotations

from ridgeward import dining_common as dc
from ridgeward.errors import ConflictError
from ridgeward.spa_common import move_status
from ridgeward.spa_packages import get_package
from ridgeward.store import Store


def cancel_package(
    store: Store, actor: str, code: str, *, reason: str | None = None
) -> dict[str, object]:
    """Cancel a package terminally, stating why.

    Live bookings already redeemed against it keep their
    session and their price; only future redemptions stop.
    """
    clean_reason = dc.require_reason(reason, "cancel a package")
    with store.write_transaction():
        package = get_package(store.conn, code)
        if package["status"] != "active":
            raise ConflictError(
                f"package {package['code']} is {package['status']} and cannot cancel",
                code="package_not_active",
            )
        move_status(
            store,
            actor,
            "package",
            package,
            "cancelled",
            clean_reason,
            extra={"sessions_remaining": package["sessions_remaining"]},
        )
    return get_package(store.conn, code)
