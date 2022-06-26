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
from ridgeward import k9_common, k9_dogs, timeutil
from ridgeward.config import Settings
from ridgeward.store import Store

cmd_dog_add = hc.write(
    k9_dogs.create_dog,
    fields=(
        "code name breed",
        ("born_on", "born_on"),
        "sex",
        "handler_code",
        "status",
        hc.NOTES,
    ),
)
cmd_dog_list = hc.read(
    k9_dogs.list_dogs,
    fields=("status", "handler_code", "search as_of"),
)
cmd_dog_status = hc.write(
    k9_dogs.change_dog_status, positional=("code", "status"), fields=("on_date",)
)
cmd_dog_update = hc.write(
    k9_dogs.update_dog,
    positional=("code",),
    fields=("name breed", "handler_code", "notes"),
)
cmd_cert_add = hc.write(
    k9_dogs.add_certification,
    fields=(
        ("dog_code", "dog"),
        "kind issued_on expires_on",
        ("assessor_code", "assessor"),
        hc.NOTES,
    ),
)
cmd_cert_list = hc.read(
    k9_dogs.list_certifications,
    fields=(("dog_code", "dog"), "kind as_of"),
)
cmd_cert_expiring = hc.read(
    k9_dogs.expiring_certifications,
    fields=("as_of within_days",),
    negative=hc.rows_negative,
)


def cmd_dog_show(store: Store, settings: Settings, args: argparse.Namespace) -> hc.Result:
    when = timeutil.parse_date(args.as_of, "as_of") if args.as_of else timeutil.today_utc()
    dog = k9_common.get_dog(store.conn, args.code, when)
    dog["certifications"] = k9_dogs.list_certifications(
        store.conn, dog_code=args.code, as_of=timeutil.format_date(when)
    )
    dog["avalanche_cert_valid"] = k9_common.cert_valid_on(store.conn, int(str(dog["id"])), when)
    dog["injury_blocked"] = k9_common.injury_blocked_on(store.conn, int(str(dog["id"])), when)
    due = k9_common.vet_due_on(store.conn, int(str(dog["id"])), when)
    dog["vet_due_on"] = timeutil.format_date(due) if due else None
    return dog, 0
