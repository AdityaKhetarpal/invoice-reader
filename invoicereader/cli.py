"""invoice-reader scan1.jpg scan2.png [--out results.json]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .pipeline import process


def main() -> int:
    ap = argparse.ArgumentParser(prog="invoice-reader", description="Read receipts and invoices, check the sums and flag doubtful ones.")
    ap.add_argument("images", nargs="+", type=Path)
    ap.add_argument("--out", type=Path, help="save everything as JSON")
    a = ap.parse_args()
    out = {}
    for p in a.images:
        if not p.exists():
            print(f"{p}: no such file", file=sys.stderr)
            return 1
        r = out[str(p)] = process(p)
        print(f"\n{p.name}: {r['decision'].upper()} ({r['type']})")
        for why in r["reasons"]:
            print(f"  ! {why}")
        for k, v in r["fields"].items():
            print(f"  {k.replace('_', ' '):16} {v}")
        for i in r["items"]:
            print(f"  item             {i['name'][:40]:40} {i['amount']}")
    if a.out:
        a.out.write_text(json.dumps(out, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
