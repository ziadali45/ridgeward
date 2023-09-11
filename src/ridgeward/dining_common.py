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
from datetime import date, datetime

from ridgeward import records, snowmaking_common, terrain_common, timeutil, validation
from ridgeward import ticketing_common as _ticketing
from ridgeward.errors import EnvironmentError_, ValidationError
from ridgeward.store import Store

num = _ticketing.num
pct_of_cents = _ticketing.pct_of_cents
ratio_round = snowmaking_common.ratio_round
date_range = snowmaking_common.date_range
window_bounds = snowmaking_common.window_bounds
pct_x10 = snowmaking_common.pct_x10
apply_updates = terrain_common.apply_updates
as_of_date = terrain_common.as_of_date


def tax_cents(taxable_cents: int, tax_bps: int) -> int:
    """Tax on an exact-cent amount at basis points, rounded half up.

    875 bps on 3,333 cents is 291.6375 cents of tax, charged as 292:
    the guest and the house each see the same whole-cent figure, and
    the tab total is taxable plus this tax plus tip, to the cent.
    """
    if taxable_cents <= 0 or tax_bps <= 0:
        return 0
    return ratio_round(taxable_cents * tax_bps, 10_000)


def split_shares(total_cents: int, ways: int) -> list[int]:
    """Split a total into exact-cent shares, remainder cents first.

    10,001 cents three ways is 3,334 + 3,334 + 3,333: the two
    remainder cents land one each on the first shares instead of
    vanishing into a rounded per-person figure, so the shares always
    sum back to the tab total exactly.
    """
    base, remainder = divmod(total_cents, ways)
    return [base + 1 if index < remainder else base for index in range(ways)]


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


def tab_money(
    subtotal_cents: int, comp_cents: int, tax_bps: int, tip_cents: int, paid_cents: int
) -> dict[str, int]:
    """The exact-cent money block every tab view and report shares.

    Taxable is subtotal less comps, tax rounds half up at the tab's
    basis-point rate, and the total adds tip after tax. Balance and
    change are the two sides of paid-versus-total, never both
    non-zero, so a settled tab's change and an open tab's balance
    read off the same figures the guest was quoted.
    """
    taxable = subtotal_cents - comp_cents
    tax = tax_cents(taxable, tax_bps)
    total = taxable + tax + tip_cents
    return {
        "taxable_cents": taxable,
        "tax_cents": tax,
        "total_cents": total,
        "balance_cents": max(0, total - paid_cents),
        "change_cents": max(0, paid_cents - total),
    }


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
    start_day, end_day = date_range(from_on, to_on)
    start = timeutil.format_date(start_day) if start_day else None
    end = timeutil.format_date(end_day) if end_day else None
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
        stamp = timeutil.now_stamp()
        store.insert_audited(actor, "create", entity, sql, (*params, stamp, stamp), detail)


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


def comparable_set(record: dict[str, object], field: str) -> dict[str, object]:
    """A record copy whose set field reads in its stored form.

    Views expose allergen-style sets as lists; ``apply_updates``
    compares against the stored comma-joined string, so handing
    it this copy makes restating the same set a no-op refusal
    instead of a phantom change.
    """
    comparable = dict(record)
    stored = record[field]
    comparable[field] = ",".join(stored) if isinstance(stored, list) else ""
    return comparable


def status_reason(
    status: str | None,
    statuses: tuple[str, ...],
    reason: str | None,
    *,
    required_for: tuple[str, ...],
    action: str,
) -> tuple[str | None, str]:
    """An optional status move and the reason it must state.

    Closing, retiring, cancelling, and their kin always say
    why; other moves record the reason when given. ``action``
    names the move for the refusal and may carry ``{status}``
    for the cleaned target. Validation order matches the
    inline form this replaces: status first, then reason.
    """
    clean_status = validation.require_choice(status, "status", statuses) if status else None
    if clean_status in required_for:
        return clean_status, require_reason(reason, action.format(status=clean_status))
    return clean_status, validation.optional_text(reason, "reason", max_length=300)


def required_status_reason(
    status: str,
    statuses: tuple[str, ...],
    reason: str | None,
    *,
    required_for: tuple[str, ...],
    action: str,
) -> tuple[str, str]:
    """A required status move and the reason it must state."""
    clean_status, clean_reason = status_reason(
        validation.require_choice(status, "status", statuses),
        statuses,
        reason,
        required_for=required_for,
        action=action,
    )
    if clean_status is None:
        raise EnvironmentError_("internal record shape broken: status move lost its status")
    return clean_status, clean_reason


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


def day_summary(
    conn: records.Connection, as_of: str | None, sql: str, fields_text: str
) -> tuple[dict[str, object], str]:
    """The integer field block of a day summary report.

    Dining and tour summaries share the shape: one aggregate query
    bound to the as-of day, every named field an exact integer,
    then each area adds its own derived figures and attention
    count. Returns the report and the day text for follow-up
    queries in the same window.
    """
    day_text = timeutil.format_date(as_of_date(as_of))
    row = conn.execute(sql, (day_text,)).fetchone()
    report: dict[str, object] = {"as_of": day_text}
    for field in fields_text.split():
        report[field] = int(row[field])
    return report, day_text


def status_counts(
    conn: records.Connection, sql: str, day_text: str, statuses: tuple[str, ...]
) -> dict[str, int]:
    """Counts by status for one day, every status present at zero.

    The query selects ``status`` and ``n`` grouped by status; the
    literal SQL stays at the call site, only the zero-filling
    shape every summary repeats lives here.
    """
    counts = dict.fromkeys(statuses, 0)
    for row in conn.execute(sql, (day_text,)).fetchall():
        counts[str(row["status"])] = int(row["n"])
    return counts


def grouped_entries(
    rows: list[records.Row], fields: tuple[str, ...]
) -> tuple[list[dict[str, object]], dict[str, int]]:
    """Grouped revenue rows and their exact totals.

    Each query selects ``grp`` plus integer figure columns; the
    entry shape and the summing are the same in every area, so
    only the literal SQL and the derived per-unit figures stay
    at the call site.
    """
    totals = dict.fromkeys(fields, 0)
    entries: list[dict[str, object]] = []
    for row in rows:
        entry: dict[str, object] = {"group": str(row["grp"])}
        for field in fields:
            entry[field] = int(row[field])
            totals[field] += int(row[field])
        entries.append(entry)
    return entries, totals


def revenue_payload(
    entries: list[dict[str, object]],
    grouping: str,
    start: str | None,
    end: str | None,
    totals: dict[str, int],
    extra_totals: dict[str, int] | None = None,
) -> dict[str, object]:
    """The grouped-revenue envelope every area returns."""
    return {
        "rows": entries,
        "by": grouping,
        "from_on": start,
        "to_on": end,
        "totals": {**totals, **(extra_totals or {})},
        "refunds_total": totals["refund_cents"],
    }


def grouped_revenue(
    conn: records.Connection,
    sql: str,
    fields: tuple[str, ...],
    grouping: str,
    start: str | None,
    end: str | None,
    *,
    derive: Callable[[dict[str, object]], None] | None = None,
    extra: Callable[[dict[str, int]], dict[str, int]] | None = None,
    totals_derive: Callable[[list[dict[str, object]], dict[str, int]], None] | None = None,
) -> dict[str, object]:
    """Run one grouped revenue query and build its payload.

    The literal SQL states its joins and money columns with the
    window bound twice at each end; grouping, per-entry derived
    figures, and extra totals stay declared at the call site.
    """
    rows = conn.execute(sql, (start, start, end, end)).fetchall()
    entries, totals = grouped_entries(rows, fields)
    if derive is not None:
        for entry in entries:
            derive(entry)
    if totals_derive is not None:
        totals_derive(entries, totals)
    return revenue_payload(entries, grouping, start, end, totals, extra(totals) if extra else None)


def booking_revenue(
    conn: records.Connection,
    select_sql: str,
    group_sql: str,
    money_fields: tuple[str, ...],
    grouping: str,
    start: str | None,
    end: str | None,
    *,
    derive: Callable[[dict[str, object]], None] | None = None,
    extra: Callable[[dict[str, int]], dict[str, int]] | None = None,
) -> dict[str, object]:
    """Grouped booking revenue over the starts_at window."""
    sql = (
        select_sql
        + "WHERE (? IS NULL OR date(b.starts_at) >= ?) "
        + "AND (? IS NULL OR date(b.starts_at) <= ?) "
        + f"GROUP BY {group_sql} ORDER BY grp"
    )
    return grouped_revenue(
        conn,
        sql,
        ("bookings", "guests", *money_fields),
        grouping,
        start,
        end,
        derive=derive,
        extra=extra,
    )


def per_unit(numerator: int, denominator: int) -> int:
    """Exact cents per guest/night/enrolment, zero when none."""
    return ratio_round(numerator, denominator) if denominator else 0


def window_span(start: str | None, end: str | None) -> tuple[date, date]:
    """Both ends of a report window, defaulting to today.

    One stated end pins the other to it, so a single-day report
    needs only one bound.
    """
    first = timeutil.parse_stored_date(start) if start else as_of_date(None)
    last = timeutil.parse_stored_date(end) if end else first
    if start and not end:
        last = first
    if end and not start:
        first = last
    return first, last


def audited_update(
    store: Store,
    actor: str,
    *,
    table: str,
    entity: str,
    record: dict[str, object],
    updates: dict[str, object],
    detail: dict[str, object],
) -> None:
    """One audited field update that always lands.

    Unlike ``apply_updates`` there is no no-op refusal: the
    caller has already earned the change (a repriced booking, a
    completed milestone), and the audit detail states the
    figures that matter beside the field list. Table and column
    names are identifier-checked; values stay bound.
    """
    records.require_identifier(table, "table")
    for key in updates:
        records.require_identifier(key)
    assignments = ", ".join(f"{key} = ?" for key in updates)
    store.execute_audited(
        actor,
        "update",
        entity,
        records.record_id(record),
        f"UPDATE {table} SET {assignments}, updated_at = ? WHERE id = ?",
        (*updates.values(), timeutil.now_stamp(), records.record_id(record)),
        detail,
    )


def booking_status_prologue(
    status: str, statuses: tuple[str, ...], reason: str | None, settled_at_text: str | None
) -> tuple[str, str, datetime]:
    """A booking status move's cleaned status, reason, and moment.

    Cancellation always states why; other moves record the
    reason when given. Validation order is status, reason,
    then the settled-at moment.
    """
    clean_status, clean_reason = required_status_reason(
        status,
        statuses,
        reason,
        required_for=("cancelled",),
        action="move a booking to {status}",
    )
    return clean_status, clean_reason, moment(settled_at_text, "at")
