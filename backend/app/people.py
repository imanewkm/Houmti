"""Hides the people in a photo before it is kept or sent. The AI can miss somebody, so this is a help, not a guarantee."""
import threading

import cv2
import numpy as np
from PIL import Image

from . import config


class People:
    def __init__(self):
        self._lock, self._model = threading.Lock(), None

    def hide(self, frame):
        """Takes and returns an OpenCV image (blue, green, red)."""
        with self._lock:
            if self._model is None:
                from ultralytics import YOLO

                self._model = YOLO(str(config.PEOPLE_WEIGHTS))
            boxes = self._model.predict(frame, classes=[0], conf=0.15, verbose=False)[0].boxes.xyxy.tolist()
        out, (h, w) = frame.copy(), frame.shape[:2]
        for x1, y1, x2, y2 in boxes:
            px, py = 0.05 * (x2 - x1), 0.05 * (y2 - y1)
            x1, y1, x2, y2 = int(max(0, x1 - px)), int(max(0, y1 - py)), int(min(w, x2 + px)), int(min(h, y2 + py))
            if x2 - x1 < 2 or y2 - y1 < 2:
                continue
            tiny = cv2.resize(out[y1:y2, x1:x2], (6, 8), interpolation=cv2.INTER_AREA)
            out[y1:y2, x1:x2] = cv2.resize(tiny, (x2 - x1, y2 - y1), interpolation=cv2.INTER_LINEAR)
        return out

    def hide_photo(self, im):
        """The same, for a Pillow image."""
        return Image.fromarray(self.hide(np.array(im)[:, :, ::-1].copy())[:, :, ::-1])
