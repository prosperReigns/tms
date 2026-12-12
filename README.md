# UrbanFlow MVP

UrbanFlow is a Lagos-focused traffic monitoring and intelligence platform.

## Technology
- **Backend:** Python 3.12, FastAPI, SQLAlchemy
- **Database:** PostgreSQL 16 + PostGIS
- **Migrations:** Alembic
- **Dashboard:** React 18 + TypeScript + Vite + Leaflet
- **Local orchestration:** Docker Compose

## Current MVP capabilities
- Register, update, view and archive road segments with WGS84 coordinates.
- Authenticate staff with short-lived JWT access tokens and Argon2 password hashes.
- Enforce administrator/operator/analyst/viewer role boundaries.
- Record management actions in an audit log.\n- Report road incidents with type, severity, occurrence time and WGS84 location.\n- Track incident response through reported, acknowledged, dispatched, on-scene, resolved and dismissed states.\n- Assign incidents to active administrators/operators and display active incident pins on the authenticated operations map.
- Bootstrap the first administrator through a one-time command.
- Store road locations as PostGIS points.
- Ingest timestamped traffic observations.
- Retrieve the latest traffic condition for a segment.
- Retrieve historical observations for a segment.
- Retrieve a GeoJSON FeatureCollection for mapped segments.
- Retrieve a latest-condition summary across monitored segments.
- View the traffic summary, distribution, mapped locations and segment list in UrbanFlow Command.

Traffic speed thresholds are provisional and must be calibrated using real measurements from the selected Lagos pilot corridor.

## Run the complete application
1. Install Docker Desktop (or Docker Engine with Compose).
2. Clone the repository and enter its directory.
3. Copy the environment template:
   ```bash
   cp .env.example .env
   ```
4. Edit `.env`. Use strong, unique values for the database password, ingestion key and JWT signing secret. Generate the JWT secret with `python -c "import secrets; print(secrets.token_urlsafe(48))"`.
5. Start the stack:
   ```bash
   docker compose up --build
   ```

Open:
- **UrbanFlow Command:** http://localhost:5173
- **Backend API docs:** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health

The API container waits for PostgreSQL, applies Alembic migrations, then starts FastAPI. The dashboard refreshes its traffic data every 30 seconds.

## First administrator and authentication

After the stack has started and migrations have completed, create the first administrator:

```bash
docker compose exec api sh -c 'BOOTSTRAP_ADMIN_EMAIL=admin@your-organisation.example BOOTSTRAP_ADMIN_NAME="UrbanFlow Administrator" BOOTSTRAP_ADMIN_PASSWORD="replace-with-a-unique-password-12-chars-minimum" python -m app.create_admin'
```

Use a unique password. The command refuses to overwrite an existing account. Authenticate with `POST /api/v1/auth/login` using JSON containing `email` and `password`. Pass the returned token as `Authorization: Bearer TOKEN`. Access tokens expire after 30 minutes.

Roles: **admin** manages users, segments, incidents and audit records; **operator** manages segments and incidents and views audit records; **analyst** and **viewer** have read access to incident records and their map. Incident reporting is an operational workflow, not an enforcement determination. Status changes are audited; resolved/dismissed incidents are excluded from the active incident map.

## API quick start

Road-network endpoints:
- `POST /api/v1/segments` — admin/operator
- `PATCH /api/v1/segments/{segment_id}` — admin/operator
- `DELETE /api/v1/segments/{segment_id}` — admin only; archives, never hard-deletes
- `GET /api/v1/segments` and `GET /api/v1/segments/{segment_id}` — read access
- `POST /api/v1/users` and `GET /api/v1/users` — admin only
- `GET /api/v1/audit-logs` — admin/operator\n- `POST /api/v1/incidents` — admin/operator; report an incident with timezone-aware `occurred_at` and coordinates\n- `GET /api/v1/incidents` and `GET /api/v1/incidents/{incident_id}` — authenticated staff\n- `GET /api/v1/incidents/map` — authenticated GeoJSON of unresolved active incidents\n- `GET /api/v1/incidents/assignees` — admin/operator; list eligible active response staff\n- `PATCH /api/v1/incidents/{incident_id}` — admin/operator; update status, severity, description or assignee

Traffic ingestion remains separate from staff login and requires the server-side `X-Ingestion-Key`. Never expose this key in browser or mobile code. A production deployment should use separate revocable credentials for each trusted ingestion source.

Submit an observation using the returned segment ID:

```http
POST /api/v1/observations
X-Ingestion-Key: YOUR_INGESTION_KEY
Content-Type: application/json
```

```json
{
  "segment_id": "RETURNED-SEGMENT-UUID",
  "observed_at": "2026-12-12T07:00:00Z",
  "vehicle_count": 42,
  "average_speed_kph": 18.5,
  "source": "manual"
}
```

Useful read endpoints include `GET /api/v1/segments/map`, `GET /api/v1/segments/{segment_id}/traffic`, `GET /api/v1/segments/{segment_id}/history` and `GET /api/v1/traffic/summary`.

## Security boundary

This is an MVP authentication baseline, not yet a production identity platform. Use HTTPS, keep JWT and ingestion secrets private, rotate secrets, configure allowed dashboard origins, and add account lockout, MFA and session revocation before public rollout. Audit logs are append-only through the API, but database administrators can still alter them. Do not submit personally identifying vehicle/driver data. Traffic observations are operational data, not proof of an offence.

## Automated checks

GitHub Actions runs backend unit tests, applies database migrations against PostGIS, and builds the TypeScript dashboard on pushes and pull requests. The checks are a guardrail; a green build does not replace corridor field validation or a security review.

Run backend tests locally from the repository root:

```bash
cd backend
python -m pip install -r requirements.txt
DATABASE_URL=postgresql+psycopg2://urbanflow:urbanflow@localhost:5432/urbanflow INGESTION_KEY=local-test-key python -m pytest
```

## Database migrations
Migration scripts live in `backend/migrations/versions`. The container applies them at startup. Do not edit an already-applied migration; create a new revision for schema changes.
