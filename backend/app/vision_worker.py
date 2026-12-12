"""Probe configured private-network RTSP cameras without retaining video."""
import logging
import time
from datetime import datetime, timezone

import cv2
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select

from app.main import CameraStream, Device, SessionLocal, settings

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("urbanflow.vision")


def probe(stream_url: str) -> tuple[bool, str | None]:
    capture = None
    try:
        capture = cv2.VideoCapture()
        opened = capture.open(stream_url, cv2.CAP_FFMPEG, [
            cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 5000,
            cv2.CAP_PROP_READ_TIMEOUT_MSEC, 5000,
        ])
        if not opened or not capture.isOpened():
            return False, "Unable to open RTSP stream"
        ok, frame = capture.read()
        if not ok or frame is None or frame.size == 0:
            return False, "Stream opened but no video frame was received"
        return True, None
    except Exception:
        log.exception("Camera probe failed")
        return False, "Camera probe failed; inspect worker logs"
    finally:
        if capture is not None:
            capture.release()


def run_cycle(cipher: Fernet) -> None:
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
                online, error = probe(stream_url)
            except (InvalidToken, UnicodeDecodeError):
                online, error = False, "Stored stream configuration could not be decrypted"
            stream.status = "online" if online else "offline"
            stream.last_checked_at = checked_at
            stream.last_error = error
            if online:
                stream.last_frame_at = checked_at
                device.last_seen_at = checked_at
            db.commit()
            log.info("Camera %s probe result: %s", device.id, stream.status)


def main() -> None:
    if not settings.camera_stream_encryption_key:
        raise RuntimeError("CAMERA_STREAM_ENCRYPTION_KEY is required by the vision worker")
    cipher = Fernet(settings.camera_stream_encryption_key.encode("ascii"))
    interval = max(15, settings.vision_probe_interval_seconds)
    log.info("UrbanFlow camera probe worker started; interval=%ss", interval)
    while True:
        try:
            run_cycle(cipher)
        except Exception:
            log.exception("Camera probe cycle failed")
        time.sleep(interval)


if __name__ == "__main__":
    main()
