"""Bounded RTSP camera sessions with optional ONNX detection and directional flow.

Frames are processed in memory only. Track IDs are camera-local and ephemeral;
only aggregate directional counts are persisted.
"""
import logging
import time
from collections import Counter
from datetime import datetime, timezone

import cv2
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.main import (
    CameraStream, Device, SessionLocal, TrafficObservation,
    VehicleFlowCount, settings,
)
from app.vision_detection import OnnxVehicleDetector
from app.vision_tracking import DirectionalVehicleTracker

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("urbanflow.vision")


def process_stream(stream_url: str, detector=None, stream=None):
    """Read a bounded session; returns last frame, detections, flow counts, error."""
    capture = cv2.VideoCapture()
    try:
        opened = capture.open(stream_url, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
        ])
        if not opened or not capture.isOpened():
            return None, [], Counter(), "Unable to open RTSP stream"

        line_ready = (
            detector is not None and stream is not None
            and None not in (stream.count_line_x1, stream.count_line_y1,
                             stream.count_line_x2, stream.count_line_y2,
                             stream.positive_direction, stream.negative_direction)
        )
        tracker = None
        latest_detections = []
        flow = Counter()
        started = time.monotonic()
        window_started_at = datetime.now(timezone.utc)
        frame_number = 0
        while time.monotonic() - started < max(5, settings.vision_stream_session_seconds):
            ok, frame = capture.read()
            if not ok or frame is None or frame.size == 0:
                if frame_number == 0:
                    return None, [], Counter(), "Stream opened but no video frame was received"
                break
            frame_number += 1
            if detector is None:
                latest_detections = []
                break
            if frame_number % max(1, settings.vision_inference_every_n_frames) != 0 and frame_number != 1:
                continue
            latest_detections = detector.detect(frame)
            if line_ready:
                height, width = frame.shape[:2]
                if tracker is None:
                    tracker = DirectionalVehicleTracker(
                        (stream.count_line_x1 * width, stream.count_line_y1 * height),
                        (stream.count_line_x2 * width, stream.count_line_y2 * height),
                        positive_direction=stream.positive_direction,
                        negative_direction=stream.negative_direction,
                    )
                for crossing in tracker.update(latest_detections):
                    flow[crossing.direction] += 1
        return frame, latest_detections, flow, None
    except Exception:
        log.exception("Camera stream processing failed")
        return None, [], Counter(), "Camera processing failed; inspect worker logs"
    finally:
        capture.release()


def run_cycle(cipher: Fernet, detector=None, detection_error: str | None = None) -> None:
    with SessionLocal() as db:
        rows = db.execute(
            select(CameraStream, Device)
            .join(Device, CameraStream.device_id == Device.id)
            .where(Device.is_active.is_(True), Device.device_type == "camera")
        ).all()
        for stream, device in rows:
            checked_at = datetime.now(timezone.utc)
            try:
                stream_url = cipher.decrypt(stream.encrypted_url.encode("ascii")).decode("utf-8")
                frame, detections, flow, error = process_stream(stream_url, detector, stream)
            except (InvalidToken, UnicodeDecodeError):
                frame, detections, flow, error = None, [], Counter(), "Stored stream configuration could not be decrypted"

            stream.last_checked_at = checked_at
            if frame is None:
                stream.status = "offline"
                stream.last_error = error
                stream.detection_status = "unavailable"
                db.commit()
                log.warning("Camera %s stream unavailable", device.id)
                continue

            stream.status = "online"
            stream.last_frame_at = checked_at
            stream.last_error = None
            device.last_seen_at = checked_at

            if detection_error:
                stream.detection_status = "error"
                stream.last_error = detection_error
            elif detector is None:
                stream.detection_status = "disabled"
                stream.last_vehicle_count = None
            else:
                try:
                    stream.detection_status = "ready"
                    stream.last_detection_at = checked_at
                    stream.last_vehicle_count = len(detections)
                    db.add(TrafficObservation(
                        segment_id=device.segment_id,
                        observed_at=checked_at,
                        vehicle_count=len(detections),
                        average_speed_kph=None,
                        source="camera",
                        device_id=device.id,
                    ))
                    device.last_observation_at = checked_at
                    if stream.positive_direction and stream.negative_direction:
                        # Persist zero-count sessions too: otherwise "no vehicles"
                        # is indistinguishable from a camera that never reported.
                        for direction in (stream.positive_direction, stream.negative_direction):
                            db.add(VehicleFlowCount(
                                device_id=device.id,
                                segment_id=device.segment_id,
                                direction=direction,
                                vehicle_count=flow.get(direction, 0),
                                window_started_at=checked_at,
                                counted_at=checked_at,
                            ))
                except Exception:
                    stream.detection_status = "error"
                    stream.last_error = "Vehicle inference failed; inspect worker logs"
                    log.exception("Vehicle inference failed for camera %s", device.id)

            db.commit()
            log.info(
                "Camera %s stream=%s detection=%s frame_vehicles=%s directional_crossings=%s",
                device.id, stream.status, stream.detection_status,
                stream.last_vehicle_count if stream.detection_status == "ready" else "n/a",
                sum(flow.values()),
            )


def main() -> None:
    if not settings.camera_stream_encryption_key:
        raise RuntimeError("CAMERA_STREAM_ENCRYPTION_KEY is required by the vision worker")
    cipher = Fernet(settings.camera_stream_encryption_key.encode("ascii"))
    detector = None
    detection_error = None
    if settings.vision_onnx_model_path:
        try:
            detector = OnnxVehicleDetector(
                settings.vision_onnx_model_path,
                confidence_threshold=settings.vision_confidence_threshold,
                input_size=settings.vision_input_size,
            )
            log.info("ONNX vehicle detector loaded using CPU inference")
        except Exception as exc:
            detection_error = "Configured ONNX model could not be loaded"
            log.error("Vehicle detector unavailable (%s)", type(exc).__name__)
    else:
        log.info("No ONNX model configured; camera connectivity checks remain enabled")

    interval = max(15, settings.vision_probe_interval_seconds)
    log.info("UrbanFlow vision worker started; probe interval=%ss", interval)
    while True:
        cycle_started = time.monotonic()
        try:
            run_cycle(cipher, detector, detection_error)
        except Exception:
            log.exception("Camera processing cycle failed")
        time.sleep(max(1, interval - (time.monotonic() - cycle_started)))


if __name__ == "__main__":
    main()
