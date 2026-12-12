"""Camera-local, ephemeral IoU tracker and virtual-line crossing counter.

Track IDs exist only in process memory and are never persisted. This is a
lightweight association baseline, not a re-identification system.
"""
from dataclasses import dataclass
from math import hypot
from typing import Iterable


@dataclass(frozen=True)
class Box:
    x1: float
    y1: float
    x2: float
    y2: float

    @property
    def centroid(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)


@dataclass(frozen=True)
class Crossing:
    track_id: int
    direction: str


@dataclass
class _Track:
    box: Box
    centroid: tuple[float, float]
    missed: int = 0
    last_side: float = 0.0
    counted: bool = False


def _iou(a: Box, b: Box) -> float:
    x1, y1 = max(a.x1, b.x1), max(a.y1, b.y1)
    x2, y2 = min(a.x2, b.x2), min(a.y2, b.y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    area_a = max(0.0, a.x2 - a.x1) * max(0.0, a.y2 - a.y1)
    area_b = max(0.0, b.x2 - b.x1) * max(0.0, b.y2 - b.y1)
    union = area_a + area_b - intersection
    return intersection / union if union else 0.0


class DirectionalVehicleTracker:
    """Greedy IoU tracker with one count per track crossing a configured line.

    Coordinates use source-frame pixels. Direction labels are relative to the
    directed line from point_a to point_b: positive means left of that vector's
    orientation; negative means right. Configure labels to match site signage.
    """
    def __init__(self, point_a: tuple[float, float], point_b: tuple[float, float],
                 positive_direction: str = "direction_a", negative_direction: str = "direction_b",
                 iou_threshold: float = 0.15, max_missed: int = 8,
                 max_centroid_distance: float = 180.0):
        if point_a == point_b:
            raise ValueError("Counting line endpoints must be different")
        if not positive_direction.strip() or not negative_direction.strip() or positive_direction == negative_direction:
            raise ValueError("Direction labels must be non-empty and different")
        if not 0 < iou_threshold <= 1 or max_missed < 0 or max_centroid_distance <= 0:
            raise ValueError("Invalid tracker thresholds")
        self.a, self.b = point_a, point_b
        self.positive_direction = positive_direction
        self.negative_direction = negative_direction
        self.iou_threshold = iou_threshold
        self.max_missed = max_missed
        self.max_centroid_distance = max_centroid_distance
        self._tracks: dict[int, _Track] = {}
        self._next_id = 1

    def _side(self, point: tuple[float, float]) -> float:
        return ((self.b[0] - self.a[0]) * (point[1] - self.a[1])
                - (self.b[1] - self.a[1]) * (point[0] - self.a[0]))

    def update(self, detections: Iterable[object]) -> list[Crossing]:
        boxes = [Box(float(d.x1), float(d.y1), float(d.x2), float(d.y2)) for d in detections]
        candidates = []
        for track_id, track in self._tracks.items():
            for index, box in enumerate(boxes):
                overlap = _iou(track.box, box)
                distance = hypot(track.centroid[0] - box.centroid[0],
                                 track.centroid[1] - box.centroid[1])
                if overlap >= self.iou_threshold or distance <= self.max_centroid_distance:
                    candidates.append((overlap, -distance, track_id, index))
        candidates.sort(reverse=True)
        matched_tracks, matched_boxes = set(), set()
        assignments = []
        for _, _, track_id, index in candidates:
            if track_id not in matched_tracks and index not in matched_boxes:
                matched_tracks.add(track_id)
                matched_boxes.add(index)
                assignments.append((track_id, index))

        crossings = []
        for track_id, index in assignments:
            track, box = self._tracks[track_id], boxes[index]
            point = box.centroid
            side = self._side(point)
            if not track.counted and track.last_side and side and (track.last_side > 0) != (side > 0):
                direction = self.negative_direction if track.last_side > 0 else self.positive_direction
                crossings.append(Crossing(track_id, direction))
                track.counted = True
            track.box, track.centroid, track.missed = box, point, 0
            if side:
                track.last_side = side

        for track_id in list(self._tracks):
            if track_id not in matched_tracks:
                self._tracks[track_id].missed += 1
                if self._tracks[track_id].missed > self.max_missed:
                    del self._tracks[track_id]

        for index, box in enumerate(boxes):
            if index in matched_boxes:
                continue
            point = box.centroid
            self._tracks[self._next_id] = _Track(box, point, last_side=self._side(point))
            self._next_id += 1
        return crossings

    @property
    def active_track_count(self) -> int:
        return len(self._tracks)
