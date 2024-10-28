"""The command-group registry: every parser group, in order.

``cli`` owns the entry point and exit-code contract; this
module owns which command groups exist and the order their
parsers attach, so adding a group is one import and one row
here instead of surgery in the entry point.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable

from ridgeward import (
    parser_asset,
    parser_auth,
    parser_banquet,
    parser_command,
    parser_commerce,
    parser_core,
    parser_debrief,
    parser_dining,
    parser_events,
    parser_facilities,
    parser_field,
    parser_forecast,
    parser_guest,
    parser_heli,
    parser_k9,
    parser_kids,
    parser_lodge,
    parser_loyalty,
    parser_mountain,
    parser_ops,
    parser_ops_analytics,
    parser_parking,
    parser_patient,
    parser_patrol,
    parser_people,
    parser_permit,
    parser_radio_billing,
    parser_reports,
    parser_response,
    parser_retail,
    parser_schedule,
    parser_school,
    parser_search,
    parser_snowmaking,
    parser_spa,
    parser_terrain,
    parser_ticketing,
    parser_tour,
    parser_training,
    parser_weather,
    parser_wellness,
)

ADDERS: tuple[Callable[[argparse._SubParsersAction[argparse.ArgumentParser]], None], ...] = (
    parser_core.add_core_commands,
    parser_patrol.add_member_commands,
    parser_patrol.add_zone_commands,
    parser_patrol.add_shift_commands,
    parser_ops.add_incident_commands,
    parser_ops.add_equipment_commands,
    parser_ops.add_condition_commands,
    parser_reports.add_report_commands,
    parser_response.add_team_commands,
    parser_response.add_dispatch_commands,
    parser_response.add_mutual_aid_commands,
    parser_patient.add_patient_commands,
    parser_mountain.add_avalanche_commands,
    parser_mountain.add_lift_commands,
    parser_search.add_search_commands,
    parser_training.add_training_commands,
    parser_training.add_roster_commands,
    parser_weather.add_weather_commands,
    parser_weather.add_snowpack_commands,
    parser_field.add_fleet_commands,
    parser_field.add_grooming_commands,
    parser_radio_billing.add_radio_commands,
    parser_radio_billing.add_billing_commands,
    parser_people.add_volunteer_commands,
    parser_people.add_safety_commands,
    parser_command.add_command_commands,
    parser_heli.add_heli_commands,
    parser_permit.add_permit_commands,
    parser_forecast.add_forecast_commands,
    parser_schedule.add_schedule_commands,
    parser_asset.add_asset_commands,
    parser_terrain.add_terrain_commands,
    parser_debrief.add_debrief_commands,
    parser_wellness.add_wellness_commands,
    parser_snowmaking.add_snowmaking_commands,
    parser_facilities.add_facility_commands,
    parser_k9.add_k9_commands,
    parser_auth.add_auth_commands,
    parser_ticketing.add_ticketing_commands,
    parser_school.add_school_commands,
    parser_events.add_event_commands,
    parser_guest.add_guest_commands,
    parser_dining.add_dining_commands,
    parser_parking.add_parking_commands,
    parser_retail.add_retail_commands,
    parser_tour.add_tour_commands,
    parser_kids.add_kids_commands,
    parser_spa.add_spa_commands,
    parser_lodge.add_lodge_commands,
    parser_banquet.add_banquet_commands,
    parser_loyalty.add_loyalty_commands,
    parser_commerce.add_commerce_commands,
    parser_ops_analytics.add_ops_analytics_commands,
)


def add_all_commands(
    sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    """Attach every command group to the top-level subparsers."""
    for adder in ADDERS:
        adder(sub)
