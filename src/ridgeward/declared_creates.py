"""Declared coded-register creation shared by catalogue areas."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Mapping

from ridgeward import dining_common as dc
from ridgeward import dining_status, records, validation
from ridgeward.store import Store

_REQUIRED = object()


def parent_prepare(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    code_field: str,
    id_field: str,
    *,
    optional: bool = False,
) -> Callable[[Store, dict[str, object]], None]:
    """Resolve one declared parent code to its id column.

    A required parent must exist; an optional one leaves the
    column null when no code was stated.
    """

    def prepare(store: Store, cleaned: dict[str, object]) -> None:
        code = cleaned.get(code_field)
        cleaned[id_field] = (
            records.record_id(getter(store.conn, str(code))) if code or not optional else None
        )

    return prepare


def _clean_declared_fields(
    specs: list[tuple[str, object, object]],
    kw: dict[str, object],
    midcheck: tuple[str, Callable[[dict[str, object]], None]] | None,
) -> dict[str, object]:
    """Clean declared create fields in stated order, defaults applied.

    A tuple cleaner is a vocabulary set; a missing required field
    is a TypeError, matching the generated creator's signature.
    """
    cleaned: dict[str, object] = {}
    for name, cleaner, default in specs:
        if name not in kw:
            if default is _REQUIRED:
                raise TypeError(f"missing create field: {name}")
            kw[name] = default() if callable(default) else default
        raw = kw[name]
        if isinstance(cleaner, tuple):
            cleaned[name] = dc.clean_set(raw if isinstance(raw, tuple) else (), name, cleaner)
        elif cleaner is None:
            cleaned[name] = raw
        else:
            cleaned[name] = cleaner(raw)  # type: ignore[operator]
        if midcheck is not None and midcheck[0] == name:
            midcheck[1](cleaned)
    return cleaned


def declared_creator(
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    fields: tuple[tuple[object, ...], ...],
    columns: str,
    insert: Callable[[Store, str, dict[str, object], tuple[object, ...]], None],
    *,
    literals: dict[str, object] | None = None,
    midcheck: tuple[str, Callable[[dict[str, object]], None]] | None = None,
    prepare: Callable[[Store, dict[str, object]], None] | None = None,
    view: Callable[[Store, dict[str, object]], dict[str, object]] | None = None,
) -> Callable[..., dict[str, object]]:
    """Build one coded creation from its field declaration.

    Fields clean in stated order -- a tuple cleaner is a
    vocabulary set -- then prepare resolves parents inside the
    transaction and states their column values before insert.
    """
    specs = [(str(spec[0]), spec[1], spec[2] if len(spec) > 2 else _REQUIRED) for spec in fields]

    def create(store: Store, actor: str, **kw: object) -> dict[str, object]:
        unknown = set(kw) - {name for name, _c, _d in specs}
        if unknown:
            raise TypeError(f"unexpected create field(s): {', '.join(sorted(unknown))}")
        cleaned = _clean_declared_fields(specs, kw, midcheck)
        with store.write_transaction():
            if prepare is not None:
                prepare(store, cleaned)
            insert(
                store,
                actor,
                cleaned,
                tuple(
                    cleaned[column] for column in columns.split() if column not in (literals or {})
                ),
            )
        if view is not None:
            return view(store, cleaned)
        return getter(store.conn, str(cleaned["code"]))

    return create


def creator(
    table: str,
    entity: str,
    label: str,
    duplicate_code: str,
    getter: Callable[[sqlite3.Connection, str], dict[str, object]],
    fields: tuple[tuple[object, ...], ...],
    columns: str,
    **options: object,
) -> Callable[..., dict[str, object]]:
    """A declared creation inserting through create_coded."""
    literals = options.pop("literals", None)
    detail = options.pop("detail", None)

    def insert(
        store: Store, actor: str, cleaned: dict[str, object], values: tuple[object, ...]
    ) -> None:
        dc.create_coded(
            store,
            actor,
            table,
            entity,
            label,
            duplicate_code,
            str(cleaned["code"]),
            columns,
            values,
            literals if isinstance(literals, dict) else None,
            detail(cleaned) if callable(detail) else None,
        )

    return declared_creator(
        getter,
        fields,
        columns,
        insert,
        literals=literals if isinstance(literals, dict) else None,
        **options,  # type: ignore[arg-type]
    )


def _collect_declared_updates(
    fields: tuple[tuple[str, validation.Cleaner], ...],
    set_fields: tuple[tuple[str, tuple[str, ...]], ...],
    values: dict[str, object],
    *,
    nonempty_sets: bool,
    derive: Callable[[dict[str, object], dict[str, object]], None] | None,
) -> dict[str, object]:
    """Clean stated update fields, set fields, then derived values."""
    updates = validation.collect_updates(
        *((name, values.get(name), cleaner) for name, cleaner in fields)
    )
    for name, choices in set_fields:
        raw_set = values.get(name)
        if raw_set is not None and (raw_set or not nonempty_sets):
            updates[name] = dc.clean_set(
                raw_set if isinstance(raw_set, tuple) else (), name, choices
            )
    if derive is not None:
        derive(values, updates)
    return updates


def update_factory(
    getter: Callable[[records.Connection, str], dict[str, object]],
    fields: tuple[tuple[str, validation.Cleaner], ...],
    *,
    set_fields: tuple[tuple[str, tuple[str, ...]], ...] = (),
    nonempty_sets: bool = False,
    guard: Callable[[Store, dict[str, object], dict[str, object], dict[str, object]], None]
    | None = None,
    precheck: Callable[[dict[str, object]], None] | None = None,
    transform: Callable[[Store, dict[str, object]], dict[str, object]] | None = None,
    extra_defaults: dict[str, object] | None = None,
    extra_allowed: tuple[str, ...] = (),
    before_collect: Callable[[dict[str, object]], dict[str, object]] | None = None,
    derive: Callable[[dict[str, object], dict[str, object]], None] | None = None,
    apply: Callable[
        [Store, str, dict[str, object], dict[str, object], dict[str, object], dict[str, object]],
        None,
    ],
    view: Callable[[Store, str, dict[str, object]], dict[str, object]] | None = None,
) -> Callable[..., dict[str, object]]:
    """One declared register correction, shared by every area.

    Fields clean through collect_updates in stated order, set
    fields through the vocabulary set cleaner, and guards run
    inside the transaction against the pre-update record. The
    apply step states how the cleaned updates land.
    """
    extras = extra_defaults or {}

    def update(store: Store, actor: str, code: str, **kw: object) -> dict[str, object]:
        allowed = {name for name, _ in fields} | {name for name, _ in set_fields}
        allowed |= set(extras) | set(extra_allowed)
        unknown = set(kw) - allowed
        if unknown:
            raise TypeError(f"unexpected update field(s): {', '.join(sorted(unknown))}")
        values = {**extras, **kw}
        if precheck is not None:
            precheck(values)
        state = before_collect(values) if before_collect is not None else {}
        updates = _collect_declared_updates(
            fields, set_fields, values, nonempty_sets=nonempty_sets, derive=derive
        )
        with store.write_transaction():
            record = getter(store.conn, code)
            for name, _choices in set_fields:
                record = dining_status.comparable_set(record, name)
            if transform is not None:
                record = transform(store, record)
            if guard is not None:
                guard(store, record, updates, {**values, **state})
            apply(store, actor, record, updates, values, state)
        if view is not None:
            return view(store, code, values)
        return getter(store.conn, code)

    return update


def updater(
    table: str,
    entity: str,
    getter: Callable[[records.Connection, str], dict[str, object]],
    fields: tuple[tuple[str, validation.Cleaner], ...],
    *,
    transitions: Mapping[str, tuple[str, ...]] | None = None,
    label: str = "",
    **options: object,
) -> Callable[..., dict[str, object]]:
    """A declared correction landing through apply_updates.

    An inline status is transition-checked before the audited
    update; the remaining options state the field mechanics.
    """

    def apply(
        store: Store,
        actor: str,
        record: dict[str, object],
        updates: dict[str, object],
        _values: dict[str, object],
        _state: dict[str, object],
    ) -> None:
        new_status = updates.get("status")
        if (
            transitions is not None
            and isinstance(new_status, str)
            and new_status != record["status"]
        ):
            records.require_transition(transitions, record, new_status, label)
        dc.apply_updates(store, actor, table, entity, record, updates)

    return update_factory(getter, fields, apply=apply, **options)  # type: ignore[arg-type]
