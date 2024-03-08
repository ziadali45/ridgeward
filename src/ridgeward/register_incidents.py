"""Incident register listing queries.

Split from ``register_lists``: incident rows and their
filtered listing; the generic window listing stays there."""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import (
    records,
    validation,
)
from ridgeward.register_lists import (
    _reject_unknown,
    window_rows,
)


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
