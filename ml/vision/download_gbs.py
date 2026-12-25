"""Download the GBS dataset (CC BY 4.0, Zenodo 14711706) to a Modal Volume and describe it.

Run: modal run ml/vision/download_gbs.py
"""
import modal

app = modal.App("houmti-data")
volume = modal.Volume.from_name("houmti-vision", create_if_missing=True)
image = modal.Image.debian_slim(python_version="3.11").apt_install("curl")

URL = "https://zenodo.org/api/records/14711706/files/GBS.zip/content"
SIZE = 5160729448


@app.function(image=image, volumes={"/vol": volume}, timeout=3 * 3600, cpu=2)
def download():
    import collections, json, os, subprocess, zipfile

    path = "/vol/raw/GBS.zip"
    os.makedirs("/vol/raw", exist_ok=True)
    if not os.path.exists(path) or os.path.getsize(path) != SIZE:
        subprocess.run(
            ["curl", "-sSfL", "--retry", "5", "-C", "-", "-o", "/tmp/GBS.zip", URL], check=True
        )
        assert os.path.getsize("/tmp/GBS.zip") == SIZE, "incomplete download"
        subprocess.run(["cp", "/tmp/GBS.zip", path], check=True)
        volume.commit()

    with zipfile.ZipFile(path) as z:
        files = [i for i in z.infolist() if not i.is_dir()]
        groups = collections.Counter(
            (os.path.dirname(f.filename), os.path.splitext(f.filename)[1]) for f in files
        )
        print("files:", len(files))
        for key, n in groups.most_common(40):
            print(n, key)
        print("samples:", [f.filename for f in files[:: max(1, len(files) // 8)]])
        for f in files:
            if f.filename.endswith(".json") and f.file_size > 100_000:
                d = json.loads(z.read(f))
                print("\nJSON", f.filename, f.file_size, type(d).__name__)
                if isinstance(d, dict) and "images" in d:
                    print("images", len(d["images"]), "anns", len(d["annotations"]), d["categories"])
                    print("image example", d["images"][0])
                    print("ann example", str(d["annotations"][0])[:400])
                    print(collections.Counter(a["category_id"] for a in d["annotations"]))


@app.local_entrypoint()
def main():
    download.remote()
