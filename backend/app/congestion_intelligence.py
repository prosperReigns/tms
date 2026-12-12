"""Measured-speed congestion assessment and conservative short-term trend forecasts.

No speed is inferred from camera frame counts or directional vehicle volumes.
"""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from statistics import median


def _speed_buckets(observations, now):
    buckets = defaultdict(list)
    for row in observations:
        speed = row.average_speed_kph
        at = row.observed_at
        if speed is None or speed < 0 or at > now or at < now - timedelta(minutes=60):
            continue
        bucket_start = int(at.timestamp() // 600) * 600
        buckets[bucket_start].append(float(speed))
    return {key: median(values) for key, values in buckets.items()}


def _status(ratio):
    if ratio >= 0.70:
        return "free_flow"
    if ratio >= 0.50:
        return "moderate"
    if ratio >= 0.30:
        return "heavy"
    return "severe"


def assess_congestion(segment, observations, now, window_minutes=30):
    base = {
        "segment_id": str(segment.id),
        "segment_name": segment.name,
        "area": segment.area,
        "free_flow_speed_kph": segment.free_flow_speed_kph,
    }
    if not segment.free_flow_speed_kph or segment.free_flow_speed_kph <= 0:
        return {**base, "status": "not_calibrated", "measured_speed_kph": None,
                "speed_ratio": None, "sample_count": 0, "populated_buckets": 0,
                "confidence": "none", "persistence_confirmed": False,
                "reason": "An operator must configure a validated free-flow speed reference."}
    cutoff = now - timedelta(minutes=window_minutes)
    recent = [r for r in observations if r.average_speed_kph is not None
              and cutoff <= r.observed_at <= now and r.average_speed_kph >= 0]
    buckets = defaultdict(list)
    for row in recent:
        key = int(row.observed_at.timestamp() // 600) * 600
        buckets[key].append(float(row.average_speed_kph))
    populated = sorted((key, median(values)) for key, values in buckets.items())
    if len(recent) < 3 or len(populated) < 2:
        return {**base, "status": "insufficient_data", "measured_speed_kph": None,
                "speed_ratio": None, "sample_count": len(recent),
                "populated_buckets": len(populated), "confidence": "none",
                "persistence_confirmed": False,
                "reason": "At least three recent measured-speed observations across two 10-minute buckets are required."}
    speed = median([float(r.average_speed_kph) for r in recent])
    ratio = speed / float(segment.free_flow_speed_kph)
    bucket_statuses = [_status(value / float(segment.free_flow_speed_kph)) for _, value in populated]
    congested_buckets = sum(1 for value in bucket_statuses if value in {"moderate", "heavy", "severe"})
    persistence = congested_buckets >= 2
    raw_status = _status(ratio)
    status = raw_status if raw_status == "free_flow" or persistence else "insufficient_data"
    confidence = "high" if len(recent) >= 8 and len(populated) >= 3 else "moderate"
    reason = ("Congestion level persisted in at least two measured 10-minute buckets."
              if persistence and raw_status != "free_flow" else
              "Measured speeds are available, but congestion persistence is not yet established."
              if raw_status != "free_flow" else "Recent measured speed is near the configured free-flow reference.")
    return {**base, "status": status, "measured_speed_kph": round(speed, 1),
            "speed_ratio": round(ratio, 3), "sample_count": len(recent),
            "populated_buckets": len(populated), "confidence": confidence,
            "persistence_confirmed": persistence, "reason": reason,
            "observed_at": max(r.observed_at for r in recent).isoformat()}


def predict_segment_speed(segment, observations, now, horizon_minutes=30):
    base = {"segment_id": str(segment.id), "segment_name": segment.name,
            "area": segment.area, "horizon_minutes": horizon_minutes,
            "predicted_speed_kph": None, "predicted_status": "insufficient_data",
            "confidence": "none", "sample_count": 0, "bucket_count": 0}
    if not segment.free_flow_speed_kph or segment.free_flow_speed_kph <= 0:
        return {**base, "reason": "Configure a validated free-flow speed reference before interpreting a forecast."}
    buckets = _speed_buckets(observations, now)
    recent = sorted((key, value) for key, value in buckets.items()
                    if key >= int((now - timedelta(hours=1)).timestamp() // 600) * 600)
    sample_count = sum(1 for r in observations if r.average_speed_kph is not None
                       and 0 <= r.average_speed_kph <= 250
                       and now - timedelta(hours=1) <= r.observed_at <= now)
    if sample_count < 6 or len(recent) < 3:
        return {**base, "sample_count": sample_count, "bucket_count": len(recent),
                "reason": "At least six measured observations across three recent 10-minute buckets are required."}
    xs = [float(key - recent[0][0]) / 600.0 for key, _ in recent]
    ys = [value for _, value in recent]
    x_mean, y_mean = sum(xs) / len(xs), sum(ys) / len(ys)
    denom = sum((x - x_mean) ** 2 for x in xs)
    slope = sum((x - x_mean) * (y - y_mean) for x, y in zip(xs, ys)) / denom if denom else 0.0
    future_x = xs[-1] + horizon_minutes / 10.0
    predicted = max(0.0, min(250.0, y_mean + slope * (future_x - x_mean)))
    ratio = predicted / float(segment.free_flow_speed_kph)
    return {**base, "predicted_speed_kph": round(predicted, 1),
            "predicted_status": _status(ratio), "confidence": "moderate" if len(recent) >= 5 else "low",
            "sample_count": sample_count, "bucket_count": len(recent),
            "trend_kph_per_10min": round(slope, 2),
            "reason": "Transparent linear trend extrapolation from measured 10-minute median speeds; validate against live corridor data."}
