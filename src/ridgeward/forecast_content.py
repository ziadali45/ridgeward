"""Bulletin content: danger ratings, avalanche problems, evidence.

Content is editable only while the bulletin is a draft or in review;
once published, the ratings and problems the public acted on are
frozen. Aspects are stored in canonical compass order so two
forecasters describing the same slope produce the same row.
"""

from __future__ import annotations

import sqlite3
from datetime import timedelta

from ridgeward import forecast, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError, NotFoundError, ValidationError
from ridgeward.store import Store

_RATING_FIELDS = ("id", "band", "level", "trend", "rationale")
_PROBLEM_FIELDS_TEXT = (
    "id problem_type aspects elevation_min_m elevation_max_m likelihood "
    "destructive_size travel_advice"
)
_PROBLEM_FIELDS: tuple[str, ...] = tuple(_PROBLEM_FIELDS_TEXT.split())
_EVIDENCE_FIELDS = ("id", "kind", "summary", "source", "observed_at")


def parse_aspects(raw: str) -> str:
    """Validate a comma aspect list and store it clockwise from north."""
    parts = [part.strip().upper() for part in raw.split(",")]
    if not parts or any(not part for part in parts):
        raise ValidationError("aspects must be a comma list like N,NE,E", code="invalid_aspects")
    unknown = [part for part in parts if part not in vocab.COMPASS_ASPECTS]
    if unknown:
        raise ValidationError(
            f"unknown aspect(s): {', '.join(unknown)}; use {', '.join(vocab.COMPASS_ASPECTS)}",
            code="invalid_aspects",
        )
    if len(set(parts)) != len(parts):
        raise ValidationError(f"aspects repeat a compass point: {raw!r}", code="duplicate_aspect")
    return ",".join(aspect for aspect in vocab.COMPASS_ASPECTS if aspect in parts)


def _rating_dict(row: sqlite3.Row) -> dict[str, object]:
    rating = records.row_dict(row, _RATING_FIELDS)
    rating["label"] = forecast.danger_label(rating["level"])
    return rating


def list_ratings(conn: sqlite3.Connection, bulletin_id: object) -> list[dict[str, object]]:
    rows = conn.execute(
        "SELECT * FROM forecast_ratings WHERE bulletin_id = ? "
        "ORDER BY CASE band WHEN 'alpine' THEN 0 WHEN 'treeline' THEN 1 ELSE 2 END",
        (bulletin_id,),
    ).fetchall()
    return [_rating_dict(row) for row in rows]


def set_rating(
    store: Store,
    actor: str,
    bulletin_code: str,
    *,
    band: str,
    level: int,
    trend: str = "steady",
    rationale: str = "",
) -> dict[str, object]:
    """Rate one elevation band; re-rating a band replaces its row."""
    clean_band = validation.require_choice(band, "band", vocab.ELEVATION_BANDS)
    clean_level = validation.require_int(level, "level", minimum=1, maximum=5)
    clean_trend = validation.require_choice(trend, "trend", vocab.DANGER_TRENDS)
    clean_rationale = validation.optional_text(rationale, "rationale", max_length=500)
    stamp = timeutil.now_stamp()
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, bulletin_code)
        forecast.require_editable(bulletin)
        store.conn.execute(
            "INSERT INTO forecast_ratings(bulletin_id, band, level, trend, rationale, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(bulletin_id, band) DO UPDATE SET level = excluded.level, "
            "trend = excluded.trend, rationale = excluded.rationale, "
            "updated_at = excluded.updated_at",
            (bulletin["id"], clean_band, clean_level, clean_trend, clean_rationale, stamp, stamp),
        )
        store.audit(
            actor,
            "rating",
            "forecast_bulletin",
            records.record_id(bulletin),
            {
                "code": bulletin["code"],
                "band": clean_band,
                "level": clean_level,
                "trend": clean_trend,
            },
        )
        ratings = list_ratings(store.conn, bulletin["id"])
    overall = max(int(str(rating["level"])) for rating in ratings)
    return {
        "bulletin": bulletin["code"],
        "ratings": ratings,
        "overall_danger": overall,
        "danger_label": forecast.danger_label(overall),
    }


def list_problems(conn: sqlite3.Connection, bulletin_id: object) -> list[dict[str, object]]:
    rows = records.list_rows(
        conn,
        "SELECT * FROM forecast_problems WHERE bulletin_id = ? ORDER BY destructive_size DESC, id",
        (bulletin_id,),
        _PROBLEM_FIELDS,
    )
    for row in rows:
        row["aspect_list"] = str(row["aspects"]).split(",")
    return rows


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
        forecast.require_editable(bulletin)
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
        forecast.require_editable(bulletin)
        row = store.conn.execute(
            "SELECT problem_type FROM forecast_problems WHERE id = ? AND bulletin_id = ?",
            (clean_id, bulletin["id"]),
        ).fetchone()
        if row is None:
            raise NotFoundError(
                f"bulletin {bulletin['code']} has no problem with id {clean_id}",
                code="problem_not_found",
            )
        store.conn.execute("DELETE FROM forecast_problems WHERE id = ?", (clean_id,))
        store.audit(
            actor,
            "problem_remove",
            "forecast_bulletin",
            records.record_id(bulletin),
            {"code": bulletin["code"], "problem_id": clean_id, "problem_type": row["problem_type"]},
        )
        problems = list_problems(store.conn, bulletin["id"])
    return {"bulletin": bulletin["code"], "removed_problem_id": clean_id, "problems": problems}


def list_evidence(conn: sqlite3.Connection, bulletin_id: object) -> list[dict[str, object]]:
    return records.list_rows(
        conn,
        "SELECT * FROM forecast_evidence WHERE bulletin_id = ? ORDER BY observed_at, id",
        (bulletin_id,),
        _EVIDENCE_FIELDS,
    )


def add_evidence(
    store: Store,
    actor: str,
    bulletin_code: str,
    *,
    kind: str,
    summary: str,
    observed_at: str,
    source: str = "",
) -> dict[str, object]:
    clean_kind = validation.require_choice(kind, "kind", vocab.EVIDENCE_KINDS)
    clean_summary = validation.require_text(summary, "summary", max_length=1000)
    clean_source = validation.optional_text(source, "source", max_length=200)
    observed = timeutil.parse_datetime(observed_at, "observed_at")
    with store.write_transaction():
        bulletin = forecast.get_bulletin(store.conn, bulletin_code)
        forecast.require_editable(bulletin)
        window_start = timeutil.parse_stored_datetime(str(bulletin["valid_from"]))
        earliest = window_start - timedelta(hours=vocab.EVIDENCE_LOOKBACK_HOURS)
        latest = timeutil.parse_stored_datetime(str(bulletin["valid_until"]))
        if observed < earliest or observed > latest:
            raise ConflictError(
                f"evidence observed at {timeutil.format_datetime(observed)} is outside "
                f"the reach of bulletin {bulletin['code']} "
                f"({timeutil.format_datetime(earliest)} to {bulletin['valid_until']})",
                code="evidence_outside_window",
            )
        evidence_id = store.insert_audited(
            actor,
            "evidence_add",
            "forecast_bulletin",
            "INSERT INTO forecast_evidence(bulletin_id, kind, summary, source, "
            "observed_at, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (
                bulletin["id"],
                clean_kind,
                clean_summary,
                clean_source,
                timeutil.format_datetime(observed),
                timeutil.now_stamp(),
            ),
            {"code": bulletin["code"], "kind": clean_kind},
        )
        evidence = list_evidence(store.conn, bulletin["id"])
    added = [entry for entry in evidence if entry["id"] == evidence_id]
    return {"bulletin": bulletin["code"], "evidence_entry": added[0], "evidence": evidence}


def bulletin_detail(conn: sqlite3.Connection, code: str) -> dict[str, object]:
    """The bulletin exactly as published, with its content attached."""
    bulletin = forecast.get_bulletin(conn, code)
    ratings = list_ratings(conn, bulletin["id"])
    problems = list_problems(conn, bulletin["id"])
    evidence = list_evidence(conn, bulletin["id"])
    bulletin["ratings"] = ratings
    bulletin["problems"] = problems
    bulletin["evidence"] = evidence
    bands_rated = [str(rating["band"]) for rating in ratings]
    bulletin["bands_rated"] = bands_rated
    bulletin["unrated_bands"] = [band for band in vocab.ELEVATION_BANDS if band not in bands_rated]
    bulletin["rising_bands"] = [rating["band"] for rating in ratings if rating["trend"] == "rising"]
    bulletin["falling_bands"] = [
        rating["band"] for rating in ratings if rating["trend"] == "falling"
    ]
    covered = {aspect for problem in problems for aspect in str(problem["aspects"]).split(",")}
    bulletin["aspects_covered"] = [aspect for aspect in vocab.COMPASS_ASPECTS if aspect in covered]
    bulletin["max_destructive_size"] = (
        max(int(str(problem["destructive_size"])) for problem in problems) if problems else None
    )
    by_kind: dict[str, int] = {}
    for entry in evidence:
        by_kind[str(entry["kind"])] = by_kind.get(str(entry["kind"]), 0) + 1
    bulletin["evidence_by_kind"] = by_kind
    bulletin["newest_evidence_at"] = evidence[-1]["observed_at"] if evidence else None
    return bulletin


def _problem_key(problem: dict[str, object]) -> tuple[object, ...]:
    return (
        problem["problem_type"],
        problem["aspects"],
        problem["elevation_min_m"],
        problem["elevation_max_m"],
    )


def diff_bulletins(conn: sqlite3.Connection, old_code: str, new_code: str) -> dict[str, object]:
    """What changed between two bulletins, for shift handover briefings."""
    old = bulletin_detail(conn, old_code)
    new = bulletin_detail(conn, new_code)
    old_ratings = {str(r["band"]): r for r in _dict_rows(old["ratings"])}
    new_ratings = {str(r["band"]): r for r in _dict_rows(new["ratings"])}
    band_changes: dict[str, object] = {}
    for band in vocab.ELEVATION_BANDS:
        before = old_ratings.get(band)
        after = new_ratings.get(band)
        if before is None and after is None:
            continue
        band_changes[band] = {
            "from_level": before["level"] if before else None,
            "to_level": after["level"] if after else None,
            "from_trend": before["trend"] if before else None,
            "to_trend": after["trend"] if after else None,
        }
    old_problems = {_problem_key(p): p for p in _dict_rows(old["problems"])}
    new_problems = {_problem_key(p): p for p in _dict_rows(new["problems"])}
    old_overall = old["overall_danger"]
    new_overall = new["overall_danger"]
    delta = None
    if old_overall is not None and new_overall is not None:
        delta = int(str(new_overall)) - int(str(old_overall))
    window_shift = (
        timeutil.parse_stored_datetime(str(new["valid_from"]))
        - timeutil.parse_stored_datetime(str(old["valid_from"]))
    ).total_seconds() / 3600
    return {
        "from_bulletin": old["code"],
        "to_bulletin": new["code"],
        "same_region": old["region_code"] == new["region_code"],
        "overall_from": old_overall,
        "overall_to": new_overall,
        "overall_delta": delta,
        "band_changes": band_changes,
        "problems_added": [
            new_problems[key]["problem_type"]
            for key in sorted(new_problems.keys() - old_problems.keys(), key=str)
        ],
        "problems_removed": [
            old_problems[key]["problem_type"]
            for key in sorted(old_problems.keys() - new_problems.keys(), key=str)
        ],
        "headline_changed": old["headline"] != new["headline"],
        "summary_changed": old["summary"] != new["summary"],
        "window_shift_hours": window_shift,
        "author_from": old["author_code"],
        "author_to": new["author_code"],
    }


def _dict_rows(value: object) -> list[dict[str, object]]:
    if not isinstance(value, list):
        return []
    return [row for row in value if isinstance(row, dict)]
