"""Capital asset register: valuation, retirement, and disposal.

Money is exact USD cents; the schedule arithmetic itself lives in
:mod:`ridgeward.depreciation`. Disposal gain/loss is measured against
the book value frozen at retirement.
"""

from __future__ import annotations

import sqlite3
from datetime import date

from ridgeward import depreciation, equipment, records, timeutil, validation, vocab, zones
from ridgeward.errors import ConflictError, DuplicateError, ValidationError
from ridgeward.store import Store

_ASSET_SELECT = (
    "SELECT a.*, e.code AS equipment_code, z.code AS zone_code FROM assets a "
    "LEFT JOIN equipment e ON e.id = a.equipment_id "
    "LEFT JOIN zones z ON z.id = a.zone_id "
)
_ASSET_FIELDS = (
    "id",
    "code",
    "equipment_code",
    "name",
    "kind",
    "manufacturer",
    "model",
    "serial_number",
    "acquired_on",
    "purchase_cost_cents",
    "salvage_cents",
    "useful_life_months",
    "depreciation_method",
    "warranty_months",
    "status",
    "zone_code",
    "retired_on",
    "retirement_reason",
    "disposed_on",
    "disposal_proceeds_cents",
    "gain_loss_cents",
    "notes",
)


def _enrich(asset: dict[str, object], as_of: date) -> dict[str, object]:
    acquired = timeutil.parse_stored_date(str(asset["acquired_on"]))
    warranty_end = depreciation.add_months(acquired, int(str(asset["warranty_months"])))
    asset["warranty_expires_on"] = timeutil.format_date(warranty_end)
    asset.update(depreciation.valuation(asset, as_of))
    return asset


def get_asset(
    conn: sqlite3.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _ASSET_SELECT + "WHERE a.code = ?", code, "asset", "asset_not_found"
    )
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    return _enrich(records.row_dict(row, _ASSET_FIELDS), when)


def create_asset(
    store: Store,
    actor: str,
    *,
    code: str,
    name: str,
    kind: str | None,
    manufacturer: str,
    serial_number: str,
    acquired_on: str,
    purchase_cost_cents: int,
    useful_life_months: int,
    model: str = "",
    equipment_code: str | None = None,
    zone_code: str | None = None,
    salvage_cents: int = 0,
    depreciation_method: str = "straight_line",
    warranty_months: int = 12,
    purchase_order_line_id: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "asset code")
    clean_name = validation.require_text(name, "name", max_length=160)
    clean_maker = validation.require_text(manufacturer, "manufacturer", max_length=120)
    clean_model = validation.optional_text(model, "model", max_length=120)
    clean_serial = validation.require_text(serial_number, "serial_number", max_length=64)
    acquired = timeutil.parse_date(acquired_on, "acquired_on")
    if acquired > timeutil.today_utc():
        raise ValidationError("acquired_on must not be in the future", code="date_in_future")
    cost = validation.require_int(
        purchase_cost_cents, "purchase_cost_cents", minimum=1, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    salvage = validation.require_int(
        salvage_cents, "salvage_cents", minimum=0, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    if salvage >= cost:
        raise ValidationError(
            f"salvage_cents {salvage} must be below purchase_cost_cents {cost}",
            code="salvage_not_below_cost",
        )
    life = validation.require_int(
        useful_life_months, "useful_life_months", minimum=1, maximum=vocab.MAX_USEFUL_LIFE_MONTHS
    )
    warranty = validation.require_int(
        warranty_months, "warranty_months", minimum=0, maximum=vocab.MAX_WARRANTY_MONTHS
    )
    method = validation.require_choice(
        depreciation_method, "depreciation_method", vocab.DEPRECIATION_METHODS
    )
    clean_notes = validation.optional_text(notes, "notes")
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        equipment_pk: int | None = None
        clean_kind = validation.optional_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
        if equipment_code:
            linked = equipment.get_equipment(store.conn, equipment_code)
            equipment_pk = records.record_id(linked)
            if clean_kind is not None and clean_kind != linked["kind"]:
                raise ValidationError(
                    f"asset kind {clean_kind} does not match equipment "
                    f"{linked['code']} kind {linked['kind']}",
                    code="asset_kind_mismatch",
                )
            clean_kind = str(linked["kind"])
        if clean_kind is None:
            raise ValidationError(
                "kind is required when no equipment is linked", code="missing_field"
            )
        zone_pk = zones.zone_id(store.conn, zone_code) if zone_code else None
        records.ensure_code_available(
            store.conn, "assets", clean_code, "asset", "duplicate_asset_code"
        )
        clash = store.conn.execute(
            "SELECT code FROM assets WHERE UPPER(serial_number) = UPPER(?)", (clean_serial,)
        ).fetchone()
        if clash is not None:
            raise DuplicateError(
                f"serial_number {clean_serial} already belongs to asset {clash['code']}",
                code="duplicate_serial_number",
            )
        store.insert_audited(
            actor,
            "create",
            "asset",
            "INSERT INTO assets(code, equipment_id, purchase_order_line_id, name, kind, "
            "manufacturer, model, serial_number, acquired_on, purchase_cost_cents, "
            "salvage_cents, useful_life_months, depreciation_method, warranty_months, "
            "status, zone_id, notes, created_at, updated_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'in_service', ?, ?, ?, ?)",
            (
                clean_code,
                equipment_pk,
                purchase_order_line_id,
                clean_name,
                clean_kind,
                clean_maker,
                clean_model,
                clean_serial,
                timeutil.format_date(acquired),
                cost,
                salvage,
                life,
                method,
                warranty,
                zone_pk,
                clean_notes,
                stamp,
                stamp,
            ),
            {"code": clean_code, "serial_number": clean_serial},
        )
    return get_asset(store.conn, clean_code)


def list_assets(
    conn: sqlite3.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    fully_depreciated: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.ASSET_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.EQUIPMENT_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    pattern = validation.search_pattern(search)
    rows = conn.execute(
        _ASSET_SELECT + "WHERE (? IS NULL OR a.status = ?) AND (? IS NULL OR a.kind = ?) "
        "AND (? IS NULL OR a.zone_id = ?) AND a.acquired_on <= ? "
        "AND (? IS NULL OR a.code LIKE ? ESCAPE '\\' OR a.name LIKE ? ESCAPE '\\' "
        "OR a.manufacturer LIKE ? ESCAPE '\\' OR a.model LIKE ? ESCAPE '\\' "
        "OR a.serial_number LIKE ? ESCAPE '\\') ORDER BY a.code",
        (
            clean_status,
            clean_status,
            clean_kind,
            clean_kind,
            zone_pk,
            zone_pk,
            timeutil.format_date(when),
            pattern,
            pattern,
            pattern,
            pattern,
            pattern,
            pattern,
        ),
    ).fetchall()
    found = [_enrich(records.row_dict(row, _ASSET_FIELDS), when) for row in rows]
    if fully_depreciated:
        found = [asset for asset in found if asset["fully_depreciated"]]
    return found


def asset_schedule(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    asset = get_asset(conn, code)
    rows = depreciation.depreciation_schedule(asset)
    return {
        "code": asset["code"],
        "depreciation_method": asset["depreciation_method"],
        "purchase_cost_cents": asset["purchase_cost_cents"],
        "salvage_cents": asset["salvage_cents"],
        "depreciable_base_cents": int(str(asset["purchase_cost_cents"]))
        - int(str(asset["salvage_cents"])),
        "total_depreciation_cents": sum(int(str(row["depreciation_cents"])) for row in rows),
        "rows": rows,
    }


def portfolio(conn: sqlite3.Connection, *, as_of: str | None = None) -> dict[str, object]:
    when = timeutil.parse_date(as_of, "as_of") if as_of else timeutil.today_utc()
    held = list_assets(conn, as_of=timeutil.format_date(when))

    def grouped(key: str) -> dict[str, dict[str, int]]:
        buckets: dict[str, dict[str, int]] = {}
        for asset in held:
            bucket = buckets.setdefault(
                str(asset[key]),
                {"count": 0, "cost_cents": 0, "accumulated_cents": 0, "book_value_cents": 0},
            )
            bucket["count"] += 1
            bucket["cost_cents"] += int(str(asset["purchase_cost_cents"]))
            bucket["accumulated_cents"] += int(str(asset["accumulated_depreciation_cents"]))
            bucket["book_value_cents"] += int(str(asset["book_value_cents"]))
        return buckets

    in_service = [a for a in held if a["status"] == "in_service"]
    lifecycle = conn.execute(
        "SELECT (SELECT COUNT(*) FROM recall_notices WHERE status = 'open') AS open_recalls, "
        "(SELECT COUNT(*) FROM purchase_orders "
        "WHERE status IN ('sent', 'partially_received')) AS open_orders, "
        "(SELECT COALESCE(SUM((l.quantity - l.received_quantity) * l.unit_cost_cents), 0) "
        "FROM purchase_order_lines l JOIN purchase_orders o ON o.id = l.order_id "
        "WHERE o.status IN ('sent', 'partially_received')) AS orders_outstanding_cents, "
        "(SELECT COALESCE(SUM(cost_covered_cents), 0) FROM warranty_claims "
        "WHERE status IN ('approved', 'resolved')) AS warranty_covered_cents"
    ).fetchone()
    claim_rows = conn.execute(
        "SELECT status, COUNT(*) AS n FROM warranty_claims GROUP BY status"
    ).fetchall()
    return {
        "as_of": timeutil.format_date(when),
        "asset_count": len(held),
        "total_cost_cents": sum(int(str(a["purchase_cost_cents"])) for a in held),
        "total_book_value_cents": sum(int(str(a["book_value_cents"])) for a in held),
        "in_service_book_value_cents": sum(int(str(a["book_value_cents"])) for a in in_service),
        "by_status": grouped("status"),
        "by_kind": grouped("kind"),
        "fully_depreciated": [a["code"] for a in held if a["fully_depreciated"]],
        "quarantined": [a["code"] for a in held if a["status"] == "quarantined"],
        "open_recalls": int(lifecycle["open_recalls"]),
        "open_purchase_orders": int(lifecycle["open_orders"]),
        "orders_outstanding_cents": int(lifecycle["orders_outstanding_cents"]),
        "warranty_claims_by_status": {row["status"]: row["n"] for row in claim_rows},
        "warranty_covered_cents": int(lifecycle["warranty_covered_cents"]),
    }


def open_recall_codes(conn: sqlite3.Connection, asset_id: int) -> list[str]:
    rows = conn.execute(
        "SELECT r.code FROM recall_assets ra JOIN recall_notices r ON r.id = ra.recall_id "
        "WHERE ra.asset_id = ? AND ra.cleared_on IS NULL AND r.status = 'open' ORDER BY r.code",
        (asset_id,),
    ).fetchall()
    return [str(row["code"]) for row in rows]


def retire_asset(
    store: Store, actor: str, code: str, *, reason: str, retired_on: str | None = None
) -> dict[str, object]:
    clean_reason = validation.require_text(reason, "reason", max_length=500)
    retired = timeutil.parse_date(retired_on, "retired_on") if retired_on else timeutil.today_utc()
    if retired > timeutil.today_utc():
        raise ValidationError("retired_on must not be in the future", code="date_in_future")
    with store.write_transaction():
        asset = get_asset(store.conn, code, as_of=timeutil.format_date(retired))
        if asset["status"] in ("retired", "disposed"):
            raise ConflictError(
                f"asset {asset['code']} is already {asset['status']}", code="asset_not_active"
            )
        blocking = open_recall_codes(store.conn, records.record_id(asset))
        if blocking:
            raise ConflictError(
                f"asset {asset['code']} is quarantined under open recall "
                f"{', '.join(blocking)} and cannot retire",
                code="asset_under_open_recall",
            )
        store.conn.execute(
            "UPDATE assets SET status = 'retired', retired_on = ?, retirement_reason = ?, "
            "updated_at = ? WHERE id = ?",
            (timeutil.format_date(retired), clean_reason, timeutil.now_stamp(), asset["id"]),
        )
        store.audit(
            actor,
            "retire",
            "asset",
            records.record_id(asset),
            {"code": asset["code"], "reason": clean_reason},
        )
    return get_asset(store.conn, code)


def dispose_asset(
    store: Store,
    actor: str,
    code: str,
    *,
    proceeds_cents: int,
    disposed_on: str | None = None,
) -> dict[str, object]:
    proceeds = validation.require_int(
        proceeds_cents, "proceeds_cents", minimum=0, maximum=vocab.MAX_ASSET_COST_CENTS
    )
    disposed = (
        timeutil.parse_date(disposed_on, "disposed_on") if disposed_on else timeutil.today_utc()
    )
    if disposed > timeutil.today_utc():
        raise ValidationError("disposed_on must not be in the future", code="date_in_future")
    with store.write_transaction():
        asset = get_asset(store.conn, code)
        if asset["status"] != "retired":
            raise ConflictError(
                f"asset {asset['code']} is {asset['status']}; retire it before disposal",
                code="asset_not_retired",
            )
        if disposed < timeutil.parse_stored_date(str(asset["retired_on"])):
            raise ValidationError(
                f"disposed_on {timeutil.format_date(disposed)} is before retirement "
                f"{asset['retired_on']}",
                code="date_before_retirement",
            )
        gain_loss = proceeds - int(str(asset["book_value_cents"]))
        store.conn.execute(
            "UPDATE assets SET status = 'disposed', disposed_on = ?, "
            "disposal_proceeds_cents = ?, gain_loss_cents = ?, updated_at = ? WHERE id = ?",
            (
                timeutil.format_date(disposed),
                proceeds,
                gain_loss,
                timeutil.now_stamp(),
                asset["id"],
            ),
        )
        store.audit(
            actor,
            "dispose",
            "asset",
            records.record_id(asset),
            {"code": asset["code"], "proceeds_cents": proceeds, "gain_loss_cents": gain_loss},
        )
    return get_asset(store.conn, code)


def return_to_service(store: Store, actor: str, code: str) -> dict[str, object]:
    with store.write_transaction():
        asset = get_asset(store.conn, code)
        if asset["status"] != "quarantined":
            raise ConflictError(
                f"asset {asset['code']} is {asset['status']}, not quarantined",
                code="asset_not_quarantined",
            )
        blocking = open_recall_codes(store.conn, records.record_id(asset))
        if blocking:
            raise ConflictError(
                f"asset {asset['code']} cannot return while recall "
                f"{', '.join(blocking)} is uncleared",
                code="asset_under_open_recall",
            )
        store.conn.execute(
            "UPDATE assets SET status = 'in_service', updated_at = ? WHERE id = ?",
            (timeutil.now_stamp(), asset["id"]),
        )
        store.audit(
            actor, "return_to_service", "asset", records.record_id(asset), {"code": asset["code"]}
        )
    return get_asset(store.conn, code)
