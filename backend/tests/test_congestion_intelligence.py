from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.congestion_intelligence import assess_congestion, predict_segment_speed


def segment(reference=60):
    return SimpleNamespace(id="seg-1", name="Allen Avenue", area="Ikeja",
                           free_flow_speed_kph=reference)


def observation(at, speed):
    return SimpleNamespace(observed_at=at, average_speed_kph=speed)


def test_congestion_requires_operator_calibration():
    now = datetime.now(timezone.utc)
    result = assess_congestion(segment(None), [], now)
    assert result["status"] == "not_calibrated"


def test_volume_or_missing_speed_cannot_create_congestion():
    now = datetime.now(timezone.utc)
    rows = [observation(now - timedelta(minutes=5), None)]
    result = assess_congestion(segment(), rows, now)
    assert result["status"] == "insufficient_data"


def test_congestion_requires_persistence_across_two_buckets():
    now = datetime.now(timezone.utc)
    now = now.replace(minute=(now.minute // 10) * 10, second=0, microsecond=0)
    rows = [
        observation(now - timedelta(minutes=22), 20),
        observation(now - timedelta(minutes=18), 22),
        observation(now - timedelta(minutes=12), 21),
    ]
    result = assess_congestion(segment(60), rows, now)
    assert result["status"] == "heavy"
    assert result["persistence_confirmed"] is True
    assert result["measured_speed_kph"] == 21


def test_single_congested_bucket_is_not_confirmed():
    now = datetime.now(timezone.utc)
    now = now.replace(minute=(now.minute // 10) * 10, second=0, microsecond=0)
    rows = [observation(now - timedelta(minutes=4), 15),
            observation(now - timedelta(minutes=3), 16),
            observation(now - timedelta(minutes=2), 14)]
    result = assess_congestion(segment(), rows, now)
    assert result["status"] == "insufficient_data"
    assert result["persistence_confirmed"] is False


def test_forecast_waits_for_six_observations_and_three_buckets():
    now = datetime.now(timezone.utc)
    now = now.replace(minute=(now.minute // 10) * 10, second=0, microsecond=0)
    sparse = [observation(now - timedelta(minutes=5), 20)]
    assert predict_segment_speed(segment(), sparse, now)["predicted_speed_kph"] is None
    rows = []
    for minute, speed in [(28, 40), (26, 39), (18, 35), (16, 34), (8, 30), (6, 29)]:
        rows.append(observation(now - timedelta(minutes=minute), speed))
    result = predict_segment_speed(segment(), rows, now)
    assert result["predicted_speed_kph"] is not None
    assert result["predicted_status"] == "severe"
