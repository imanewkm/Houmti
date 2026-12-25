"""Build a compact YOLO dataset from the original photos of GBS (CC BY 4.0, Zenodo 14711706).

Only files named like 002260.jpg are kept. The rest of GBS is augmented copies or generated
images, which would leak between splits. Near-identical photos are grouped so that a group
never spans two splits. Only the needed part of the 5.2 GB zip is downloaded.

Run: python ml/vision/prepare_gbs.py            -> data/gbs_yolo.zip
"""
import collections
import http.client
import io
import json
import pathlib
import random
import re
import struct
import time
import urllib.request
import zipfile
import zlib

import numpy as np
from PIL import Image

URL = "https://zenodo.org/api/records/14711706/files/GBS.zip/content"
SIZE = 5160729448
CLASSES = ["overflow", "garbage_bin", "garbage"]  # same ids as the GBS annotations
OUT = pathlib.Path("data/gbs_yolo.zip")
CACHE = pathlib.Path("data/cache")  # safe to delete once the zip is built


def fetch(start, end):
    """Read a byte range. Finished pieces stay in data/cache, and dropped connections resume."""
    CACHE.mkdir(parents=True, exist_ok=True)
    done = CACHE / f"{start}-{end}"
    if done.exists():
        return done.read_bytes()
    part, fails = CACHE / f"{start}-{end}.part", 0
    while (have := part.stat().st_size if part.exists() else 0) < end - start:
        try:
            req = urllib.request.Request(URL, headers={"Range": f"bytes={start + have}-{end - 1}"})
            with urllib.request.urlopen(req, timeout=60) as r, part.open("ab") as f:
                assert r.status == 206, "server ignored the range"
                while block := r.read1(1 << 16):
                    f.write(block)
        except (OSError, http.client.HTTPException) as err:
            print("connection problem, resuming:", err, flush=True)
        # Give up only after 8 attempts in a row that bring nothing.
        fails = 0 if part.exists() and part.stat().st_size > have else fails + 1
        if fails >= 8:
            raise SystemExit("No connection. Run this again later, finished pieces are kept.")
        time.sleep(min(60, 2 ** (fails + 1)))
    part.replace(done)
    return done.read_bytes()


class RemoteZip(io.RawIOBase):
    """Just enough of a file object for zipfile to read the index."""

    def __init__(self):
        self.pos, self.blocks = 0, {}

    def seekable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, offset, whence=0):
        self.pos = offset + (0, self.pos, SIZE)[whence]
        return self.pos

    def read(self, n=-1):
        n = SIZE - self.pos if n < 0 else min(n, SIZE - self.pos)
        out, block = b"", 4 << 20
        while n > 0:
            i = self.pos // block
            if i not in self.blocks:
                self.blocks[i] = fetch(i * block, min(SIZE, (i + 1) * block))
            part = self.blocks[i][self.pos - i * block :][:n]
            out += part
            self.pos += len(part)
            n -= len(part)
        return out


def dhash(im):
    a = np.asarray(im.convert("L").resize((17, 16)), dtype=int)
    return np.packbits(a[:, 1:] > a[:, :-1])


def main():
    z = zipfile.ZipFile(RemoteZip())
    infos = sorted((i for i in z.infolist() if not i.is_dir()), key=lambda i: i.header_offset)
    coco = json.loads(z.read("Annotations/GBS_coco.json"))
    ids = {i["file_name"]: i["id"] for i in coco["images"]}
    anns = collections.defaultdict(list)
    for a in coco["annotations"]:
        anns[a["image_id"]].append(a)

    wanted = [
        (i, infos[k + 1].header_offset)
        for k, i in enumerate(infos[:-1])
        if re.fullmatch(r"\d+\.jpg", i.filename.split("/")[-1]) and i.header_offset < 300e6
    ]
    print("original photos:", len(wanted), flush=True)

    samples, dropped, chunk = [], collections.Counter(), 16 << 20
    while wanted:
        start = wanted[0][0].header_offset
        part = [w for w in wanted if w[1] <= start + chunk]
        wanted = wanted[len(part) :]
        buf = fetch(start, part[-1][1])
        for info, _ in part:
            o = info.header_offset - start
            name_len, extra_len = struct.unpack("<HH", buf[o + 26 : o + 30])
            o += 30 + name_len + extra_len
            raw = buf[o : o + info.compress_size]
            raw = zlib.decompress(raw, -15) if info.compress_type == 8 else raw
            name = info.filename.split("/")[-1]
            if name not in ids or not anns[ids[name]]:
                dropped["no annotation"] += 1
                continue
            im = Image.open(io.BytesIO(raw)).convert("RGB")
            w, h = im.size
            lines = []
            for a in anns[ids[name]]:
                x, y, bw, bh = a["bbox"]
                x1, y1, x2, y2 = max(0, x), max(0, y), min(w, x + bw), min(h, y + bh)
                if x2 - x1 < 2 or y2 - y1 < 2:
                    dropped["bad box"] += 1
                    continue
                lines.append(
                    f"{a['category_id']} {(x1 + x2) / 2 / w:.6f} {(y1 + y2) / 2 / h:.6f} "
                    f"{(x2 - x1) / w:.6f} {(y2 - y1) / h:.6f}"
                )
            if not lines:
                continue
            fp = dhash(im)
            im.thumbnail((640, 640))
            jpg = io.BytesIO()
            im.save(jpg, "JPEG", quality=75, optimize=True)
            samples.append((name, jpg.getvalue(), lines, fp))
        print(f"{len(samples)} ready, {len(wanted)} left", flush=True)

    # Union near-identical photos (<= 20 of 256 bits differ).
    parent = list(range(len(samples)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    bits = np.unpackbits(np.stack([s[3] for s in samples]), axis=1)
    for i in range(len(samples)):
        for j in np.nonzero((bits[i] != bits[i + 1 :]).sum(1) <= 20)[0]:
            parent[find(i)] = find(i + 1 + int(j))
    groups = collections.defaultdict(list)
    for i in range(len(samples)):
        groups[find(i)].append(i)
    groups = list(groups.values())
    random.Random(0).shuffle(groups)

    OUT.parent.mkdir(exist_ok=True)
    counts, done = collections.defaultdict(collections.Counter), 0
    with zipfile.ZipFile(OUT, "w") as out:
        for g in groups:
            frac = done / len(samples)
            split = "test" if frac < 0.1 else "val" if frac < 0.2 else "train"
            done += len(g)
            for i in g:
                name, jpg, lines, _ = samples[i]
                out.writestr(f"images/{split}/{name}", jpg)
                out.writestr(f"labels/{split}/{name[:-4]}.txt", "\n".join(lines))
                counts[split]["images"] += 1
                counts[split].update(CLASSES[int(line[0])] for line in lines)
        out.writestr(
            "data.yaml",
            "train: images/train\nval: images/val\ntest: images/test\n"
            f"names: {json.dumps(CLASSES)}\n",
        )
    print("groups:", len(groups), "dropped:", dict(dropped))
    for split, c in counts.items():
        print(split, dict(c))
    print(OUT, round(OUT.stat().st_size / 1e6), "MB")


if __name__ == "__main__":
    main()
