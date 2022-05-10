"""Forecast-era schema: avalanche bulletins and danger ratings (19).

A bulletin is a reviewed, time-boxed statement for one forecast
region. Ratings, problems, and evidence hang off the bulletin so a
published statement can be reproduced exactly as the public saw it;
supersession links keep the chain from an old bulletin to its
replacement instead of overwriting history.
"""

from __future__ import annotations

FORECAST_MIGRATIONS: tuple[tuple[int, str], ...] = (
    (
        19,
        """
        CREATE TABLE forecast_regions (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            zone_id INTEGER REFERENCES zones(id),
            name TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'active',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE forecast_bulletins (
            id INTEGER PRIMARY KEY,
            code TEXT NOT NULL UNIQUE,
            region_id INTEGER NOT NULL REFERENCES forecast_regions(id),
            author_id INTEGER NOT NULL REFERENCES members(id),
            reviewer_id INTEGER REFERENCES members(id),
            valid_from TEXT NOT NULL,
            valid_until TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'draft',
            headline TEXT NOT NULL,
            summary TEXT NOT NULL,
            no_problem_statement TEXT NOT NULL DEFAULT '',
            supersedes_id INTEGER REFERENCES forecast_bulletins(id),
            superseded_by_id INTEGER REFERENCES forecast_bulletins(id),
            published_at TEXT,
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE INDEX idx_bulletins_region_window
            ON forecast_bulletins(region_id, status, valid_from, valid_until);
        CREATE INDEX idx_bulletins_author ON forecast_bulletins(author_id, status);
        CREATE TABLE forecast_ratings (
            id INTEGER PRIMARY KEY,
            bulletin_id INTEGER NOT NULL REFERENCES forecast_bulletins(id),
            band TEXT NOT NULL,
            level INTEGER NOT NULL,
            trend TEXT NOT NULL DEFAULT 'steady',
            rationale TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE (bulletin_id, band)
        );
        CREATE TABLE forecast_problems (
            id INTEGER PRIMARY KEY,
            bulletin_id INTEGER NOT NULL REFERENCES forecast_bulletins(id),
            problem_type TEXT NOT NULL,
            aspects TEXT NOT NULL,
            elevation_min_m INTEGER NOT NULL,
            elevation_max_m INTEGER NOT NULL,
            likelihood TEXT NOT NULL,
            destructive_size INTEGER NOT NULL,
            travel_advice TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_problems_bulletin ON forecast_problems(bulletin_id, problem_type);
        CREATE TABLE forecast_evidence (
            id INTEGER PRIMARY KEY,
            bulletin_id INTEGER NOT NULL REFERENCES forecast_bulletins(id),
            kind TEXT NOT NULL,
            summary TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            observed_at TEXT NOT NULL,
            created_at TEXT NOT NULL
        );
        CREATE INDEX idx_evidence_bulletin ON forecast_evidence(bulletin_id, observed_at);
        """,
    ),
)
