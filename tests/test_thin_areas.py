"""Targeted tests for the thinnest-coverage areas.

Safety campaigns/signs, patient listing/status, import payload parsing,
and every export kind, asserted on exact values and error codes.
"""

from pathlib import Path

import pytest

from conftest import TEST_SECRET, Cli, flags
from ridgeward import (
    auth,
    exports,
    exports_render,
    incidents,
    patients,
    safety,
    safety_signs,
    transfer,
    zones,
)
from ridgeward.errors import RidgewardError
from ridgeward.store import Store


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    opened = Store(tmp_path / "thin.db").open(create=True)
    auth.bootstrap(opened, "dispatch", TEST_SECRET)
    yield opened
    opened.close()


def _campaign(store: Store, code: str = "C-01", theme: str = "speed") -> dict[str, object]:
    return safety.create_campaign(
        store,
        "dispatch",
        code=code,
        name=f"Campaign {code}",
        theme=theme,
        starts_on="2026-12-01",
        ends_on="2027-03-31",
    )


def test_campaign_lifecycle_and_closed_refusal(store: Store) -> None:
    campaign = _campaign(store)
    assert campaign["status"] == "planned"
    with pytest.raises(RidgewardError) as same:
        safety.set_campaign_status(store, "dispatch", "C-01", "planned")
    assert same.value.code == "no_changes"
    assert safety.set_campaign_status(store, "dispatch", "C-01", "active")["status"] == "active"
    assert safety.set_campaign_status(store, "dispatch", "C-01", "completed")["status"] == (
        "completed"
    )
    with pytest.raises(RidgewardError) as closed:
        safety.set_campaign_status(store, "dispatch", "C-01", "active")
    assert closed.value.code == "campaign_closed"
    assert closed.value.exit_code == 1


def test_campaign_window_and_filters(store: Store) -> None:
    with pytest.raises(RidgewardError) as window:
        safety.create_campaign(
            store,
            "dispatch",
            code="C-09",
            name="Backwards",
            theme="helmet",
            starts_on="2027-02-01",
            ends_on="2027-01-01",
        )
    assert window.value.code == "campaign_window_invalid"
    _campaign(store, "C-01", "speed")
    _campaign(store, "C-02", "helmet")
    safety.set_campaign_status(store, "dispatch", "C-02", "active")
    assert [row["code"] for row in safety.list_campaigns(store.conn)] == ["C-01", "C-02"]
    assert [row["code"] for row in safety.list_campaigns(store.conn, status="active")] == ["C-02"]
    assert [row["code"] for row in safety.list_campaigns(store.conn, theme="speed")] == ["C-01"]
    with pytest.raises(RidgewardError) as bad_filter:
        safety.list_campaigns(store.conn, status="running")
    assert bad_filter.value.code == "invalid_choice"


def test_sign_creation_rules_and_filters(store: Store) -> None:
    zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
    _campaign(store)
    sign = safety_signs.create_sign(
        store,
        "dispatch",
        code="S-01",
        zone_code="T-01",
        kind="warning",
        message="Thin ice",
        campaign_code="C-01",
        installed_on="2026-12-01",
        inspection_interval_days=30,
    )
    assert sign["next_due_on"] == "2026-12-31"
    assert sign["campaign_code"] == "C-01"
    with pytest.raises(RidgewardError) as future:
        safety_signs.create_sign(
            store,
            "dispatch",
            code="S-02",
            zone_code="T-01",
            kind="closure",
            message="Closed",
            installed_on="2999-01-01",
        )
    assert future.value.code == "date_in_future"
    with pytest.raises(RidgewardError) as interval:
        safety_signs.create_sign(
            store,
            "dispatch",
            code="S-03",
            zone_code="T-01",
            kind="closure",
            message="Closed",
            inspection_interval_days=3,
        )
    assert interval.value.code == "out_of_range"
    listed = safety_signs.list_signs(store.conn, zone_code="T-01")
    assert [row["code"] for row in listed] == ["S-01"]
    assert safety_signs.list_signs(store.conn, kind="closure") == []
    in_place = safety_signs.list_signs(store.conn, status="in_place")
    assert [row["code"] for row in in_place] == ["S-01"]


def _incident(store: Store, code: str = "I-01", patient_count: int = 3) -> dict[str, object]:
    zones.create_zone(store, "dispatch", code="T-01", name="North", kind="trail")
    return incidents.report_incident(
        store,
        "dispatch",
        code=code,
        zone_code="T-01",
        title="Fall on ice",
        severity="moderate",
        mechanism="fall",
        patient_count=patient_count,
    )


def test_patient_listing_filters_and_triage_only_update(store: Store) -> None:
    _incident(store)
    patients.create_patient(
        store, "dispatch", code="P-01", incident_code="I-01", triage="delayed", age_band="adult"
    )
    patients.create_patient(
        store, "dispatch", code="P-02", incident_code="I-01", triage="immediate"
    )
    assert [row["code"] for row in patients.list_patients(store.conn)] == ["P-01", "P-02"]
    assert [row["code"] for row in patients.list_patients(store.conn, triage="delayed")] == ["P-01"]
    assert [row["code"] for row in patients.list_patients(store.conn, incident_code="I-01")] == [
        "P-01",
        "P-02",
    ]
    assert patients.list_patients(store.conn, status="released") == []
    updated = patients.set_patient_status(store, "dispatch", "P-01", "under_care", triage="minimal")
    assert updated["triage"] == "minimal"
    assert updated["status"] == "under_care"
    with pytest.raises(RidgewardError) as no_change:
        patients.set_patient_status(store, "dispatch", "P-01", "under_care", triage="minimal")
    assert no_change.value.code == "no_changes"
    summary = patients.patient_summary(store.conn)
    assert summary["by_status"] == {"under_care": 2}
    assert summary["under_care"] == 2


def test_import_payload_shapes_fail_with_exact_codes() -> None:
    cases = [
        ("not json", "zones", "json", "invalid_json"),
        ('{"kind": "members", "records": []}', "zones", "json", "kind_mismatch"),
        ('{"records": {"a": 1}}', "zones", "json", "invalid_import_shape"),
        ("[1, 2]", "zones", "json", "invalid_import_shape"),
        ("", "zones", "csv", "invalid_csv"),
        ("a,b\n1,2,3\n", "zones", "csv", "invalid_csv"),
        ("[]", "zones", "yaml", "invalid_choice"),
        ("[]", "spaceships", "json", "invalid_choice"),
    ]
    for text, kind, fmt, expected in cases:
        with pytest.raises(RidgewardError) as excinfo:
            transfer.parse_import_payload(text, kind, fmt)
        assert excinfo.value.code == expected, (text, kind, fmt)
        assert excinfo.value.exit_code == 2
    assert transfer.parse_import_payload('[{"code": "T-01"}]', "zones", "json") == [
        {"code": "T-01"}
    ]
    assert transfer.parse_import_payload("code,name\nT-01,North\n", "zones", "csv") == [
        {"code": "T-01", "name": "North"}
    ]


def test_import_field_type_refusals(store: Store) -> None:
    records = [
        {"code": "T-01", "name": 42, "kind": "trail"},
        {"code": "T-02", "name": "South", "kind": "trail", "elevation_m": "high"},
        {"code": "T-03", "name": "East", "kind": "trail", "elevation_m": True},
    ]
    result = transfer.import_records(store, "dispatch", "zones", records)
    assert result["imported_count"] == 0
    assert result["failed_count"] == 3
    assert zones.list_zones(store.conn) == []


def test_every_export_kind_answers_on_empty_database(store: Store) -> None:
    for kind in exports.EXPORT_KINDS:
        assert exports_render.export_records(store.conn, kind) == [], kind
        payload = exports_render.export_json(store.conn, kind)
        assert f'"kind": "{kind}"' in payload
    with pytest.raises(RidgewardError) as empty_csv:
        exports_render.export_csv(store.conn, "zones")
    assert empty_csv.value.code == "empty_export"
    with pytest.raises(RidgewardError) as bad_kind:
        exports_render.export_records(store.conn, "spaceships")
    assert bad_kind.value.code == "invalid_choice"


def test_field_list_and_show_commands(zone_cli: Cli) -> None:
    zone_cli.ok("weather", "station-add", "W-01", "--name", "Summit", "--zone", "T-01")
    assert zone_cli.ok("weather", "station-list")[0]["code"] == "W-01"
    assert zone_cli.ok("weather", "station-show", "W-01")["name"] == "Summit"
    code, payload, _ = zone_cli.json("weather", "reading-list")
    assert code == 0 and payload == []
    zone_cli.ok(
        "snowpack",
        "pit-add",
        "PIT-01",
        *flags(
            zone="T-01",
            aspect="north",
            slope_degrees="32",
            total_depth_cm="120",
            at="2026-12-20T09:00:00",
        ),
    )
    assert zone_cli.ok("snowpack", "pit-list")[0]["code"] == "PIT-01"
    assert zone_cli.ok("snowpack", "pit-show", "PIT-01")["total_depth_cm"] == 120
    assert zone_cli.ok("snowpack", "layer-list", "--pit", "PIT-01") == []
    assert zone_cli.ok("snowpack", "test-list", "--pit", "PIT-01") == []
