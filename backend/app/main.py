from datetime import datetime, timedelta, timezone
import hashlib
import secrets
import ipaddress
from urllib.parse import urlsplit
import json
from enum import Enum
from hmac import compare_digest
from uuid import UUID, uuid4

import jwt
from fastapi import Depends, FastAPI, Header, HTTPException, Query, status
from fastapi.middleware.cors import CORSMiddleware
from pwdlib import PasswordHash
from pydantic import BaseModel, ConfigDict, EmailStr, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text, func, select
from geoalchemy2 import Geometry, WKTElement
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker
from sqlalchemy import create_engine


class Settings(BaseSettings):
    database_url: str
    ingestion_key: str
    jwt_secret: str = "CHANGE-ME-BEFORE-DEPLOYMENT"
    access_token_minutes: int = 30
    environment: str = "development"
    camera_stream_encryption_key: str | None = None
    vision_probe_interval_seconds: int = 60
    vision_onnx_model_path: str | None = None
    vision_confidence_threshold: float = 0.35
    vision_input_size: int = 640
    vision_stream_session_seconds: int = 20
    vision_inference_every_n_frames: int = 3
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @model_validator(mode="after")
    def validate_production_secrets(self):
        if self.environment == "production":
            if len(self.jwt_secret) < 32 or self.jwt_secret == "CHANGE-ME-BEFORE-DEPLOYMENT":
                raise ValueError("Production JWT_SECRET must contain at least 32 characters")
            if len(self.ingestion_key) < 32:
                raise ValueError("Production INGESTION_KEY must contain at least 32 characters")
            if not self.camera_stream_encryption_key:
                raise ValueError("CAMERA_STREAM_ENCRYPTION_KEY is required in production")
            try:
                Fernet(self.camera_stream_encryption_key.encode())
            except (TypeError, ValueError) as exc:
                raise ValueError("CAMERA_STREAM_ENCRYPTION_KEY must be a valid Fernet key") from exc
        return self


settings = Settings()
engine = create_engine(settings.database_url, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)
password_hash = PasswordHash.recommended()


class Base(DeclarativeBase):
    pass


class UserRole(str, Enum):
    admin = "admin"
    operator = "operator"
    analyst = "analyst"
    viewer = "viewer"


class User(Base):
    __tablename__ = "users"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    email: Mapped[str] = mapped_column(String(254), unique=True, nullable=False, index=True)
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    role: Mapped[str] = mapped_column(String(20), nullable=False, default=UserRole.viewer.value)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    actor_user_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    action: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_type: Mapped[str] = mapped_column(String(80), nullable=False)
    resource_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    details: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Incident(Base):
    __tablename__ = "incidents"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    title: Mapped[str] = mapped_column(String(180), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    incident_type: Mapped[str] = mapped_column(String(40), nullable=False)
    severity: Mapped[str] = mapped_column(String(20), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="reported")
    latitude: Mapped[float] = mapped_column(Float, nullable=False)
    longitude: Mapped[float] = mapped_column(Float, nullable=False)
    location: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    segment_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="SET NULL"), nullable=True)
    reported_by: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="RESTRICT"), nullable=False)
    assigned_to: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RoadSegment(Base):
    __tablename__ = "road_segments"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(180), nullable=False, index=True)
    area: Mapped[str | None] = mapped_column(String(120), nullable=True, index=True)
    road_class: Mapped[str | None] = mapped_column(String(50), nullable=True)
    free_flow_speed_kph: Mapped[float | None] = mapped_column(Float, nullable=True)
    location: Mapped[object | None] = mapped_column(Geometry("POINT", srid=4326), nullable=True)
    route_geometry: Mapped[object | None] = mapped_column(Geometry("LINESTRING", srid=4326), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    observations: Mapped[list["TrafficObservation"]] = relationship(back_populates="segment", cascade="all, delete-orphan")


class Device(Base):
    __tablename__ = "devices"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    device_type: Mapped[str] = mapped_column(String(20), nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="RESTRICT"), nullable=False)
    key_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_observation_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class CameraStream(Base):
    __tablename__ = "camera_streams"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, unique=True)
    encrypted_url: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="unknown")
    last_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_frame_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(500), nullable=True)
    detection_status: Mapped[str] = mapped_column(String(20), nullable=False, default="disabled")
    last_detection_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_vehicle_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    count_line_x1: Mapped[float | None] = mapped_column(Float, nullable=True)
    count_line_y1: Mapped[float | None] = mapped_column(Float, nullable=True)
    count_line_x2: Mapped[float | None] = mapped_column(Float, nullable=True)
    count_line_y2: Mapped[float | None] = mapped_column(Float, nullable=True)
    positive_direction: Mapped[str | None] = mapped_column(String(80), nullable=True)
    negative_direction: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class VehicleFlowCount(Base):
    __tablename__ = "vehicle_flow_counts"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    device_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("devices.id", ondelete="CASCADE"), nullable=False, index=True)
    segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True)
    direction: Mapped[str] = mapped_column(String(80), nullable=False)
    vehicle_count: Mapped[int] = mapped_column(Integer, nullable=False)
    window_started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    counted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class RoadConnection(Base):
    __tablename__ = "road_connections"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    from_segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True)
    to_segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="CASCADE"), nullable=False, index=True)
    distance_km: Mapped[float] = mapped_column(Float, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TurnRestriction(Base):
    __tablename__ = "turn_restrictions"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    incoming_connection_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    outgoing_connection_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    restriction_type: Mapped[str] = mapped_column(String(20), nullable=False)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class TrafficObservation(Base):
    __tablename__ = "traffic_observations"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    segment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("road_segments.id", ondelete="CASCADE"), index=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    vehicle_count: Mapped[int] = mapped_column(Integer, nullable=False)
    average_speed_kph: Mapped[float | None] = mapped_column(Float, nullable=True)
    source: Mapped[str] = mapped_column(String(40), nullable=False, default="manual")
    device_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), ForeignKey("devices.id", ondelete="SET NULL"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    segment: Mapped[RoadSegment] = relationship(back_populates="observations")


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)
    role: UserRole = UserRole.viewer


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    email: EmailStr
    full_name: str
    role: UserRole
    is_active: bool
    created_at: datetime


class SegmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=180)
    area: str | None = Field(default=None, max_length=120)
    road_class: str | None = Field(default=None, max_length=50)
    free_flow_speed_kph: float | None = Field(default=None, gt=0, le=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_must_be_paired(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be supplied together")
        return self


class SegmentUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=180)
    area: str | None = Field(default=None, max_length=120)
    road_class: str | None = Field(default=None, max_length=50)
    free_flow_speed_kph: float | None = Field(default=None, gt=0, le=200)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def coordinates_must_be_paired(self):
        if (self.latitude is None) != (self.longitude is None):
            raise ValueError("latitude and longitude must be supplied together")
        return self


class SegmentGeometryUpdate(BaseModel):
    # Coordinates use GeoJSON order: [longitude, latitude].
    coordinates: list[tuple[float, float]] = Field(min_length=2, max_length=5000)

    @model_validator(mode="after")
    def validate_linestring(self):
        for longitude, latitude in self.coordinates:
            if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                raise ValueError("Each coordinate must be [longitude, latitude] within WGS84 bounds")
        if len(set(self.coordinates)) < 2:
            raise ValueError("A road centerline must contain at least two distinct points")
        return self




class SegmentGeometryImportItem(BaseModel):
    segment_id: UUID
    # GeoJSON coordinate order: [longitude, latitude].
    coordinates: list[tuple[float, float]] = Field(min_length=2, max_length=5000)

    @model_validator(mode="after")
    def validate_linestring(self):
        for longitude, latitude in self.coordinates:
            if not (-180 <= longitude <= 180 and -90 <= latitude <= 90):
                raise ValueError("Each coordinate must be [longitude, latitude] within WGS84 bounds")
        if len(set(self.coordinates)) < 2:
            raise ValueError("A road centerline must contain at least two distinct points")
        return self


class SegmentGeometryBulkImport(BaseModel):
    features: list[SegmentGeometryImportItem] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def unique_segments(self):
        ids = [item.segment_id for item in self.features]
        if len(ids) != len(set(ids)):
            raise ValueError("Each road segment may appear only once in an import batch")
        return self


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    name: str
    area: str | None
    road_class: str | None
    free_flow_speed_kph: float | None
    is_active: bool
    created_at: datetime


class RoadConnectionCreate(BaseModel):
    from_segment_id: UUID
    to_segment_id: UUID
    distance_km: float = Field(gt=0, le=100)


class RoadConnectionOut(BaseModel):
    id: UUID
    from_segment_id: UUID
    to_segment_id: UUID
    distance_km: float
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class TurnRestrictionCreate(BaseModel):
    incoming_connection_id: UUID
    outgoing_connection_id: UUID
    restriction_type: str = Field(pattern="^(prohibited|only)$")
    description: str = Field(min_length=4, max_length=500)


class TurnRestrictionOut(BaseModel):
    id: UUID
    incoming_connection_id: UUID
    outgoing_connection_id: UUID
    restriction_type: str
    description: str
    is_active: bool
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)


class IncidentCreate(BaseModel):
    title: str = Field(min_length=4, max_length=180)
    description: str | None = Field(default=None, max_length=4000)
    incident_type: str = Field(min_length=3, max_length=40, pattern="^(collision|breakdown|road_hazard|flooding|fire|road_closure|security|other)$")
    severity: str = Field(default="medium", pattern="^(low|medium|high|critical)$")
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    segment_id: UUID | None = None
    occurred_at: datetime

    @model_validator(mode="after")
    def occurred_at_requires_timezone(self):
        if self.occurred_at.tzinfo is None:
            raise ValueError("occurred_at must include a timezone")
        return self


class IncidentUpdate(BaseModel):
    status: str | None = Field(default=None, pattern="^(reported|acknowledged|dispatched|on_scene|resolved|dismissed)$")
    severity: str | None = Field(default=None, pattern="^(low|medium|high|critical)$")
    assigned_to: UUID | None = None
    description: str | None = Field(default=None, max_length=4000)


class IncidentOut(BaseModel):
    id: UUID
    title: str
    description: str | None
    incident_type: str
    severity: str
    status: str
    latitude: float
    longitude: float
    segment_id: UUID | None
    reported_by: UUID
    assigned_to: UUID | None
    occurred_at: datetime
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None

    model_config = ConfigDict(from_attributes=True)


class DeviceCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    device_type: str = Field(pattern="^(camera|gps)$")
    external_id: str | None = Field(default=None, max_length=120)
    segment_id: UUID


class DeviceUpdate(BaseModel):
    is_active: bool


class DeviceOut(BaseModel):
    id: UUID
    name: str
    device_type: str
    external_id: str | None
    segment_id: UUID
    is_active: bool
    last_seen_at: datetime | None
    last_observation_at: datetime | None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CameraStreamCreate(BaseModel):
    stream_url: str = Field(min_length=12, max_length=2048)

    @model_validator(mode="after")
    def validate_private_rtsp_endpoint(self):
        parsed = urlsplit(self.stream_url)
        if parsed.scheme not in {"rtsp", "rtsps"} or not parsed.hostname:
            raise ValueError("Only RTSP/RTSPS stream URLs are supported")
        try:
            address = ipaddress.ip_address(parsed.hostname)
        except ValueError:
            raise ValueError("Camera host must be a private IPv4 or IPv6 address")
        if not address.is_private or address.is_loopback or address.is_link_local or address.is_multicast or address.is_unspecified or address.is_reserved:
            raise ValueError("Camera host must be a usable private-network address")
        if parsed.port is not None and not (1 <= parsed.port <= 65535):
            raise ValueError("Invalid camera stream port")
        if parsed.fragment:
            raise ValueError("Stream URL fragments are not supported")
        return self


class CameraCountingLineUpdate(BaseModel):
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)
    x2: float = Field(ge=0, le=1)
    y2: float = Field(ge=0, le=1)
    positive_direction: str = Field(min_length=1, max_length=80)
    negative_direction: str = Field(min_length=1, max_length=80)

    @model_validator(mode="after")
    def validate_line(self):
        if self.x1 == self.x2 and self.y1 == self.y2:
            raise ValueError("Counting line endpoints must be different")
        if self.positive_direction.strip() == self.negative_direction.strip():
            raise ValueError("Direction labels must be different")
        return self


class CameraStreamOut(BaseModel):
    id: UUID
    device_id: UUID
    status: str
    last_checked_at: datetime | None
    last_frame_at: datetime | None
    last_error: str | None
    detection_status: str
    last_detection_at: datetime | None
    last_vehicle_count: int | None
    count_line_x1: float | None
    count_line_y1: float | None
    count_line_x2: float | None
    count_line_y2: float | None
    positive_direction: str | None
    negative_direction: str | None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DeviceObservationCreate(BaseModel):
    observed_at: datetime
    vehicle_count: int = Field(ge=0, le=100000)
    average_speed_kph: float | None = Field(default=None, ge=0, le=250)

    @model_validator(mode="after")
    def observed_at_requires_timezone(self):
        if self.observed_at.tzinfo is None:
            raise ValueError("observed_at must include a timezone")
        return self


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
    device_id: UUID | None = None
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


def create_access_token(user: User) -> str:
    now = datetime.now(timezone.utc)
    payload = {"sub": str(user.id), "role": user.role, "iat": now, "exp": now + timedelta(minutes=settings.access_token_minutes)}
    return jwt.encode(payload, settings.jwt_secret, algorithm="HS256")


def get_current_user(authorization: str | None = Header(default=None), db=Depends(get_db)) -> User:
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Authentication required", headers={"WWW-Authenticate": "Bearer"})
    token = authorization[7:].strip()
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        user_id = UUID(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, ValueError):
        raise HTTPException(status_code=401, detail="Invalid or expired access token", headers={"WWW-Authenticate": "Bearer"})
    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise HTTPException(status_code=401, detail="User account is inactive or unavailable")
    return user


def require_roles(*roles: UserRole):
    def dependency(user: User = Depends(get_current_user)):
        if user.role not in {role.value for role in roles}:
            raise HTTPException(status_code=403, detail="You do not have permission to perform this action")
        return user
    return dependency


def require_ingestion_key(x_ingestion_key: str | None = Header(default=None)):
    if not x_ingestion_key or not compare_digest(x_ingestion_key, settings.ingestion_key):
        raise HTTPException(status_code=401, detail="Invalid ingestion key")


def audit(db, actor: User | None, action: str, resource_type: str, resource_id: str | None = None, details: dict | None = None):
    db.add(AuditLog(actor_user_id=actor.id if actor else None, action=action, resource_type=resource_type,
                    resource_id=resource_id, details=json.dumps(details) if details else None))


def segment_location_values(payload: SegmentCreate | SegmentUpdate) -> dict:
    values = payload.model_dump(exclude_unset=True, exclude={"latitude", "longitude"})
    if payload.latitude is not None and payload.longitude is not None:
        values["location"] = WKTElement(f"POINT({payload.longitude} {payload.latitude})", srid=4326)
    return values


app = FastAPI(title="UrbanFlow API", description="Lagos traffic intelligence and road operations API.", version="0.4.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173", "http://localhost:8080"],
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "Authorization", "X-Ingestion-Key", "X-Device-Key"],
)


@app.get("/health")
def health(db=Depends(get_db)):
    db.execute(select(1))
    return {"status": "ok", "service": "urbanflow-api", "timestamp": datetime.now(timezone.utc)}


@app.post("/api/v1/auth/login")
def login(payload: LoginIn, db=Depends(get_db)):
    user = db.scalar(select(User).where(func.lower(User.email) == payload.email.lower()))
    if user is None or not user.is_active or not password_hash.verify(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"access_token": create_access_token(user), "token_type": "bearer", "expires_in": settings.access_token_minutes * 60,
            "user": UserOut.model_validate(user)}


@app.get("/api/v1/auth/me", response_model=UserOut)
def current_user(user: User = Depends(get_current_user)):
    return user


@app.post("/api/v1/users", response_model=UserOut, status_code=201)
def create_user(payload: UserCreate, db=Depends(get_db), actor: User = Depends(require_roles(UserRole.admin))):
    email = payload.email.lower()
    if db.scalar(select(User).where(func.lower(User.email) == email)):
        raise HTTPException(status_code=409, detail="A user with this email already exists")
    user = User(email=email, full_name=payload.full_name, password_hash=password_hash.hash(payload.password), role=payload.role.value)
    db.add(user)
    db.flush()
    audit(db, actor, "user.created", "user", str(user.id), {"email": email, "role": user.role})
    db.commit()
    db.refresh(user)
    return user


@app.get("/api/v1/users", response_model=list[UserOut])
def list_users(db=Depends(get_db), _actor: User = Depends(require_roles(UserRole.admin))):
    return list(db.scalars(select(User).order_by(User.created_at.desc())))


@app.get("/api/v1/audit-logs")
def list_audit_logs(limit: int = Query(default=100, ge=1, le=500), db=Depends(get_db),
                    _actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    rows = db.scalars(select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit))
    return [{"id": row.id, "actor_user_id": row.actor_user_id, "action": row.action,
             "resource_type": row.resource_type, "resource_id": row.resource_id,
             "details": row.details, "created_at": row.created_at} for row in rows]


@app.post("/api/v1/segments", response_model=SegmentOut, status_code=201)
def create_segment(payload: SegmentCreate, db=Depends(get_db), actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    segment = RoadSegment(**segment_location_values(payload))
    db.add(segment)
    db.flush()
    audit(db, actor, "segment.created", "road_segment", str(segment.id), {"name": segment.name})
    db.commit()
    db.refresh(segment)
    return segment


@app.get("/api/v1/segments", response_model=list[SegmentOut])
def list_segments(area: str | None = None, include_archived: bool = False,
                  limit: int = Query(default=100, ge=1, le=500), offset: int = Query(default=0, ge=0), db=Depends(get_db)):
    stmt = select(RoadSegment).order_by(RoadSegment.name).limit(limit).offset(offset)
    if area:
        stmt = stmt.where(RoadSegment.area.ilike(f"%{area}%"))
    if not include_archived:
        stmt = stmt.where(RoadSegment.is_active.is_(True))
    return list(db.scalars(stmt))


@app.get("/api/v1/segments/{segment_id}", response_model=SegmentOut)
def get_segment(segment_id: UUID, db=Depends(get_db)):
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    return segment


@app.patch("/api/v1/segments/{segment_id}", response_model=SegmentOut)
def update_segment(segment_id: UUID, payload: SegmentUpdate, db=Depends(get_db),
                   actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    for key, value in segment_location_values(payload).items():
        setattr(segment, key, value)
    audit(db, actor, "segment.updated", "road_segment", str(segment.id), payload.model_dump(exclude_unset=True))
    db.commit()
    db.refresh(segment)
    return segment


@app.put("/api/v1/segments/{segment_id}/geometry")
def update_segment_geometry(segment_id: UUID, payload: SegmentGeometryUpdate, db=Depends(get_db),
                            actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    """Set an operator-verified WGS84 road centerline; coordinates are [longitude, latitude]."""
    segment = db.get(RoadSegment, segment_id)
    if segment is None or not segment.is_active:
        raise HTTPException(status_code=404, detail="Active road segment not found")
    pairs = ", ".join(f"{longitude} {latitude}" for longitude, latitude in payload.coordinates)
    segment.route_geometry = WKTElement(f"LINESTRING({pairs})", srid=4326)
    audit(db, actor, "segment.geometry_updated", "road_segment", str(segment.id),
          {"vertex_count": len(payload.coordinates), "coordinate_order": "longitude,latitude"})
    db.commit()
    return {"segment_id": str(segment.id), "geometry_status": "operator_supplied",
            "vertex_count": len(payload.coordinates), "coordinate_order": "longitude,latitude"}


@app.get("/api/v1/segments/geometry/geojson")
def export_segment_geometries(
    db=Depends(get_db),
    _actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    """Export active operator-supplied centerlines as an editable GeoJSON FeatureCollection."""
    rows = db.execute(select(
        RoadSegment.id, RoadSegment.name, RoadSegment.area,
        func.ST_AsGeoJSON(RoadSegment.route_geometry).label("geometry"),
    ).where(RoadSegment.is_active.is_(True), RoadSegment.route_geometry.is_not(None))
      .order_by(RoadSegment.name)).all()
    return {
        "type": "FeatureCollection",
        "features": [{
            "type": "Feature",
            "geometry": json.loads(row.geometry),
            "properties": {"segment_id": str(row.id), "id": str(row.id), "name": row.name, "area": row.area},
        } for row in rows],
    }


@app.put("/api/v1/segments/geometry/bulk")
def import_segment_geometries(
    payload: SegmentGeometryBulkImport,
    db=Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    """Atomically replace centerlines for active existing segments; never creates segments."""
    ids = [item.segment_id for item in payload.features]
    segments = list(db.scalars(select(RoadSegment).where(
        RoadSegment.id.in_(ids), RoadSegment.is_active.is_(True)
    )))
    by_id = {segment.id: segment for segment in segments}
    missing = [str(segment_id) for segment_id in ids if segment_id not in by_id]
    if missing:
        raise HTTPException(status_code=422, detail={
            "message": "Import contains unknown or archived road segments; no geometries were changed.",
            "segment_ids": missing,
        })
    try:
        for item in payload.features:
            pairs = ", ".join(f"{longitude} {latitude}" for longitude, latitude in item.coordinates)
            by_id[item.segment_id].route_geometry = WKTElement(f"LINESTRING({pairs})", srid=4326)
        audit(db, actor, "segment.geometry_bulk_imported", "road_segment", None, {
            "segment_count": len(payload.features),
            "vertex_count": sum(len(item.coordinates) for item in payload.features),
            "segment_ids": [str(segment_id) for segment_id in ids],
            "coordinate_order": "longitude,latitude",
        })
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {
        "imported_segments": len(payload.features),
        "vertex_count": sum(len(item.coordinates) for item in payload.features),
        "geometry_status": "operator_supplied",
    }


@app.delete("/api/v1/segments/{segment_id}/geometry", status_code=204)
def clear_segment_geometry(segment_id: UUID, db=Depends(get_db),
                           actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    segment.route_geometry = None
    audit(db, actor, "segment.geometry_cleared", "road_segment", str(segment.id))
    db.commit()
    return None


@app.delete("/api/v1/segments/{segment_id}", status_code=204)
def archive_segment(segment_id: UUID, db=Depends(get_db), actor: User = Depends(require_roles(UserRole.admin))):
    segment = db.get(RoadSegment, segment_id)
    if segment is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    if segment.is_active:
        segment.is_active = False
        audit(db, actor, "segment.archived", "road_segment", str(segment.id), {"name": segment.name})
        db.commit()
    return None


@app.post("/api/v1/incidents", response_model=IncidentOut, status_code=201)
def create_incident(payload: IncidentCreate, db=Depends(get_db),
                    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    if payload.occurred_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="occurred_at must include a timezone")
    if payload.segment_id:
        segment = db.get(RoadSegment, payload.segment_id)
        if segment is None or not segment.is_active:
            raise HTTPException(status_code=404, detail="Active road segment not found")
    incident = Incident(**payload.model_dump(exclude={"latitude", "longitude"}),
                        latitude=payload.latitude, longitude=payload.longitude,
                        location=WKTElement(f"POINT({payload.longitude} {payload.latitude})", srid=4326),
                        reported_by=actor.id)
    db.add(incident)
    db.flush()
    audit(db, actor, "incident.reported", "incident", str(incident.id),
          {"type": incident.incident_type, "severity": incident.severity})
    db.commit()
    db.refresh(incident)
    return incident


@app.get("/api/v1/incidents", response_model=list[IncidentOut])
def list_incidents(status_filter: str | None = Query(default=None, alias="status"),
                   severity: str | None = None, limit: int = Query(default=100, ge=1, le=500),
                   offset: int = Query(default=0, ge=0), db=Depends(get_db),
                   _actor: User = Depends(get_current_user)):
    stmt = select(Incident).order_by(Incident.created_at.desc()).limit(limit).offset(offset)
    if status_filter:
        if status_filter not in {"reported", "acknowledged", "dispatched", "on_scene", "resolved", "dismissed"}:
            raise HTTPException(status_code=422, detail="Invalid incident status")
        stmt = stmt.where(Incident.status == status_filter)
    if severity:
        if severity not in {"low", "medium", "high", "critical"}:
            raise HTTPException(status_code=422, detail="Invalid incident severity")
        stmt = stmt.where(Incident.severity == severity)
    return list(db.scalars(stmt))


@app.get("/api/v1/incidents/assignees")
def incident_assignees(db=Depends(get_db),
                       _actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    users = db.scalars(select(User).where(User.is_active.is_(True),
                         User.role.in_([UserRole.admin.value, UserRole.operator.value]))
                       .order_by(User.full_name))
    return [{"id": user.id, "full_name": user.full_name, "role": user.role} for user in users]


@app.get("/api/v1/incidents/map")
def incidents_map(db=Depends(get_db), _actor: User = Depends(get_current_user)):
    rows = db.execute(select(Incident.id, Incident.title, Incident.incident_type, Incident.severity,
                             Incident.status, Incident.latitude, Incident.longitude, Incident.created_at)
                      .where(Incident.status.not_in(["resolved", "dismissed"]))
                      .order_by(Incident.created_at.desc())).all()
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": {"type": "Point", "coordinates": [row.longitude, row.latitude]},
         "properties": {"id": str(row.id), "title": row.title, "incident_type": row.incident_type,
                        "severity": row.severity, "status": row.status, "created_at": row.created_at.isoformat()}}
        for row in rows]}


@app.patch("/api/v1/incidents/{incident_id}", response_model=IncidentOut)
def update_incident(incident_id: UUID, payload: IncidentUpdate, db=Depends(get_db),
                    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    changes = payload.model_dump(exclude_unset=True)
    if "assigned_to" in changes and changes["assigned_to"] is not None:
        assignee = db.get(User, changes["assigned_to"])
        if assignee is None or not assignee.is_active or assignee.role not in {UserRole.admin.value, UserRole.operator.value}:
            raise HTTPException(status_code=422, detail="Assignee must be an active administrator or operator")
    previous_status = incident.status
    for key, value in changes.items():
        setattr(incident, key, value)
    if incident.status == "resolved" and previous_status != "resolved":
        incident.resolved_at = datetime.now(timezone.utc)
    elif incident.status != "resolved":
        incident.resolved_at = None
    audit(db, actor, "incident.updated", "incident", str(incident.id),
          {key: str(value) if isinstance(value, UUID) else value for key, value in changes.items()})
    db.commit()
    db.refresh(incident)
    return incident


@app.get("/api/v1/incidents/{incident_id}", response_model=IncidentOut)
def get_incident(incident_id: UUID, db=Depends(get_db), _actor: User = Depends(get_current_user)):
    incident = db.get(Incident, incident_id)
    if incident is None:
        raise HTTPException(status_code=404, detail="Incident not found")
    return incident


def device_key_hash(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def authenticate_device(raw_key: str | None, db) -> Device:
    if not raw_key:
        raise HTTPException(status_code=401, detail="Device credential required")
    device = db.scalar(select(Device).where(Device.key_hash == device_key_hash(raw_key)))
    if device is None or not device.is_active:
        raise HTTPException(status_code=401, detail="Invalid or disabled device credential")
    return device


@app.post("/api/v1/devices", status_code=201)
def register_device(payload: DeviceCreate, db=Depends(get_db),
                    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    segment = db.get(RoadSegment, payload.segment_id)
    if segment is None or not segment.is_active:
        raise HTTPException(status_code=404, detail="Active road segment not found")
    if payload.external_id and db.scalar(select(Device).where(Device.external_id == payload.external_id)):
        raise HTTPException(status_code=409, detail="A device with this external ID already exists")
    raw_key = "uf_dev_" + secrets.token_urlsafe(36)
    device = Device(**payload.model_dump(), key_hash=device_key_hash(raw_key), created_by=actor.id)
    db.add(device)
    db.flush()
    audit(db, actor, "device.registered", "device", str(device.id),
          {"device_type": device.device_type, "segment_id": str(device.segment_id)})
    db.commit()
    db.refresh(device)
    return {"device": DeviceOut.model_validate(device), "device_key": raw_key}


@app.get("/api/v1/devices", response_model=list[DeviceOut])
def list_devices(db=Depends(get_db), _actor: User = Depends(get_current_user)):
    return list(db.scalars(select(Device).order_by(Device.created_at.desc())))


@app.patch("/api/v1/devices/{device_id}", response_model=DeviceOut)
def update_device(device_id: UUID, payload: DeviceUpdate, db=Depends(get_db),
                  actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    device.is_active = payload.is_active
    if device.device_type == "camera":
        stream = db.scalar(select(CameraStream).where(CameraStream.device_id == device.id))
        if stream is not None:
            stream.status = "pending" if payload.is_active else "disabled"
            if not payload.is_active:
                stream.last_error = "Camera device is disabled"
    audit(db, actor, "device.enabled" if payload.is_active else "device.disabled",
          "device", str(device.id), {"is_active": payload.is_active})
    db.commit()
    db.refresh(device)
    return device


@app.post("/api/v1/devices/{device_id}/rotate-key")
def rotate_device_key(device_id: UUID, db=Depends(get_db),
                      actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    device = db.get(Device, device_id)
    if device is None:
        raise HTTPException(status_code=404, detail="Device not found")
    raw_key = "uf_dev_" + secrets.token_urlsafe(36)
    device.key_hash = device_key_hash(raw_key)
    audit(db, actor, "device.credential_rotated", "device", str(device.id))
    db.commit()
    return {"device_id": device.id, "device_key": raw_key}


def camera_fernet() -> Fernet:
    if not settings.camera_stream_encryption_key:
        raise HTTPException(status_code=503, detail="Camera stream encryption is not configured")
    try:
        return Fernet(settings.camera_stream_encryption_key.encode("ascii"))
    except (ValueError, TypeError):
        raise HTTPException(status_code=503, detail="Camera stream encryption key is invalid")


@app.put("/api/v1/devices/{device_id}/camera-stream", response_model=CameraStreamOut)
def configure_camera_stream(device_id: UUID, payload: CameraStreamCreate, db=Depends(get_db),
                             actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    device = db.get(Device, device_id)
    if device is None or device.device_type != "camera":
        raise HTTPException(status_code=404, detail="Camera device not found")
    cipher = camera_fernet()
    encrypted = cipher.encrypt(payload.stream_url.encode("utf-8")).decode("ascii")
    stream = db.scalar(select(CameraStream).where(CameraStream.device_id == device.id))
    if stream is None:
        stream = CameraStream(device_id=device.id, encrypted_url=encrypted, status="pending")
        db.add(stream)
    else:
        stream.encrypted_url = encrypted
        stream.status = "pending"
        stream.last_error = None
    audit(db, actor, "camera_stream.configured", "device", str(device.id), {"protocol": urlsplit(payload.stream_url).scheme})
    db.commit()
    db.refresh(stream)
    return stream


@app.put("/api/v1/devices/{device_id}/counting-line", response_model=CameraStreamOut)
def configure_counting_line(device_id: UUID, payload: CameraCountingLineUpdate, db=Depends(get_db),
                            actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    device = db.get(Device, device_id)
    if device is None or device.device_type != "camera":
        raise HTTPException(status_code=404, detail="Camera device not found")
    stream = db.scalar(select(CameraStream).where(CameraStream.device_id == device.id))
    if stream is None:
        raise HTTPException(status_code=409, detail="Configure the camera stream before its counting line")
    stream.count_line_x1, stream.count_line_y1 = payload.x1, payload.y1
    stream.count_line_x2, stream.count_line_y2 = payload.x2, payload.y2
    stream.positive_direction = payload.positive_direction.strip()
    stream.negative_direction = payload.negative_direction.strip()
    audit(db, actor, "camera.counting_line_configured", "device", str(device.id),
          {"positive_direction": stream.positive_direction, "negative_direction": stream.negative_direction})
    db.commit()
    db.refresh(stream)
    return stream


@app.get("/api/v1/devices/{device_id}/vehicle-flow")
def get_vehicle_flow(device_id: UUID, since: datetime | None = None,
                     limit: int = Query(default=100, ge=1, le=1000), db=Depends(get_db),
                     _actor: User = Depends(get_current_user)):
    device = db.get(Device, device_id)
    if device is None or device.device_type != "camera":
        raise HTTPException(status_code=404, detail="Camera device not found")
    if since is not None and since.tzinfo is None:
        raise HTTPException(status_code=422, detail="since must include a timezone offset")
    stmt = select(VehicleFlowCount).where(VehicleFlowCount.device_id == device_id)
    if since is not None:
        stmt = stmt.where(VehicleFlowCount.counted_at >= since)
    rows = db.scalars(stmt.order_by(VehicleFlowCount.counted_at.desc()).limit(limit))
    return [{"id": row.id, "direction": row.direction, "vehicle_count": row.vehicle_count,
             "window_started_at": row.window_started_at, "counted_at": row.counted_at} for row in rows]


@app.get("/api/v1/camera-streams", response_model=list[CameraStreamOut])
def list_camera_streams(db=Depends(get_db), _actor: User = Depends(get_current_user)):
    return list(db.scalars(select(CameraStream).order_by(CameraStream.updated_at.desc())))


@app.delete("/api/v1/devices/{device_id}/camera-stream", status_code=204)
def remove_camera_stream(device_id: UUID, db=Depends(get_db),
                         actor: User = Depends(require_roles(UserRole.admin, UserRole.operator))):
    device = db.get(Device, device_id)
    if device is None or device.device_type != "camera":
        raise HTTPException(status_code=404, detail="Camera device not found")
    stream = db.scalar(select(CameraStream).where(CameraStream.device_id == device.id))
    if stream is not None:
        db.delete(stream)
        audit(db, actor, "camera_stream.removed", "device", str(device.id))
        db.commit()
    return None


@app.post("/api/v1/device-ingest/heartbeat")
def device_heartbeat(x_device_key: str | None = Header(default=None), db=Depends(get_db)):
    device = authenticate_device(x_device_key, db)
    device.last_seen_at = datetime.now(timezone.utc)
    db.commit()
    return {"status": "ok", "device_id": device.id, "server_time": device.last_seen_at}


@app.post("/api/v1/device-ingest/observations", response_model=ObservationOut, status_code=201)
def ingest_device_observation(payload: DeviceObservationCreate,
                               x_device_key: str | None = Header(default=None), db=Depends(get_db)):
    device = authenticate_device(x_device_key, db)
    segment = db.get(RoadSegment, device.segment_id)
    if segment is None or not segment.is_active:
        raise HTTPException(status_code=409, detail="The device's assigned road segment is unavailable")
    now = datetime.now(timezone.utc)
    observation = TrafficObservation(segment_id=device.segment_id, observed_at=payload.observed_at,
                                     vehicle_count=payload.vehicle_count,
                                     average_speed_kph=payload.average_speed_kph,
                                     source=device.device_type, device_id=device.id)
    device.last_seen_at = now
    device.last_observation_at = now
    db.add(observation)
    db.commit()
    db.refresh(observation)
    return observation


@app.post("/api/v1/observations", response_model=ObservationOut, status_code=201)
def create_observation(payload: ObservationCreate, db=Depends(get_db), _=Depends(require_ingestion_key)):
    if payload.observed_at.tzinfo is None:
        raise HTTPException(status_code=422, detail="observed_at must include a timezone")
    segment = db.get(RoadSegment, payload.segment_id)
    if segment is None or not segment.is_active:
        raise HTTPException(status_code=404, detail="Active road segment not found")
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
    latest = db.scalar(select(TrafficObservation).where(TrafficObservation.segment_id == segment_id)
                        .order_by(TrafficObservation.observed_at.desc(), TrafficObservation.created_at.desc()).limit(1))
    if latest is None:
        return {"segment_id": segment_id, "segment_name": segment.name, "condition": Condition.unknown, "latest_observation": None}
    return {"segment_id": segment_id, "segment_name": segment.name, "condition": classify(latest.average_speed_kph),
            "latest_observation": ObservationOut.model_validate(latest)}


@app.get("/api/v1/segments/{segment_id}/history", response_model=list[ObservationOut])
def segment_history(segment_id: UUID, since: datetime | None = None, until: datetime | None = None,
                   limit: int = Query(default=100, ge=1, le=1000), db=Depends(get_db)):
    if db.get(RoadSegment, segment_id) is None:
        raise HTTPException(status_code=404, detail="Road segment not found")
    if (since and since.tzinfo is None) or (until and until.tzinfo is None):
        raise HTTPException(status_code=422, detail="since and until must include timezone offsets")
    if since and until and since > until:
        raise HTTPException(status_code=422, detail="since must be earlier than until")
    stmt = select(TrafficObservation).where(TrafficObservation.segment_id == segment_id)
    if since:
        stmt = stmt.where(TrafficObservation.observed_at >= since)
    if until:
        stmt = stmt.where(TrafficObservation.observed_at <= until)
    return list(db.scalars(stmt.order_by(TrafficObservation.observed_at.desc()).limit(limit)))


@app.get("/api/v1/segments/map")
def segments_map(db=Depends(get_db)):
    rows = db.execute(select(RoadSegment.id, RoadSegment.name, RoadSegment.area,
                             func.ST_AsGeoJSON(RoadSegment.location).label("geometry"))
                      .where(RoadSegment.location.is_not(None), RoadSegment.is_active.is_(True))).all()
    return {"type": "FeatureCollection", "features": [
        {"type": "Feature", "geometry": json.loads(row.geometry),
         "properties": {"id": str(row.id), "name": row.name, "area": row.area}} for row in rows]}


@app.get("/api/v1/traffic/flow-analytics")
def traffic_flow_analytics(
    hours: int = Query(default=24, ge=1, le=168),
    bucket_minutes: int = Query(default=15),
    segment_id: UUID | None = None,
    db=Depends(get_db),
    _actor: User = Depends(get_current_user),
):
    """Directional crossing volume; deliberately does not infer congestion."""
    if bucket_minutes not in {5, 15, 60}:
        raise HTTPException(status_code=422, detail="bucket_minutes must be 5, 15 or 60")
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=hours)
    query = (
        select(VehicleFlowCount)
        .join(RoadSegment, RoadSegment.id == VehicleFlowCount.segment_id)
        .where(
            RoadSegment.is_active.is_(True),
            VehicleFlowCount.counted_at >= since - timedelta(days=28),
            VehicleFlowCount.counted_at < now,
        )
        .order_by(VehicleFlowCount.counted_at)
    )
    if segment_id is not None:
        segment = db.get(RoadSegment, segment_id)
        if segment is None or not segment.is_active:
            raise HTTPException(status_code=404, detail="Active road segment not found")
        query = query.where(VehicleFlowCount.segment_id == segment_id)
    rows = list(db.scalars(query))
    from app.traffic_analytics import build_flow_analytics
    result = build_flow_analytics(rows, since, now, bucket_minutes)
    names = {
        str(segment.id): {"name": segment.name, "area": segment.area}
        for segment in db.scalars(select(RoadSegment).where(RoadSegment.is_active.is_(True)))
    }
    for item in result["segments"]:
        item.update(names.get(item["segment_id"], {"name": "Unknown segment", "area": None}))
    result["generated_at"] = now.isoformat()
    return result



@app.get("/api/v1/traffic/congestion")
def traffic_congestion(
    window_minutes: int = Query(default=30, ge=10, le=120),
    db=Depends(get_db),
    _actor: User = Depends(get_current_user),
):
    """Assess congestion only from recent measured speeds and configured segment baselines."""
    from app.congestion_intelligence import assess_congestion
    now = datetime.now(timezone.utc)
    since = now - timedelta(minutes=window_minutes)
    rows = db.execute(
        select(TrafficObservation, RoadSegment)
        .join(RoadSegment, RoadSegment.id == TrafficObservation.segment_id)
        .where(
            RoadSegment.is_active.is_(True),
            TrafficObservation.observed_at >= since,
            TrafficObservation.observed_at <= now,
            TrafficObservation.average_speed_kph.is_not(None),
            TrafficObservation.average_speed_kph >= 0,
        )
        .order_by(TrafficObservation.observed_at)
    ).all()
    grouped = {}
    for observation, segment in rows:
        grouped.setdefault(str(segment.id), {"segment": segment, "observations": []})["observations"].append(observation)
    segments = []
    for item in db.scalars(select(RoadSegment).where(RoadSegment.is_active.is_(True))):
        record = grouped.get(str(item.id), {"segment": item, "observations": []})
        segments.append(assess_congestion(
            record["segment"], record["observations"], now, window_minutes
        ))
    assessed = [item for item in segments if item["status"] not in {"insufficient_data", "not_calibrated"}]
    return {
        "generated_at": now.isoformat(),
        "window_minutes": window_minutes,
        "segments": segments,
        "summary": {
            "assessed_segments": len(assessed),
            "insufficient_data": sum(1 for item in segments if item["status"] == "insufficient_data"),
            "not_calibrated": sum(1 for item in segments if item["status"] == "not_calibrated"),
            "congested_segments": sum(1 for item in assessed if item["status"] in {"moderate", "heavy", "severe"}),
        },
        "method": "rolling measured-speed median versus operator-configured free-flow reference; persistence requires at least two populated 10-minute buckets",
    }


@app.get("/api/v1/traffic/predictions")
def traffic_predictions(
    horizon_minutes: int = Query(default=30, ge=10, le=60),
    db=Depends(get_db),
    _actor: User = Depends(get_current_user),
):
    """Short-horizon speed trend extrapolation; unavailable until enough real samples exist."""
    from app.congestion_intelligence import predict_segment_speed
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=2)
    rows = db.execute(
        select(TrafficObservation, RoadSegment)
        .join(RoadSegment, RoadSegment.id == TrafficObservation.segment_id)
        .where(
            RoadSegment.is_active.is_(True),
            TrafficObservation.observed_at >= since,
            TrafficObservation.observed_at <= now,
            TrafficObservation.average_speed_kph.is_not(None),
            TrafficObservation.average_speed_kph >= 0,
        )
        .order_by(TrafficObservation.observed_at)
    ).all()
    grouped = {}
    for observation, segment in rows:
        grouped.setdefault(str(segment.id), {"segment": segment, "observations": []})["observations"].append(observation)
    predictions = []
    for segment in db.scalars(select(RoadSegment).where(RoadSegment.is_active.is_(True))):
        record = grouped.get(str(segment.id), {"segment": segment, "observations": []})
        predictions.append(predict_segment_speed(
            record["segment"], record["observations"], now, horizon_minutes
        ))
    return {
        "generated_at": now.isoformat(),
        "horizon_minutes": horizon_minutes,
        "predictions": predictions,
        "method": "ordinary least-squares trend over recent 10-minute median speed buckets; requires six measured observations across three buckets; not a route ETA",
    }


@app.post("/api/v1/road-connections", response_model=RoadConnectionOut, status_code=201)
def create_road_connection(
    payload: RoadConnectionCreate,
    db=Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    if payload.from_segment_id == payload.to_segment_id:
        raise HTTPException(status_code=422, detail="A road connection must link two different segments")
    source = db.get(RoadSegment, payload.from_segment_id)
    target = db.get(RoadSegment, payload.to_segment_id)
    if source is None or target is None or not source.is_active or not target.is_active:
        raise HTTPException(status_code=404, detail="Both connected road segments must exist and be active")
    duplicate = db.scalar(select(RoadConnection).where(
        RoadConnection.from_segment_id == payload.from_segment_id,
        RoadConnection.to_segment_id == payload.to_segment_id,
        RoadConnection.is_active.is_(True),
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="An active connection already exists for this direction")
    connection = RoadConnection(**payload.model_dump(), created_by=actor.id)
    db.add(connection)
    audit(db, actor, "road_connection.created", "road_connection", details={
        "from_segment_id": str(payload.from_segment_id),
        "to_segment_id": str(payload.to_segment_id),
        "distance_km": payload.distance_km,
    })
    db.commit()
    db.refresh(connection)
    return connection


@app.get("/api/v1/road-connections", response_model=list[RoadConnectionOut])
def list_road_connections(
    include_inactive: bool = False,
    db=Depends(get_db),
    _actor: User = Depends(get_current_user),
):
    query = select(RoadConnection).order_by(RoadConnection.created_at.desc())
    if not include_inactive:
        query = query.where(RoadConnection.is_active.is_(True))
    return list(db.scalars(query))


@app.delete("/api/v1/road-connections/{connection_id}", status_code=204)
def archive_road_connection(
    connection_id: UUID,
    db=Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    connection = db.get(RoadConnection, connection_id)
    if connection is None or not connection.is_active:
        raise HTTPException(status_code=404, detail="Active road connection not found")
    connection.is_active = False
    dependent_rules = list(db.scalars(select(TurnRestriction).where(
        TurnRestriction.is_active.is_(True),
    )))
    archived_rule_ids = []
    for rule in dependent_rules:
        if rule.incoming_connection_id == connection.id or rule.outgoing_connection_id == connection.id:
            rule.is_active = False
            archived_rule_ids.append(str(rule.id))
    audit(db, actor, "road_connection.archived", "road_connection", str(connection.id),
          details={"dependent_turn_restrictions_archived": len(archived_rule_ids)})
    db.commit()
    return None




@app.post("/api/v1/turn-restrictions", response_model=TurnRestrictionOut, status_code=201)
def create_turn_restriction(
    payload: TurnRestrictionCreate,
    db=Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    if payload.incoming_connection_id == payload.outgoing_connection_id:
        raise HTTPException(status_code=422, detail="A turn restriction must reference two different road connections")
    incoming = db.get(RoadConnection, payload.incoming_connection_id)
    outgoing = db.get(RoadConnection, payload.outgoing_connection_id)
    if incoming is None or outgoing is None or not incoming.is_active or not outgoing.is_active:
        raise HTTPException(status_code=404, detail="Both referenced road connections must exist and be active")
    if incoming.to_segment_id != outgoing.from_segment_id:
        raise HTTPException(status_code=422, detail="The incoming connection must end at the segment where the outgoing connection begins")
    duplicate = db.scalar(select(TurnRestriction).where(
        TurnRestriction.incoming_connection_id == incoming.id,
        TurnRestriction.outgoing_connection_id == outgoing.id,
        TurnRestriction.is_active.is_(True),
    ))
    if duplicate:
        raise HTTPException(status_code=409, detail="An active turn rule already exists for this movement")
    rule = TurnRestriction(**payload.model_dump(), created_by=actor.id)
    db.add(rule)
    audit(db, actor, "turn_restriction.created", "turn_restriction", details={
        "incoming_connection_id": str(incoming.id),
        "outgoing_connection_id": str(outgoing.id),
        "restriction_type": payload.restriction_type,
        "description": payload.description,
    })
    db.commit()
    db.refresh(rule)
    return rule


@app.get("/api/v1/turn-restrictions", response_model=list[TurnRestrictionOut])
def list_turn_restrictions(
    include_inactive: bool = False,
    db=Depends(get_db),
    _actor: User = Depends(require_roles(UserRole.admin, UserRole.operator, UserRole.analyst, UserRole.viewer)),
):
    query = select(TurnRestriction).order_by(TurnRestriction.created_at.desc())
    if not include_inactive:
        query = query.where(TurnRestriction.is_active.is_(True))
    return list(db.scalars(query))


@app.delete("/api/v1/turn-restrictions/{restriction_id}", status_code=204)
def archive_turn_restriction(
    restriction_id: UUID,
    db=Depends(get_db),
    actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    rule = db.get(TurnRestriction, restriction_id)
    if rule is None or not rule.is_active:
        raise HTTPException(status_code=404, detail="Active turn restriction not found")
    rule.is_active = False
    audit(db, actor, "turn_restriction.archived", "turn_restriction", str(rule.id))
    db.commit()
    return None


@app.get("/api/v1/road-network/validation")
def validate_road_network(
    db=Depends(get_db),
    _actor: User = Depends(require_roles(UserRole.admin, UserRole.operator)),
):
    """Read-only diagnostics for mapped segments, centerlines and directed junctions."""
    from app.route_intelligence import validate_road_network_topology
    rows = db.execute(select(
        RoadSegment.id, RoadSegment.name, RoadSegment.area,
        func.ST_AsGeoJSON(RoadSegment.location).label("location_geojson"),
        func.ST_AsGeoJSON(RoadSegment.route_geometry).label("route_geojson"),
    ).where(RoadSegment.is_active.is_(True)).order_by(RoadSegment.name)).all()
    segments = [{
        "id": str(row.id), "name": row.name, "area": row.area,
        "has_location": row.location_geojson is not None,
        "geometry": json.loads(row.route_geojson)["coordinates"] if row.route_geojson else None,
    } for row in rows]
    connections = [{
        "id": str(edge.id), "from": str(edge.from_segment_id), "to": str(edge.to_segment_id),
        "distance_km": float(edge.distance_km),
    } for edge in db.scalars(select(RoadConnection).where(RoadConnection.is_active.is_(True)))]
    result = validate_road_network_topology(segments, connections, endpoint_tolerance_m=40)
    result["generated_at"] = datetime.now(timezone.utc).isoformat()
    return result


@app.get("/api/v1/routes/plan")
def plan_routes(
    origin_latitude: float = Query(ge=-90, le=90),
    origin_longitude: float = Query(ge=-180, le=180),
    destination_latitude: float = Query(ge=-90, le=90),
    destination_longitude: float = Query(ge=-180, le=180),
    alternatives: int = Query(default=3, ge=1, le=3),
    db=Depends(get_db),
    # Public, read-only commuter endpoint. It exposes route geometry and traffic
    # quality only; authority management APIs remain authenticated.
):
    """Plan a commuter route on the operator-configured road graph."""
    from app.route_intelligence import plan_route_options, haversine_km, build_route_maneuvers
    now = datetime.now(timezone.utc)
    segments = list(db.scalars(select(RoadSegment).where(
        RoadSegment.is_active.is_(True), RoadSegment.location.is_not(None)
    )))
    if len(segments) < 2:
        raise HTTPException(status_code=422, detail="At least two mapped active road segments are required")
    coordinates = db.execute(select(
        RoadSegment.id,
        func.ST_X(RoadSegment.location).label("longitude"),
        func.ST_Y(RoadSegment.location).label("latitude"),
        func.ST_AsGeoJSON(RoadSegment.route_geometry).label("route_geometry"),
    ).where(RoadSegment.is_active.is_(True), RoadSegment.location.is_not(None))).all()
    coordinate_rows = list(coordinates)
    coords = {str(row.id): (float(row.latitude), float(row.longitude)) for row in coordinate_rows}
    geometry_by_id = {str(row.id): (json.loads(row.route_geometry)["coordinates"] if row.route_geometry else None) for row in coordinate_rows}
    segment_by_id = {str(segment.id): segment for segment in segments}
    origin_id = min(coords, key=lambda key: haversine_km(origin_latitude, origin_longitude, *coords[key]))
    destination_id = min(coords, key=lambda key: haversine_km(destination_latitude, destination_longitude, *coords[key]))
    origin_snap = haversine_km(origin_latitude, origin_longitude, *coords[origin_id])
    destination_snap = haversine_km(destination_latitude, destination_longitude, *coords[destination_id])
    if origin_snap > 2 or destination_snap > 2:
        raise HTTPException(status_code=422, detail="A requested point is more than 2 km from the mapped road network; add nearby road segments.")
    if origin_id == destination_id:
        raise HTTPException(status_code=422, detail="Origin and destination snap to the same road segment; choose points farther apart.")
    connections = list(db.scalars(select(RoadConnection).where(RoadConnection.is_active.is_(True))))
    latest_rows = db.execute(
        select(TrafficObservation.segment_id, TrafficObservation.average_speed_kph, TrafficObservation.observed_at)
        .where(TrafficObservation.average_speed_kph.is_not(None), TrafficObservation.average_speed_kph >= 0, TrafficObservation.observed_at >= now - timedelta(minutes=15))
        .order_by(TrafficObservation.observed_at.desc())
    ).all()
    latest_speed = {}
    for row in latest_rows:
        key = str(row.segment_id)
        if key not in latest_speed:
            latest_speed[key] = row
    speed_inputs = {}
    for key, segment in segment_by_id.items():
        observation = latest_speed.get(key)
        if observation and observation.observed_at >= now - timedelta(minutes=15):
            speed_inputs[key] = {"speed_kph": float(observation.average_speed_kph), "source": "measured", "observed_at": observation.observed_at.isoformat()}
        elif segment.free_flow_speed_kph:
            speed_inputs[key] = {"speed_kph": float(segment.free_flow_speed_kph), "source": "calibrated_fallback", "observed_at": None}
    incident_rows = list(db.scalars(select(Incident).where(
        Incident.status.notin_(["resolved", "dismissed"])
    )))
    closed_segments = {str(i.segment_id) for i in incident_rows if i.segment_id and i.incident_type == "road_closure"}
    incident_by_segment = {}
    for incident in incident_rows:
        if incident.segment_id:
            incident_by_segment.setdefault(str(incident.segment_id), []).append({
                "title": incident.title, "type": incident.incident_type,
                "severity": incident.severity, "status": incident.status,
            })
    graph_edges = [{
        "id": str(edge.id), "from": str(edge.from_segment_id), "to": str(edge.to_segment_id),
        "distance_km": float(edge.distance_km),
    } for edge in connections]
    active_turn_rules = list(db.scalars(select(TurnRestriction).where(TurnRestriction.is_active.is_(True))))
    turn_restrictions = [{
        "incoming_connection_id": str(rule.incoming_connection_id),
        "outgoing_connection_id": str(rule.outgoing_connection_id),
        "restriction_type": rule.restriction_type,
        "is_active": True,
    } for rule in active_turn_rules]
    result = plan_route_options(
        origin_id, destination_id, graph_edges, speed_inputs, closed_segments,
        incident_by_segment, alternatives=alternatives, turn_restrictions=turn_restrictions,
    )
    if not result["routes"]:
        raise HTTPException(status_code=422, detail=result["reason"])
    edge_distances = {(str(edge.from_segment_id), str(edge.to_segment_id)): float(edge.distance_km) for edge in connections}
    for route in result["routes"]:
        route["origin_snap_distance_km"] = round(origin_snap, 3)
        route["destination_snap_distance_km"] = round(destination_snap, 3)
        route["segments"] = [{
            "segment_id": item["segment_id"],
            "name": segment_by_id[item["segment_id"]].name,
            "area": segment_by_id[item["segment_id"]].area,
            "latitude": coords[item["segment_id"]][0],
            "longitude": coords[item["segment_id"]][1],
            "geometry": ([[float(lat), float(lon)] for lon, lat in geometry_by_id[item["segment_id"]]] if geometry_by_id[item["segment_id"]] else None),
            "geometry_source": ("operator_supplied" if geometry_by_id[item["segment_id"]] else "representative_point"),
            "speed_source": item["speed_source"],
            "speed_kph": item["speed_kph"],
            "incidents": incident_by_segment.get(item["segment_id"], []),
        } for item in route["segments"]]
        route["maneuvers"] = build_route_maneuvers(
            [item["segment_id"] for item in route["segments"]], geometry_by_id, edge_distances
        )
    return {
        "generated_at": now.isoformat(),
        "origin": {"latitude": origin_latitude, "longitude": origin_longitude, "snapped_segment_id": origin_id, "snap_distance_km": round(origin_snap, 3)},
        "destination": {"latitude": destination_latitude, "longitude": destination_longitude, "snapped_segment_id": destination_id, "snap_distance_km": round(destination_snap, 3)},
        "routes": result["routes"],
        "turn_restrictions_applied": len(turn_restrictions),
        "routing_method": "Dijkstra shortest travel-time path over explicitly configured directed road connections and operator-configured junction turn restrictions; up to three alternatives generated by edge exclusion.",
        "limitations": ["Routes are only as complete as the operator-configured road graph.", "Road centerlines are returned only where an operator has supplied geometry; other sections use representative points and must not be treated as precise road paths.", "Missing measured speeds use a segment's configured free-flow reference; segments without either are excluded.", "Reported active road closures block affected segments; other incidents are shown as warnings and are not assigned invented delay penalties.", "Maneuvers are inferred only where consecutive operator-supplied centerlines meet within 40 metres and are digitized in the directed travel direction; gaps or missing geometry produce no instruction.", "This is a pilot route planner, not turn-by-turn navigation or a guaranteed live ETA."],
    }

@app.get("/api/v1/traffic/summary")
def traffic_summary(db=Depends(get_db)):
    latest_ids = select(TrafficObservation.segment_id, func.max(TrafficObservation.observed_at).label("latest_at")).group_by(TrafficObservation.segment_id).subquery()
    rows = db.execute(select(RoadSegment, TrafficObservation)
                      .join(latest_ids, latest_ids.c.segment_id == RoadSegment.id)
                      .join(TrafficObservation, (TrafficObservation.segment_id == RoadSegment.id) &
                            (TrafficObservation.observed_at == latest_ids.c.latest_at))
                      .where(RoadSegment.is_active.is_(True))).all()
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
        items.append({"segment_id": segment.id, "segment_name": segment.name, "area": segment.area,
                      "condition": condition, "average_speed_kph": observation.average_speed_kph,
                      "vehicle_count": observation.vehicle_count, "observed_at": observation.observed_at})
    return {"monitored_segments": len(items), "conditions": counts, "segments": items}
