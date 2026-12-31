"""Run the OCR once over a folder of pictures and keep the text, so later steps are quick.

python scripts/ocr_folder.py IMAGES_DIR OUT_DIR [--workers 4]
"""
import argparse
import sys
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from invoicereader.ocr import read_page  # noqa: E402


def one(job):
    src, dst = job
    if not dst.exists():
        read_page(src, threads=1).save(dst)
    return src.name


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("images", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    jobs = [(p, a.out / f"{p.stem}.json") for p in sorted(a.images.iterdir()) if p.suffix.lower() in (".jpg", ".png", ".jpeg")]
    with Pool(a.workers) as pool:
        for i, _ in enumerate(pool.imap_unordered(one, jobs), 1):
            if i % 50 == 0:
                print(i, "of", len(jobs), flush=True)
