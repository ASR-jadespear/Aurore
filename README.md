# Aurore v0.1

Aurore is a local academic prototype for navigating synthetic care pathways. The React frontend uses FastAPI and PostgreSQL by default. Every patient, provider, facility, slot, and consultation result is demonstration data. Slot selection previews a time in memory for the current tab.

Run both services on loopback only. The API has a loopback peer and host check, allows only local browser origins, and requires `X-Aurore-Demo: local` on API requests. This header is a demo guard. Keep the service off public hosts and reverse proxies and use synthetic data only.

## Run locally

Use Python 3.11 or newer, Node 22.18 or newer, and either Docker Compose or a local PostgreSQL instance. Run these steps in order.

### 1. Start PostgreSQL

From the repository root, start the project database and wait for it to accept connections:

```bash
docker compose up -d --wait postgres
```

Compose publishes PostgreSQL at `127.0.0.1:54321` and keeps the data in the `aurore-pg` volume. If you already have the older `aurore-postgres` container, start it with `docker start aurore-postgres` and wait for PostgreSQL to accept connections before continuing. For an existing native PostgreSQL instance, use its actual port, database, and credentials in `DATABASE_URL` below.

### 2. Migrate, seed, and start FastAPI

From the repository root, open a backend terminal:

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-dev.txt
export DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore
python -m alembic upgrade head &&
  python -m aurore.seed &&
  python -m uvicorn aurore.main:app --host 127.0.0.1 --port 8000 --no-proxy-headers
```

Export `DATABASE_URL` in every new backend terminal that starts FastAPI, runs migrations, or runs the seed. Leave FastAPI running. To verify the seed and API before opening React, run this in another terminal:

```bash
curl -i -H 'X-Aurore-Demo: local' \
  http://127.0.0.1:8000/api/patients/demo-alex/history
```

Expect HTTP 200 and a JSON array with the seeded assessment history.

### 3. Start React

In that second terminal, from the repository root:

```bash
cd frontend
npm ci
npm run dev -- --strictPort
```

Open [Assessment History](http://127.0.0.1:5173/history). If Vite is already running on port 5173, reuse that server and select **Retry history**. The browser sends a same-origin request to `/api`, and Vite forwards it to `http://127.0.0.1:8000`. Keep the browser on the Vite URL for the UI. The API schema is available at [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs).

The seed is safe to rerun. It inserts the questionnaire, Alex Taylor’s synthetic profile and sample history, and 12 fictional doctors. It generates slot times relative to the UTC date of the seed run. Rerun `python -m aurore.seed` to refresh demo slot dates, or pass `--as-of YYYY-MM-DD` for a reproducible schedule.

## Expanded database schema

Alembic revision `0002` installs [backend/aurore_schema.sql](backend/aurore_schema.sql) in the `aurore` schema on PostgreSQL 15 or newer. The original `public` tables continue to serve the v0.1 demo and retain its existing records. Run migrations with a local database role permitted to create schemas, the `citext` and `btree_gist` extensions, and the `aurore_*` group roles. The Compose database owner has those permissions. Apply the SQL through Alembic so the revision is recorded. Revision `0002` has no automatic downgrade because dropping the schema would erase clinical records. Keep this baseline SQL fixed after deployment and put later schema changes in new revisions.

The schema covers identity and recovery, role assignments, independent consent, versioned intake protocols, facilities and doctor verification, appointment occupancy, record sharing, consultations and follow-ups, reviewed document extraction, chartable readings, reminders, library publishing, alerts, and audit history. `X-Aurore-Demo: local` is only the existing loopback demo check. Future authenticated services must use dedicated database logins and set `aurore.user_id` from a server-verified identity for each transaction. Keep the app, account-recovery, analytics, and worker database roles separate.

FastAPI serves two additional read endpoints through the optional-data directory views:

- `GET /api/facilities?district=Dhaka` returns listed facilities with contact details when available, service names, and manually maintained status metadata. Demo seeds leave facility status unknown and flag the entries as fictional.
- `GET /api/library/articles?language=bn&search=...` returns published articles in the requested language with sources. A fresh database has an empty library until qualified reviewers publish content.

The API selects the read-only `aurore_directory` role for these queries. A separate non-owner API login needs membership in that role. The schema can record model versions, extracted output, and provider-confirmed records. The local demo does not run MedGemma or Qwen, process uploads, send reminders, or expose authenticated write endpoints for the expanded schema.

## Troubleshoot assessment history

The history request is `GET /api/patients/demo-alex/history` with `X-Aurore-Demo: local`. HTTP 200 returns an array of completed assessments. Each entry has `id`, `status: "completed"`, `startedAt`, `completedAt`, `answers`, and `result`. The result contains the mock category, selected concern, relevant answers, and rule.

| Observation | Check |
| --- | --- |
| Port 8000 refuses the direct request, or the Vite request returns 502 | Check the FastAPI startup output. Export `DATABASE_URL` in the backend terminal and keep Uvicorn running on port 8000. |
| FastAPI returns 503 with `The demo database is unavailable` | Check that PostgreSQL is running and that the host, port, database, and credentials in `DATABASE_URL` are correct. |
| FastAPI returns 404 with `Demo patient not found` | Run the seed against the same database used by FastAPI. If the tables are missing, run `python -m alembic upgrade head` first. |
| FastAPI returns 403 | Use the demo header when testing with curl. The React UI supplies it automatically through the loopback Vite proxy. |

## API examples

```bash
curl -H 'X-Aurore-Demo: local' -H 'Content-Type: application/json' \
  -d '{"patientId":"demo-alex"}' http://127.0.0.1:8000/api/assessments
curl -H 'X-Aurore-Demo: local' \
  'http://127.0.0.1:8000/api/doctors?category_id=eye&district=Dhaka&within_days=7'
```

Use the returned assessment `id` and `revision` when you submit an answer to `POST /api/assessments/{id}/answers`. Send `questionId`, `optionValue`, and `revision`. Use `GET /api/assessments/{id}/next-question` for the current question, or pass `question_id` to revisit a previously answered question. Revising an earlier answer discards dependent answers in the same transaction. `GET /api/assessments/{id}/result` and `GET /api/patients/demo-alex/history` return completed records. `GET /api/doctors/{id}/slots` returns future available slots.

## Mock mode and tests

For standalone UI development, start Vite with explicit mock mode:

```bash
cd frontend
VITE_AURORE_DATA_MODE=mock npm run dev
```

Mock mode uses fixtures and browser storage. In API mode a failed request displays an error. Completed assessments in PostgreSQL and browser mock history are separate.

On Overview, **Reset demo data** asks for confirmation before clearing added synthetic assessments and the selected slot. It preserves the original sample history and provider directory. Reset affects the mode currently shown in the sidebar.

Use the [patient journey QA checklist](QA-CHECKLIST.md) to rehearse the demo and check failure states.

Backend integration tests run migrations and seed data in temporary PostgreSQL schemas and a disposable database. Use a role with permission to create schemas, test databases, extensions, and the Aurore group roles. For the Docker instance above, create the test database once:

```bash
docker compose exec -T postgres createdb -U aurore aurore_test
cd backend
source .venv/bin/activate
TEST_DATABASE_URL=postgresql+psycopg://aurore:aurore_local@127.0.0.1:54321/aurore_test python -m pytest -q
```

From the repository root, run the frontend checks and production build:

```bash
cd frontend
npm test
npm run lint
npm run typecheck
npm run build
npm run preview
```

`npm run preview` serves the production build locally. Keep the API running on port 8000 to use the default build.
