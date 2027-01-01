# Bangladesh synthetic development dataset

The default run adds 1,000 core patients, 300 upazila localities, 320 establishments, and 1,600 doctors. It prepares 6,000 open slots for demo booking and 6,000 separate open slots for core booking. Two extra historical core slots support two completed appointments, neutral consultation notes and active record grants. The verified flag makes fictional doctors eligible for portal discovery. Their names and registration IDs identify them as synthetic.

The fixture uses normalized English district names for exact-match filters and Bengali upazila labels from the National Portal. The default selection takes one locality from every district before adding more. Establishments use fictional names and site descriptions. Coordinates are omitted. The three specialty groups and their category mappings come from the baseline. Consultation fees are deferred because the current discovery and portal responses have no fee field. [National Portal district list](https://bangladesh.gov.bd/views/district-list/) and [National Portal upazila list](https://bangladesh.gov.bd/views/upazila-list/).

## Fresh local development database

Run the PowerShell commands from the repository root. On a database where you already ran the migrations and baseline seeder, skip the first and third commands.

```powershell
docker compose up -d --wait postgres
docker compose build migrate
docker compose run --rm --no-deps migrate
```

Review the plan without connecting to PostgreSQL.

```powershell
docker compose run --rm --no-deps migrate python -m aurore.bangladesh_seed
```

## Mark the local database explicitly

Run this only on the local Compose development PostgreSQL service. It writes a database comment tied to the cluster system identifier and database OID. A schema migration is unnecessary. The seeder checks the stored comment, the PostgreSQL address, and Alembic revision `0007` before opening its write phase. The operator who owns this development database provisions the marker once. Provision it again after creating a new development cluster or database. The database comment is reserved for this marker. If it already contains metadata, review it before replacing it.

```powershell
@'
SELECT format('COMMENT ON DATABASE %I IS %L', d.datname,
              format('aurore-bangladesh-seed-local-v1:%s:%s', c.system_identifier, d.oid))
FROM pg_catalog.pg_database d CROSS JOIN pg_catalog.pg_control_system() c
WHERE d.datname = current_database()
\gexec
'@ | docker compose exec -T postgres bash -c 'export PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB; exec psql -X -v ON_ERROR_STOP=1'
```

## Apply and validate

Choose a demo-only password of 12–128 characters. It is used for the four synthetic login accounts on their first insert. Reruns preserve existing account credentials and statuses.

```powershell
$env:AURORE_BD_PORTAL_PASSWORD = [System.Net.NetworkCredential]::new('', (Read-Host 'Synthetic portal password' -AsSecureString)).Password
try {
    docker compose run --rm --no-deps -e AURORE_BD_PORTAL_PASSWORD migrate python -m aurore.bangladesh_seed --apply
    if ($LASTEXITCODE -ne 0) { throw 'Bangladesh seeder failed' }
} finally {
    Remove-Item Env:AURORE_BD_PORTAL_PASSWORD
}

Get-Content -Raw docs/bangladesh-seed-validation.sql |
    docker compose exec -T postgres bash -c 'export PGUSER=$POSTGRES_USER PGDATABASE=$POSTGRES_DB; exec psql -X -v ON_ERROR_STOP=1'
```

Use `patient-0001@bangladesh.aurore.invalid`, `patient-0002@bangladesh.aurore.invalid`, `doctor-0001@bangladesh.aurore.invalid`, or `doctor-0002@bangladesh.aurore.invalid` at the existing portal login. Each numbered doctor has a grant from the matching patient and a completed synthetic visit. The other generated accounts are suspended. The demo assessment and booking surfaces continue to use the existing demo patient.

Optional flags are `--patients`, `--localities`, `--facilities`, `--doctors`, `--slots`, `--seed`, `--as-of YYYY-MM-DD`, and `--horizon-days`. The date defaults to today in Dhaka. Apply requires planned slots on both surfaces for every doctor within the next three days. For a small nationwide dataset, use `--patients 20 --localities 64 --facilities 64 --doctors 192 --slots 384`.

Repeat the same configuration and date to see zero inserted rows. Applying with a later reference date adds absent windows and preserves booked and historical slots. The validation SQL shows currently available inventory, so bookings and elapsed time will change its counts. The requested slot counts describe the plan for one run. Keep the seed and identity counts fixed on an existing dataset for predictable results. If a different configuration would overwrite an existing synthetic identity, apply fails and rolls back. Use a fresh, separately marked development database for a different dataset.
