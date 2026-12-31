"""Download CORD v2 (1,000 Indonesian receipts, CC BY 4.0) and save smaller pictures and answers.

python scripts/get_cord.py OUT_DIR [--parquet FOLDER_ALREADY_DOWNLOADED]
"""
import argparse
import io
import json
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pyarrow.parquet as pq
from PIL import Image

BASE = "https://huggingface.co/datasets/naver-clova-ix/cord-v2/resolve/main/data/"
FILES = ["test-00000-of-00001-9c204eb3f4e11791", "validation-00000-of-00001-cc3c5779fe22e8ca", "train-00000-of-00004-b4aaeceff1d90ecb",
         "train-00001-of-00004-7dbbe248962764c5", "train-00002-of-00004-688fe1305a55e5cc", "train-00003-of-00004-2d0cd200555ed7fd"]


def save(job):
    img, truth, name, out = job
    im = Image.open(io.BytesIO(img)).convert("RGB")
    im.thumbnail((1600, 1600), Image.LANCZOS)
    im.save(out / "img" / f"{name}.jpg", quality=88)
    (out / "key" / f"{name}.json").write_text(truth)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--parquet", type=Path)
    ap.add_argument("--only", nargs="+", help="parts to fetch: test, validation, train")
    a = ap.parse_args()
    for d in ("img", "key"):
        (a.out / d).mkdir(parents=True, exist_ok=True)
    seen = {}
    for f in FILES:
        split = f.split("-")[0]
        if a.only and split not in a.only:
            continue
        path = (a.parquet or a.out) / f"{f}.parquet"
        if not path.exists():
            urllib.request.urlretrieve(BASE + path.name, path)
        for batch in pq.ParquetFile(path).iter_batches(batch_size=32):
            jobs = []
            for row in batch.to_pylist():
                i = seen[split] = seen.get(split, -1) + 1
                jobs.append((row["image"]["bytes"], row["ground_truth"], f"cord-{split}-{i:03d}", a.out))
            with ThreadPoolExecutor(4) as ex:
                list(ex.map(save, jobs))
    print(json.dumps({k: v + 1 for k, v in seen.items()}))
