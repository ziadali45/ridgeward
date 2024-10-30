"""Capital asset listing, valued as of a stated day.

Registering and retiring assets stay in ``assets``; this
module lists the register by status, kind, and zone, each row
enriched with its warranty end and depreciation valuation on
the as-of day, optionally only the fully depreciated.
"""

from __future__ import annotations

from ridgeward import records, timeutil, validation, vocab, zones
from ridgeward.assets import _ASSET_FIELDS, _ASSET_SELECT, _enrich


def list_assets(
    conn: records.Connection,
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
