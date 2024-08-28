"""Register list declarations: filters as data, one list shape.

Register lists share cleaning, equality binding, code/name
search, and ordering; each area states its select, fields, and
filters instead of restating that function body.
"""

from __future__ import annotations

from collections.abc import Callable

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
