"""Build the waste-type dataset from TACO on Modal: 60 original classes merged into 6.

Run: modal run ml/vision/prepare_taco.py      -> /taco_yolo.zip on the houmti-vision volume
"""
import modal

app = modal.App("houmti-taco")
volume = modal.Volume.from_name("houmti-vision", create_if_missing=True)
image = modal.Image.debian_slim(python_version="3.11").pip_install("pillow", "requests")

ANNOTATIONS = "https://raw.githubusercontent.com/pedropro/TACO/master/data/annotations.json"
CLASSES = ["plastic", "metal", "glass", "paper", "cigarette", "other"]
MERGE = {
    "metal": [0, 8, 10, 11, 12, 28, 50, 52],
    "glass": [6, 9, 23, 26],
    "paper": [13, 14, 15, 16, 17, 18, 19, 20, 30, 31, 32, 33, 34, 35, 56],
    "cigarette": [59],
    "other": [1, 2, 3, 25, 51, 53, 58],
}  # everything else is plastic
BLOCK = 10  # neighbouring photos often show the same place, so they share a split


@app.function(image=image, volumes={"/vol": volume}, cpu=4, memory=8192, timeout=3600)
def prepare():
    import collections, io, json, random, time, zipfile
    from concurrent.futures import ThreadPoolExecutor

    import requests
    from PIL import Image, ImageOps

    to_class = {i: CLASSES.index(k) for k, ids in MERGE.items() for i in ids}
    coco = requests.get(ANNOTATIONS, timeout=60).json()
    anns = collections.defaultdict(list)
    for a in coco["annotations"]:
        anns[a["image_id"]].append(a)
    images = sorted((i for i in coco["images"] if anns[i["id"]]), key=lambda i: i["file_name"])

    def load(i):
        for attempt in range(4):
            try:
                r = requests.get(i["flickr_url"], timeout=60)
                r.raise_for_status()
                im = Image.open(io.BytesIO(r.content))
                if im.size != (i["width"], i["height"]):
                    im = ImageOps.exif_transpose(im)
                im = im.convert("RGB")
                break
            except Exception as err:
                reason = f"{type(err).__name__} {getattr(getattr(err, 'response', None), 'status_code', '')}"
                time.sleep(2 ** attempt)
        else:
            return reason
        # Boxes are relative, so a resized copy is fine, but not a rotated one.
        if abs(im.width / im.height - i["width"] / i["height"]) > 0.02:
            return "rotated"
        lines = []
        for a in anns[i["id"]]:
            x, y, w, h = a["bbox"]
            x1, y1 = max(0, x) / i["width"], max(0, y) / i["height"]
            x2, y2 = min(1, (x + w) / i["width"]), min(1, (y + h) / i["height"])
            if x2 > x1 and y2 > y1:
                c = to_class.get(a["category_id"], 0)
                lines.append(f"{c} {(x1 + x2) / 2:.6f} {(y1 + y2) / 2:.6f} {x2 - x1:.6f} {y2 - y1:.6f}")
        im.thumbnail((1280, 1280))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        return b.getvalue(), lines

    with ThreadPoolExecutor(6) as pool:
        done = list(pool.map(load, images))

    blocks = [list(range(k, min(k + BLOCK, len(images)))) for k in range(0, len(images), BLOCK)]
    random.Random(0).shuffle(blocks)
    counts, failed, n = collections.defaultdict(collections.Counter), collections.Counter(), 0
    with zipfile.ZipFile("/tmp/t.zip", "w") as z:
        for b in blocks:
            f = n / len(images)
            split = "test" if f < 0.15 else "val" if f < 0.3 else "train"
            n += len(b)
            for k in b:
                if isinstance(done[k], str):
                    failed[done[k]] += 1
                    continue
                name = images[k]["file_name"].rsplit(".", 1)[0].replace("/", "_")
                z.writestr(f"images/{split}/{name}.jpg", done[k][0])
                z.writestr(f"labels/{split}/{name}.txt", "\n".join(done[k][1]))
                counts[split]["images"] += 1
                counts[split].update(CLASSES[int(x[0])] for x in done[k][1])
        z.writestr("data.yaml", f"train: images/train\nval: images/val\ntest: images/test\nnames: {json.dumps(CLASSES)}\n")
    print("failed:", dict(failed))
    for s, c in counts.items():
        print(s, dict(c))
    assert sum(c["images"] for c in counts.values()) > 1200, "too many photos missing, not saved"
    with open("/tmp/t.zip", "rb") as a, open("/vol/taco_yolo.zip", "wb") as b:
        b.write(a.read())
    volume.commit()


@app.local_entrypoint()
def main():
    prepare.remote()
