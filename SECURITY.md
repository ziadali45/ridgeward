# Security

## Data held

The Ridgeward database holds patrol member contact details, shift
rosters, incident records (which may describe injured people), and an
audit trail. Treat the database file and its backups as sensitive
operational records.

## File permissions

The database and every backup are created with `0600` permissions
(readable and writable only by the owner). On filesystems that cannot
store POSIX modes this tightening is best-effort; keep the database on a
filesystem and account you control.

## Actor attribution, not authentication

Every mutation requires an actor (`--actor` or `RIDGEWARD_ACTOR`) and is
written to the audit trail with that actor. This is attribution for
after-the-fact review, not authentication: anyone who can run the tool
against the database can claim any actor name. Protect the database
file with operating-system accounts and permissions; do not expose it
on a shared drive to people who should not change patrol records.

## Input handling

- All SQL values are bound parameters; user text in search is escaped so
  LIKE wildcards match literally.
- Invalid input fails loudly with a typed error and exit code 2. Nothing
  is silently clamped, defaulted, or skipped.
- Restore validates a backup (SQLite integrity check and schema
  version) before replacing the live database, and refuses to overwrite
  without `--force`.

## Secrets

Ridgeward has no credentials of its own and reads no secret files. Do
not commit a database, backup, or `.env` file to version control; the
shipped `.gitignore` and the hygiene test guard against that.

## Reporting a vulnerability

Open a private security advisory on the project host, or contact the
maintainer listed in `pyproject.toml`. Please include the version
(`ridgeward --version`) and a reproduction.
