# UrbanFlow MVP

UrbanFlow is a Lagos-focused traffic monitoring and intelligence platform.

## MVP stack
- Python 3.12 + FastAPI
- PostgreSQL 16 + PostGIS
- SQLAlchemy 2 + Alembic
- Docker Compose

## Current backend capabilities
- Register and list monitored road segments.
- Store optional road-segment coordinates as PostGIS points (WGS84 / SRID 4326).
- Ingest timestamped traffic observations.
- Retrieve the latest condition for a road segment.
- Retrieve historical observations for a segment.
- Retrieve a GeoJSON FeatureCollection of mapped road segments.
- Retrieve a latest-condition summary across monitored segments.

Traffic condition speed thresholds are provisional and must be calibrated using real measurements from the selected Lagos pilot corridor.

## Run locally
1. Install Docker Desktop (or Docker Engine with Compose).
2. Copy the environment template and edit the credentials:
   ```bash
   cp .env.example .env
   ```
3. Start the services:
   ```bash
   docker compose up --build
   ```

The API container runs Alembic migrations before starting FastAPI.

- API docs: http://localhost:8000/docs
- Health: http://localhost:8000/health
- GeoJSON map data: http://localhost:8000/api/v1/segments/map

## API quick start

Create a road segment with coordinates:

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

```json
{
  "segment_id": "RETURNED-SEGMENT-UUID",
  "observed_at": "2026-12-12T07:00:00Z",
  "vehicle_count": 42,
  "average_speed_kph": 18.5,
  "source": "manual"
}
```

Send this to `POST /api/v1/observations` with the same `X-Ingestion-Key` header.

## Security and scope
Write/ingestion endpoints require the configured ingestion key. This is a development-stage service credential, not a replacement for production user authentication, role-based permissions, key rotation or tenant isolation. Do not expose the ingestion key in browser code. Do not submit personally identifying vehicle or driver data to this MVP. Traffic observations are operational data, not proof of an offence.

## Database migrations
Migration files are in `backend/migrations/versions`. The service applies migrations at container startup. For a local migration command from the backend directory, ensure `DATABASE_URL` and `INGESTION_KEY` are set, then run:

```bash
alembic upgrade head
```
