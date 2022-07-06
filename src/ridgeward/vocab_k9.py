"""Controlled vocabularies for the avalanche rescue dog (K9) programme.

A dog works with one named handler, earns certifications assessed by
someone other than that handler, trains every week, deploys to open
incidents, and stays under veterinary care. Operational status is
earned, never assumed: it requires a currently valid avalanche-search
certification, and retirement is terminal. These tuples are the only
values K9 records may carry; the domain modules import them directly.
"""

from __future__ import annotations

# Dog lifecycle. Training dogs are learning the job, operational dogs
# may deploy, resting dogs are stood down temporarily, and retired
# dogs are done for good: no transition leaves retirement.
DOG_STATUSES = ("training", "operational", "rest", "retired")
DOG_TRANSITIONS: dict[str, tuple[str, ...]] = {
    "training": ("operational", "rest", "retired"),
    "operational": ("training", "rest", "retired"),
    "rest": ("training", "operational", "retired"),
    "retired": (),
}
DOG_SEXES = ("female", "male")

# Certifications. Only avalanche_search gates operational status and
# deployment; the rest are recorded competence. The assessor must not
# be the dog's handler, so the pass is independent evidence.
CERT_KINDS = ("avalanche_search", "tracking", "obedience", "first_aid_k9")
OPERATIONAL_CERT_KIND = "avalanche_search"
# Default warning window for the expiring-certifications report.
CERT_EXPIRY_WARNING_DAYS = 30

# Training sessions and the weekly minutes target a working dog is
# expected to meet. Sessions are short, frequent, and varied.
TRAINING_KINDS = ("search", "obedience", "agility", "scent")
TRAINING_RESULTS = ("pass", "fail", "partial")
WEEKLY_TRAINING_TARGET_MINUTES = 180
MAX_TRAINING_MINUTES = 480

# Deployments to incidents. A deployment is open until the dog returns
# with an outcome; stood_down means the team was recalled before the
# search produced a find or a cleared area.
DEPLOYMENT_OUTCOMES = ("find", "no_find", "stood_down")
# Incident states a dog may still deploy to. Resolved or cancelled
# incidents have no live search left to join.
DEPLOYABLE_INCIDENT_STATUSES = ("reported", "dispatched", "on_scene", "transporting")

# Veterinary care. An injury visit blocks deployment until a later
# visit explicitly clears the dog; checkups carry the next due date
# the overdue report watches.
VET_KINDS = ("checkup", "vaccination", "injury")
# When a visit records no explicit next due date, the dog is due
# again a year after that visit.
VET_DEFAULT_INTERVAL_DAYS = 365
# Weight is stored in exact tenths of a kilogram, bounded to a
# plausible rescue-dog range so a misplaced decimal is refused.
MIN_WEIGHT_KG_X10 = 10
MAX_WEIGHT_KG_X10 = 900

# Readiness: a deployed dog rests at least this long after returning
# before it counts ready again.
DEFAULT_REST_HOURS = 12
