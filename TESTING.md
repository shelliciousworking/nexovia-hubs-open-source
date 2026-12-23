# Testing

Run tests in a local development environment with disposable accounts and
synthetic content. Do not use production databases, real private uploads or
active credentials.

## Automated tests

Run the core suites from the repository root:

```powershell
py -m unittest -q security_tests privacy_tests school_tests image_ocr_tests vault_tests
```

For PostgreSQL import coverage, configure `PGHOST`, `PGPORT`, `PGUSER`,
`PGPASSWORD` and `PGDATABASE` for a disposable PostgreSQL 18 database, then run:

```powershell
py -m unittest -q ops.postgres_import_tests
```

The PostgreSQL tests use a temporary schema and roll back or remove their test
data. Never point them at a production database.

## Optional operational drills

These drills exercise disposable local services, not a live deployment:

```powershell
py -m ops.local_capacity --requests 80 --workers 4
py -m ops.recovery_drill --help
py -m ops.scan_drill --help
```

Read each command's help before running it. Recovery testing needs a disposable
PostgreSQL instance and local PostgreSQL tools. Scanner testing uses a harmless
fixture and does not measure real malware coverage.

## Manual checks before hosting

- Create a fresh local instance and verify sign-in, account recovery and logout.
- Create a private portfolio, share a public portfolio, and confirm private
  drafts and media are not visible to other accounts.
- Test team roles and permissions, including a denied action and access removal.
- Check supported uploads, file-size limits, content reporting and moderation.
- Exercise account data export and deletion with synthetic content.
- Check keyboard access, narrow-screen layout and browser-console errors.
- Rehearse restoring a backup in an isolated environment before relying on it.

Before exposing an instance to other people, its operator must independently
review authentication, privacy disclosures, moderation, backups, dependencies,
hosting configuration and applicable legal obligations.
