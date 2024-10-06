"""Shared mechanics for the dining modules.

Exact-cent tax in basis points, exact-cent bill splitting, and the
allergen/dietary set handling every menu item shares. The
round-half-up integer division and the date-range rule are reused
from the snowmaking commons rather than copied: they are the same
rules under a second name, and a second implementation would be a
second chance to drift by a cent.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime

from ridgeward import records, snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as _ticketing
from ridgeward.dining_money import split_shares as split_shares
from ridgeward.dining_money import tab_money as tab_money
from ridgeward.dining_money import tax_cents as tax_cents
from ridgeward.errors import ValidationError
from ridgeward.store import Store

num = _ticketing.num
pct_of_cents = _ticketing.pct_of_cents
ratio_round = snowmaking_common.ratio_round
date_range = snowmaking_common.date_range
window_bounds = snowmaking_common.window_bounds
pct_x10 = snowmaking_common.pct_x10
apply_updates = records.apply_updates
audited_update = records.audited_update
as_of_date = terrain_common.as_of_date


def clean_set(values: tuple[str, ...], field: str, choices: tuple[str, ...]) -> str:
    """A validated allergen/dietary set, stored comma-joined.

    Stored in vocabulary order so two items carrying the same set
    store the same string; unknown values and repeats are refused
    rather than silently cleaned up, because an allergen list that
    quietly drops a typo is a safety problem, not a convenience.
    """
    seen: set[str] = set()
    for raw in values:
        value = raw.strip().lower()
        if value not in choices:
            raise ValidationError(
                f"{field} must be chosen from {', '.join(choices)}, got {raw!r}",
                code="invalid_choice",
            )
        if value in seen:
            raise ValidationError(f"{field} must not repeat {value}", code="duplicate_choice")
        seen.add(value)
    return ",".join(choice for choice in choices if choice in seen)


def stored_list(stored: object) -> list[str]:
    """A stored comma-joined set as the list guests and cooks read."""
    text = str(stored or "")
    return text.split(",") if text else []


def moment(value: str | None, field: str) -> datetime:
    """An optional dining timestamp defaulting to now (UTC)."""
    return timeutil.parse_datetime(value, field) if value else timeutil.now_utc()


def require_reason(reason: str | None, action: str) -> str:
    """Comps, voids, cancellations, and waste always say why."""
    text = validation.optional_text(reason, "reason", max_length=300)
    if not text:
        raise ValidationError(f"a reason is required to {action}", code="reason_required")
    return text


def list_params(
    keys: tuple[object, ...],
    from_on: str | None,
    to_on: str | None,
    pattern: str | None = None,
    pattern_slots: int = 0,
) -> tuple[object, ...]:
    """Bound parameters for a dining list query's optional filters.

    The list queries share one filter shape -- equality keys, an
    inclusive date window, and a search pattern repeated per column
    -- each spelled ``(? IS NULL OR column = ?)`` in the SQL, so
    every value travels twice: once for the null test, once for the
    comparison. Building that tuple here keeps the shape in one
    place instead of re-derived at every list endpoint.
    """
    start, end = window_bounds(from_on, to_on)
    params: list[object] = []
    for key in keys:
        params.extend((key, key))
    params.extend((start, start, end, end))
    params.extend([pattern] * (1 + pattern_slots) if pattern_slots else [])
    return tuple(params)


def create_coded(
    store: Store,
    actor: str,
    table: str,
    entity: str,
    label: str,
    duplicate_code: str,
    code: str,
    columns: str,
    values: tuple[object, ...],
    literals: dict[str, object] | None = None,
    detail: dict[str, object] | None = None,
) -> None:
    """Register one coded row, refusing a taken code.

    Every coded register is created the same way inside the
    caller's write transaction: check the human code is free,
    insert the stated columns (literal starting values such as a
    status beside the bound ones) with equal created/updated
    stamps, audit the creation. Call sites state columns and
    values; the insert shape lives here.
    """
    records.ensure_code_available(store.conn, table, code, label, duplicate_code)
    names = columns.split()
    for name in names:
        records.require_identifier(name)
    fixed = literals or {}
    bound = iter(values)
    params = tuple(fixed[name] if name in fixed else next(bound) for name in names)
    marks = ", ".join("?" for _ in names)
    sql = f"INSERT INTO {table}({', '.join(names)}, created_at, updated_at) VALUES ({marks}, ?, ?)"
    if detail is None:
        store.insert_register(actor, entity, sql, params, code)
    else:
        store.insert_stamped(actor, "create", entity, sql, params, detail)


def mapped_getter(
    select_sql: str,
    label: str,
    error_code: str,
    mapper: Callable[[records.Row], dict[str, object]],
) -> Callable[[records.Connection, str], dict[str, object]]:
    """A get-by-code function whose rows need derived fields.

    Menus gain their window length, items their allergen lists,
    tabs their money block, and ingredients their low-stock
    shortfall; the fetch-or-refuse shape is the same one
    ``records.code_getter`` builds, with the mapper turning the
    fetched row into the record callers read.
    """

    def get(conn: records.Connection, code: str) -> dict[str, object]:
        row = records.fetch_by_code(conn, select_sql, code, label, error_code)
        return mapper(row)

    return get


def clean_name(name: str, field: str = "name") -> str:
    """A register or person display name, validated.

    Every register names its rows and people the same way --
    required, trimmed, at most 160 characters -- so the rule
    lives here once instead of restated at each create and
    update; ``field`` names the refusal.
    """
    return validation.require_text(name, field, max_length=160)


def clean_guest(name: str) -> str:
    """A booking guest name, validated like every register name."""
    return clean_name(name, "guest_name")


def clean_notes(notes: str) -> str:
    """Optional register notes, trimmed and length-checked once."""
    return validation.optional_text(notes, "notes")


def average_x10(total: int, count: int) -> int:
    """A signed average in tenths, half up on magnitude.

    Early stays early and a refunded day stays negative, so the
    sign rides outside the rounding instead of through it; no
    observations average to zero. Commerce and parking reports
    share this one rule rather than restating it per area.
    """
    if count <= 0 or total == 0:
        return 0
    magnitude = ratio_round(abs(total) * 10, count)
    return -magnitude if total < 0 else magnitude


def bps(part: int, whole: int) -> int:
    """Basis points of a base, signed, zero when the base is not positive.

    250 of 10,000 is 250 bps; -1 of 3 is -3,333 bps, the mirror
    of the positive rounding, so a loss rate reads the same way
    a gain rate does. Commerce reports and work-order variance
    share this one rule rather than restating it per area.
    """
    if whole <= 0 or part == 0:
        return 0
    magnitude = ratio_round(abs(part) * 10_000, whole)
    return -magnitude if part < 0 else magnitude
