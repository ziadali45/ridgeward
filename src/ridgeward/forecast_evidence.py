"""Bulletin evidence and bulletin diff.

forecast_content holds ratings and problems; this module
holds the evidence behind a bulletin and the diff between
two bulletins, detail included."""

from __future__ import annotations

from datetime import timedelta

from ridgeward import forecast, forecast_editing, records, timeutil, validation, vocab
from ridgeward.errors import ConflictError
from ridgeward.forecast_content import list_problems, list_ratings
from ridgeward.store import Store

_EVIDENCE_FIELDS = ("id", "kind", "summary", "source", "observed_at")


def list_evidence(conn: records.Connection, bulletin_id: object) -> list[dict[str, object]]:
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
        forecast_editing.require_editable(bulletin)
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


def bulletin_detail(conn: records.Connection, code: str) -> dict[str, object]:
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


def diff_bulletins(conn: records.Connection, old_code: str, new_code: str) -> dict[str, object]:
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
