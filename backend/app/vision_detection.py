"""YOLOv8-style ONNX vehicle detector.

Expected model output: [1, 4 + class_count, candidates] or
[1, candidates, 4 + class_count], with COCO class ordering.
No model weights are bundled or downloaded automatically.
"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
import onnxruntime as ort

VEHICLE_CLASSES = {2: "car", 3: "motorcycle", 5: "bus", 7: "truck"}


@dataclass(frozen=True)
class Detection:
    label: str
    confidence: float
    x1: float
    y1: float
    x2: float
    y2: float


class OnnxVehicleDetector:
    def __init__(self, model_path: str, confidence_threshold: float = 0.35,
                 input_size: int = 640, providers: list[str] | None = None):
        path = Path(model_path)
        if not path.is_file():
            raise FileNotFoundError(f"ONNX model file not found: {path}")
        if not 0.0 < confidence_threshold < 1.0:
            raise ValueError("confidence_threshold must be between 0 and 1")
        if input_size < 160 or input_size > 1280:
            raise ValueError("input_size must be between 160 and 1280")
        self.confidence_threshold = confidence_threshold
        self.input_size = input_size
        self.session = ort.InferenceSession(
            str(path), providers=providers or ["CPUExecutionProvider"]
        )
        inputs = self.session.get_inputs()
        if len(inputs) != 1:
            raise ValueError("Vehicle model must have exactly one input tensor")
        self.input_name = inputs[0].name

    def detect(self, frame: np.ndarray) -> list[Detection]:
        if frame is None or frame.size == 0 or frame.ndim != 3:
            raise ValueError("A non-empty color frame is required")
        height, width = frame.shape[:2]
        resized = cv2.resize(frame, (self.input_size, self.input_size))
        rgb = cv2.cvtColor(resized, cv2.COLOR_BGR2RGB)
        tensor = np.transpose(rgb.astype(np.float32) / 255.0, (2, 0, 1))[None, ...]
        output = self.session.run(None, {self.input_name: tensor})[0]
        predictions = np.asarray(output)
        if predictions.ndim != 3 or predictions.shape[0] != 1:
            raise ValueError("Unsupported ONNX output; expected a single-batch YOLO tensor")
        predictions = predictions[0]
        if predictions.shape[0] in (84, 85) and predictions.shape[1] > predictions.shape[0]:
            predictions = predictions.T
        if predictions.shape[1] < 8:
            raise ValueError("Unsupported YOLO output; expected COCO class scores")

        boxes_by_class: dict[int, list[list[int]]] = {}
        scores_by_class: dict[int, list[float]] = {}
        for row in predictions:
            class_scores = row[4:]
            class_id = int(np.argmax(class_scores))
            if class_id not in VEHICLE_CLASSES:
                continue
            score = float(class_scores[class_id])
            if not np.isfinite(score) or score < self.confidence_threshold:
                continue
            cx, cy, box_width, box_height = (float(v) for v in row[:4])
            x1 = max(0, min(width, int((cx - box_width / 2) * width / self.input_size)))
            y1 = max(0, min(height, int((cy - box_height / 2) * height / self.input_size)))
            x2 = max(0, min(width, int((cx + box_width / 2) * width / self.input_size)))
            y2 = max(0, min(height, int((cy + box_height / 2) * height / self.input_size)))
            if x2 <= x1 or y2 <= y1:
                continue
            boxes_by_class.setdefault(class_id, []).append([x1, y1, x2 - x1, y2 - y1])
            scores_by_class.setdefault(class_id, []).append(score)

        detections: list[Detection] = []
        for class_id, boxes in boxes_by_class.items():
            indices = cv2.dnn.NMSBoxes(boxes, scores_by_class[class_id],
                                       self.confidence_threshold, 0.45)
            for index in np.asarray(indices).reshape(-1):
                x, y, box_width, box_height = boxes[int(index)]
                detections.append(Detection(
                    label=VEHICLE_CLASSES[class_id],
                    confidence=scores_by_class[class_id][int(index)],
                    x1=float(x), y1=float(y),
                    x2=float(x + box_width), y2=float(y + box_height),
                ))
        return detections
