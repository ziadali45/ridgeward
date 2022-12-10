"""Handlers for fleet workshop commands.

Declared as data through the shared handler factories; problem
reports answer negative: a service-due list with anything overdue
or due soon, an availability report with a vehicle held back, and
a cost report is a plain account. The base register handlers stay
in handlers_ground beside grooming and radio.
"""

from __future__ import annotations

from ridgeward import fleet_common
from ridgeward import handlers_common as hc

cmd_vehicle_reading = hc.write(
    fleet_common.record_reading,
    positional=("code",),
    fields=("odometer_km engine_hours",),
)
