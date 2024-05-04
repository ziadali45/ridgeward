"""Shuttle run completion: actuals, counts, signed delay.

Split from parking_runs: scheduling a run and listing runs
stay there; finishing one, completed or cancelled, lives here.
"""

from __future__ import annotations

from ridgeward import records, snowmaking_common, timeutil, validation
from ridgeward.errors import ValidationError
from ridgeward.parking_runs import get_run
from ridgeward.store import Store
from ridgeward.vocab_parking import MAX_BOARDED, MAX_RUN_HOURS


def complete_run(
    store: Store,
    actor: str,
    code: str,
    *,
    actual_start: str | None = None,
    actual_end: str | None = None,
    boarded: int = 0,
    alighted: int = 0,
    cancelled: bool = False,
) -> dict[str, object]:
    """Finish a scheduled run, completed with counts or cancelled.

    Boarded may exceed seats over a route with turnover, but nobody
    alights who never boarded. Delay is signed whole minutes from
    the scheduled departure, so an early bus and a late bus never
    average into a punctual one without the report seeing both.
    """
    clean_boarded = validation.require_int(boarded, "boarded", minimum=0, maximum=MAX_BOARDED)
    clean_alighted = validation.require_int(alighted, "alighted", minimum=0, maximum=MAX_BOARDED)
    if clean_alighted > clean_boarded:
        raise ValidationError(
            f"alighted {clean_alighted} exceeds boarded {clean_boarded}",
            code="alighted_exceeds_boarded",
        )
    if cancelled and (clean_boarded or clean_alighted):
        raise ValidationError(
            "a cancelled run carries no passengers", code="cancelled_run_passengers"
        )
    actual: tuple[str | None, str | None, int] = (None, None, 0)
    if not cancelled:
        start, end, _minutes = snowmaking_common.interval(
            actual_start,
            actual_end,
            start_field="actual_start",
            end_field="actual_end",
            max_hours=MAX_RUN_HOURS,
        )
        actual = (timeutil.format_datetime(start), timeutil.format_datetime(end), 0)
    with store.write_transaction():
        run = get_run(store.conn, code)
        records.require_status(run, "scheduled", "shuttle run")
        delay = 0
        if actual[0] is not None:
            scheduled = timeutil.parse_stored_datetime(str(run["scheduled_start"]))
            departed = timeutil.parse_stored_datetime(actual[0])
            delay = int((departed - scheduled).total_seconds()) // 60
        new_status = "cancelled" if cancelled else "completed"
        store.execute_audited(
            actor,
            "complete" if not cancelled else "cancel",
            "shuttle_run",
            records.record_id(run),
            "UPDATE shuttle_runs SET status = ?, actual_start = ?, actual_end = ?, "
            "boarded = ?, alighted = ?, delay_minutes = ?, updated_at = ? WHERE id = ?",
            (
                new_status,
                actual[0],
                actual[1],
                clean_boarded,
                clean_alighted,
                delay,
                timeutil.now_stamp(),
                run["id"],
            ),
            {
                "code": run["code"],
                "boarded": clean_boarded,
                "alighted": clean_alighted,
                "delay_minutes": delay,
            },
        )
    return get_run(store.conn, code)
