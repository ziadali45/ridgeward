"""Register list declarations: filters as data, one list shape.

Register lists share cleaning, equality binding, code/name
search, and ordering; each area states its select, fields, and
filters instead of restating that function body.
"""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import dining_common as dc
from ridgeward import records, validation

# A listing filter: parameter name, SQL column, and how the raw
# value cleans -- a choices tuple, a (conn, value) cleaner for
# parent codes and bounded numbers, or None to bind as stated.
ListingFilter = tuple[
    str, str, tuple[str, ...] | Callable[[records.Connection, object], object] | None
]
ListingPostprocess = Callable[
    [records.Connection, list[dict[str, object]], dict[str, object]],
    list[dict[str, object]],
]


def _clean_filters(
    conn: records.Connection, filters: tuple[ListingFilter, ...], kw: dict[str, object]
) -> tuple[tuple[str, object], ...]:
    equals: list[tuple[str, object]] = []
    for name, column, cleaner in filters:
        raw = kw.get(name)
        if isinstance(cleaner, tuple):
            value: object = validation.optional_choice(
                raw if isinstance(raw, str) else None, name, cleaner
            )
        elif cleaner is None:
            value = raw
        else:
            value = cleaner(conn, raw)
        equals.append((column, value))
    return tuple(equals)


def _reject_unknown(kw: dict[str, object], allowed: set[str]) -> None:
    unknown = set(kw) - allowed
    if unknown:
        raise TypeError(f"unexpected list filter(s): {', '.join(sorted(unknown))}")


def listing(
    select_sql: str,
    fields: tuple[str, ...],
    filters: tuple[ListingFilter, ...],
    *,
    search_columns: tuple[str, ...] | None = None,
    order_by: str | None = None,
    mapper: Callable[[records.Row], dict[str, object]] | None = None,
    postprocess: ListingPostprocess | None = None,
    extra_defaults: dict[str, object] | None = None,
) -> Callable[..., list[dict[str, object]]]:
    """Build a register list function from its filter declaration.

    Register lists share one shape: clean each stated filter,
    bind the equality clauses, search code and name, order by
    code. The select, fields, filters in cleaning order, and any
    post-filtering stay declared at the definition site; search
    columns and ordering default to the first filter's alias.
    """
    alias = filters[0][1].split(".")[0] if filters else "p"
    columns = search_columns if search_columns is not None else (f"{alias}.code", f"{alias}.name")
    ordering = order_by or f"{alias}.code"
    extras = extra_defaults or {}

    def list_rows_for(conn: records.Connection, **kw: object) -> list[dict[str, object]]:
        _reject_unknown(kw, {name for name, _, _ in filters} | {"search"} | set(extras))
        equals = _clean_filters(conn, filters, kw)
        search = kw.get("search")
        rows = records.filtered_rows(
            conn,
            select_sql,
            fields,
            equals,
            search_pattern=validation.search_pattern(search if isinstance(search, str) else None),
            search_columns=columns,
            order_by=ordering,
            mapper=mapper,
        )
        if postprocess is None:
            return rows
        return postprocess(conn, rows, {**extras, **kw})

    return list_rows_for


def _set_filter_rows(
    field: str,
    param: str,
    choices: tuple[str, ...],
    rows: list[dict[str, object]],
    kw: dict[str, object],
) -> list[dict[str, object]]:
    raw = kw.get(param)
    wanted = validation.optional_choice(raw if isinstance(raw, str) else None, param, choices)
    if wanted is None:
        return rows
    return [
        row
        for row in rows
        if isinstance(row[field], list) and wanted in row[field]  # type: ignore[operator]
    ]


def set_filter(field: str, param: str, choices: tuple[str, ...]) -> ListingPostprocess:
    """Keep rows whose stored set field contains the wanted value."""
    return lambda _conn, rows, kw: _set_filter_rows(field, param, choices, rows, kw)


def window_rows(
    conn: records.Connection,
    select_sql: str,
    *,
    equals: tuple[tuple[str, object], ...],
    date_column: str,
    from_on: str | None,
    to_on: str | None,
    order_by: str,
    search: str | None = None,
    search_columns: tuple[str, ...] = (),
) -> list[records.Row]:
    """Rows of a tour list query: equality filters, a date window
    on one column, and an optional name search.

    Columns and ordering are literal identifiers from call sites
    in the tour modules; every value travels as a bound parameter
    through ``list_params``, whose tuple order matches the clause
    order built here.
    """
    clauses = [f"(? IS NULL OR {column} = ?)" for column, _ in equals]
    clauses.append(f"(? IS NULL OR date({date_column}) >= ?)")
    clauses.append(f"(? IS NULL OR date({date_column}) <= ?)")
    pattern = validation.search_pattern(search)
    if search_columns:
        likes = " OR ".join(f"{column} LIKE ? ESCAPE '\\'" for column in search_columns)
        clauses.append(f"(? IS NULL OR {likes})")
    sql = select_sql + "WHERE " + " AND ".join(clauses) + f" ORDER BY {order_by}"
    params = dc.list_params(
        tuple(value for _, value in equals),
        from_on,
        to_on,
        pattern,
        pattern_slots=len(search_columns),
    )
    return conn.execute(sql, params).fetchall()


def incident_rows(
    conn: records.Connection,
    select_sql: str,
    *,
    parent: tuple[str, object],
    kinds: tuple[str, ...],
    severities: tuple[str, ...],
    kind: str | None,
    severity: str | None,
    from_on: str | None,
    to_on: str | None,
    extra: tuple[tuple[str, object], ...] = (),
    search: str | None = None,
    search_columns: tuple[str, ...] = (),
) -> list[records.Row]:
    """Rows of an incident list: parent, kind, and severity filters
    over the occurred_at window, oldest first.

    The parking, kids, and tour incident logs differ only in
    their parent column, vocabularies, and one extra filter each;
    that shape is stated here once. The parent value arrives
    already resolved, so a missing parent refuses before any
    filter cleaning, exactly as the hand-written lists did.
    """
    return window_rows(
        conn,
        select_sql,
        equals=(
            parent,
            ("i.kind", validation.optional_choice(kind, "kind", kinds)),
            ("i.severity", validation.optional_choice(severity, "severity", severities)),
            *extra,
        ),
        date_column="i.occurred_at",
        from_on=from_on,
        to_on=to_on,
        order_by="i.occurred_at, i.code",
        search=search,
        search_columns=search_columns,
    )


def _opt_str(kw: dict[str, object], name: str) -> str | None:
    value = kw.get(name)
    return value if isinstance(value, str) else None


def incident_listing(
    select_sql: str,
    fields: tuple[str, ...],
    *,
    parent_param: str,
    parent_column: str,
    parent_getter: Callable[[records.Connection, str], dict[str, object]],
    kinds: tuple[str, ...],
    severities: tuple[str, ...],
    mapper: Callable[[records.Row], dict[str, object]] | None = None,
    extra: Callable[[dict[str, object]], tuple[tuple[str, object], ...]] | None = None,
    extra_defaults: dict[str, object] | None = None,
    search_columns: tuple[str, ...] = (),
) -> Callable[..., list[dict[str, object]]]:
    """Build one incident list function from its declaration.

    The parking, kids, and tour incident lists differ only in
    their parent, vocabularies, one extra filter, and row
    mapping; that shape is stated here once. The parent code
    resolves before any filter cleaning, exactly as the
    hand-written lists did, so a missing parent refuses first.
    """
    extras = extra_defaults or {}
    allowed = {parent_param, "kind", "severity", "from_on", "to_on"} | set(extras)
    if search_columns:
        allowed.add("search")

    def list_incidents_for(conn: records.Connection, **kw: object) -> list[dict[str, object]]:
        _reject_unknown(kw, allowed)
        parent_code = _opt_str(kw, parent_param)
        parent_id = records.record_id(parent_getter(conn, parent_code)) if parent_code else None
        rows = incident_rows(
            conn,
            select_sql,
            parent=(parent_column, parent_id),
            kinds=kinds,
            severities=severities,
            kind=_opt_str(kw, "kind"),
            severity=_opt_str(kw, "severity"),
            from_on=_opt_str(kw, "from_on"),
            to_on=_opt_str(kw, "to_on"),
            extra=extra({**extras, **kw}) if extra is not None else (),
            search=_opt_str(kw, "search"),
            search_columns=search_columns,
        )
        if mapper is not None:
            return [mapper(row) for row in rows]
        return [records.row_dict(row, fields) for row in rows]

    return list_incidents_for


def window_listing(
    select_sql: str,
    filters: tuple[ListingFilter, ...],
    *,
    date_column: str,
    order_by: str,
    search_columns: tuple[str, ...] = (),
    mapper: Callable[[records.Row], dict[str, object]],
    postprocess: ListingPostprocess | None = None,
) -> Callable[..., list[dict[str, object]]]:
    """Build one date-window list function from its declaration."""

    def list_window(conn: records.Connection, **kw: object) -> list[dict[str, object]]:
        _reject_unknown(kw, {name for name, _, _ in filters} | {"from_on", "to_on", "search"})
        equals = _clean_filters(conn, filters, kw)
        from_on = kw.get("from_on")
        to_on = kw.get("to_on")
        search = kw.get("search")
        rows = window_rows(
            conn,
            select_sql,
            equals=equals,
            date_column=date_column,
            from_on=from_on if isinstance(from_on, str) else None,
            to_on=to_on if isinstance(to_on, str) else None,
            order_by=order_by,
            search=search if isinstance(search, str) else None,
            search_columns=search_columns,
        )
        mapped = [mapper(row) for row in rows]
        if postprocess is None:
            return mapped
        return postprocess(conn, mapped, kw)

    return list_window
