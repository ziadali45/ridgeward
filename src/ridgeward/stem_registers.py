"""Stem register mechanics shared by the catalogue areas.

Areas whose registers share a naming shape state their prefix
once; creation, status moves, and corrections then follow one
audited shape instead of a copy per register.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import NamedTuple

from ridgeward import dining_common as dc
from ridgeward import records
from ridgeward.errors import ValidationError
from ridgeward.stem_factories import StemFactories
from ridgeward.stem_status import audit_status
from ridgeward.store import Store


class StemMechanics(NamedTuple):
    """The register mechanics one area common re-exports by name."""

    register: Callable[..., None]
    move_status: Callable[..., None]
    apply_register_update: Callable[..., None]
    apply_inline_update: Callable[..., None]
    creator: Callable[..., Callable[..., dict[str, object]]]
    updater: Callable[..., Callable[..., dict[str, object]]]


class StemRegisters(StemFactories):
    """Register mechanics for one area, bound to its naming shape.

    Areas whose registers share the table/entity/label naming
    shape state only their prefix once -- spa rooms, banquet
    spaces, loyalty tiers -- and call sites state only the
    stem, the literal SQL, and the values, inside their write
    transaction. An area with irregular plurals (lodge
    properties, rate seasons) passes its stem table instead,
    and one whose duplicate codes carry the prefix (loyalty)
    states that template. The update half is the shape every
    register correction shares: field updates audited against
    the pre-update row, then a transition-checked status move
    stating its reason; restating the current status with no
    field change is a no-op refusal.
    """

    def __init__(
        self,
        prefix: str,
        *,
        duplicate: str = "duplicate_{stem}_code",
        stems: Mapping[str, tuple[str, str, str]] | None = None,
    ) -> None:
        self._prefix = prefix
        self._duplicate = duplicate
        self._stems = stems

    def mechanics(self) -> StemMechanics:
        """Every mechanic, in the order area commons state them."""
        return StemMechanics(
            self.register,
            self.move_status,
            self.apply_register_update,
            self.apply_inline_update,
            self.creator,
            self.updater,
        )

    def _names(self, stem: str) -> tuple[str, str, str]:
        if self._stems is not None:
            return self._stems[stem]
        prefix = self._prefix
        return f"{prefix}_{stem}s", f"{prefix}_{stem}", f"{prefix} {stem}"

    def register(
        self,
        store: Store,
        actor: str,
        stem: str,
        code: str,
        columns: str,
        values: tuple[object, ...],
        literals: dict[str, object] | None = None,
    ) -> None:
        table, entity, label = self._names(stem)
        dc.create_coded(
            store,
            actor,
            table=table,
            entity=entity,
            label=label,
            duplicate_code=self._duplicate.format(stem=stem),
            code=code,
            columns=columns,
            values=values,
            literals=literals,
        )

    def move_status(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        status: str,
        reason: str,
        extra: dict[str, object] | None = None,
    ) -> None:
        table, entity, _label = self._names(stem)
        audit_status(
            store,
            actor,
            table=table,
            entity=entity,
            record=record,
            status=status,
            reason=reason,
            extra=extra,
        )

    def apply_register_update(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        status: str | None,
        reason: str,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
        before_move: Callable[[], None] | None = None,
    ) -> None:
        if status is None and not updates:
            raise ValidationError("nothing to update", code="no_changes")
        if updates:
            table, entity, _label = self._names(stem)
            dc.apply_updates(
                store, actor, table=table, entity=entity, record=record, updates=updates
            )
        if status is not None and status != record["status"]:
            records.require_transition(transitions, record, status, label)
            if before_move is not None:
                before_move()
            self.move_status(store, actor, stem, record, status, reason)
        elif status is not None and not updates:
            raise ValidationError("nothing to update", code="no_changes")

    def apply_inline_update(
        self,
        store: Store,
        actor: str,
        stem: str,
        record: dict[str, object],
        updates: dict[str, object],
        *,
        transitions: Mapping[str, tuple[str, ...]],
        label: str,
    ) -> None:
        # No separate status command or reason: the status is one
        # corrected field among the rest, transition-checked
        # before the audited update lands it.
        new_status = updates.get("status")
        if isinstance(new_status, str) and new_status != record["status"]:
            records.require_transition(transitions, record, new_status, label)
        table, entity, _label = self._names(stem)
        dc.apply_updates(store, actor, table=table, entity=entity, record=record, updates=updates)
