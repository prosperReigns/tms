"""Time-bucketed directional traffic-volume analytics.

These metrics describe counted vehicle crossings, not speed or congestion.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median


def _bucket_start(value: datetime, seconds: int) -> datetime:
    epoch = int(value.timestamp())
    return datetime.fromtimestamp(epoch - epoch % seconds, tz=timezone.utc)


def _quality(samples: int, cameras: int) -> str:
    if samples == 0:
        return "no_data"
    if samples >= 3 and cameras >= 1:
        return "good"
    return "limited"


def build_flow_analytics(rows, since: datetime, until: datetime, bucket_minutes: int):
    """Aggregate DB row-like objects and compare with matching historical buckets."""
    seconds = bucket_minutes * 60
    current = [r for r in rows if since <= r.counted_at < until]
    history = [r for r in rows if since - timedelta(days=28) <= r.counted_at < since]

    current_bucket = defaultdict(lambda: {"count": 0, "samples": 0, "devices": set()})
    history_bucket = defaultdict(int)
    for row in current:
        start = _bucket_start(row.counted_at, seconds)
        key = (str(row.segment_id), row.direction, start)
        item = current_bucket[key]
        item["count"] += row.vehicle_count
        item["samples"] += 1
        item["devices"].add(str(row.device_id))

    for row in history:
        start = _bucket_start(row.counted_at, seconds)
        key = (str(row.segment_id), row.direction, start)
        history_bucket[key] += row.vehicle_count

    baseline = defaultdict(list)
    for (segment_id, direction, start), count in history_bucket.items():
        baseline[(segment_id, direction, start.weekday(), start.hour, start.minute)].append(count)

    series = defaultdict(lambda: {"vehicle_count": 0, "sample_sessions": 0, "camera_ids": set()})
    segments = defaultdict(lambda: {"vehicle_count": 0, "directions": defaultdict(int), "sample_sessions": 0, "camera_ids": set()})
    directions = defaultdict(int)
    anomalies = []
    quality_counts = defaultdict(int)

    for (segment_id, direction, start), item in current_bucket.items():
        count = item["count"]
        cameras = len(item["devices"])
        quality = _quality(item["samples"], cameras)
        quality_counts[quality] += 1
        slot = series[start]
        slot["vehicle_count"] += count
        slot["sample_sessions"] += item["samples"]
        slot["camera_ids"].update(item["devices"])
        segment = segments[segment_id]
        segment["vehicle_count"] += count
        segment["directions"][direction] += count
        segment["sample_sessions"] += item["samples"]
        segment["camera_ids"].update(item["devices"])
        directions[direction] += count

        baseline_key = (segment_id, direction, start.weekday(), start.hour, start.minute)
        samples = baseline.get(baseline_key, [])
        if len(samples) >= 4:
            typical = float(median(samples))
            if count >= max(typical + 5, typical * 1.75):
                anomalies.append({
                    "segment_id": segment_id, "direction": direction,
                    "bucket_start": start.isoformat(), "vehicle_count": count,
                    "historical_median": typical, "increase_ratio": round(count / max(typical, 1), 2),
                    "baseline_buckets": len(samples), "data_quality": quality,
                })

    timeseries = []
    cursor = _bucket_start(since, seconds)
    final_bucket = _bucket_start(until - timedelta(microseconds=1), seconds)
    while cursor <= final_bucket:
        item = series.get(cursor, {"vehicle_count": 0, "sample_sessions": 0, "camera_ids": set()})
        timeseries.append({
            "bucket_start": cursor.isoformat(),
            "vehicle_count": item["vehicle_count"],
            "sample_sessions": item["sample_sessions"],
            "camera_count": len(item["camera_ids"]),
            "data_quality": _quality(item["sample_sessions"], len(item["camera_ids"])),
        })
        cursor += timedelta(seconds=seconds)

    segment_rows = [{
        "segment_id": segment_id,
        "vehicle_count": item["vehicle_count"],
        "directions": dict(item["directions"]),
        "sample_sessions": item["sample_sessions"],
        "camera_count": len(item["camera_ids"]),
        "data_quality": _quality(item["sample_sessions"], len(item["camera_ids"])),
    } for segment_id, item in segments.items()]
    segment_rows.sort(key=lambda x: x["vehicle_count"], reverse=True)
    anomalies.sort(key=lambda x: (x["increase_ratio"], x["vehicle_count"]), reverse=True)

    total = sum(item["vehicle_count"] for item in timeseries)
    return {
        "period": {"since": since.isoformat(), "until": until.isoformat(), "bucket_minutes": bucket_minutes},
        "total_vehicle_crossings": total,
        "timeseries": timeseries,
        "segments": segment_rows,
        "direction_totals": dict(directions),
        "anomalies": anomalies[:100],
        "data_quality": {
            "buckets_with_data": sum(1 for item in timeseries if item["sample_sessions"]),
            "buckets_without_data": sum(1 for item in timeseries if not item["sample_sessions"]),
            "segment_direction_buckets": dict(quality_counts),
            "historical_baseline_days": 28,
        },
        "congestion_assessment": "not_assessed",
        "congestion_note": "Vehicle volume alone cannot establish congestion. Reliable calibrated speed or occupancy data is required.",
    }
