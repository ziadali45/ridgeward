"""Handlers for the avalanche rescue dog (K9) programme.

Declared as data through the shared handler factories; only the dog
detail, which composes certifications and the dog's other records
into one answer, stays explicit. Reports that surface work still
owed -- expiring certifications, dogs under their training target,
overdue vet care, unready operational dogs -- answer negative so
schedulers can alert on them.
"""

from __future__ import annotations

import argparse

from ridgeward import handlers_common as hc
from ridgeward import (
    k9_certifications,
    k9_common,
    k9_deployment_close,
    k9_deployment_create,
    k9_deployment_reports,
    k9_deployments,
    k9_dogs,
    k9_health,
    k9_readiness,
    k9_reports,
    k9_training,
    timeutil,
)
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_dog_add = hc.write(
    k9_dogs.create_dog,
    fields=("code name breed", ("born_on", "born_on"), "sex handler_code status", hc.NOTES),
)
cmd_dog_list = hc.read(
    k9_dogs.list_dogs,
    fields=("status handler_code", "search as_of"),
)
cmd_dog_status = hc.write(k9_dogs.change_dog_status, positional="code status", fields=("on_date",))
cmd_dog_update = hc.write(
    k9_dogs.update_dog,
    positional="code",
    fields=("name breed", "handler_code notes"),
)
cmd_cert_add = hc.write(
    k9_certifications.add_certification,
    fields=(
        ("dog_code", "dog"),
        "kind issued_on expires_on",
        ("assessor_code", "assessor"),
        hc.NOTES,
    ),
)
cmd_cert_list = hc.read(
    k9_certifications.list_certifications,
    fields=(("dog_code", "dog"), "kind as_of"),
)
cmd_cert_expiring = hc.read(
    k9_certifications.expiring_certifications,
    fields=("as_of within_days",),
    negative=hc.rows_negative,
)

cmd_training_add = hc.write(
    k9_training.add_training,
    fields=(
        ("dog_code", "dog"),
        "handler_code on_date kind duration_minutes result",
        hc.NOTES,
    ),
)
cmd_training_list = hc.read(
    k9_training.list_training,
    fields=(("dog_code", "dog"), "handler_code kind from_on to_on"),
)
cmd_training_weekly = hc.read(
    k9_training.weekly_training,
    fields=("as_of week_start target_minutes",),
    negative=lambda payload, _args: (
        isinstance(payload, list)
        and any(isinstance(row, dict) and not row.get("met") for row in payload)
    ),
)
cmd_deploy_add = hc.write(
    k9_deployment_create.create_deployment,
    fields=(
        "code",
        ("dog_code", "dog"),
        ("incident_code", "incident"),
        "deployed_at handler_code",
        hc.blank("substitute_reason"),
        "returned_at outcome area_searched_m2",
        hc.NOTES,
    ),
)
cmd_deploy_close = hc.write(
    k9_deployment_close.close_deployment,
    positional="code",
    fields=("returned_at outcome area_searched_m2",),
)
cmd_deploy_list = hc.read(
    k9_deployment_reports.list_deployments,
    fields=(
        ("dog_code", "dog"),
        ("incident_code", "incident"),
        "handler_code outcome open_only",
    ),
)
cmd_deploy_show = hc.read(k9_deployments.get_deployment, positional="code")
cmd_deploy_stats = hc.read(k9_deployment_reports.deployment_stats, fields=("from_on to_on",))

cmd_vet_add = hc.write(
    k9_health.add_vet_visit,
    fields=(
        ("dog_code", "dog"),
        "on_date kind",
        ("vet_name", "vet_name"),
        "next_due_on cleared",
        hc.NOTES,
    ),
)
cmd_vet_list = hc.read(k9_health.list_vet_visits, fields=(("dog_code", "dog"), "kind"))
cmd_vet_overdue = hc.read(k9_health.overdue_vet, fields=("as_of",), negative=hc.rows_negative)
cmd_weight_add = hc.write(
    k9_health.add_weight,
    fields=(("dog_code", "dog"), "on_date kg_x10", hc.NOTES),
)
cmd_weight_list = hc.read(k9_health.list_weights, positional="dog_code")
cmd_readiness = hc.read(
    k9_readiness.readiness,
    fields=("at rest_hours target_minutes dog_code",),
    negative=lambda payload, _args: (
        isinstance(payload, list)
        and any(
            isinstance(row, dict)
            and row.get("dog_status") == "operational"
            and not row.get("ready")
            for row in payload
        )
    ),
)
cmd_summary = hc.read(k9_reports.summary, fields=("as_of",), negative=hc.key_negative("problems"))
cmd_handler_workload = hc.read(k9_reports.handler_workload, fields=("as_of days",))


def cmd_dog_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    when = timeutil.parse_date(args.as_of, "as_of") if args.as_of else timeutil.today_utc()
    dog = k9_common.get_dog(store.conn, args.code, when)
    dog["certifications"] = k9_certifications.list_certifications(
        store.conn, dog_code=args.code, as_of=timeutil.format_date(when)
    )
    dog["avalanche_cert_valid"] = k9_common.cert_valid_on(store.conn, int(str(dog["id"])), when)
    dog["injury_blocked"] = k9_common.injury_blocked_on(store.conn, int(str(dog["id"])), when)
    due = k9_common.vet_due_on(store.conn, int(str(dog["id"])), when)
    dog["vet_due_on"] = timeutil.format_date(due) if due else None
    dog["vet_visits"] = k9_health.list_vet_visits(store.conn, dog_code=args.code)
    dog["weights"] = k9_health.list_weights(store.conn, args.code)
    dog["deployments"] = k9_deployment_reports.list_deployments(store.conn, dog_code=args.code)
    dog["training"] = k9_training.list_training(store.conn, dog_code=args.code)
    return dog, 0
