"""Shared record builders for the requirement and asset import tests.

Both import suites round-trip the same export shapes, so the record
factories and the import runner live here once instead of being copied
into each file.
"""

from __future__ import annotations

import json
from pathlib import Path

from conftest import Cli


def write_records(tmp_path: Path, name: str, records: object) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


def other_cli(cli: Cli, tmp_path: Path) -> Cli:
    other = Cli(tmp_path / "other.db", cli.capsys)
    assert other.run("init")[0] == 0
    return other


def requirement_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "code": "R-01",
        "zone_code": "T-01",
        "role": "patroller",
        "min_count": 2,
        "weekdays": "mon,wed,fri",
        "starts_on": None,
        "ends_on": None,
        "start_time": "07:30",
        "end_time": "15:30",
        "priority": "high",
        "status": "active",
        "notes": "Weekday cover",
    }
    record.update(overrides)
    return record


def asset_record(**overrides: object) -> dict[str, object]:
    record: dict[str, object] = {
        "code": "A-01",
        "name": "Summit AED",
        "kind": "aed",
        "manufacturer": "CardioPeak",
        "model": "CP-9",
        "serial_number": "SN-A-01",
        "acquired_on": "2025-01-15",
        "purchase_cost_cents": 120000,
        "salvage_cents": 20000,
        "useful_life_months": 60,
        "depreciation_method": "straight_line",
        "warranty_months": 24,
        "equipment_code": None,
        "zone_code": "T-01",
        "status": "in_service",
        "notes": "Summit cache",
    }
    record.update(overrides)
    return record


def radio_record() -> dict[str, object]:
    return asset_record(
        code="A-02",
        name="Base radio",
        kind="radio",
        manufacturer="Waveform",
        model="W-7",
        serial_number="SN-RADIO-7",
        acquired_on="2025-09-01",
        purchase_cost_cents=60000,
        salvage_cents=0,
        useful_life_months=36,
        depreciation_method="declining_balance",
        warranty_months=12,
        zone_code=None,
        notes="",
    )


def import_records(cli: Cli, kind: str, path: Path, *, expected: int = 0) -> dict[str, object]:
    code, payload, err = cli.json("import", kind, str(path))
    assert code == expected, f"import {kind}: expected {expected}, got {code}: {err}"
    assert isinstance(payload, dict), err
    return payload
