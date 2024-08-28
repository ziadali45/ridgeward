"""Date-window register lists and the booking list shape.

Split from ``register_lists``, which keeps plain register
listings and set filters. A windowed list binds equality
filters, an inclusive date window, and optional search;
bookings and reservations all list by start then code,
searched by code and guest name, stated once here.
"""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import dining_common as dc
from ridgeward import records, validation
from ridgeward.register_lists import (
    ListingFilter,
    ListingPostprocess,
    _clean_filters,
    _reject_unknown,
)


def window_rows(
    conn: records.Connection, select_sql: str, *, equals: tuple[tuple[str, object], ...],
    date_column: str, from_on: str | None, to_on: str | None, order_by: str,
    search: str | None = None, search_columns: tuple[str, ...] = ()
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

def booking_listing(
    select_sql: str,
    filters: tuple[ListingFilter, ...],
    *,
    date_column: str,
    name_column: str,
    mapper: Callable[[records.Row], dict[str, object]],
    code_column: str = "b.code",
    postprocess: ListingPostprocess | None = None,
) -> Callable[..., list[dict[str, object]]]:
    """One booking list: windowed by its start, searched by code/name.

    Banquet, spa, and tour bookings and lodge reservations all
    list the same way -- ordered by start then code, searched
    by code and guest/client name -- so that shape lives here
    and each area states only its select, filters, and columns.
    """
    return window_listing(
        select_sql,
        filters,
        date_column=date_column,
        order_by=f"{date_column}, {code_column}",
        search_columns=(code_column, name_column),
        mapper=mapper,
        postprocess=postprocess,
    )
