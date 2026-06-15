# Security

## Data held

The Ridgeward database holds patrol member contact details, shift
rosters, incident and patient care records, avalanche control material
stock levels, pay rates, and an audit trail. Patient records are coded
(age band, triage, clinical picture) with no names or identity
documents, but treat them as sensitive medical records all the same. Treat the database file and its backups as sensitive
operational records.

## File permissions

The database, every backup, and every export file are created with
`0600` permissions (readable and writable only by the owner); an
export over an existing file tightens it to `0600` before the
contents land. On filesystems that cannot
store POSIX modes this tightening is best-effort; keep the database on a
filesystem and account you control.

## Authentication and authorization

Mutations require an authenticated actor, fail closed:

- `ridgeward auth bootstrap` creates the first admin credential.
  Before bootstrap, every mutation except bootstrap itself is
  refused; after it, bootstrap is closed permanently.
- The actor name comes from `--actor` or `RIDGEWARD_ACTOR`; the
  secret comes only from `RIDGEWARD_ACTOR_SECRET` or an interactive
  prompt — never an argument, so it stays out of argv, shell
  history, and logs. New secrets use `RIDGEWARD_ACTOR_SECRET_NEW`.
- Secrets are stored as salted PBKDF2-HMAC-SHA256 hashes (600,000
  iterations, per-credential salt and iteration count). The secret
  itself is never stored, rendered, logged, or audited.
- Roles: `viewer` may not mutate, `operator` may run domain
  mutations, `admin` may also add, disable, enable, and rotate
  credentials. The last enabled admin cannot be disabled.
  Enforcement sits at the write-transaction boundary, and the audit
  actor must match the authenticated actor.
- **Read trust model (explicit decision).** Reads are unauthenticated
  by design: Ridgeward is a single-operator local tool, and the
  database file is the trust boundary. Anyone who can open the file
  can read every record in it, including patient and pay records;
  anyone who can write the file can bypass the CLI entirely.
  Authentication governs mutations through the tool, not the disk.
  Export and backup are reads under the same boundary: they need
  no credential and create `0600` copies of the same records, so
  anyone who can run the tool as the database owner can copy the
  data out -- which is why the operating-system account, not the
  actor secret, is the read boundary.
  Protect the file with operating-system accounts and permissions
  (the tool creates it `0600`), keep it off shared drives, and treat
  backups the same way. This boundary is pinned by
  `tests/test_auth.py::test_reads_are_open_local_trust_model` so it
  cannot drift silently; if multi-user read access is ever needed,
  it requires a server in front of the file, not a CLI flag.

## Input handling

- All SQL values are bound parameters; user text in search is escaped so
  LIKE wildcards match literally.
- Invalid input fails loudly with a typed error and exit code 2. Nothing
  is silently clamped, defaulted, or skipped.
- Restore validates a backup (SQLite integrity check and schema
  version) before replacing the live database, and refuses to overwrite
  without `--force`.

## Secrets

Actor secrets are read only from the environment variables above;
Ridgeward reads no secret files.
Structured logs carry event names and small operational fields only —
never patient details, contact details, or database contents — but log
files still reveal operational tempo, so handle them accordingly. Do
not commit a database, backup, or `.env` file to version control; the
shipped `.gitignore` and the hygiene test guard against that.

External error tracking is opt-in via `RIDGEWARD_SENTRY_DSN`. Only
unexpected internal failures are reported to Sentry, with the
exception type, leaf command, and release; automatic collection of
user info, stack-frame variables, and database query data is disabled
and event payloads are scrubbed before sending, so record contents
never leave the machine through this path. Typed refusals stay local
in the error journal.


## CI supply-chain checks

Every push runs `pip-audit` against the locked dependency set and a
`git grep` secret scan; both gates fail the pipeline on a hit so
vulnerable or leaked material cannot land on main unnoticed.

## Reporting a vulnerability

Open a private security advisory on the project host, or contact the
maintainer listed in `pyproject.toml`. Please include the version
(`ridgeward --version`) and a reproduction.
