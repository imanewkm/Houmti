"""Waste types in two steps, on Modal: model 1 finds waste (one class), model 2 names the material of each crop.

Deploy:   modal deploy ml/vision/train_types.py
Run:      python ml/vision/train_types.py crops | find | name | eval
Only TACO shows real outdoor litter, so it alone trains model 1. The other datasets show single
objects and only help model 2. TACO val chooses settings; TACO test is used once, at the end.
"""
import modal

app = modal.App("houmti-types")
volume = modal.Volume.from_name("houmti-vision")
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("libgl1", "libglib2.0-0")
    .pip_install("ultralytics==8.4.39")
)
CLASSES = ["plastic", "metal", "glass", "paper", "cigarette", "other"]
CAP = 800  # photos per class and per extra dataset
SIZE = 224


def square(im, x, y, w, h, margin=1.3):
    """Square crop around a box, with a little context. Training and use must share this."""
    from PIL import ImageOps

    side = max(w, h) * margin
    cx, cy = x + w / 2, y + h / 2
    box = [int(round(v)) for v in (cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2)]
    inside = (max(0, box[0]), max(0, box[1]), min(im.width, box[2]), min(im.height, box[3]))
    if inside[2] - inside[0] < 4 or inside[3] - inside[1] < 4:
        return None
    return ImageOps.pad(im.crop(inside), (SIZE, SIZE), color=(114, 114, 114))


def read_labels(text, w, h):
    for line in text.splitlines():
        v = line.split()
        if len(v) == 5:
            c, cx, cy, bw, bh = int(v[0]), *map(float, v[1:])
            yield c, (cx - bw / 2) * w, (cy - bh / 2) * h, bw * w, bh * h


@app.function(image=image, cpu=8, memory=8192, volumes={"/vol": volume}, timeout=1500)
def crops():
    import collections, io, json, random, zipfile
    from concurrent.futures import ThreadPoolExecutor

    import numpy as np
    from PIL import Image

    rng = random.Random(0)
    out = zipfile.ZipFile("/tmp/crops.zip", "w")
    counts = collections.Counter()
    sheets = collections.defaultdict(list)

    def add(split, source, cls, im):
        if im is None:
            return
        counts[split, source, cls] += 1
        b = io.BytesIO()
        im.save(b, "JPEG", quality=90)
        out.writestr(f"{split}/{cls}/{source}_{counts[split, source, cls]}.jpg", b.getvalue())
        if len(sheets[source, cls]) < 6:
            sheets[source, cls].append(im)

    def dhash(im):
        a = np.asarray(im.convert("L").resize((9, 8)), dtype=int)
        return (a[:, 1:] > a[:, :-1]).ravel()

    # TACO
    z = zipfile.ZipFile("/vol/taco_yolo.zip")
    protected = []
    for n in z.namelist():
        if not n.endswith(".jpg"):
            continue
        split = n.split("/")[1]
        im = Image.open(io.BytesIO(z.read(n))).convert("RGB")
        if split != "train":
            protected.append(dhash(im))
        if split == "test":
            continue
        text = z.read(n.replace("images/", "labels/").replace(".jpg", ".txt")).decode()
        for c, x, y, w, h in read_labels(text, *im.size):
            if max(w, h) < 10:
                continue
            add(split, "taco", CLASSES[c], square(im, x, y, w, h))
            for _ in range(2 if split == "train" else 0):  # imperfect boxes, like model 1 gives
                j = [rng.uniform(-0.12, 0.12) for _ in range(4)]
                add(split, "taco", CLASSES[c], square(im, x + j[0] * w, y + j[1] * h, w * (1 + j[2]), h * (1 + j[3])))
    protected = np.array(protected)

    # Extra datasets: list candidates first, then open a limited random sample.
    todo = collections.defaultdict(list)
    mrs = zipfile.ZipFile("/vol/raw/MRS-Trash-Detection.zip")
    # MRS "metal" (4) is mostly cables and plugs, so it is left out.
    names = {1: "other", 2: "glass", 3: "other", 6: "other", 7: "plastic", 8: "other", 9: "paper"}
    for n in mrs.namelist():
        if n.startswith("labels/") and n.endswith(".txt"):
            boxes = [l for l in mrs.read(n).decode().splitlines() if len(l.split()) == 5]
            if boxes:
                l = rng.choice(boxes)
                if int(l.split()[0]) in names:
                    todo["mrs", names[int(l.split()[0])]].append((mrs, n.replace("labels/", "images/").replace(".txt", ".jpg"), ("yolo", l)))
    outer = zipfile.ZipFile("/vol/raw/garbage-object-detection.zip")
    names = {"plastic": "plastic", "metal": "metal", "glass": "glass", "paper": "paper", "cardboard": "paper", "biodegradable": "other"}
    for part in ("train", "valid", "test"):
        g = zipfile.ZipFile(io.BytesIO(outer.read(f"data/{part}.zip")))
        coco = json.loads(g.read("_annotations.coco.json"))
        cat = {c["id"]: c["name"] for c in coco["categories"]}
        anns = collections.defaultdict(list)
        for a in coco["annotations"]:
            anns[a["image_id"]].append(a)
        for i in coco["images"]:
            if anns[i["id"]]:
                a = max(anns[i["id"]], key=lambda a: a["bbox"][2] * a["bbox"][3])
                if cat[a["category_id"]] in names:
                    todo["gc3", names[cat[a["category_id"]]]].append((g, i["file_name"], ("abs", a["bbox"])))
    om = zipfile.ZipFile("/vol/raw/waste-garbage-management-dataset.zip")
    names = {"plastic": "plastic", "metal": "metal", "glass": "glass", "paper": "paper", "cardboard": "paper",
             "biological": "other", "battery": "other", "shoes": "other", "clothes": "other"}
    for n in om.namelist():
        if n.lower().endswith((".jpg", ".png")) and n.split("/")[0] in names:
            todo["om", names[n.split("/")[0]]].append((om, n, ("whole", None)))

    copies = collections.Counter()
    for (source, cls), items in sorted(todo.items()):
        rng.shuffle(items)
        for zf, n, (kind, box) in items[:CAP]:
            try:
                im = Image.open(io.BytesIO(zf.read(n))).convert("RGB")
            except Exception:
                counts["unreadable", source, cls] += 1
                continue
            if (protected != dhash(im)).sum(1).min() <= 5:
                copies[source] += 1
                continue
            if kind == "yolo":
                _, *box = next(read_labels(box, *im.size))
            elif kind == "whole":
                box = [0, 0, *im.size]
            add("train", source, cls, square(im, *box))
    out.close()
    with open("/tmp/crops.zip", "rb") as a, open("/vol/type_crops.zip", "wb") as b:
        b.write(a.read())
    for source in ("taco", "mrs", "gc3", "om"):
        M = Image.new("RGB", (6 * 150, 6 * 150))
        for r, cls in enumerate(CLASSES):
            for c, im in enumerate(sheets[source, cls]):
                M.paste(im.resize((150, 150)), (c * 150, r * 150))
        M.save(f"/vol/inspect/crops_{source}.jpg", quality=80)
    volume.commit()
    return {"counts": {"/".join(k): v for k, v in sorted(counts.items())}, "possible copies of protected photos skipped": dict(copies)}


def saver(run, out):
    import shutil

    def save(trainer=None):
        if trainer is None or (trainer.epoch + 1) % 5 == 0:
            shutil.copytree(run, out, dirs_exist_ok=True)
            volume.commit()
    return save


def unpack_taco(one_class):
    import glob, zipfile

    zipfile.ZipFile("/vol/taco_yolo.zip").extractall("/tmp/data")
    names = ["waste"] if one_class else CLASSES
    if one_class:
        for p in glob.glob("/tmp/data/labels/*/*.txt"):
            lines = [l.split() for l in open(p) if l.strip()]
            open(p, "w").write("\n".join(" ".join(["0", *v[1:]]) for v in lines))
    open("/tmp/data/data.yaml", "w").write(f"path: /tmp/data\ntrain: images/train\nval: images/val\ntest: images/test\nnames: {names}\n")


@app.function(image=image, gpu="A10G", cpu=8, memory=20480, volumes={"/vol": volume}, timeout=3000)
def find(epochs=70):
    import time
    from ultralytics import YOLO

    unpack_taco(one_class=True)
    model = YOLO("yolo11s.pt")
    model.add_callback("on_model_save", saver("/tmp/runs/find", "/vol/runs/find"))
    # time= is a budget in hours: training ends cleanly before the hard timeout.
    model.train(data="/tmp/data/data.yaml", epochs=epochs, time=0.7, imgsz=1280, batch=12, patience=20, cache="ram",
                workers=8, seed=0, project="/tmp/runs", name="find", exist_ok=True, plots=False, close_mosaic=10)
    saver("/tmp/runs/find", "/vol/runs/find")()


@app.function(image=image, gpu="A10G", cpu=8, memory=16384, volumes={"/vol": volume}, timeout=1200)
def name(epochs=20):
    import glob, os, zipfile
    from ultralytics import YOLO

    zipfile.ZipFile("/vol/type_crops.zip").extractall("/tmp/crops")
    for p in glob.glob("/tmp/crops/train/metal/mrs_*"):  # in case the zip was built before they were left out
        os.remove(p)
    model = YOLO("yolo11s-cls.pt")
    model.add_callback("on_model_save", saver("/tmp/runs/name", "/vol/runs/name"))
    model.train(data="/tmp/crops", epochs=epochs, time=0.25, imgsz=SIZE, batch=128, patience=8, workers=8, seed=0,
                flipud=0.5, degrees=20, dropout=0.2, project="/tmp/runs", name="name", exist_ok=True, plots=False)
    saver("/tmp/runs/name", "/vol/runs/name")()


def match(pred_box, pred_cls, true_box, true_cls):
    """Correct flags at IoU 0.50..0.95, the same one-to-one matching as Ultralytics."""
    import numpy as np
    import torch
    from ultralytics.utils.metrics import box_iou

    thresholds = np.linspace(0.5, 0.95, 10)
    ok = np.zeros((len(pred_box), 10), bool)
    if len(pred_box) and len(true_box):
        iou = box_iou(torch.tensor(true_box), torch.tensor(pred_box)).numpy() * (true_cls[:, None] == pred_cls[None])
        for k, t in enumerate(thresholds):
            m = np.array(np.nonzero(iou >= t)).T
            if len(m):
                m = m[iou[m[:, 0], m[:, 1]].argsort()[::-1]]
                m = m[np.unique(m[:, 1], return_index=True)[1]]
                m = m[np.unique(m[:, 0], return_index=True)[1]]
                ok[m[:, 1], k] = True
    return ok


@app.function(image=image, gpu="A10G", cpu=4, memory=16384, volumes={"/vol": volume}, timeout=900)
def eval():
    """Settings are chosen on val. Test is only measured with the chosen setting."""
    import glob, json, os

    import numpy as np
    from PIL import Image
    from ultralytics import YOLO
    from ultralytics.utils.metrics import ap_per_class

    unpack_taco(one_class=False)
    old, finder, namer = (YOLO(f"/vol/runs/{r}/weights/best.pt") for r in ("types", "find", "name"))
    order = [CLASSES.index(namer.names[i]) for i in range(len(CLASSES))]

    def load(split):
        rows = []
        for p in sorted(glob.glob(f"/tmp/data/images/{split}/*.jpg")):
            im = Image.open(p).convert("RGB")
            gt = list(read_labels(open(p.replace("/images/", "/labels/")[:-4] + ".txt").read(), *im.size))
            tb = np.array([[x, y, x + w, y + h] for _, x, y, w, h in gt], dtype=np.float32).reshape(-1, 4)
            tc = np.array([g[0] for g in gt], dtype=int)
            o = old.predict(im, imgsz=1024, conf=0.001, iou=0.7, verbose=False)[0].boxes.cpu().numpy()
            f = finder.predict(im, imgsz=1280, conf=0.001, iou=0.7, verbose=False)[0].boxes.cpu().numpy()
            probs = np.full((len(f), len(CLASSES)), 1 / len(CLASSES))
            cs = [square(im, a, b, c - a, d - b) for a, b, c, d in f.xyxy]
            keep = [i for i, c in enumerate(cs) if c is not None]
            if keep:
                for i, r in zip(keep, namer.predict([cs[i] for i in keep], imgsz=SIZE, batch=64, verbose=False)):
                    probs[i, order] = r.probs.data.cpu().numpy()
            rows.append(dict(tb=tb, tc=tc, old=(o.xyxy, o.conf, o.cls.astype(int)), box=f.xyxy, conf=f.conf, probs=probs))
        return rows

    def measure(rows, pick):
        ok, conf, pc, tc = [], [], [], []
        for r in rows:
            b, c, k = pick(r)
            ok.append(match(b, k, r["tb"], r["tc"])); conf.append(c); pc.append(k); tc.append(r["tc"])
        res = ap_per_class(*(np.concatenate(v) for v in (ok, conf, pc, tc)), names=dict(enumerate(CLASSES)))
        p, rec, ap, cls = res[2], res[3], res[5], res[6]
        return {"mAP50": ap[:, 0].mean(), "mAP50-95": ap.mean(), "precision": p.mean(), "recall": rec.mean(),
                "AP50": {CLASSES[int(c)]: round(float(ap[i, 0]), 4) for i, c in enumerate(cls)}}

    def two_step(power):
        def pick(r):
            q = r["probs"] ** power
            s = (r["conf"][:, None] * q / q.sum(1, keepdims=True)).astype(np.float32)
            i, k = np.nonzero(s > 0.001)
            o = s[i, k].argsort()[::-1][:300]
            return r["box"][i[o]], s[i[o], k[o]], k[o]
        return pick

    def use(rows, conf, sure):
        """What a person would see: boxes above conf, named only when the namer is sure enough."""
        shown = hit = named = right = total = 0
        per = {c: [0, 0] for c in CLASSES}
        for r in rows:
            keep = r["conf"] >= conf
            b, pr = r["box"][keep], r["probs"][keep]
            total += len(r["tb"]); shown += len(b)
            n = pr.max(1) >= sure if len(b) else np.zeros(0, bool)
            k = pr.argmax(1) if len(b) else np.zeros(0, int)
            hit += match(b, np.zeros(len(b), int), r["tb"], np.zeros(len(r["tb"]), int))[:, 0].sum()
            good = match(b[n], k[n], r["tb"], r["tc"])[:, 0]
            named += n.sum(); right += good.sum()
            for c, g in zip(k[n], good):
                per[CLASSES[c]][0] += int(g); per[CLASSES[c]][1] += 1
        return {"conf": conf, "sure": sure, "waste in photos": total, "boxes shown": int(shown), "real waste": int(hit),
                "named": int(named), "named correctly": int(right), "correct/named by type": per}

    val = load("val")
    powers = {p: measure(val, two_step(p))["mAP50"] for p in (0.5, 0.75, 1, 1.5, 2)}
    power = max(powers, key=powers.get)
    test = load("test")
    out = {
        "val": {"old": measure(val, lambda r: r["old"]), "two-step by power": powers, "two-step": measure(val, two_step(power))},
        "test": {"old": measure(test, lambda r: r["old"]), "two-step": measure(test, two_step(power)), "power": power},
        "use": {s: [use(rows, c, q) for c in (0.25, 0.4, 0.5) for q in (0.0, 0.6, 0.8)] for s, rows in (("val", val), ("test", test))},
    }
    out = json.loads(json.dumps(out, default=float))
    os.makedirs("/vol/runs/types2", exist_ok=True)
    json.dump(out, open("/vol/runs/types2/metrics.json", "w"), indent=2)
    volume.commit()
    return out


if __name__ == "__main__":
    import sys

    print(sys.argv[1], modal.Function.from_name("houmti-types", sys.argv[1]).spawn().object_id)
