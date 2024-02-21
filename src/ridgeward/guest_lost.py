"""Lost and found: the guest property register.

An item is registered with its kind, the zone and time it was
found, where it is stored, and a distinguishing detail only its
owner should know. A claim must repeat that detail (case and
whitespace aside) before the item is handed back, so ``returned``
is earned by a proof-matched claim, never set directly. Retention
runs whole days from the found date; ``disposed`` is earned only
once retention has elapsed with no claim standing. Valuable items
-- phone, wallet, keys, card, document, or anything estimated at
10,000 cents or more -- need a supervisor note to leave storage,
whether by return or by disposal.
"""

from __future__ import annotations

from datetime import date, timedelta
from functools import partial

from ridgeward import guest_common as gc
from ridgeward import records, terrain_common, timeutil, validation, zones
from ridgeward import vocab_guest as vocab
from ridgeward.store import Store

_SELECT = (
    "SELECT i.*, z.code AS zone_code FROM guest_lost_items i JOIN zones z ON z.id = i.zone_id "
)
_FIELDS: tuple[str, ...] = records.field_tuple(
    "id code kind description distinguishing_detail zone_code found_at finder_name "
    "storage_location valuable estimated_value_cents retention_days retention_until "
    "status claimant_name claim_proof claimed_at returned_at disposed_on "
    "disposal_method supervisor_note notes"
)

_transition = partial(records.audited_update, table="guest_lost_items", entity="guest_lost_item")


def _item_dict(row: records.Row, as_of: date) -> dict[str, object]:
    item = records.row_dict(row, _FIELDS)
    item["valuable"] = bool(item["valuable"])
    found_on = gc.stored_datetime(item["found_at"]).date()
    retention_until = gc.stored_date(item["retention_until"])
    item["as_of"] = timeutil.format_date(as_of)
    item["days_stored"] = max(0, (as_of - found_on).days)
    item["days_past_retention"] = max(0, (as_of - retention_until).days)
    item["dispose_eligible"] = item["status"] == "stored" and as_of >= retention_until
    return item


def get_lost_item(
    conn: records.Connection, code: str, *, as_of: str | None = None
) -> dict[str, object]:
    row = records.fetch_by_code(
        conn, _SELECT + "WHERE i.code = ?", code, "lost item", "lost_item_not_found"
    )
    return _item_dict(row, terrain_common.as_of_date(as_of))


def _is_valuable(kind: str, estimated_value_cents: int | None) -> bool:
    return kind in vocab.VALUABLE_KINDS or (
        estimated_value_cents is not None and estimated_value_cents >= vocab.VALUABLE_VALUE_CENTS
    )


def register_item(
    store: Store,
    actor: str,
    code: str,
    *,
    kind: str,
    description: str,
    distinguishing_detail: str,
    zone_code: str,
    storage_location: str,
    found_at: str | None = None,
    finder_name: str = "",
    estimated_value_cents: int | None = None,
    retention_days: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "lost item code")
    clean_kind = validation.require_choice(kind, "kind", vocab.LOST_KINDS)
    clean_description = validation.require_text(description, "description", max_length=300)
    clean_detail = validation.require_text(
        distinguishing_detail, "distinguishing_detail", max_length=300
    )
    clean_storage = validation.require_text(storage_location, "storage_location", max_length=160)
    found = gc.past_datetime(found_at, "found_at")
    value = validation.optional_int(
        estimated_value_cents,
        "estimated_value_cents",
        minimum=0,
        maximum=vocab.MAX_ESTIMATED_VALUE_CENTS,
    )
    retention = validation.require_int(
        vocab.RETENTION_DAYS[clean_kind] if retention_days is None else retention_days,
        "retention_days",
        minimum=vocab.MIN_RETENTION_DAYS,
        maximum=vocab.MAX_RETENTION_DAYS,
    )
    retention_until = found.date() + timedelta(days=retention)
    with store.write_transaction():
        zone_pk = zones.zone_id(store.conn, zone_code)
        records.ensure_code_available(
            store.conn, "guest_lost_items", clean_code, "lost item", "duplicate_lost_item_code"
        )
        store.insert_register(
            actor,
            "guest_lost_item",
            "INSERT INTO guest_lost_items(code, kind, description, distinguishing_detail, "
            "zone_id, found_at, finder_name, storage_location, valuable, "
            "estimated_value_cents, retention_days, retention_until, status, notes, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, "
            "'stored', ?, ?, ?)",
            (
                clean_code,
                clean_kind,
                clean_description,
                clean_detail,
                zone_pk,
                timeutil.format_datetime(found),
                validation.optional_text(finder_name, "finder_name", max_length=160),
                clean_storage,
                int(_is_valuable(clean_kind, value)),
                value,
                retention,
                timeutil.format_date(retention_until),
                validation.optional_text(notes, "notes"),
            ),
            clean_code,
        )
    return get_lost_item(store.conn, clean_code)


def list_lost_items(
    conn: records.Connection,
    *,
    status: str | None = None,
    kind: str | None = None,
    zone_code: str | None = None,
    valuable_only: bool = False,
    as_of: str | None = None,
    search: str | None = None,
) -> list[dict[str, object]]:
    clean_status = validation.optional_choice(status, "status", vocab.LOST_STATUSES)
    clean_kind = validation.optional_choice(kind, "kind", vocab.LOST_KINDS)
    zone_pk = zones.zone_id(conn, zone_code) if zone_code else None
    on = terrain_common.as_of_date(as_of)
    return records.filtered_rows(
        conn,
        _SELECT,
        _FIELDS,
        (
            ("i.status", clean_status),
            ("i.kind", clean_kind),
            ("i.zone_id", zone_pk),
            ("i.valuable", 1 if valuable_only else None),
        ),
        search_pattern=validation.search_pattern(search),
        search_columns=("i.code", "i.description", "i.storage_location"),
        order_by="i.code",
        mapper=lambda row: _item_dict(row, on),
    )
