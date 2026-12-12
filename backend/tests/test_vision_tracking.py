import pytest

from app.vision_detection import Detection
from app.vision_tracking import DirectionalVehicleTracker


def det(x, y, w=30, h=30):
    return Detection("car", 0.9, x, y, x + w, y + h)


def tracker(**kwargs):
    return DirectionalVehicleTracker((100, 0), (100, 200),
                                     positive_direction="northbound",
                                     negative_direction="southbound", **kwargs)


def test_vehicle_is_counted_once_when_crossing_line():
    t = tracker()
    assert t.update([det(40, 40)]) == []
    result = t.update([det(110, 40)])
    assert len(result) == 1
    assert t.update([det(130, 40)]) == []


def test_crossing_direction_and_single_count_per_track():
    t = tracker()
    t.update([det(40, 40)])
    result = t.update([det(110, 40)])
    assert len(result) == 1
    assert result[0].direction == "southbound"
    assert t.update([det(120, 40)]) == []


def test_opposite_direction_is_labelled_separately():
    t = tracker()
    t.update([det(130, 40)])
    result = t.update([det(80, 40)])
    assert len(result) == 1
    assert result[0].direction == "northbound"


def test_stationary_vehicle_does_not_count():
    t = tracker()
    for _ in range(5):
        assert t.update([det(30, 40)]) == []


def test_track_expires_after_configured_missed_frames():
    t = tracker(max_missed=1)
    t.update([det(30, 40)])
    t.update([])
    t.update([])
    assert t.active_track_count == 0


def test_invalid_line_is_rejected():
    with pytest.raises(ValueError):
        DirectionalVehicleTracker((1, 1), (1, 1))


def test_direction_labels_must_differ():
    with pytest.raises(ValueError):
        DirectionalVehicleTracker((0, 0), (1, 1), "same", "same")
