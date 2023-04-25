"""Spa session packages: bought, redeemed, expired, exact.

A package is one guest's bundle of treatment sessions -- either
for one named treatment or for any -- bought for exact cents on
one date and expiring on another. Redemption is exact: one
booking takes one session, the remaining count is sessions
bought minus sessions used, and a package with none left, past
its expiry on the booking date, cancelled, for another guest,
or for another treatment redeems nothing. Cancelling a booking
at least 24 hours ahead returns its session; inside that
window, and on a no-show, the session is forfeited. Cancelling
the package itself is terminal and states why; sessions already
redeemed stay redeemed.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import dining_common as dc
from ridgeward import records, timeutil, validation
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.spa_common import (
    creator,
    move_status,
)
from ridgeward.spa_treatments import get_treatment
from ridgeward.store import Store
from ridgeward.ticketing_common import num
from ridgeward.tour_common import window_rows
from ridgeward.vocab_spa import MAX_PACKAGE_SESSIONS, MAX_PRICE_CENTS, PACKAGE_STATUSES

_PACKAGE_SELECT = (
    "SELECT p.*, t.code AS treatment_code, t.name AS treatment_name, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.package_id = p.id) "
    "AS bookings_count, "
    "(SELECT COUNT(*) FROM spa_bookings b WHERE b.package_id = p.id "
    "AND b.status IN ('booked', 'confirmed')) AS live_bookings "
    "FROM spa_packages p LEFT JOIN spa_treatments t ON t.id = p.treatment_id "
)
_PACKAGE_FIELDS_TEXT = (
    "id code guest_name treatment_code treatment_name sessions_total "
    "sessions_used price_cents purchased_on expires_on status "
    "status_reason bookings_count live_bookings notes"
)
_PACKAGE_FIELDS: tuple[str, ...] = tuple(_PACKAGE_FIELDS_TEXT.split())


def _package_dict(row: sqlite3.Row) -> dict[str, object]:
    package = records.row_dict(row, _PACKAGE_FIELDS)
    total = num(package, "sessions_total")
    used = num(package, "sessions_used")
    package["sessions_remaining"] = total - used
    package["is_exhausted"] = used >= total
    package["value_per_session_cents"] = num(package, "price_cents") // total if total else 0
    return package


get_package = dc.mapped_getter(
    _PACKAGE_SELECT + "WHERE p.code = ?", "spa package", "package_not_found", _package_dict
)


def _package_midcheck(cleaned: dict[str, object]) -> None:
    if str(cleaned["expires_on"]) < str(cleaned["purchased_on"]):
        raise ValidationError(
            f"expires_on {cleaned['expires_on']} is before purchased_on {cleaned['purchased_on']}",
            code="invalid_interval",
        )


def _package_prepare(store: Store, cleaned: dict[str, object]) -> None:
    treatment_code = cleaned["treatment_code"]
    cleaned["treatment_id"] = (
        records.record_id(get_treatment(store.conn, str(treatment_code)))
        if treatment_code
        else None
    )


create_package = creator(
    "package",
    get_package,
    (
        ("code", validation.code_field("package code")),
        ("guest_name", dc.clean_guest),
        ("sessions_total", validation.bounded("sessions_total", MAX_PACKAGE_SESSIONS, 1)),
        ("price_cents", validation.bounded("price_cents", MAX_PRICE_CENTS)),
        (
            "purchased_on",
            lambda v: timeutil.format_date(
                timeutil.parse_date(v, "purchased_on") if v else timeutil.today_utc()
            ),
            None,
        ),
        ("expires_on", lambda v: timeutil.format_date(timeutil.parse_date(v, "expires_on"))),
        ("treatment_code", None, None),
        ("notes", dc.clean_notes, ""),
    ),
    "code guest_name treatment_id sessions_total price_cents purchased_on expires_on status notes",
    literals={"status": "active"},
    midcheck=("expires_on", _package_midcheck),
    prepare=_package_prepare,
)


def list_packages(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    guest_name: str | None = None,
    guest_search: str | None = None,
    from_on: str | None = None,
    to_on: str | None = None,
) -> list[dict[str, object]]:
    rows = window_rows(
        conn,
        _PACKAGE_SELECT,
        equals=(
            ("p.status", validation.optional_choice(status, "status", PACKAGE_STATUSES)),
            ("p.guest_name", dc.clean_guest(guest_name) if guest_name else None),
        ),
        date_column="p.expires_on",
        from_on=from_on,
        to_on=to_on,
        order_by="p.expires_on, p.code",
        search=guest_search,
        search_columns=("p.code", "p.guest_name"),
    )
    return [_package_dict(row) for row in rows]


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


def require_redeemable(
    conn: sqlite3.Connection, code: str, *, guest_name: str, treatment_code: str, on_date: date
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
