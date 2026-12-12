# UrbanFlow MVP

UrbanFlow is a Lagos-focused traffic monitoring and intelligence platform.

## Technology
- **Backend:** Python 3.12, FastAPI, SQLAlchemy
- **Database:** PostgreSQL 16 + PostGIS
- **Migrations:** Alembic
- **Dashboard:** React 18 + TypeScript + Vite + Leaflet
- **Local orchestration:** Docker Compose

## Current MVP capabilities
- Register monitored road segments, optionally with WGS84 coordinates.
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
4. Edit `.env`. Use a strong database password and a long random ingestion key.
5. Start the stack:
   ```bash
   docker compose up --build
   ```

Open:
- **UrbanFlow Command:** http://localhost:5173
- **Backend API docs:** http://localhost:8000/docs
- **Health check:** http://localhost:8000/health

The API container waits for PostgreSQL, applies Alembic migrations, then starts FastAPI. The dashboard refreshes its traffic data every 30 seconds.

## API quick start

Create a road segment:

```http
POST /api/v1/segments
X-Ingestion-Key: YOUR_INGESTION_KEY
Content-Type: application/json
```

```json
{
  "name": "Allen Avenue",
  "area": "Ikeja",
  "road_class": "arterial",
  "latitude": 6.6018,
  "longitude": 3.3515
}
```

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

Useful read endpoints:
- `GET /api/v1/segments`
- `GET /api/v1/segments/map`
- `GET /api/v1/segments/{segment_id}/traffic`
- `GET /api/v1/segments/{segment_id}/history`
- `GET /api/v1/traffic/summary`

## Important security boundary
Write and ingestion endpoints currently use one shared development-stage ingestion key. This is not production user authentication. Do not put this key in frontend/browser code. Before a real pilot, implement individual accounts, role-based access, scoped source credentials, key rotation, audit trails, tenant isolation and appropriate retention controls. Do not submit personally identifying vehicle/driver data to this MVP. Traffic observations are operational data, not proof of an offence.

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
