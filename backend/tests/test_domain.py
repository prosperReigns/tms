import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg2://urbanflow:urbanflow@localhost:5432/urbanflow")
os.environ.setdefault("INGESTION_KEY", "unit-test-ingestion-key")

import pytest
import numpy as np
from pydantic import ValidationError

from app.main import Condition, ObservationCreate, SegmentCreate, classify


@pytest.mark.parametrize(
    ("speed", "expected"),
    [
        (None, Condition.unknown),
        (60, Condition.free_flow),
        (45, Condition.free_flow),
        (44.9, Condition.moderate),
        (25, Condition.moderate),
        (24.9, Condition.heavy),
        (10, Condition.heavy),
        (9.9, Condition.severe),
        (0, Condition.severe),
    ],
)
def test_classify_uses_documented_provisional_thresholds(speed, expected):
    assert classify(speed) is expected


def test_segment_accepts_valid_lagos_coordinates():
    segment = SegmentCreate(
        name="Allen Avenue",
        area="Ikeja",
        latitude=6.6018,
        longitude=3.3515,
    )
    assert segment.latitude == pytest.approx(6.6018)
    assert segment.longitude == pytest.approx(3.3515)


def test_segment_rejects_only_one_coordinate():
    with pytest.raises(ValidationError):
        SegmentCreate(name="Allen Avenue", latitude=6.6018)


@pytest.mark.parametrize(
    ("latitude", "longitude"),
    [(91, 3), (6, 181), (-91, 3), (6, -181)],
)
def test_segment_rejects_out_of_range_coordinates(latitude, longitude):
    with pytest.raises(ValidationError):
        SegmentCreate(name="Invalid location", latitude=latitude, longitude=longitude)


def test_observation_rejects_negative_vehicle_count():
    with pytest.raises(ValidationError):
        ObservationCreate(
            segment_id="00000000-0000-0000-0000-000000000001",
            observed_at="2026-12-12T08:00:00Z",
            vehicle_count=-1,
        )


def test_observation_rejects_implausible_speed():
    with pytest.raises(ValidationError):
        ObservationCreate(
            segment_id="00000000-0000-0000-0000-000000000001",
            observed_at="2026-12-12T08:00:00Z",
            vehicle_count=10,
            average_speed_kph=251,
        )


from app.main import IncidentCreate, IncidentUpdate


def test_incident_requires_timezone_aware_occurred_at():
    with pytest.raises(ValidationError):
        IncidentCreate(
            title="Multi-vehicle collision",
            incident_type="collision",
            severity="high",
            latitude=6.5244,
            longitude=3.3792,
            occurred_at="2026-12-12T08:00:00",
        )


def test_incident_accepts_valid_report():
    incident = IncidentCreate(
        title="Flooding on service lane",
        description="Water is obstructing one lane.",
        incident_type="flooding",
        severity="critical",
        latitude=6.5244,
        longitude=3.3792,
        occurred_at="2026-12-12T08:00:00Z",
    )
    assert incident.severity == "critical"
    assert incident.incident_type == "flooding"


@pytest.mark.parametrize("status", ["unknown", "closed", "pending"])
def test_incident_update_rejects_unknown_status(status):
    with pytest.raises(ValidationError):
        IncidentUpdate(status=status)


@pytest.mark.parametrize("severity", ["urgent", "extreme", ""])
def test_incident_rejects_unknown_severity(severity):
    with pytest.raises(ValidationError):
        IncidentCreate(
            title="Road obstruction",
            incident_type="road_hazard",
            severity=severity,
            latitude=6.5,
            longitude=3.3,
            occurred_at="2026-12-12T08:00:00Z",
        )


from app.main import DeviceCreate, DeviceObservationCreate, device_key_hash


def test_device_registration_accepts_camera_and_segment():
    device = DeviceCreate(
        name="Ikeja Allen Avenue camera 01",
        device_type="camera",
        external_id="CAM-IKEJA-001",
        segment_id="00000000-0000-0000-0000-000000000001",
    )
    assert device.device_type == "camera"


@pytest.mark.parametrize("device_type", ["drone", "phone", "unknown"])
def test_device_registration_rejects_unsupported_device_type(device_type):
    with pytest.raises(ValidationError):
        DeviceCreate(
            name="Unknown device",
            device_type=device_type,
            segment_id="00000000-0000-0000-0000-000000000001",
        )


def test_device_observation_requires_timezone_aware_timestamp():
    with pytest.raises(ValidationError):
        DeviceObservationCreate(
            observed_at="2026-12-12T08:00:00",
            vehicle_count=18,
            average_speed_kph=22.5,
        )


def test_device_observation_accepts_valid_telemetry():
    payload = DeviceObservationCreate(
        observed_at="2026-12-12T08:00:00Z",
        vehicle_count=18,
        average_speed_kph=22.5,
    )
    assert payload.vehicle_count == 18


def test_device_key_hash_is_one_way_and_deterministic():
    key = "uf_dev_test-secret-value"
    assert device_key_hash(key) == device_key_hash(key)
    assert device_key_hash(key) != key


from app.main import CameraStreamCreate


def test_camera_stream_accepts_private_rtsp_url():
    config = CameraStreamCreate(stream_url="rtsp://viewer:secret@192.168.10.25:554/live/ch0")
    assert config.stream_url.startswith("rtsp://")


@pytest.mark.parametrize(
    "stream_url",
    [
        "http://192.168.10.25/live",
        "rtsp://8.8.8.8:554/live",
        "rtsp://localhost:554/live",
        "rtsp://camera.local:554/live",
        "rtsp://127.0.0.1:554/live",
        "rtsp://169.254.10.2:554/live",
    ],
)
def test_camera_stream_rejects_non_private_or_unsupported_endpoint(stream_url):
    with pytest.raises(ValidationError):
        CameraStreamCreate(stream_url=stream_url)


from app.vision_detection import OnnxVehicleDetector


class FakeOnnxSession:
    def __init__(self, output):
        self.output = output

    def run(self, _outputs, _inputs):
        return [self.output]


def make_yolo_output(rows):
    return np.asarray(rows, dtype=np.float32)[None, :, :]


def test_vehicle_detector_returns_only_coco_vehicle_classes():
    rows = np.zeros((3, 84), dtype=np.float32)
    rows[:, :4] = [320, 320, 100, 80]
    rows[0, 4 + 2] = 0.91  # car
    rows[1, 4 + 3] = 0.82  # motorcycle
    rows[2, 4 + 0] = 0.99  # person: deliberately excluded
    detector = object.__new__(OnnxVehicleDetector)
    detector.confidence_threshold = 0.35
    detector.input_size = 640
    detector.input_name = "images"
    detector.session = FakeOnnxSession(make_yolo_output(rows))
    detections = detector.detect(np.zeros((640, 640, 3), dtype=np.uint8))
    assert [item.label for item in detections] == ["car", "motorcycle"]
    assert detections[0].confidence == pytest.approx(0.91)


def test_vehicle_detector_supports_channel_first_yolo_output():
    rows = np.zeros((84, 2), dtype=np.float32)
    rows[:4, :] = np.asarray([[320, 320], [320, 320], [100, 100], [80, 80]])
    rows[4 + 7, 0] = 0.88
    rows[4 + 5, 1] = 0.77
    detector = object.__new__(OnnxVehicleDetector)
    detector.confidence_threshold = 0.35
    detector.input_size = 640
    detector.input_name = "images"
    detector.session = FakeOnnxSession(rows[None, :, :])
    detections = detector.detect(np.zeros((640, 640, 3), dtype=np.uint8))
    assert {item.label for item in detections} == {"truck", "bus"}


def test_vehicle_detector_rejects_empty_frame():
    detector = object.__new__(OnnxVehicleDetector)
    with pytest.raises(ValueError, match="non-empty"):
        detector.detect(np.zeros((0, 0, 3), dtype=np.uint8))


def test_vehicle_detector_maps_letterboxed_boxes_back_to_source_frame():
    rows = np.zeros((1, 84), dtype=np.float32)
    rows[0, :4] = [320, 320, 100, 100]
    rows[0, 4 + 2] = 0.9
    detector = object.__new__(OnnxVehicleDetector)
    detector.confidence_threshold = 0.35
    detector.input_size = 640
    detector.input_name = "images"
    detector.session = FakeOnnxSession(make_yolo_output(rows))
    detections = detector.detect(np.zeros((320, 640, 3), dtype=np.uint8))
    assert len(detections) == 1
    assert detections[0].y1 == 110
    assert detections[0].y2 == 210


def test_vehicle_detector_rejects_incompatible_model_output():
    detector = object.__new__(OnnxVehicleDetector)
    detector.confidence_threshold = 0.35
    detector.input_size = 640
    detector.input_name = "images"
    detector.session = FakeOnnxSession(np.zeros((1, 10, 20), dtype=np.float32))
    with pytest.raises(ValueError, match="84 YOLOv8 COCO"):
        detector.detect(np.zeros((640, 640, 3), dtype=np.uint8))


from app.main import Settings
from cryptography.fernet import Fernet


def test_production_settings_accept_strong_secrets():
    settings = Settings(
        database_url="postgresql+psycopg2://urbanflow:urbanflow@localhost:5432/urbanflow",
        ingestion_key="i" * 48,
        jwt_secret="j" * 48,
        environment="production",
        camera_stream_encryption_key=Fernet.generate_key().decode(),
    )
    assert settings.environment == "production"


@pytest.mark.parametrize(
    "overrides",
    [
        {"jwt_secret": "short"},
        {"ingestion_key": "short"},
        {"camera_stream_encryption_key": None},
        {"camera_stream_encryption_key": "not-a-fernet-key"},
    ],
)
def test_production_settings_reject_weak_or_missing_secrets(overrides):
    values = {
        "database_url": "postgresql+psycopg2://urbanflow:urbanflow@localhost:5432/urbanflow",
        "ingestion_key": "i" * 48,
        "jwt_secret": "j" * 48,
        "environment": "production",
        "camera_stream_encryption_key": Fernet.generate_key().decode(),
    }
    values.update(overrides)
    with pytest.raises(ValidationError):
        Settings(**values)
