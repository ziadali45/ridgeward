"""Daily inspections: items, severities, earned in-service gate."""

from __future__ import annotations

from conftest import Cli
from fleet_support import (
    TODAY,
    leaf_error,
    leaf_ok,
    record_items,
    seed_fleet_base,
    seed_inspection,
)


def test_inspection_opens_at_register_meters(cli: Cli) -> None:
    seed_fleet_base(cli)
    made = seed_inspection(cli)
    assert (made["status"], made["result"], made["items_recorded"]) == ("open", None, 0)
    assert (made["odometer_km"], made["engine_hours"]) == (12000, 2000)
    assert made["inspector_code"] == "M-01" and made["inspected_on"] == TODAY


def test_items_record_once_with_honest_severity(cli: Cli) -> None:
    seed_fleet_base(cli)
    seed_inspection(cli)
    first = leaf_ok(cli, "inspection-item-add", "INSP-01", item="lights", result="pass")
    assert (first["items_recorded"], first["items_remaining"]) == (1, 9)
    leaf_error(cli, "duplicate_inspection_item", "inspection-item-add", "INSP-01",
               item="lights", result="pass")
    leaf_error(cli, "severity_required", "inspection-item-add", "INSP-01",
               exit_code=2, item="brakes", result="fail")
    leaf_error(cli, "severity_not_allowed", "inspection-item-add", "INSP-01",
               exit_code=2, item="brakes", result="pass", severity="minor")
    failed = leaf_ok(cli, "inspection-item-add", "INSP-01", item="brakes",
                     result="fail", severity="major")
    assert (failed["items_failed"], failed["critical_defects"]) == (1, 0)


def test_inspection_refusals(cli: Cli) -> None:
    seed_fleet_base(cli)
    leaf_error(cli, "member_not_found", "inspection-add", "INSP-X",
               vehicle="CAT-01", inspector="NOPE-01", inspected_on=TODAY)
    leaf_error(cli, "inspection_not_found", "inspection-item-add", "INSP-NOPE",
               item="lights", result="pass")
