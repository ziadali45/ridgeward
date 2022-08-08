# Security

## Data held

The Ridgeward database holds patrol member contact details, shift
rosters, incident and patient care records, avalanche control material
stock levels, pay rates, and an audit trail. Patient records are coded
(age band, triage, clinical picture) with no names or identity
documents, but treat them as sensitive medical records all the same. Treat the database file and its backups as sensitive
operational records.

## File permissions

The database and every backup are created with `0600` permissions
(readable and writable only by the owner). On filesystems that cannot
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
- Reads stay open to anyone who can open the database file. File
  permissions remain the boundary for reads: protect the database
  file with operating-system accounts and permissions, and do not
  expose it on a shared drive to people who should not see patrol
  records. Anyone who can write the file directly can bypass the
  CLI entirely — authentication governs the tool, not the disk.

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

## Reporting a vulnerability

Open a private security advisory on the project host, or contact the
maintainer listed in `pyproject.toml`. Please include the version
(`ridgeward --version`) and a reproduction.
