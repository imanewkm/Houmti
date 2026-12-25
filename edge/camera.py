"""Houmti on a camera: finds waste by itself, reports it, and confirms when it is gone.

Runs on a small computer next to the camera. From the project folder:

  python edge/camera.py --place tram-la-resistance                  normal: one check per minute, 10 minutes to be sure
  python edge/camera.py --place tram-la-resistance --demo --show    demo: one check per second, 10 seconds to be sure

--source is a webcam number, a video file, a camera address (rtsp://...) or a folder of photos (a rehearsal without a camera).
Images are analyzed here. Photos are sent only when waste is confirmed and when it is gone, with people blurred.
"""
import argparse
import json
import os
import sys
import time
from collections import deque
from pathlib import Path

import cv2
import httpx
import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
from app.detector import Detector  # noqa: E402
from app.people import People  # noqa: E402
from app.risk import amount_of  # noqa: E402


class Memory:
    """Decides from many checks, so a bag put down for a moment or one wrong image changes nothing."""

    def __init__(self, seconds):
        self.seconds, self.checks = seconds, deque()

    def add(self, t, dirty):
        self.checks.append((t, dirty))
        # Keep just enough checks to cover the waiting time.
        while len(self.checks) > 3 and t - self.checks[1][0] >= self.seconds:
            self.checks.popleft()

    def sure(self):
        """True: waste is staying. False: the place is staying clean. None: not sure yet."""
        if len(self.checks) < 3 or self.checks[-1][0] - self.checks[0][0] < self.seconds:
            return None
        part = sum(d for _, d in self.checks) / len(self.checks)
        now = self.checks[-1][1]
        if now and part >= 0.7:
            return True
        if not now and part <= 0.1:
            return False
        return None


class Source:
    def __init__(self, source, hold):
        self.photos, self.cap, self.start, self.hold = None, None, None, hold
        self.address = int(source) if source.isdigit() else source
        self.live = isinstance(self.address, int) or "://" in source
        if Path(source).is_dir():
            self.photos = [p for p in sorted(Path(source).iterdir()) if p.suffix.lower() in (".jpg", ".jpeg", ".png")]

    def read(self):
        """The newest image, or None when there is none. Raises StopIteration at the end of a file or folder."""
        if self.photos is not None:
            self.start = self.start or time.time()
            k = int((time.time() - self.start) / self.hold)
            if k >= len(self.photos):
                raise StopIteration
            return cv2.cvtColor(np.array(Image.open(self.photos[k]).convert("RGB")), cv2.COLOR_RGB2BGR)
        if self.cap is None or not self.cap.isOpened():
            self.cap = cv2.VideoCapture(self.address)
        if self.live:
            for _ in range(5):  # skip images that were waiting in the buffer
                self.cap.grab()
        ok, frame = self.cap.read()
        if ok:
            return frame
        if not self.live:
            raise StopIteration
        self.cap.release()
        return None


class Server:
    def __init__(self, url, place, key):
        base = f"{url.rstrip('/')}/api/cameras/{place}"
        self.http = httpx.Client(base_url=base, timeout=30, headers={"X-Camera-Key": key})

    def _answer(self, r):
        if r.status_code in (401, 404):
            sys.exit(r.json()["detail"])
        r.raise_for_status()
        return r.json()

    def status(self, state, ms):
        return self._answer(self.http.post("/status", json={"state": state, "check_ms": ms}))

    def send(self, what, frame, found):
        jpg = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 90])[1].tobytes()
        photo = {"photo": ("camera.jpg", jpg, "image/jpeg")}
        return self._answer(self.http.post(f"/{what}", files=photo, data={"detections": json.dumps(found)}))


class Camera:
    """One check at a time: look, remember, and tell the server only when sure."""

    def __init__(self, detector, people, server, confirm):
        self.detector, self.people, self.server, self.confirm = detector, people, server, confirm
        self.memory, self.reported = Memory(confirm), None

    def check(self, frame, now):
        began = time.time()
        found = self.detector.detect(Image.fromarray(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)))
        ms = round(1000 * (time.time() - began))
        dirty = amount_of(found) > 0
        self.memory.add(now, dirty)
        sure = self.memory.sure()
        if self.reported is None:  # after a restart: is this camera already following a report?
            self.reported = self.server.status("clean", ms)["report"] is not None
        if sure is True and not self.reported:
            print("Waste is staying:", self.server.send("waste", self.people.hide(frame), found))
            self.reported = True
        elif sure is False and self.reported:
            answer = self.server.send("clean", self.people.hide(frame), found)
            print("The waste is gone:", answer)
            self.reported = answer["status"] == "open"
        state = ("reported" if dirty else "clearing") if self.reported else ("waste_seen" if dirty else "clean")
        answer = self.server.status(state, ms)
        if self.reported and answer["status"] == "cleaned":  # closed by a cleaner's photo: look again from zero
            self.reported, self.memory = False, Memory(self.confirm)
        return found, state, ms


def draw(frame, found, text):
    h, w = frame.shape[:2]
    for d in found:
        x, y, bw, bh = d["box"]
        color = (87, 139, 46) if d["label"] == "garbage_bin" else (31, 50, 200)
        cv2.rectangle(frame, (int(x * w), int(y * h)), (int((x + bw) * w), int((y + bh) * h)), color, 3)
    cv2.rectangle(frame, (0, 0), (w, 36), (42, 55, 18), -1)
    cv2.putText(frame, text, (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
    cv2.imshow("Houmti camera (press Q to stop)", frame)
    return cv2.waitKey(1) & 0xFF != ord("q")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--place", required=True, help="id of the stop or vehicle, for example tram-la-resistance")
    ap.add_argument("--source", default="0")
    ap.add_argument("--server", default="http://127.0.0.1:8000")
    ap.add_argument("--every", type=float, default=60, help="seconds between two checks")
    ap.add_argument("--confirm", type=float, default=600, help="seconds before waste, or its absence, is believed")
    ap.add_argument("--demo", action="store_true", help="one check per second, 10 seconds to be sure")
    ap.add_argument("--show", action="store_true", help="show the camera image on this screen")
    a = ap.parse_args()
    if a.demo:
        a.every, a.confirm = 1, 10

    detector = Detector()
    if not detector.trained:
        sys.exit("The waste model ml/weights/bins.pt is missing.")
    people = People()
    detector.warm_up()
    source = Source(a.source, 2 * a.confirm + 5)
    camera = Camera(detector, people, Server(a.server, a.place, os.getenv("CAMERA_KEY", "")), a.confirm)
    said = None
    while True:
        began = time.time()
        try:
            frame = source.read()
        except StopIteration:
            print("End of the recording.")
            return
        if frame is None:
            print("No image from the camera, trying again.")
            time.sleep(max(1, a.every))
            continue
        try:
            found, state, ms = camera.check(frame, began)
        except httpx.HTTPError as err:
            found, state, ms = [], "no connection", 0
            print("Server problem, trying again:", type(err).__name__)
        if state != said:
            print(time.strftime("%H:%M:%S"), state, f"({ms} ms per check)", flush=True)
            said = state
        if a.show and not draw(frame, found, state.replace("_", " ")):
            return
        time.sleep(max(0, a.every - (time.time() - began)))


if __name__ == "__main__":
    main()
