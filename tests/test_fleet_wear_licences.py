"""Fleet wear limits, operator licences, and critical holds."""

from conftest import Cli
from fleet_support import (
    TODAY,
    answer,
    ok,
    record_items,
    refusals,
    seed_inspection,
    seed_licence,
)


def _wear(fleet: Cli, remaining: str, position: str = "left") -> object:
    return ok(
        fleet,
        "wear-add",
        vehicle="CAT-01",
        component="track",
        position=position,
        remaining_tenths_mm=remaining,
        limit_tenths_mm="100",
        measured_on=TODAY,
    )


def test_wear_state_derives_from_limit(fleet: Cli) -> None:
    assert _wear(fleet, "150")["state"] == "ok"
    worn = _wear(fleet, "120", position="right")
    assert (worn["state"], worn["margin_tenths_mm"]) == ("worn", 20)
    critical = _wear(fleet, "100", position="centre")
    assert (critical["state"], critical["margin_tenths_mm"]) == ("critical", 0)


def test_wear_latest_only_speaks_for_the_machine(fleet: Cli) -> None:
    _wear(fleet, "90")
    _wear(fleet, "180")
    latest = ok(fleet, "wear-list", vehicle="CAT-01", latest_only=True)
    assert [(row["remaining_tenths_mm"], row["state"]) for row in latest] == [(180, "ok")]
    history = ok(fleet, "wear-list", vehicle="CAT-01", state="critical")
    assert [row["remaining_tenths_mm"] for row in history] == [90]


def test_wear_refusals(fleet: Cli) -> None:
    refusals(
        fleet,
        (
            (
                "vehicle_not_found",
                "wear-add",
                None,
                {
                    "vehicle": "NOPE-01",
                    "component": "tyre",
                    "position": "front_left",
                    "remaining_tenths_mm": "50",
                    "limit_tenths_mm": "16",
                },
            ),
        ),
    )


def test_licence_register_and_duplicate_window(fleet: Cli) -> None:

    made = seed_licence(fleet)
    assert (made["member_code"], made["vehicle_kind"], made["status"]) == (
        "M-01",
        "snowcat",
        "active",
    )
    refusals(
        fleet,
        (
            (
                "duplicate_licence",
                "licence-add",
                "LIC-02",
                {
                    "member": "M-01",
                    "vehicle_kind": "snowcat",
                    "licence_number": "CAT-2026-002",
                    "issued_on": "2026-01-01",
                    "expires_on": "2028-01-01",
                },
            ),
        ),
    )
    sled = seed_licence(fleet, "LIC-SLED", vehicle_kind="snowmobile", licence_number="SM-001")
    assert sled["vehicle_kind"] == "snowmobile"
    rows = ok(fleet, "licence-list", member="M-01")
    assert [row["code"] for row in rows] == ["LIC-01", "LIC-SLED"]


def test_licence_refusals(fleet: Cli) -> None:
    refusals(
        fleet,
        (
            (
                "licence_window_backwards",
                "licence-add",
                "LIC-X",
                {
                    "member": "M-01",
                    "vehicle_kind": "truck",
                    "licence_number": "T-1",
                    "issued_on": "2026-01-01",
                    "expires_on": "2026-01-01",
                },
            ),
            (
                "member_not_found",
                "licence-add",
                "LIC-Y",
                {
                    "member": "NOPE-01",
                    "vehicle_kind": "truck",
                    "licence_number": "T-2",
                    "issued_on": "2025-01-01",
                    "expires_on": "2027-01-01",
                },
            ),
        ),
    )


def test_wear_and_availability_critical_hold(fleet: Cli) -> None:
    seed_inspection(fleet)
    record_items(fleet)
    ok(fleet, "inspection-complete", "INSP-01")
    seed_inspection(fleet, "INSP-SM", vehicle="SM-01")
    record_items(fleet, "INSP-SM")
    ok(fleet, "inspection-complete", "INSP-SM")
    assert answer(fleet, 0, "availability")["held_count"] == 0
    worn = ok(
        fleet,
        "wear-add",
        vehicle="SM-01",
        component="tyre",
        position="front_left",
        remaining_tenths_mm="16",
        limit_tenths_mm="16",
        measured_on=TODAY,
    )
    assert worn["state"] == "critical" and worn["margin_tenths_mm"] == 0
    report = answer(fleet, 1, "availability", kind="snowmobile")
    sled = report["vehicles"][0]
    assert sled["holds"] == ["wear_critical"]
    assert sled["critical_wear"] == ["tyre:front_left"]
