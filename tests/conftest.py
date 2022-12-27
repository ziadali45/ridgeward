"""Shared fixtures: a fresh database and seeded area runners.

The CLI runner and seed mechanics live in ``cli_support`` and the
terrain builders in ``terrain_support``; both are re-exported here
so suites keep importing their starting point from one place.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from cli_support import (
    TEST_SECRET,
    Cli,
    answer,
    area_answer,
    area_error,
    area_helpers,
    area_ok,
    area_raw_error,
    briefing_payload,
    coded_seed,
    day_offset,
    flag_seed,
    flag_values,
    flags,
    leaf_helpers,
    seed_member,
    seed_open_incident,
    seed_zone,
    seed_zone_and_member,
    seeded_cli,
    write_json,
)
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
)

__all__ = [
    "TEST_SECRET",
    "Cli",
    "add_closure",
    "answer",
    "area_answer",
    "area_error",
    "area_helpers",
    "area_ok",
    "area_raw_error",
    "briefing_payload",
    "check_segment",
    "coded_seed",
    "day_offset",
    "flag_seed",
    "flag_values",
    "flags",
    "inspect_feature",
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


@pytest.fixture()
def guest_cli(cli: Cli) -> Cli:
    """The guest-services resort: lodge zone, guide, sit-ski item."""
    from guest_support import seed_guest_base

    seed_guest_base(cli)
    return cli


@pytest.fixture()
def dining(cli: Cli) -> Cli:
    """The Summit House dining base (dining_support)."""
    from dining_support import seed_dining_base

    seed_dining_base(cli)
    return cli


@pytest.fixture()
def parking(cli: Cli) -> Cli:
    """The Lot A parking base (parking_support)."""
    from parking_support import seed_parking_base

    seed_parking_base(cli)
    return cli


@pytest.fixture()
def zone_cli(cli: Cli) -> Cli:
    """Trail zone T-01 seeded, nothing else."""
    return seeded_cli(cli, seed_zone)


@pytest.fixture()
def zone_member_cli(cli: Cli) -> Cli:
    """Trail zone T-01 and lead member M-01 seeded."""
    return seeded_cli(cli, seed_zone_and_member)


@pytest.fixture()
def lift_cli(cli: Cli) -> Cli:
    """The lift-operations base hill (lift_support)."""
    from lift_support import seed_lift_base

    return seeded_cli(cli, seed_lift_base)


@pytest.fixture()
def ticket_cli(cli: Cli) -> Cli:
    """The ticketing resort base (ticketing_support)."""
    from ticketing_support import seed_ticket_base

    return seeded_cli(cli, seed_ticket_base)


@pytest.fixture()
def snow_cli(cli: Cli) -> Cli:
    """The snowmaking base hill (snowmaking_support)."""
    from snowmaking_support import seed_snow_base

    return seeded_cli(cli, seed_snow_base)


@pytest.fixture()
def event_cli(cli: Cli) -> Cli:
    """The event base hill (event_support)."""
    from event_support import seed_event_base

    return seeded_cli(cli, seed_event_base)


@pytest.fixture()
def tour_cli(cli: Cli) -> Cli:
    """The guided-tour base hill (tour_support)."""
    from tour_support import seed_tour_base

    return seeded_cli(cli, seed_tour_base)


@pytest.fixture()
def spa_cli(cli: Cli) -> Cli:
    """The spa base centre (spa_support)."""
    from spa_support import seed_spa_base

    return seeded_cli(cli, seed_spa_base)


@pytest.fixture()
def retail_cli(cli: Cli) -> Cli:
    """The retail base shop (retail_support)."""
    from retail_support import seed_retail_base

    return seeded_cli(cli, seed_retail_base)


@pytest.fixture()
def facility_cli(cli: Cli) -> Cli:
    """The facility base buildings (facility_support)."""
    from facility_support import seed_base

    return seeded_cli(cli, seed_base)


@pytest.fixture()
def boundary_cli(cli: Cli) -> Cli:
    """Terrain base plus boundary segment SEG-01."""
    return seeded_cli(cli, seed_boundary)


@pytest.fixture()
def park_cli(cli: Cli) -> Cli:
    """Terrain base plus park feature FEA-01."""
    return seeded_cli(cli, seed_park)


@pytest.fixture()
def dog_cli(cli: Cli) -> Cli:
    """The K9 cast plus training dog K9-01 (k9_support)."""
    from k9_support import seed_dog

    return seeded_cli(cli, seed_dog)


@pytest.fixture()
def deployable_cli(cli: Cli) -> Cli:
    """The K9 cast plus an operational dog (k9_support)."""
    from k9_support import seed_deployable

    return seeded_cli(cli, seed_deployable)


@pytest.fixture()
def forecast_cli(cli: Cli) -> Cli:
    """Two members and forecast region FR-01 (test_forecast_bulletins)."""
    from test_forecast_bulletins import seed_forecast

    return seeded_cli(cli, seed_forecast)


@pytest.fixture()
def kids_cli(cli: Cli) -> Cli:
    """The kids club base (kids_support)."""
    from kids_support import seed_kids_base

    return seeded_cli(cli, seed_kids_base)


def fleet(cli: Cli) -> Cli:
    """The fleet workshop base yard (fleet_support)."""
    from fleet_support import seed_fleet_base

    seed_fleet_base(cli)
    return cli
