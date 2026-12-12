from datetime import datetime, timezone
import json
from enum import Enum
from hmac import compare_digest
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, ConfigDict, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func, select
from geoalchemy2 import Geometry, WKTElement
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy import create_engine


class Settings(BaseSettings):
    database_url: str
    ingestion_key: str
    environment: str = "development"
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")


settings = Settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


class Base(DeclarativeBase):
    pass


class RoadSegment(Base):
    __tablename__ = "road_segments"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    area: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    road_class: Mapped[str | None] = mapped_column(String(50), nullable=True)
    location: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    observations: Mapped[list["TrafficObservation"]] = relationship(back_populates="segment", cascade="all, delete-orphan")


class TrafficObservation(Base):
    __tablename__ = "traffic_observations"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="CASCADE"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    vehicle_count: Mapped[int] = mapped_column(Integer, nullable=False)
    average_speed_kph: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    segment: Mapped[RoadSegment] = relationship(back_populates="observations")


class SegmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    area: str | None = Field(default=None, max_length=120)
    road_class: str | None = Field(default=None, max_length=50)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_must_be_paired(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be supplied together")
        return self


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    area: str | None
    road_class: str | None
    created_at: datetime


class ObservationCreate(BaseModel):
    segment_id: UUID
    observed_at: datetime
    vehicle_count: int = Field(ge=0, le=100000)
    average_speed_kph: float | None = Field(default=None, ge=0, le=250)
    source: str = Field(default="manual", min_length=2, max_length=40)


class ObservationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    segment_id: UUID
    observed_at: datetime
    vehicle_count: int
    average_speed_kph: float | None
    source: str
    created_at: datetime


class Condition(str, Enum):
    free_flow = "free_flow"
    moderate = "moderate"
    heavy = "heavy"
    severe = "severe"
    unknown = "unknown"


def classify(speed: float | None) -> Condition:
    # Provisional thresholds; calibrate with measured Lagos corridor data.
    if speed is None:
        return Condition.unknown
    if speed >= 45:
        return Condition.free_flow
    if speed >= 25:
        return Condition.moderate
    if speed >= 10:
        return Condition.heavy
    return Condition.severe


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def require_ingestion_key(x_ingestion_key: str | None = Header(default=None)):
    if not x_ingestion_key or not compare_digest(x_ingestion_key, settings.ingestion_key):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ingestion key")


app = FastAPI(
    title="UrbanFlow API",
    description="MVP traffic observation and road-condition API for Lagos.",
    version="0.2.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8080"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type", "X-Ingestion-Key"],
)


@app.get("/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "service": "urbanflow-api", "timestamp": datetime.now(timezone.utc)}


@app.post("/api/v1/segments", response_model=SegmentOut, status_code=201)
def create_segment(payload: SegmentCreate, db=Depends(get_db), _=Depends(require_ingestion_key)):
    values = payload.model_dump(exclude={"latitude", "longitude"})
    if payload.latitude is not None and payload.longitude is not None:
        values["location"] = WKTElement(f"POINT({payload.longitude} {payload.latitude})", srid=4326)
    segment = RoadSegment(**values)
    db.add(segment)
    db.commit()
    db.refresh(segment)
    return segment


@app.get("/api/v1/segments", response_model=list[SegmentOut])
def list_segments(
    area: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    db=Depends(get_db),
):
    stmt = select(RoadSegment).order_by(RoadSegment.name).limit(limit).offset(offset)
    if area:
        stmt = stmt.where(RoadSegment.area.ilike(f"%{area}%"))
    return list(db.scalars(stmt))


@app.post("/api/v1/observations", response_model=ObservationOut, status_code=201)
def create_observation(payload: ObservationCreate, db=Depends(get_db), _=Depends(require_ingestion_key)):
    if payload.observed_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="observed_at must include a timezone")
    if db.get(RoadSegment, payload.segment_id) is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    observation = TrafficObservation(**payload.model_dump())
    db.add(observation)
    db.commit()
    db.refresh(observation)
    return observation


@app.get("/api/v1/segments/{segment_id}/traffic")
def segment_traffic(segment_id: UUID, db=Depends(get_db)):
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    latest = db.scalar(
        select(TrafficObservation)
        .where(TrafficObservation.segment_id == segment_id)
        .order_by(TrafficObservation.observed_at.desc(), TrafficObservation.created_at.desc())
        .limit(1)
    )
    if latest is None:
        return {"segment_id": segment_id, "segment_name": segment.name, "condition": Condition.unknown, "latest_observation": None}
    return {
        "segment_id": segment_id,
        "segment_name": segment.name,
        "condition": classify(latest.average_speed_kph),
        "latest_observation": ObservationOut.model_validate(latest),
    }


@app.get("/api/v1/segments/{segment_id}/history", response_model=list[ObservationOut])
def segment_history(
    segment_id: UUID,
    since: datetime | None = None,
    until: datetime | None = None,
    limit: int = Query(default=100, ge=1, le=1000),
    db=Depends(get_db),
):
    if db.get(RoadSegment, segment_id) is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    if since and since.tzinfo is None or until and until.tzinfo is None:
        raise HTTPException(status_code=422, detail="since and until must include timezone offsets")
    if since and until and since > until:
        raise HTTPException(status_code=422, detail="since must be earlier than until")
    stmt = select(TrafficObservation).where(TrafficObservation.segment_id == segment_id)
    if since:
        stmt = stmt.where(TrafficObservation.observed_at >= since)
    if until:
        stmt = stmt.where(TrafficObservation.observed_at <= until)
    stmt = stmt.order_by(TrafficObservation.observed_at.desc()).limit(limit)
    return list(db.scalars(stmt))


@app.get("/api/v1/segments/map")
def segments_map(db=Depends(get_db)):
    rows = db.execute(
        select(
            RoadSegment.id,
            RoadSegment.name,
            RoadSegment.area,
            func.ST_AsGeoJSON(RoadSegment.location).label("geometry"),
        ).where(RoadSegment.location.is_not(None))
    ).all()
    return {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "geometry": json.loads(row.geometry),
                "properties": {"id": str(row.id), "name": row.name, "area": row.area},
            }
            for row in rows
        ],
    }


@app.get("/api/v1/traffic/summary")
def traffic_summary(db=Depends(get_db)):
    latest_ids = (
        select(
            TrafficObservation.segment_id,
            func.max(TrafficObservation.observed_at).label("latest_at"),
        )
        .group_by(TrafficObservation.segment_id)
        .subquery()
    )
    rows = db.execute(
        select(RoadSegment, TrafficObservation)
        .join(latest_ids, latest_ids.c.segment_id == RoadSegment.id)
        .join(
            TrafficObservation,
            (TrafficObservation.segment_id == RoadSegment.id)
            & (TrafficObservation.observed_at == latest_ids.c.latest_at),
        )
    ).all()
    # Resolve equal observation timestamps deterministically in Python.
    newest_by_segment = {}
    for segment, observation in rows:
        current = newest_by_segment.get(segment.id)
        if current is None or observation.created_at > current[1].created_at:
            newest_by_segment[segment.id] = (segment, observation)
    counts = {condition.value: 0 for condition in Condition}
    items = []
    for segment, observation in newest_by_segment.values():
        condition = classify(observation.average_speed_kph)
        counts[condition.value] += 1
        items.append({
            "segment_id": segment.id,
            "segment_name": segment.name,
            "area": segment.area,
            "condition": condition,
            "average_speed_kph": observation.average_speed_kph,
            "vehicle_count": observation.vehicle_count,
            "observed_at": observation.observed_at,
        })
    return {"monitored_segments": len(items), "conditions": counts, "segments": items}
