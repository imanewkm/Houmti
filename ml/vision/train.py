"""Train YOLO on Modal.

Upload data once:  modal volume put houmti-vision data/gbs_yolo.zip /gbs_yolo.zip
Deploy:            modal deploy ml/vision/train.py
Start training:    python ml/vision/train.py --epochs 80 --name bins
Check progress:    python ml/vision/train.py --status --name bins

The job is started on the deployed app, so it does not depend on this PC staying connected.
Progress is saved to the volume every 5 epochs, and a restarted job continues from there.
"""
import modal

app = modal.App("houmti-train")
volume = modal.Volume.from_name("houmti-vision", create_if_missing=True)
image = (
    modal.Image.debian_slim(python_version="3.11")
    .apt_install("libgl1", "libglib2.0-0")
    .pip_install("ultralytics==8.4.39")
)


@app.function(image=image, gpu="A10G", cpu=8, memory=16384, volumes={"/vol": volume}, timeout=4 * 3600, retries=2)
def train(dataset: str, base: str, epochs: int, name: str, imgsz: int, batch: int = 32):
    import json, os, shutil, time, zipfile
    from ultralytics import YOLO

    began = time.time()
    with zipfile.ZipFile(f"/vol/{dataset}.zip") as z:
        z.extractall("/tmp/data")
    # Absolute root, so Ultralytics does not look in its own datasets folder.
    text = open("/tmp/data/data.yaml").read()
    open("/tmp/data/data.yaml", "w").write("path: /tmp/data\n" + text)

    run, out = f"/tmp/runs/{name}", f"/vol/runs/{name}"

    def save(trainer=None):
        if trainer is None or (trainer.epoch + 1) % 5 == 0:
            shutil.copytree(run, out, dirs_exist_ok=True)
            volume.commit()

    t0 = time.time()
    resume = os.path.exists(f"{out}/weights/last.pt") and not os.path.exists(f"{out}/metrics.json")
    if resume:
        shutil.copytree(out, run, dirs_exist_ok=True)
        model = YOLO(f"{run}/weights/last.pt")
    else:
        shutil.rmtree(out, ignore_errors=True)
        model = YOLO(base)
    model.add_callback("on_model_save", save)
    if resume:
        model.train(resume=True)
    else:
        model.train(
            data="/tmp/data/data.yaml", epochs=epochs, imgsz=imgsz, batch=batch, patience=20,
            workers=8, seed=0, project="/tmp/runs", name=name, exist_ok=True, plots=True,
        )
    train_seconds = time.time() - t0

    best = YOLO(f"{run}/weights/best.pt")
    m = best.val(data="/tmp/data/data.yaml", split="test", imgsz=imgsz, project="/tmp/runs", name=name + "_test", exist_ok=True)
    result = {
        "name": name, "base": base, "epochs": epochs, "imgsz": imgsz,
        "train_seconds": round(train_seconds), "total_seconds": round(time.time() - began),
        "test": {
            "mAP50": float(m.box.map50), "mAP50-95": float(m.box.map),
            "precision": float(m.box.mp), "recall": float(m.box.mr),
            "per_class": {
                best.names[int(c)]: {"AP50": float(m.box.ap50[i]), "P": float(m.box.p[i]), "R": float(m.box.r[i])}
                for i, c in enumerate(m.box.ap_class_index)
            },
        },
    }
    with open(f"{run}/metrics.json", "w") as f:
        json.dump(result, f, indent=2)
    save()
    return result


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=1)
    ap.add_argument("--name", default="smoke")
    ap.add_argument("--dataset", default="gbs_yolo")
    ap.add_argument("--base", default="yolo11s.pt")
    ap.add_argument("--imgsz", type=int, default=640)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    if a.status:
        files = {e.path.split("/")[-1] for e in volume.listdir(f"runs/{a.name}")}
        for f in ("results.csv", "metrics.json"):
            if f in files:
                text = b"".join(volume.read_file(f"runs/{a.name}/{f}")).decode()
                print(text if f == "metrics.json" else "saved epochs: %d" % (len(text.strip().splitlines()) - 1))
        print("finished" if "metrics.json" in files else "not finished")
    else:
        call = modal.Function.from_name("houmti-train", "train").spawn(a.dataset, a.base, a.epochs, a.name, a.imgsz, a.batch)
        print("started:", call.object_id)
