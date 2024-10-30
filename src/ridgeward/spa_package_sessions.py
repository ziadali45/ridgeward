"""Spa package session redemption: take, return, and refuse.

Buying and listing packages stay in ``spa_packages``; spending
one is decided here, inside the booking's write transaction --
guest, treatment scope, expiry on the booking date, and the
exact remaining count -- so the session taken and the booking
that took it commit together, and an early cancellation can
return the session the same way.
"""

from __future__ import annotations

from datetime import date

from ridgeward import records, timeutil
from ridgeward.errors import ConflictError
from ridgeward.spa_packages import get_package
from ridgeward.store import Store
from ridgeward.ticketing_common import num


def require_redeemable(
    conn: records.Connection, code: str, *, guest_name: str, treatment_code: str, on_date: date
) -> dict[str, object]:
    """A package that may pay for this booking, or a refusal.

    Guest, treatment scope, expiry on the booking date, and
    the exact remaining count are all checked here, inside
    the caller's write transaction, so the session taken by
    the booking and the booking itself commit together.
    """
    package = get_package(conn, code)
    if package["status"] != "active":
        raise ConflictError(
            f"package {package['code']} is {package['status']} and redeems nothing",
            code="package_not_active",
        )
    if package["guest_name"] != guest_name:
        raise ConflictError(
            f"package {package['code']} belongs to {package['guest_name']}, not {guest_name}",
            code="package_guest_mismatch",
        )
    scoped = package["treatment_code"]
    if scoped is not None and scoped != treatment_code:
        raise ConflictError(
            f"package {package['code']} covers {scoped}, not {treatment_code}",
            code="package_treatment_mismatch",
        )
    if timeutil.parse_stored_date(str(package["expires_on"])) < on_date:
        raise ConflictError(
            f"package {package['code']} expired {package['expires_on']} "
            f"before the {timeutil.format_date(on_date)} booking",
            code="package_expired",
        )
    if num(package, "sessions_remaining") <= 0:
        raise ConflictError(
            f"package {package['code']} has no sessions remaining "
            f"({package['sessions_used']} of {package['sessions_total']} used)",
            code="package_exhausted",
        )
    return package


def take_session(store: Store, actor: str, package: dict[str, object]) -> int:
    """Redeem one session inside the caller's transaction.

    Returns the exact remaining count after this redemption.
    """
    used = num(package, "sessions_used") + 1
    store.conn.execute(
        "UPDATE spa_packages SET sessions_used = ?, updated_at = ? WHERE id = ?",
        (used, timeutil.now_stamp(), package["id"]),
    )
    remaining = num(package, "sessions_total") - used
    store.audit(
        actor,
        "update",
        "spa_package",
        records.record_id(package),
        {"code": package["code"], "fields": ["sessions_used"], "sessions_remaining": remaining},
    )
    return remaining


def return_session(store: Store, actor: str, package_pk: int) -> int:
    """Return one redeemed session; returns the remaining count."""
    row = store.conn.execute(
        "SELECT code, sessions_total, sessions_used FROM spa_packages WHERE id = ?", (package_pk,)
    ).fetchone()
    used = max(0, int(row["sessions_used"]) - 1)
    store.conn.execute(
        "UPDATE spa_packages SET sessions_used = ?, updated_at = ? WHERE id = ?",
        (used, timeutil.now_stamp(), package_pk),
    )
    remaining = int(row["sessions_total"]) - used
    store.audit(
        actor,
        "update",
        "spa_package",
        package_pk,
        {"code": str(row["code"]), "fields": ["sessions_used"], "sessions_remaining": remaining},
    )
    return remaining
