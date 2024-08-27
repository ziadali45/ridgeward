"""Bulletin avalanche problems: naming and removing problem rows.

Split from ``forecast_content``, which keeps danger ratings
and the problem reads. Content is editable only while the
bulletin is a draft or in review; once published, the
problems the public acted on are frozen. Aspects are stored
in canonical compass order so two forecasters describing
the same slope produce the same row.
"""

from __future__ import annotations

from ridgeward import forecast, forecast_editing, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.forecast_content import list_problems, parse_aspects
from ridgeward.store import Store


def add_problem(
    store: Store,
    actor: str,
    bulletin_code: str,
    *,
    problem_type: str,
    aspects: str,
    elevation_min_m: int,
    elevation_max_m: int,
    likelihood: str,
    destructive_size: int,
    travel_advice: str,
) -> dict[str, object]:
    clean_type = validation.require_choice(
        problem_type, "problem_type", vocab.AVALANCHE_PROBLEM_TYPES
    )
    clean_aspects = parse_aspects(aspects)
    clean_min = validation.require_int(elevation_min_m, "elevation_min_m", minimum=0, maximum=9000)
    clean_max = validation.require_int(elevation_max_m, "elevation_max_m", minimum=0, maximum=9000)
    if clean_min >= clean_max:
        raise ValidationError(
            f"elevation_min_m ({clean_min}) must be below elevation_max_m ({clean_max})",
            code="elevation_range_invalid",
        )
    clean_likelihood = validation.require_choice(
        likelihood, "likelihood", vocab.PROBLEM_LIKELIHOODS
    )
    clean_size = validation.require_int(destructive_size, "destructive_size", minimum=1, maximum=5)
    clean_advice = validation.require_text(travel_advice, "travel_advice", max_length=500)
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, bulletin_code)
        forecast_editing.require_editable(bulletin)
        existing = store.conn.execute(
            "SELECT COUNT(*) AS n FROM forecast_problems WHERE bulletin_id = ?",
            (bulletin["id"],),
        ).fetchone()
        if int(existing["n"]) >= vocab.MAX_PROBLEMS_PER_BULLETIN:
            raise ConflictError(
                f"bulletin {bulletin['code']} already names "
                f"{vocab.MAX_PROBLEMS_PER_BULLETIN} problems; a forecast the public "
                "can act on stays focused",
                code="too_many_problems",
            )
        problem_id = store.insert_audited(
            actor,
            "problem_add",
            "forecast_bulletin",
            "INSERT INTO forecast_problems(bulletin_id, problem_type, aspects, "
            "elevation_min_m, elevation_max_m, likelihood, destructive_size, "
            "travel_advice, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                bulletin["id"],
                clean_type,
                clean_aspects,
                clean_min,
                clean_max,
                clean_likelihood,
                clean_size,
                clean_advice,
                timeutil.now_stamp(),
            ),
            {"code": bulletin["code"], "problem_type": clean_type, "aspects": clean_aspects},
        )
        problems = list_problems(store.conn, bulletin["id"])
    added = [problem for problem in problems if problem["id"] == problem_id]
    return {"bulletin": bulletin["code"], "problem": added[0], "problems": problems}


def remove_problem(
    store: Store, actor: str, bulletin_code: str, problem_id: int
) -> dict[str, object]:
    clean_id = validation.require_int(problem_id, "problem_id", minimum=1)
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, bulletin_code)
        forecast_editing.require_editable(bulletin)
        row = store.conn.execute(
            "SELECT problem_type FROM forecast_problems WHERE id = ? AND bulletin_id = ?",
            (clean_id, bulletin["id"]),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"bulletin {bulletin['code']} has no problem with id {clean_id}",
                code="problem_not_found",
            )
        store.execute_audited(
            actor,
            "problem_remove",
            "forecast_bulletin",
            records.record_id(bulletin),
            "DELETE FROM forecast_problems WHERE id = ?",
            (clean_id,),
            {"code": bulletin["code"], "problem_id": clean_id, "problem_type": row["problem_type"]},
        )
        problems = list_problems(store.conn, bulletin["id"])
    return {"bulletin": bulletin["code"], "removed_problem_id": clean_id, "problems": problems}
