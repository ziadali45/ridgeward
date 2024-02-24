"""Lodge, banquet, and loyalty register importer declarations.

The earned-status gates are stated with the export tuples in
``export_fields``: a property imports open, a room dirty, a space
closed, and every other register active, because ready, occupied,
open, suspended, closed, retired, and cancelled are earned or
audited states import must not fabricate. No reservation, booking,
or loyalty point travels with these registers.
"""

from __future__ import annotations

from collections.abc import Callable

from ridgeward import (
    banquet_coordinators,
    banquet_packages,
    banquet_spaces,
    lodge_catalog,
    lodge_rooms,
    lodge_seasons,
    loyalty_campaigns,
    loyalty_members,
    loyalty_rewards,
    loyalty_tiers,
)
from ridgeward import export_fields as ef
from ridgeward.transfer_fields import _earned_gate, _Importer, _Record, _register_importer


def _gated(
    fields: tuple[str, ...],
    label: str,
    create: Callable[..., _Record],
    spec: str,
    allowed: str,
) -> _Importer:
    """One register importer behind its single earned-status gate."""
    code = f"{label.replace(' ', '_')}_status_not_importable"
    return _register_importer(
        fields,
        label,
        create,
        spec,
        gate=_earned_gate(label, (allowed,), code, f"{allowed} {label}s"),
    )


ROUND12_IMPORTERS: dict[str, _Importer] = {
    "lodgeproperties": _gated(
        ef.LODGE_PROPERTY_FIELDS,
        "lodge property",
        lodge_catalog.create_property,
        "code name kind notes",
        "open",
    ),
    "lodgeroomtypes": _gated(
        ef.LODGE_ROOM_TYPE_FIELDS,
        "lodge room type",
        lodge_catalog.create_room_type,
        "code property_code name capacity! base_rate_cents! bed_kind notes",
        "active",
    ),
    "lodgerooms": _gated(
        ef.LODGE_ROOM_FIELDS,
        "lodge room",
        lodge_rooms.create_room,
        "code property_code room_type_code floor! features* notes",
        "dirty",
    ),
    "lodgeseasons": _register_importer(
        ef.LODGE_SEASON_FIELDS,
        "lodge rate season",
        lodge_seasons.create_season,
        "code room_type_code name starts_on ends_on multiplier_bps! notes",
    ),
    "banquetspaces": _gated(
        ef.BANQUET_SPACE_FIELDS,
        "banquet space",
        banquet_spaces.create_space,
        "code name kind seated_capacity! standing_capacity! theatre_capacity! "
        "cabaret_capacity! rental_cents! notes",
        "closed",
    ),
    "banquetpackages": _gated(
        ef.BANQUET_PACKAGE_FIELDS,
        "banquet package",
        banquet_packages.create_package,
        "code name kind per_head_cents! minimum_guests! inclusions* notes",
        "active",
    ),
    "banquetcoordinators": _gated(
        ef.BANQUET_COORDINATOR_FIELDS,
        "banquet coordinator",
        banquet_coordinators.create_coordinator,
        "code member_code specialties* notes",
        "active",
    ),
    "loyaltytiers": _gated(
        ef.LOYALTY_TIER_FIELDS,
        "loyalty tier",
        loyalty_tiers.create_tier,
        "code name threshold_points! earn_multiplier_bps! benefits* notes",
        "active",
    ),
    "loyaltymembers": _gated(
        ef.LOYALTY_MEMBER_FIELDS,
        "loyalty member",
        loyalty_members.create_member,
        "code name email pass_code? enrolled_on? notes",
        "active",
    ),
    "loyaltyrewards": _gated(
        ef.LOYALTY_REWARD_FIELDS,
        "loyalty reward",
        loyalty_rewards.create_reward,
        "code name kind points_cost! value_cents! min_tier_code? notes",
        "active",
    ),
    "loyaltycampaigns": _gated(
        ef.LOYALTY_CAMPAIGN_FIELDS,
        "loyalty campaign",
        loyalty_campaigns.create_campaign,
        "code name source_kind? multiplier_bps! starts_on ends_on notes",
        "active",
    ),
}
