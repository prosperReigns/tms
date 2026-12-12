# UrbanFlow MVP

UrbanFlow is a Lagos-focused traffic monitoring and intelligence platform.

## MVP stack
- Python 3.12 + FastAPI
- PostgreSQL 16 + PostGIS
- SQLAlchemy 2 + Alembic
- Docker Compose

## MVP workflow
1. Register monitored road segments.
2. Ingest traffic observations from authorised sources.
3. Store observations with timestamps and vehicle counts/speeds.
4. Retrieve the latest condition for each segment and an area-wide summary.

The first release is an API-first backend. A dashboard and mobile client will consume this API in a later implementation phase.

## Run locally
```bash
cp .env.example .env
docker compose up --build
```

API docs: http://localhost:8000/docs  
Health: http://localhost:8000/health

## Ingest an observation
Send `POST /api/v1/observations` with the configured `X-Ingestion-Key` header.

```json
{
  "segment_id": "00000000-0000-0000-0000-000000000001",
  "observed_at": "2026-12-12T07:00:00Z",
  "vehicle_count": 42,
  "average_speed_kph": 18.5,
  "source": "manual"
}
```

## Important
This is an MVP foundation, not a production traffic-enforcement system. Observations are operational data, not proof of an offence. Do not ingest personally identifying vehicle/driver data until lawful purpose, access controls, retention and review procedures are in place.
