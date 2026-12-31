"""Fix which documents are used for training, for setting the cut-off, and for the final test.

SROIE is split by shop, so the test shops were never seen. CORD keeps its own official split.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from invoicereader.data import norm, split_by_shop  # noqa: E402
from invoicereader.values import to_amount, to_date  # noqa: E402

sroie_key, out = Path(sys.argv[1]), Path(sys.argv[2])
docs = []
for k in sorted(sroie_key.glob("*.json")):
    t = json.loads(k.read_text())
    if t.get("company") and t.get("address") and to_date(t.get("date", "")) and to_amount(t.get("total", "")) is not None:
        docs.append(dict(id=f"sroie-{k.stem}", group=norm(t["company"])[:9]))
parts = {p: [d["id"] for d in ds] for p, ds in split_by_shop(docs).items()}
name = {"test": "test", "cal": "validation", "train": "train"}
for p, n in (("train", 800), ("cal", 100), ("test", 100)):
    parts[p] += [f"cord-{name[p]}-{i:03d}" for i in range(n)]
parts["train"] += [f"gst11-{i:03d}" for i in range(180)]
parts["cal"] += [f"gst12-{i:03d}" for i in range(60)]
parts["test"] += [f"gst2026-{i:03d}" for i in range(50)]
out.write_text(json.dumps({k: sorted(v) for k, v in parts.items()}, indent=0))
print({k: len(v) for k, v in parts.items()})
