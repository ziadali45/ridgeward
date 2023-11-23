"""Lifecycles shared by more than one area's vocabulary.

A bookable space -- a banquet space, a lodge property, a spa
room, a terrain-park feature -- lives the same life everywhere:
open, closed, in maintenance, or retired. Maintenance returns
through ``closed`` so reopening is a deliberate move (for a spa
pool it also re-earns the water check), and retiring is
terminal. The areas alias these names in their own vocabulary
modules so call sites keep reading the area's word for it.
"""

from __future__ import annotations

FACILITY_STATUSES = ("open", "closed", "maintenance", "retired")
FACILITY_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "open": ("closed", "maintenance", "retired"),
    "closed": ("open", "maintenance", "retired"),
    "maintenance": ("closed", "retired"),
    "retired": (),
}
