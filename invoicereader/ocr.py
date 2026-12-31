"""Turn a picture into text lines with positions. Uses PP-OCR through RapidOCR, on CPU."""
from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
import json


@dataclass
class Word:
    """One piece of text the OCR found. x0, y0, x1, y1 are fractions of the page (0 to 1)."""
    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: float = 1.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2

    @property
    def h(self) -> float:
        return max(self.y1 - self.y0, 1e-4)


@dataclass
class Page:
    words: list[Word]
    width: int = 0
    height: int = 0
    rows: list[list[Word]] = field(default_factory=list)

    def __post_init__(self) -> None:
        if not self.rows:
            self.rows = group_rows(self.words)

    def save(self, path: Path) -> None:
        data = {"width": self.width, "height": self.height,
                "words": [[w.text, *(round(v, 4) for v in (w.x0, w.y0, w.x1, w.y1, w.conf))] for w in self.words]}
        Path(path).write_text(json.dumps(data, ensure_ascii=False))

    @classmethod
    def load(cls, path: Path) -> "Page":
        d = json.loads(Path(path).read_text())
        return cls([Word(*w) for w in d["words"]], d["width"], d["height"])


def group_rows(words: list[Word]) -> list[list[Word]]:
    """Group words that sit side by side into rows, top to bottom, each row left to right."""
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.cy):
        best = None
        for row in rows[-4:]:
            cy = sum(r.cy for r in row) / len(row)
            h = min(w.h, min(r.h for r in row))
            clash = any(min(w.x1, r.x1) - max(w.x0, r.x0) > 0.3 * min(w.x1 - w.x0, r.x1 - r.x0) for r in row)
            if abs(cy - w.cy) < 0.55 * h and not clash:
                if best is None or abs(cy - w.cy) < best[0]:
                    best = (abs(cy - w.cy), row)
        if best:
            best[1].append(w)
        else:
            rows.append([w])
    for row in rows:
        row.sort(key=lambda w: w.x0)
    rows.sort(key=lambda r: sum(w.cy for w in r) / len(r))
    return rows


@lru_cache(maxsize=1)
def _engine(threads: int):
    from rapidocr import RapidOCR
    return RapidOCR(params={"EngineConfig.onnxruntime.intra_op_num_threads": threads,
                            "Global.max_side_len": 2000, "Global.log_level": "warning"})


def read_page(image, threads: int = 4) -> Page:
    """image: a path or a PIL image."""
    import numpy as np
    from PIL import Image, ImageOps
    im = image if isinstance(image, Image.Image) else Image.open(image)
    im = ImageOps.exif_transpose(im).convert("RGB")
    out = _engine(threads)(np.asarray(im)[:, :, ::-1])
    words = []
    if out.boxes is not None:
        for box, text, conf in zip(out.boxes, out.txts, out.scores):
            xs, ys = box[:, 0] / im.width, box[:, 1] / im.height
            if text.strip():
                words.append(Word(text.strip(), float(xs.min()), float(ys.min()), float(xs.max()), float(ys.max()), float(conf)))
    return Page(words, im.width, im.height)
