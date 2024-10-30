"""Event result rankings and podiums, split from ``event_results``.

Recording a result stays there; ranking finishers with
ties sharing a rank and the next rank skipped, exact gaps
to the winner, and each category's podium read on their own.
"""

from __future__ import annotations

from ridgeward import event_register, records, validation
from ridgeward import vocab_events as vocab
from ridgeward.event_results import RESULT_FIELDS, RESULT_SELECT


def _ranked(rows: list[dict[str, object]]) -> list[dict[str, object]]:
    """Finishers ranked with ties; non-finishers listed after, unranked."""
    finishers = [row for row in rows if row["outcome"] == "finished"]
    others = [row for row in rows if row["outcome"] != "finished"]
    finishers.sort(key=lambda row: (int(str(row["finish_time_ms"])), str(row["entry_code"])))
    others.sort(key=lambda row: (str(row["outcome"]), str(row["entry_code"])))
    winner_ms = int(str(finishers[0]["finish_time_ms"])) if finishers else None
    ranked: list[dict[str, object]] = []
    rank = 0
    previous_ms: int | None = None
    for position, row in enumerate(finishers, start=1):
        finish_ms = int(str(row["finish_time_ms"]))
        if finish_ms != previous_ms:
            rank = position
            previous_ms = finish_ms
        ranked.append(
            {
                **row,
                "rank": rank,
                "gap_ms": finish_ms - winner_ms if winner_ms is not None else None,
            }
        )
    ranked.extend({**row, "rank": None, "gap_ms": None} for row in others)
    return ranked


def list_results(
    conn: records.Connection,
    *,
    event_code: str,
    category: str | None = None,
    outcome: str | None = None,
) -> list[dict[str, object]]:
    event = event_register.get_event(conn, event_code)
    clean_outcome = validation.optional_choice(outcome, "outcome", vocab.RESULT_OUTCOMES)
    clean_category = validation.optional_text(category, "category", max_length=40) or None
    rows = conn.execute(
        RESULT_SELECT + "WHERE r.event_id = ? AND (? IS NULL OR en.category = ?) "
        "AND (? IS NULL OR r.outcome = ?)",
        (event["id"], clean_category, clean_category, clean_outcome, clean_outcome),
    ).fetchall()
    return _ranked([records.row_dict(row, RESULT_FIELDS) for row in rows])


def podiums(conn: records.Connection, *, event_code: str) -> dict[str, object]:
    """The top three ranks of every category; ties widen the podium."""
    event = event_register.get_event(conn, event_code)
    rows = conn.execute(
        RESULT_SELECT + "WHERE r.event_id = ? AND r.outcome = 'finished'", (event["id"],)
    ).fetchall()
    by_category: dict[str, list[dict[str, object]]] = {}
    for row in rows:
        record = records.row_dict(row, RESULT_FIELDS)
        by_category.setdefault(str(record["category"]), []).append(record)
    categories: list[dict[str, object]] = []
    for category in sorted(by_category):
        ranked = _ranked(by_category[category])
        places = [row for row in ranked if int(str(row["rank"])) <= 3]
        categories.append({"category": category, "finishers": len(ranked), "podium": places})
    return {
        "event_code": event["code"],
        "event_status": event["status"],
        "categories": categories,
        "podium_places": sum(len(records.dict_list(c["podium"], "podium")) for c in categories),
    }
