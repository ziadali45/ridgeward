"""Bulletin content: danger ratings, avalanche problems, evidence.

Content is editable only while the bulletin is a draft or in review;
once published, the ratings and problems the public acted on are
frozen. Aspects are stored in canonical compass order so two
forecasters describing the same slope produce the same row.
"""

from __future__ import annotations

from ridgeward import forecast, forecast_editing, records, timeutil, validation, vocab
from ridgeward.errors import ValidationError
from ridgeward.store import Store

_RATING_FIELDS = ("id", "band", "level", "trend", "rationale")
_PROBLEM_FIELDS: tuple[str, ...] = records.field_tuple(
    "id problem_type aspects elevation_min_m elevation_max_m likelihood "
    "destructive_size travel_advice"
)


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


def _rating_dict(row: records.Row) -> dict[str, object]:
    rating = records.row_dict(row, _RATING_FIELDS)
    rating["label"] = forecast.danger_label(rating["level"])
    return rating


def list_ratings(conn: records.Connection, bulletin_id: object) -> list[dict[str, object]]:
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
        forecast_editing.require_editable(bulletin)
        store.execute_audited(
            actor,
            "rating",
            "forecast_bulletin",
            records.record_id(bulletin),
            "INSERT INTO forecast_ratings(bulletin_id, band, level, trend, rationale, "
            "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(bulletin_id, band) DO UPDATE SET level = excluded.level, "
            "trend = excluded.trend, rationale = excluded.rationale, "
            "updated_at = excluded.updated_at",
            (bulletin["id"], clean_band, clean_level, clean_trend, clean_rationale, stamp, stamp),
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


def list_problems(conn: records.Connection, bulletin_id: object) -> list[dict[str, object]]:
    rows = records.list_rows(
        conn,
        "SELECT * FROM forecast_problems WHERE bulletin_id = ? ORDER BY destructive_size DESC, id",
        (bulletin_id,),
        _PROBLEM_FIELDS,
    )
    for row in rows:
        row["aspect_list"] = str(row["aspects"]).split(",")
    return rows
