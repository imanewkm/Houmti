"""YOLO wrapper. Uses our trained weights when present, otherwise a clearly labeled stand-in."""
import threading

from PIL import Image

from . import config

# Stand-in only: a few everyday COCO objects that are often litter.
COCO_LITTER = {"bottle", "cup", "wine glass", "banana", "apple", "orange", "bowl", "fork", "knife", "spoon"}


class Detector:
    def __init__(self):
        self._lock = threading.Lock()
        self._model = None
        self.trained = config.WEIGHTS.exists()

    @property
    def name(self):
        return "Houmti YOLO (bins)" if self.trained else "Stand-in model (not trained on waste yet)"

    def warm_up(self):
        """The first run is slow, so do it at startup instead of on the first citizen's photo."""
        try:
            self.detect(Image.new("RGB", (640, 640)))
        except Exception as err:
            print("Model warm-up failed:", err)

    def detect(self, image):
        with self._lock:
            if self._model is None:
                from ultralytics import YOLO

                self._model = YOLO(str(config.WEIGHTS) if self.trained else str(config.DATA / "yolo11n.pt"))
            r = self._model.predict(image, conf=0.3, imgsz=640, verbose=False)[0]
        out = []
        for cls, conf, (x1, y1, x2, y2) in zip(r.boxes.cls.tolist(), r.boxes.conf.tolist(), r.boxes.xyxyn.tolist()):
            label = r.names[int(cls)]
            detail = label
            if not self.trained:
                if label not in COCO_LITTER:
                    continue
                label = "garbage"
            out.append({
                "label": label, "detail": detail, "conf": round(conf, 2),
                "box": [round(v, 4) for v in (x1, y1, x2 - x1, y2 - y1)],
            })
        return out
