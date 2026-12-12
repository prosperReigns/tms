from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from app.traffic_analytics import build_flow_analytics


def flow_row(at, count, direction="towards Ikeja", device="camera-1", segment="segment-1"):
    return SimpleNamespace(
        counted_at=at,
        vehicle_count=count,
        direction=direction,
        device_id=device,
        segment_id=segment,
    )


def test_flow_analytics_aggregates_directional_counts_into_time_buckets():
    since = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    until = since + timedelta(hours=1)
    rows = [
        flow_row(since + timedelta(minutes=1), 3),
        flow_row(since + timedelta(minutes=2), 4, device="camera-2"),
        flow_row(since + timedelta(minutes=7), 5, direction="towards Maryland"),
    ]
    result = build_flow_analytics(rows, since, until, 5)
    assert result["total_vehicle_crossings"] == 12
    assert result["direction_totals"] == {"towards Ikeja": 7, "towards Maryland": 5}
    assert result["timeseries"][0]["vehicle_count"] == 7
    assert result["timeseries"][0]["camera_count"] == 2
    assert result["timeseries"][0]["data_quality"] == "limited"
    assert result["segments"][0]["vehicle_count"] == 12


def test_flow_analytics_preserves_empty_buckets_as_no_data():
    since = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    result = build_flow_analytics([], since, since + timedelta(minutes=15), 5)
    assert len(result["timeseries"]) == 3
    assert all(item["data_quality"] == "no_data" for item in result["timeseries"])
    assert result["data_quality"]["buckets_without_data"] == 3


def test_flow_analytics_flags_volume_surge_only_with_matching_history():
    since = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    until = since + timedelta(minutes=15)
    rows = [flow_row(since - timedelta(days=days) + timedelta(minutes=1), 10)
            for days in (7, 14, 21, 28)]
    rows.extend([
        flow_row(since + timedelta(minutes=1), 10),
        flow_row(since + timedelta(minutes=2), 10, device="camera-2"),
        flow_row(since + timedelta(minutes=3), 10, device="camera-3"),
    ])
    result = build_flow_analytics(rows, since, until, 15)
    assert len(result["anomalies"]) == 1
    anomaly = result["anomalies"][0]
    assert anomaly["historical_median"] == 10
    assert anomaly["vehicle_count"] == 30
    assert anomaly["increase_ratio"] == 3.0


def test_flow_analytics_does_not_claim_congestion_from_volume():
    since = datetime(2026, 12, 12, 12, 0, tzinfo=timezone.utc)
    result = build_flow_analytics([], since, since + timedelta(hours=1), 60)
    assert result["congestion_assessment"] == "not_assessed"
    assert "speed" in result["congestion_note"].lower()
