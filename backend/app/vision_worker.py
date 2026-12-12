"""Probe private RTSP cameras and optionally emit ONNX vehicle-count observations.

One frame is sampled per configured probe interval. Counts are frame-level detections,
not unique vehicle passages, traffic flow, or speed measurements.
"""
import logging
import time
from datetime import datetime, timezone

import cv2
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.main import CameraStream, Device, SessionLocal, TrafficObservation, settings
from app.vision_detection import OnnxVehicleDetector

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("urbanflow.vision")


def read_frame(stream_url: str):
    capture = None
    try:
        capture = cv2.VideoCapture()
        opened = capture.open(stream_url, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
        ])
        if not opened or not capture.isOpened():
            return None, "Unable to open RTSP stream"
        ok, frame = capture.read()
        if not ok or frame is None or frame.size == 0:
            return None, "Stream opened but no video frame was received"
        return frame, None
    except Exception:
        log.exception("Camera frame read failed")
        return None, "Camera frame read failed; inspect worker logs"
    finally:
        if capture is not None:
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
                frame, error = read_frame(stream_url)
            except (InvalidToken, UnicodeDecodeError):
                frame, error = None, "Stored stream configuration could not be decrypted"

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
                    detections = detector.detect(frame)
                    count = len(detections)
                    stream.detection_status = "ready"
                    stream.last_detection_at = checked_at
                    stream.last_vehicle_count = count
                    db.add(TrafficObservation(
                        segment_id=device.segment_id,
                        observed_at=checked_at,
                        vehicle_count=count,
                        average_speed_kph=None,
                        source="camera",
                        device_id=device.id,
                    ))
                    device.last_observation_at = checked_at
                except Exception:
                    stream.detection_status = "error"
                    stream.last_error = "Vehicle inference failed; inspect worker logs"
                    log.exception("Vehicle inference failed for camera %s", device.id)

            db.commit()
            log.info(
                "Camera %s stream=%s detection=%s vehicles=%s",
                device.id, stream.status, stream.detection_status,
                stream.last_vehicle_count if stream.detection_status == "ready" else "n/a",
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
    log.info("UrbanFlow vision worker started; interval=%ss", interval)
    while True:
        try:
            run_cycle(cipher, detector, detection_error)
        except Exception:
            log.exception("Camera processing cycle failed")
        time.sleep(interval)


if __name__ == "__main__":
    main()
