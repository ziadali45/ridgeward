"""Warranty claims against registered assets.

A claim is refused outside the asset's warranty window (acquisition
through the warranty expiry month) and covered cost can never exceed
what the asset cost. Claims move filed -> approved/denied -> resolved,
and a denial or resolution must carry its reason.
"""

from __future__ import annotations

import sqlite3

from ridgeward import assets, depreciation, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, ValidationError
from ridgeward.store import Store

_CLAIM_SELECT = (
    "SELECT w.*, a.code AS asset_code FROM warranty_claims w JOIN assets a ON a.id = w.asset_id "
)
_CLAIM_FIELDS_TEXT = (
    "id code asset_code claimed_on description status cost_covered_cents "
    "resolution_note resolved_on"
)
_CLAIM_FIELDS: tuple[str, ...] = tuple(_CLAIM_FIELDS_TEXT.split())

get_claim = records.code_getter(
    _CLAIM_SELECT + "WHERE w.code = ?", _CLAIM_FIELDS, "warranty claim", "warranty_not_found"
)


def _require_coverage(asset: dict[str, object], covered: int) -> None:
    """Covered cost can never exceed what the asset itself cost."""
    if covered > int(str(asset["purchase_cost_cents"])):
        raise ValidationError(
            f"cost_covered_cents {covered} exceeds purchase cost "
            f"{asset['purchase_cost_cents']} for asset {asset['code']}",
            code="coverage_exceeds_cost",
        )


def file_claim(
    store: Store,
    actor: str,
    *,
    code: str,
    asset_code: str,
    claimed_on: str | None = None,
    description: str,
    cost_covered_cents: int = 0,
) -> dict[str, object]:
    clean_code = validation.require_code(code, "warranty claim code")
    claimed = timeutil.parse_date(claimed_on, "claimed_on") if claimed_on else timeutil.today_utc()
    if claimed > timeutil.today_utc():
        raise ValidationError("claimed_on must not be in the future", code="date_in_future")
    clean_description = validation.require_text(description, "description", max_length=1000)
    covered = validation.require_int(
        cost_covered_cents, "cost_covered_cents", minimum=0, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        asset = assets.get_asset(store.conn, asset_code)
        if asset["status"] in ("retired", "disposed"):
            raise ConflictError(
                f"asset {asset['code']} is {asset['status']} and takes no warranty claims",
                code="asset_not_active",
            )
        acquired = timeutil.parse_stored_date(str(asset["acquired_on"]))
        expires = depreciation.add_months(acquired, int(str(asset["warranty_months"])))
        if claimed < acquired or claimed > expires:
            raise ValidationError(
                f"claimed_on {timeutil.format_date(claimed)} is outside the warranty "
                f"window {asset['acquired_on']} to {timeutil.format_date(expires)} "
                f"for asset {asset['code']}",
                code="outside_warranty_window",
            )
        _require_coverage(asset, covered)
        records.ensure_code_available(
            store.conn, "warranty_claims", clean_code, "warranty claim", "duplicate_warranty_code"
        )
        store.insert_audited(
            actor,
            "create",
            "warranty_claim",
            "INSERT INTO warranty_claims(code, asset_id, claimed_on, description, status, "
            "cost_covered_cents, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, 'filed', ?, ?, ?)",
            (
                clean_code,
                asset["id"],
                timeutil.format_date(claimed),
                clean_description,
                covered,
                stamp,
                stamp,
            ),
            {"code": clean_code, "asset": asset["code"]},
        )
    return get_claim(store.conn, clean_code)


def advance_claim(
    store: Store,
    actor: str,
    code: str,
    *,
    status: str,
    note: str = "",
    on: str | None = None,
    cost_covered_cents: int | None = None,
) -> dict[str, object]:
    target = validation.require_choice(status, "status", vocab.WARRANTY_STATUSES)
    clean_note = validation.optional_text(note, "note", max_length=1000)
    when = timeutil.parse_date(on, "on") if on else timeutil.today_utc()
    if when > timeutil.today_utc():
        raise ValidationError("on must not be in the future", code="date_in_future")
    covered = validation.optional_int(
        cost_covered_cents,
        "cost_covered_cents",
        minimum=0,
        maximum=vocab.MAX_ASSET_COST_CENTS,
    )
    if target in ("denied", "resolved") and not clean_note:
        raise ValidationError(
            f"a {target} warranty claim needs a resolution note", code="missing_field"
        )
    with store.write_transaction():
        claim = get_claim(store.conn, code)
        records.require_transition(
            vocab.WARRANTY_TRANSITIONS, str(claim["status"]), target, "warranty claim", code
        )
        if when < timeutil.parse_stored_date(str(claim["claimed_on"])):
            raise ValidationError(
                f"on {timeutil.format_date(when)} is before claimed_on {claim['claimed_on']}",
                code="date_before_claim",
            )
        if covered is not None:
            asset = assets.get_asset(store.conn, str(claim["asset_code"]))
            _require_coverage(asset, covered)
        resolved_on = timeutil.format_date(when) if target in ("denied", "resolved") else None
        store.conn.execute(
            "UPDATE warranty_claims SET status = ?, resolution_note = ?, resolved_on = ?, "
            "cost_covered_cents = COALESCE(?, cost_covered_cents), updated_at = ? WHERE id = ?",
            (target, clean_note, resolved_on, covered, timeutil.now_stamp(), claim["id"]),
        )
        store.audit(
            actor,
            "warranty_advance",
            "warranty_claim",
            records.record_id(claim),
            {"code": claim["code"], "from": claim["status"], "to": target},
        )
    return get_claim(store.conn, code)


def claims_for_asset(conn: sqlite3.Connection, asset_code: str) -> list[dict[str, object]]:
    asset = assets.get_asset(conn, asset_code)
    return records.list_rows(
        conn,
        _CLAIM_SELECT + "WHERE w.asset_id = ? ORDER BY w.claimed_on, w.code",
        (asset["id"],),
        _CLAIM_FIELDS,
    )
