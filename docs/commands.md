# Command reference

Global flags come before the subcommand:

```
ridgeward [--db PATH] [--actor NAME] [--json] <command> ...
ridgeward --version
```

Mutations require `--actor` or `RIDGEWARD_ACTOR`. Exit codes: 0 success,
1 negative or partial answer, 2 unusable input or environment.

## Setup and overview

| Command | Purpose |
|---|---|
| `init` | Create or migrate the database |
| `dashboard` | Operational snapshot counts |
| `audit list [--entity E] [--limit N]` | Recent audit entries, newest first |

## Members and certifications

| Command | Purpose |
|---|---|
| `member add CODE --name N --role R [--status S] [--phone P] [--email E] [--joined-on D] [--notes T]` | Add a member |
| `member list [--status S] [--role R] [--search T] [--limit N]` | List members |
| `member show CODE` | One member with certifications |
| `member update CODE [--name N] [--role R] [--status S] [--phone P] [--email E] [--notes T]` | Update fields |
| `cert add --member CODE --kind K --issued-on D --expires-on D [--issuer I] [--cert-number N]` | Record a certification |
| `cert list [--member CODE]` | List certifications |

Roles: `patroller`, `medic`, `dispatcher`, `lead`, `candidate`.
Statuses: `active`, `leave`, `inactive`.
Certification kinds: `patrol`, `first_aid`, `advanced_medical`,
`avalanche_level_1`, `avalanche_level_2`, `rope_rescue`,
`lift_evacuation`, `dispatch`.

## Zones

| Command | Purpose |
|---|---|
| `zone add CODE --name N --kind K [--difficulty D] [--status S] [--elevation-m M] [--notes T]` | Add a zone |
| `zone list [--status S] [--kind K] [--search T]` | List zones |
| `zone show CODE` | One zone |
| `zone status CODE STATUS` | Set `open`, `hold`, or `closed` |

Kinds: `trail`, `lift`, `bowl`, `road`, `building`, `terrain_park`.
Difficulties: `green`, `blue`, `black`, `double_black`, `unrated`.

## Shifts

| Command | Purpose |
|---|---|
| `shift add CODE --zone Z --starts-at T --ends-at T [--min-staff N] [--notes T]` | Add a shift (max 16 hours) |
| `shift list [--zone Z] [--status S] [--from T] [--to T]` | List shifts |
| `shift show CODE` | One shift with its roster |
| `shift status CODE STATUS` | `planned`, `confirmed`, `completed`, `cancelled` |
| `shift assign SHIFT MEMBER --role R` | Assign, enforcing certification and overlap rules |
| `shift assignment-status SHIFT MEMBER STATUS` | `assigned`, `confirmed`, `declined`, `completed`, `no_show` |

Assignment roles and required certifications (valid on the shift date):
`lead` = patrol + first_aid, `patroller` = patrol,
`medic` = first_aid + advanced_medical, `dispatcher` = dispatch.

## Incidents

| Command | Purpose |
|---|---|
| `incident report CODE --title T --severity S [--reported-at T] [--zone Z] [--mechanism M] [--patient-count N] [--lead MEMBER] [--description T]` | Report an incident |
| `incident list [--status S] [--severity S] [--zone Z]` | List incidents |
| `incident show CODE` | One incident with its timeline |
| `incident advance CODE STATUS [--at T] [--note T]` | Move along the state machine |
| `incident lead CODE MEMBER` | Assign the lead |
| `incident note CODE TEXT` | Add a timeline note |

Severities: `minor`, `moderate`, `serious`, `critical`.
States: `reported -> dispatched -> on_scene -> transporting -> resolved`,
plus `cancelled` from any open state. Dispatch requires a lead.

## Equipment

| Command | Purpose |
|---|---|
| `equipment add CODE --name N --kind K [--zone Z] [--serial S] [--last-checked-on D]` | Add an item |
| `equipment list [--status S] [--kind K] [--zone Z]` | List items |
| `equipment show CODE` | One item with check history |
| `equipment check CODE pass\|fail [--checked-on D] [--checker MEMBER] [--note T]` | Record a check; `fail` exits 1 |
| `equipment retire CODE` | Retire from service |

Kinds: `toboggan`, `aed`, `oxygen`, `radio`, `splint_kit`,
`avalanche_kit`, `rope_kit`, `snowmobile`, `backboard`, `first_aid_kit`.

## Observations and closures

| Command | Purpose |
|---|---|
| `observation add --kind K --summary T --observer NAME [--observed-at T] [--zone Z] [--temperature-c N] [--wind-kph N] [--new-snow-cm N] [--danger-level 1-5]` | Record an observation |
| `observation list [--kind K] [--zone Z] [--limit N]` | List observations |
| `closure add --zone Z --reason R [--starts-at T] [--ends-at T] [--note T]` | Close a zone |
| `closure list [--zone Z] [--status S]` | List closures |
| `closure lift ID` | Lift a closure; reopens the zone if it was the last |

Avalanche observations require `--danger-level`. Closure reasons:
`avalanche_risk`, `weather`, `maintenance`, `incident`, `grooming`,
`competition`, `other`.

## Reports

| Command | Purpose | Exit 1 when |
|---|---|---|
| `report coverage --from T --to T` | Shifts below minimum staffing | gaps exist |
| `report certs [--within-days N] [--as-of D]` | Certifications expiring soon | any listed |
| `report expired-certs [--as-of D]` | Lapsed certifications without renewal | any listed |
| `report incidents [--from T] [--to T]` | Incident statistics | never |
| `report equipment [--within-days N] [--as-of D]` | Equipment checks due | any overdue |
| `report workload --from T --to T` | Member shift hours | never |
| `report zones` | Zone counts by status | never |

## Import, export, backup

| Command | Purpose |
|---|---|
| `export KIND [--format json\|csv] [--output FILE]` | Export `members`, `zones`, `equipment`, or `certifications` |
| `import KIND FILE [--format json\|csv]` | Import `members`, `zones`, or `equipment`; partial imports exit 1 and list failed rows |
| `backup DESTINATION [--force]` | Consistent database backup, 0600 |
| `restore SOURCE [--force]` | Validate and restore a backup |

Import records use the same field names as export. Unknown fields are
refused per row; valid rows still land.
