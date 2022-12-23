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


def test_licence_register_and_duplicate_window(cli: Cli) -> None:
    from fleet_support import seed_licence

    seed_fleet_base(cli)
    made = seed_licence(cli)
    assert (made["member_code"], made["vehicle_kind"], made["status"]) == ("M-01", "snowcat", "active")
    leaf_error(cli, "duplicate_licence", "licence-add", "LIC-02", member="M-01",
               vehicle_kind="snowcat", licence_number="CAT-2026-002",
               issued_on="2026-01-01", expires_on="2028-01-01")
    sled = seed_licence(cli, "LIC-SLED", vehicle_kind="snowmobile", licence_number="SM-001")
    assert sled["vehicle_kind"] == "snowmobile"
    rows = leaf_ok(cli, "licence-list", member="M-01")
    assert [row["code"] for row in rows] == ["LIC-01", "LIC-SLED"]


def test_licence_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(cli, "licence_window_backwards", "licence-add", "LIC-X", exit_code=2,
               member="M-01", vehicle_kind="truck", licence_number="T-1",
               issued_on="2026-01-01", expires_on="2026-01-01")
    leaf_error(cli, "member_not_found", "licence-add", "LIC-Y",
               member="NOPE-01", vehicle_kind="truck", licence_number="T-2",
               issued_on="2025-01-01", expires_on="2027-01-01")
