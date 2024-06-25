"""Declared coded-register corrections shared by catalogue areas.

Split from ``declared_creates``: creation declarations stay there,
correction declarations live here, and ``declared_creates``
re-exports ``updater`` so area modules keep one import home.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping

from ridgeward import dining_common as dc
from ridgeward import dining_status, records, validation
from ridgeward.store import Store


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
