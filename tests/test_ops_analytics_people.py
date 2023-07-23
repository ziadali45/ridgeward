"""Operations analytics: members, shifts, training, schedule."""

import ops_support as seed
from conftest import Cli, answer


def _cert(cli: Cli, member_id: int, kind: str, expires: str) -> int:
    return seed.put(
        cli,
        "certifications",
        member_id=member_id,
        kind=kind,
        issued_on="2025-01-01",
        expires_on=expires,
    )


def test_cert_expiry_forecast_sole_holder(cli: Cli) -> None:
    first = seed.member(cli, "M-01")
    second = seed.member(cli, "M-02", role="patroller")
    third = seed.member(cli, "M-03", role="medic")
    fourth = seed.member(cli, "M-04", role="patroller")
    _cert(cli, first, "patrol", "2026-02-10")
    _cert(cli, second, "patrol", "2027-01-01")
    _cert(cli, third, "first_aid", "2026-01-15")
    _cert(cli, fourth, "avalanche_level_1", "2026-02-20")
    report = answer(cli, 1, "ops", "cert-expiry-forecast", "--as-of", "2026-02-01")
    assert isinstance(report, dict)
    assert report["kinds"] == [
        {
            "kind": "avalanche_level_1",
            "holders": 1,
            "valid_holders": 1,
            "expiring": 1,
            "expired": 0,
            "sole_holder_risk": True,
        },
        {
            "kind": "first_aid",
            "holders": 1,
            "valid_holders": 0,
            "expiring": 1,
            "expired": 1,
            "sole_holder_risk": True,
        },
        {
            "kind": "patrol",
            "holders": 2,
            "valid_holders": 2,
            "expiring": 1,
            "expired": 0,
            "sole_holder_risk": False,
        },
    ]
    assert [e["member_code"] for e in report["expiring"]] == ["M-03", "M-01", "M-04"]
    assert report["expiring"][0]["days_until_expiry"] == -17
    assert report["attention"] == 3
