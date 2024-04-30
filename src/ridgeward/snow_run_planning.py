"""Snowmaking run planning and direct recording.

Split from snow_runs: reading runs, overlap rules, and party
resolution stay there; creating a planned or directly
recorded run lives here.
"""

from __future__ import annotations

from ridgeward import (
    records,
    snow_windows,
    snowmaking_common,
    timeutil,
    validation,
    vocab_snowmaking,
)
from ridgeward.errors import ConflictError
from ridgeward.snow_runs import get_run, require_no_overlap, resolve_parties
from ridgeward.store import Store


def plan_run(
    store: Store,
    actor: str,
    *,
    code: str,
    gun_code: str,
    source_code: str,
    operator_code: str,
    starts_at: str,
    ends_at: str,
    window_code: str | None = None,
    planned_water_litres: int | None = None,
    notes: str = "",
) -> dict[str, object]:
    clean_code = validation.require_code(code, "run code")
    start, end, _minutes = snowmaking_common.interval(
        starts_at, ends_at, max_hours=vocab_snowmaking.MAX_RUN_HOURS
    )
    planned_water = validation.optional_int(
        planned_water_litres,
        "planned_water_litres",
        minimum=1,
        maximum=vocab_snowmaking.MAX_WATER_LITRES,
    )
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        gun, source, operator_pk = resolve_parties(store, gun_code, source_code, operator_code)
        window_pk = None
        if window_code:
            window = snow_windows.get_window(store.conn, window_code)
            snow_windows.require_plannable(window, start, end)
            window_pk = window["id"]
        if planned_water is not None and planned_water > int(str(source["level_litres"])):
            raise ConflictError(
                f"planned water {planned_water} litres exceeds source "
                f"{source['code']} level {source['level_litres']}",
                code="insufficient_water",
            )
        require_no_overlap(store.conn, gun, start, end)
        records.ensure_code_available(
            store.conn, "snow_runs", clean_code, "snow run", "duplicate_run_code"
        )
        store.insert_audited(
            actor,
            "plan",
            "snow_run",
            "INSERT INTO snow_runs(code, gun_id, source_id, operator_id, window_id, "
            "status, starts_at, ends_at, planned_water_litres, notes, created_at, "
            "updated_at) VALUES (?, ?, ?, ?, ?, 'planned', ?, ?, ?, ?, ?, ?)",
            (
                clean_code,
                gun["id"],
                source["id"],
                operator_pk,
                window_pk,
                timeutil.format_datetime(start),
                timeutil.format_datetime(end),
                planned_water,
                validation.optional_text(notes, "notes"),
                stamp,
                stamp,
            ),
            {"code": clean_code, "gun": gun["code"], "source": source["code"]},
        )
    return get_run(store.conn, clean_code)
