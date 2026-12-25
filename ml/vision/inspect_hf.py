"""Inspect the candidate Hugging Face datasets on Modal (CPU). Writes preview images locally.

Run: modal run ml/vision/inspect_hf.py --out <folder>
"""
import modal

app = modal.App("houmti-inspect")
image = modal.Image.debian_slim(python_version="3.11").pip_install(
    "huggingface_hub", "pyarrow", "pillow", "imagehash"
)


@app.function(image=image, timeout=1800, cpu=4, memory=8192)
def inspect(repo: str):
    import collections, glob, io, random, re
    import imagehash
    import pyarrow.parquet as pq
    from huggingface_hub import snapshot_download
    from PIL import Image, ImageDraw

    root = snapshot_download(repo, repo_type="dataset")
    hashes, tiles = {}, []
    for path in sorted(glob.glob(root + "/**/*.parquet", recursive=True)):
        split = path.split("/")[-1].split("-")[0]
        pf = pq.ParquetFile(path)
        rows, boxes, empty, mismatch = 0, 0, 0, 0
        labels, sizes, seen = collections.Counter(), collections.Counter(), set()
        random.seed(0)
        for batch in pf.iter_batches(batch_size=64):
            for r in batch.to_pylist():
                rows += 1
                im = Image.open(io.BytesIO(r["image"]["bytes"])).convert("RGB")
                sizes[im.size] += 1
                seen.add(str(imagehash.phash(im)))
                if "objects" in r:
                    o = r["objects"]
                    bbs = o["bbox"]
                    # class names only exist in "<loc....>x4 name ; ..." text
                    names = [
                        re.sub(r"<loc\d+>", "", part).strip()
                        for part in r["label_for_paligemma"].split(";")
                        if part.strip()
                    ]
                    mismatch += len(names) != len(bbs)
                else:
                    names, bbs = r["labels"], r["boxes"]
                labels.update(names)
                boxes += len(bbs)
                empty += not bbs
                if rows <= 2:
                    print({k: v for k, v in r.items() if k != "image"})
                if random.random() < 0.004 and len(tiles) < 24:
                    d = ImageDraw.Draw(im)
                    for n, b in zip(names, bbs):
                        b = [float(x) for x in b]
                        if max(b) <= 1.01:
                            b = [b[0]*im.width, b[1]*im.height, b[2]*im.width, b[3]*im.height]
                        d.rectangle([b[0], b[1], b[0]+b[2], b[1]+b[3]], outline="red", width=4)
                        d.text((b[0]+5, b[1]+5), n, fill="yellow", font_size=28)
                    tiles.append(im.resize((320, 320)))
        hashes[split] = seen
        print(split, "rows", rows, "unique", len(seen), "boxes", boxes, "no-box", empty, "label/box mismatch", mismatch)
        print("labels", labels.most_common(30), "sizes", sizes.most_common(4))
    ks = list(hashes)
    if len(ks) > 1:
        print("near-identical images across splits:", len(hashes[ks[0]] & hashes[ks[1]]))
    sheet = Image.new("RGB", (6 * 320, 4 * 320))
    for i, t in enumerate(tiles):
        sheet.paste(t, (i % 6 * 320, i // 6 * 320))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=70)
    return buf.getvalue()


@app.local_entrypoint()
def main(out: str):
    import pathlib

    for repo in ["junaidfayazlone/GarbageOverflow", "moondream/waste_detection"]:
        print("########", repo)
        pathlib.Path(out, repo.split("/")[1] + ".jpg").write_bytes(inspect.remote(repo))
