"""Wear, operator licences, and timed operator assignments."""

from __future__ import annotations

from conftest import Cli
from fleet_support import TODAY, leaf_error, leaf_ok, seed_fleet_base


def _wear(cli: Cli, remaining: str, position: str = "left") -> object:
    return leaf_ok(cli, "wear-add", vehicle="CAT-01", component="track",
                   position=position, remaining_tenths_mm=remaining,
                   limit_tenths_mm="100", measured_on=TODAY)


def test_wear_state_derives_from_limit(cli: Cli) -> None:
    seed_fleet_base(cli)
    assert _wear(cli, "150")["state"] == "ok"
    worn = _wear(cli, "120", position="right")
    assert (worn["state"], worn["margin_tenths_mm"]) == ("worn", 20)
    critical = _wear(cli, "100", position="centre")
    assert (critical["state"], critical["margin_tenths_mm"]) == ("critical", 0)


def test_wear_latest_only_speaks_for_the_machine(cli: Cli) -> None:
    seed_fleet_base(cli)
    _wear(cli, "90")
    _wear(cli, "180")
    latest = leaf_ok(cli, "wear-list", vehicle="CAT-01", latest_only=True)
    assert [(row["remaining_tenths_mm"], row["state"]) for row in latest] == [(180, "ok")]
    history = leaf_ok(cli, "wear-list", vehicle="CAT-01", state="critical")
    assert [row["remaining_tenths_mm"] for row in history] == [90]


def test_wear_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(cli, "vehicle_not_found", "wear-add", vehicle="NOPE-01",
               component="tyre", position="front_left",
               remaining_tenths_mm="50", limit_tenths_mm="16")
