from datetime import datetime, timezone
from enum import Enum
from uuid import UUID, uuid4

from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, create_engine, func, select, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg2://urbanflow:urbanflow@db:5432/urbanflow"
    ingestion_key: str = "change-this-before-deployment"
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
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    observations: Mapped[list["TrafficObservation"]] = relationship(back_populates="segment")


class TrafficObservation(Base):
    __tablename__ = "traffic_observations"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id"), index=True)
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
    # Initial thresholds are provisional and must be calibrated against Lagos field data.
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
    if not x_ingestion_key or x_ingestion_key != settings.ingestion_key:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid ingestion key")


app = FastAPI(
    title="UrbanFlow API",
    description="MVP traffic observation and road-condition API for Lagos.",
    version="0.1.0",
)


@app.on_event("startup")
def startup():
    # Local MVP bootstrap. Replace create_all with Alembic migrations before shared deployment.
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS postgis"))
    Base.metadata.create_all(bind=engine)


@app.get("/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "service": "urbanflow-api", "timestamp": datetime.now(timezone.utc)}


@app.post("/api/v1/segments", response_model=SegmentOut, status_code=201)
def create_segment(payload: SegmentCreate, db=Depends(get_db), _=Depends(require_ingestion_key)):
    segment = RoadSegment(**payload.model_dump())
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


@app.get("/api/v1/traffic/summary")
def traffic_summary(db=Depends(get_db)):
    # Select the latest observation per road segment; tie-break on creation time.
    latest_per_segment = (
        select(
            TrafficObservation.segment_id,
            func.max(TrafficObservation.observed_at).label("latest_at"),
        )
        .group_by(TrafficObservation.segment_id)
        .subquery()
    )
    rows = db.execute(
        select(RoadSegment, TrafficObservation)
        .join(latest_per_segment, latest_per_segment.c.segment_id == RoadSegment.id)
        .join(
            TrafficObservation,
            (TrafficObservation.segment_id == RoadSegment.id)
            & (TrafficObservation.observed_at == latest_per_segment.c.latest_at),
        )
    ).all()
    counts = {condition.value: 0 for condition in Condition}
    items = []
    for segment, observation in rows:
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
