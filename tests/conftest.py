"""Shared fixtures: a fresh database and seeded area runners.

The CLI runner and seed mechanics live in ``cli_support`` and the
terrain builders in ``terrain_support``; both are re-exported here
so suites keep importing their starting point from one place.
"""

from collections.abc import Iterator
from pathlib import Path

import pytest

from area_support import (
    area_answer,
    area_error,
    area_helpers,
    area_ok,
    area_raw_error,
    coded_seed,
    flag_seed,
    leaf_helpers,
    validation_error,
)
from cli_support import (
    DAY,
    TEST_SECRET,
    Cli,
    answer,
    as_dict,
    as_list,
    briefing_payload,
    day_offset,
    flag_values,
    flags,
    late_cancel_refused,
    seed_member,
    seed_open_incident,
    seed_zone,
    seed_zone_and_member,
    seeded_cli,
    write_json,
)
from ridgeward import auth
from ridgeward.store import Store
from terrain_support import (
    add_closure,
    check_segment,
    inspect_feature,
    seed_boundary,
    seed_feature,
    seed_park,
    seed_repair,
    seed_segment,
    seed_terrain_base,
    terrain_error,
    terrain_validation_error,
)

__all__ = [
    "DAY",
    "TEST_SECRET",
    "Cli",
    "add_closure",
    "answer",
    "area_answer",
    "area_error",
    "area_helpers",
    "area_ok",
    "area_raw_error",
    "as_dict",
    "as_list",
    "briefing_payload",
    "check_segment",
    "coded_seed",
    "day_offset",
    "flag_seed",
    "flag_values",
    "flags",
    "inspect_feature",
    "late_cancel_refused",
    "leaf_helpers",
    "seed_boundary",
    "seed_feature",
    "seed_member",
    "seed_open_incident",
    "seed_park",
    "seed_repair",
    "seed_segment",
    "seed_terrain_base",
    "seed_zone",
    "seed_zone_and_member",
    "seeded_cli",
    "terrain_error",
    "terrain_validation_error",
    "validation_error",
    "write_json",
]


@pytest.fixture()
def cli(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> Cli:
    monkeypatch.setenv("RIDGEWARD_ACTOR_SECRET", TEST_SECRET)
    runner = Cli(tmp_path / "ridgeward.db", capsys)
    runner.init_and_bootstrap()
    return runner


@pytest.fixture()
def store(tmp_path: Path) -> Iterator[Store]:
    """A bootstrapped store on a fresh database, closed after.

    Domain-level suites that call create functions directly
    share this instead of each opening its own database.
    """
    opened = Store(tmp_path / "ridgeward.db").open(create=True)
    auth.bootstrap(opened, "dispatch", TEST_SECRET)
    yield opened
    opened.close()


@pytest.fixture()
def people(cli: Cli) -> Cli:
    """Debrief cast and zone, with no incident yet (debrief_support)."""
    from debrief_support import seed_people

    seed_people(cli)
    return cli


@pytest.fixture()
def resolved(people: Cli) -> Cli:
    """The cast plus INC-01 resolved, ready to schedule a debrief."""
    from debrief_support import seed_resolved_incident

    seed_resolved_incident(people)
    return people


@pytest.fixture()
def held(resolved: Cli) -> Cli:
    """DB-01 held with quorum present and a summary recorded."""
    from debrief_support import seed_held_debrief

    seed_held_debrief(resolved)
    return resolved


@pytest.fixture()
def school(cli: Cli) -> None:
    """The ski school base hill (school_support)."""
    from school_support import seed_school_base

    seed_school_base(cli)


@pytest.fixture()
def booked(cli: Cli, school: None) -> None:
    """The school base plus booking BKG-01 (4 students, GRP-01)."""
    from school_support import seed_booking

    seed_booking(cli)


@pytest.fixture()
def rented(cli: Cli, school: None) -> None:
    """The school base plus walk-in rental RNT-01 out on SKI-01."""
    from school_support import seed_rental

    seed_rental(cli)


# Seeded area fixtures, declared as data: fixture name, support
# module, seed function, and what the seed stands up. Every one
# is the same shape -- run the area seed on the fresh runner --
# so the table states it once and registration below builds the
# fixtures. Chained fixtures (people/resolved/held, school and
# its bookings) stay explicit above.
_SEEDED_FIXTURES = (
    (
        "guest_cli",
        "guest_support",
        "seed_guest_base",
        "The guest-services resort: lodge zone, guide, sit-ski item.",
    ),
    ("dining", "dining_support", "seed_dining_base", "The Summit House dining base."),
    ("parking", "parking_support", "seed_parking_base", "The Lot A parking base."),
    ("zone_cli", None, "seed_zone", "Trail zone T-01 seeded, nothing else."),
    (
        "zone_member_cli",
        None,
        "seed_zone_and_member",
        "Trail zone T-01 and lead member M-01 seeded.",
    ),
    ("lift_cli", "lift_support", "seed_lift_base", "The lift-operations base hill."),
    ("ticket_cli", "ticketing_support", "seed_ticket_base", "The ticketing resort base."),
    ("snow_cli", "snowmaking_support", "seed_snow_base", "The snowmaking base hill."),
    ("event_cli", "event_support", "seed_event_base", "The event base hill."),
    ("tour_cli", "tour_support", "seed_tour_base", "The guided-tour base hill."),
    ("spa_cli", "spa_support", "seed_spa_base", "The spa base centre."),
    ("retail_cli", "retail_support", "seed_retail_base", "The retail base shop."),
    ("facility_cli", "facility_support", "seed_base", "The facility base buildings."),
    ("boundary_cli", None, "seed_boundary", "Terrain base plus boundary segment SEG-01."),
    ("park_cli", None, "seed_park", "Terrain base plus park feature FEA-01."),
    ("dog_cli", "k9_support", "seed_dog", "The K9 cast plus training dog K9-01."),
    ("deployable_cli", "k9_support", "seed_deployable", "The K9 cast plus an operational dog."),
    (
        "forecast_cli",
        "test_forecast_bulletins",
        "seed_forecast",
        "Two members and forecast region FR-01.",
    ),
    ("kids_cli", "kids_support", "seed_kids_base", "The kids club base."),
    ("fleet", "fleet_support", "seed_fleet_base", "The fleet workshop base yard."),
    ("banquet_cli", "banquet_support", "seed_banquet_base", "The banquet base venue."),
)


def _seeded_fixture(module: str | None, seed_name: str, doc: str) -> object:
    """One seeded-area fixture; the seed imports lazily per area."""

    def fixture(cli: Cli) -> Cli:
        if module is None:
            seed = globals()[seed_name]
        else:
            import importlib

            seed = getattr(importlib.import_module(module), seed_name)
        return seeded_cli(cli, seed)

    fixture.__doc__ = doc
    return fixture


for _name, _module, _seed, _doc in _SEEDED_FIXTURES:
    globals()[_name] = pytest.fixture(name=_name)(_seeded_fixture(_module, _seed, _doc))
