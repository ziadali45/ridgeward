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
        unknown = set(kw) - {name for name, _, _ in filters} - {"search"} - set(extras)
        if unknown:
            raise TypeError(f"unexpected list filter(s): {', '.join(sorted(unknown))}")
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
        search = kw.get("search")
        rows = records.filtered_rows(
            conn,
            select_sql,
            fields,
            tuple(equals),
            search_pattern=validation.search_pattern(search if isinstance(search, str) else None),
            search_columns=columns,
            order_by=ordering,
            mapper=mapper,
        )
        if postprocess is None:
            return rows
        return postprocess(conn, rows, {**extras, **kw})

    return list_rows_for


def set_filter(field: str, param: str, choices: tuple[str, ...]) -> ListingPostprocess:
    """Keep rows whose stored set field contains the wanted value."""

    def postprocess(
        _conn: records.Connection,
        rows: list[dict[str, object]],
        kw: dict[str, object],
    ) -> list[dict[str, object]]:
        raw = kw.get(param)
        wanted = validation.optional_choice(raw if isinstance(raw, str) else None, param, choices)
        if wanted is None:
            return rows
        kept: list[dict[str, object]] = []
        for row in rows:
            values = row[field]
            if isinstance(values, list) and wanted in values:
                kept.append(row)
        return kept

    return postprocess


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
        allowed = {name for name, _, _ in filters} | {"from_on", "to_on", "search"}
        unknown = set(kw) - allowed
        if unknown:
            raise TypeError(f"unexpected list filter(s): {', '.join(sorted(unknown))}")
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
        from_on = kw.get("from_on")
        to_on = kw.get("to_on")
        search = kw.get("search")
        rows = window_rows(
            conn,
            select_sql,
            equals=tuple(equals),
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
