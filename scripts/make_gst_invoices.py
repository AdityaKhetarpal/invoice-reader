"""Make synthetic Indian GST tax invoices that look scanned, with the right answers saved beside them.

Every company, address, GST number and amount is invented. The GST numbers have a correct
check character but use "Z" where a real one shows the holder type, so none can belong to anyone.

python scripts/make_gst_invoices.py OUT_DIR --n 50 --seed 2026 --layouts test --planted 10
"""
from __future__ import annotations

import argparse
import json
import math
import random
import subprocess
import sys
from decimal import ROUND_HALF_UP
from decimal import Decimal as D
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from invoicereader.gstin import check_char  # noqa: E402

STATES = {"07": "Delhi", "27": "Maharashtra", "29": "Karnataka", "33": "Tamil Nadu", "24": "Gujarat",
          "09": "Uttar Pradesh", "08": "Rajasthan", "36": "Telangana", "19": "West Bengal", "32": "Kerala"}
CITY = {"07": ("New Delhi", "1100"), "27": ("Pune", "4110"), "29": ("Bengaluru", "5600"), "33": ("Chennai", "6000"),
        "24": ("Surat", "3950"), "09": ("Noida", "2013"), "08": ("Jaipur", "3020"), "36": ("Hyderabad", "5000"),
        "19": ("Kolkata", "7000"), "32": ("Kochi", "6820")}
FIRST = "Neelgagan Amberleaf Kaveriya Suryodha Brightpeak Lotusfield Marigold Vindhyan Bluebanyan Tamarind Silverneem Peacockhill Monsoona Sandalwick Greenghat Redchilli Jasminor Copperkite Starfern Mangrovia".split()
SECOND = "Traders|Enterprises|Industries|Supplies|Electricals|Stationers|Foods|Textiles|Hardware|Technologies|Packaging|Agencies".split("|")
SUFFIX = ["Pvt Ltd", "LLP", "& Co", "", "Private Limited"]
STREET = "Station Road|MG Road|Industrial Area Phase 2|Gandhi Chowk|Ring Road|Market Yard|Temple Street|Lake View Road|Sector 18|Old Bazaar".split("|")
GOODS = [("A4 Paper Ream 75 GSM", "4802", 12, 180, 320), ("Ball Pen Blue (Box of 50)", "9608", 18, 150, 420),
         ("LED Bulb 9W", "8539", 18, 70, 160), ("Copper Wire 1.5 sq mm", "8544", 18, 900, 2100),
         ("Cotton Bedsheet Double", "6304", 5, 450, 1300), ("Basmati Rice 25 kg", "1006", 5, 1500, 3200),
         ("Steel Water Bottle 1L", "7323", 18, 220, 650), ("Corrugated Box 12x10x8", "4819", 18, 18, 45),
         ("Office Chair Mesh Back", "9401", 18, 2800, 7400), ("USB Keyboard", "8471", 18, 380, 1150),
         ("Packing Tape 48 mm", "3919", 18, 28, 65), ("Ceiling Fan 1200 mm", "8414", 18, 1200, 2900),
         ("Assam Tea 1 kg", "0902", 5, 280, 620), ("PVC Pipe 1 inch", "3917", 18, 85, 240),
         ("Wall Paint White 10L", "3209", 18, 1400, 3600), ("School Notebook 200 pg", "4820", 12, 32, 78),
         ("Printer Toner Cartridge", "8443", 18, 950, 3300), ("Hand Towel Set of 6", "6302", 5, 240, 560),
         ("Extension Board 4 Way", "8536", 18, 210, 540), ("Sunflower Oil 15L Tin", "1512", 5, 1700, 2500)]

SERIF, SANS, MONO, HUM, SER2, BOOK = "Liberation Serif", "Liberation Sans", "Liberation Mono", "Carlito", "Caladea", "DejaVu Sans"
# Layouts 0 to 5 appear in training. Layouts 6 to 9 are kept for the test set only.
LAYOUTS = [
    dict(font=SANS, title="TAX INVOICE", title_at="center", party="stack", grid="full", hsn=True, inv="Invoice No", date="Date", fmt="%d/%m/%Y", taxable="Taxable Value", total="Grand Total", totals_at="right", rate_col=True, gst="GSTIN"),
    dict(font=SERIF, title="Tax Invoice", title_at="right", party="side", grid="rows", hsn=True, inv="Invoice #", date="Invoice Date", fmt="%d-%b-%Y", taxable="Sub Total", total="Total", totals_at="right", rate_col=True, gst="GSTIN/UIN"),
    dict(font=HUM, title="INVOICE", title_at="left", party="side", grid="none", hsn=True, inv="Inv No.", date="Dated", fmt="%d-%m-%Y", taxable="Total Before Tax", total="Total Amount", totals_at="right", rate_col=True, gst="GST No"),
    dict(font=MONO, title="TAX INVOICE", title_at="center", party="stack", grid="rows", hsn=False, inv="Bill No", date="Date", fmt="%d/%m/%y", taxable="Taxable Amt", total="Net Amount", totals_at="right", rate_col=True, gst="GSTIN"),
    dict(font=BOOK, title="GST INVOICE", title_at="center", party="side", grid="full", hsn=True, inv="Invoice No.", date="Date of Issue", fmt="%d %b %Y", taxable="Taxable Amount", total="Invoice Total", totals_at="table", rate_col=True, gst="GSTIN"),
    dict(font=SANS, title="Tax Invoice", title_at="left", party="stack", grid="none", hsn=True, inv="Invoice Number", date="Invoice Date", fmt="%d.%m.%Y", taxable="Subtotal", total="Total Due", totals_at="right", rate_col=True, gst="GST Number"),
    dict(font=SER2, title="TAX INVOICE", title_at="right", party="stack", grid="full", hsn=True, inv="Inv. No", date="Inv. Date", fmt="%d-%b-%y", taxable="Total Taxable Value", total="Amount Payable", totals_at="table", rate_col=True, gst="GSTIN No"),
    dict(font=HUM, title="Tax Invoice", title_at="center", party="side", grid="rows", hsn=False, inv="Document No", date="Document Date", fmt="%d/%m/%Y", taxable="Value of Goods", total="Total Payable", totals_at="right", rate_col=True, gst="GSTIN"),
    dict(font=BOOK, title="CASH / CREDIT BILL", title_at="center", party="stack", grid="rows", hsn=True, inv="Bill Number", date="Bill Date", fmt="%d-%m-%Y", taxable="Assessable Value", total="Bill Amount", totals_at="right", rate_col=True, gst="GSTIN"),
    dict(font=SERIF, title="Tax Invoice (Original for Recipient)", title_at="left", party="side", grid="full", hsn=True, inv="Serial No. of Invoice", date="Date", fmt="%d %B %Y", taxable="Amount Before Tax", total="Total Invoice Value", totals_at="table", rate_col=True, gst="GSTIN"),
]
GROUPS = {"train": range(6), "test": range(10), "unseen": range(6, 10)}


@lru_cache(None)
def font(family: str, bold: bool, size: int):
    path = subprocess.run(["fc-match", "-f", "%{file}", f"{family}:style={'Bold' if bold else 'Regular'}"], capture_output=True, text=True).stdout
    return ImageFont.truetype(path, size)


def q(x) -> D:
    return D(x).quantize(D("0.01"), ROUND_HALF_UP)


def inr(x: D) -> str:
    """12345678.9 as 1,23,45,678.90, the Indian way."""
    s = f"{abs(x):.2f}"
    whole, dec = s.split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while head:
            parts.insert(0, head[-2:])
            head = head[:-2]
        whole = ",".join(parts) + "," + tail
    return ("-" if x < 0 else "") + whole + "." + dec


ONES = "Zero One Two Three Four Five Six Seven Eight Nine Ten Eleven Twelve Thirteen Fourteen Fifteen Sixteen Seventeen Eighteen Nineteen".split()
TENS = "_ _ Twenty Thirty Forty Fifty Sixty Seventy Eighty Ninety".split()


def words(n: int) -> str:
    if n < 20:
        return ONES[n]
    if n < 100:
        return TENS[n // 10] + ("" if n % 10 == 0 else " " + ONES[n % 10])
    for size, name in ((10 ** 7, "Crore"), (10 ** 5, "Lakh"), (1000, "Thousand"), (100, "Hundred")):
        if n >= size:
            return words(n // size) + " " + name + ("" if n % size == 0 else " " + words(n % size))
    return ""


def gstin(r: random.Random, state: str) -> str:
    L = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    body = state + "".join(r.choice(L) for _ in range(3)) + "Z" + r.choice(L) + f"{r.randrange(10000):04d}" + r.choice(L) + str(r.randint(1, 9)) + "Z"
    return body + check_char(body)


def company(r):
    return " ".join(x for x in (r.choice(FIRST), r.choice(SECOND), r.choice(SUFFIX)) if x)


def address(r, st):
    city, pin = CITY[st]
    return [f"{r.randint(1, 240)}, {r.choice(STREET)}", f"{city} - {pin}{r.randint(10, 99)}, {STATES[st]}"]


def make_facts(r: random.Random, planted: bool) -> dict:
    import datetime as dt
    s, b = r.choice(list(STATES)), r.choice(list(STATES))
    if r.random() < 0.55:
        b = s
    items = []
    for name, hsn, rate, lo, hi in r.sample(GOODS, r.choice([1, 2, 2, 3, 3, 4, 5, 6])):
        qty = r.choice([1, 2, 3, 4, 5, 6, 8, 10, 12, 20, 25, 50])
        price = q(r.randint(lo * 4, hi * 4) / 4)
        items.append(dict(name=name, hsn=hsn, gst=rate, qty=qty, rate=price, amount=q(price * qty)))
    taxable = sum(i["amount"] for i in items)
    tax = sum(D(i["amount"]) * i["gst"] / 100 for i in items)
    cgst = sgst = igst = D(0)
    if s == b:
        cgst = sgst = q(tax / 2)
    else:
        igst = q(tax)
    exact = taxable + cgst + sgst + igst
    rounded = r.random() < 0.6
    total = q(exact.quantize(D(1), ROUND_HALF_UP)) if rounded else exact
    f = dict(supplier=company(r), supplier_gstin=gstin(r, s), buyer=company(r), buyer_gstin=gstin(r, b),
             invoice_no=r.choice(["INV-{:04d}", "GST/26-27/{:04d}", "{:05d}", "SB{:05d}", "26-27/{:03d}"]).format(r.randint(1, 990)),
             date=(dt.date(2026, 4, 1) + dt.timedelta(days=r.randrange(270))).isoformat(),
             items=items, taxable=taxable, cgst=cgst, sgst=sgst, igst=igst, round_off=total - exact, total=total, planted=None)
    if planted:
        kind = r.choice(["total", "tax", "item"])
        if kind == "total":
            f["total"] = q(total + r.choice([-1, 1]) * r.choice([10, 90, 100, 270, 1000]))
        elif kind == "tax":
            k = "igst" if igst else "cgst"
            f[k] = q(f[k] * D(r.choice(["1.5", "0.5", "1.1"])) + 1)
        else:
            it = r.choice(items)
            it["amount"] = q(it["amount"] + r.choice([-1, 1]) * r.choice([9, 45, 100]) * D("0.5") + 50)
        f["planted"] = kind
    f["_sa"], f["_ba"] = address(r, s), address(r, b)
    return f


def draw(f: dict, L: dict, r: random.Random) -> Image.Image:
    import datetime as dt
    W, H = 1240, 1754
    im = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(im)
    size = r.choice([22, 23, 24])
    F, B = font(L["font"], False, size), font(L["font"], True, size)
    T, N = font(L["font"], True, 38), font(L["font"], True, 32)
    x0, x1, y = 80, W - 80, 70
    lh = size + 12

    def text(x, y, s, f_=F, align="l"):
        w = d.textlength(s, font=f_)
        d.text((x - (w if align == "r" else w / 2 if align == "c" else 0), y), s, font=f_, fill=(25, 25, 30))

    date = dt.date.fromisoformat(f["date"]).strftime(L["fmt"])
    pos = {"center": (W / 2, "c"), "left": (x0, "l"), "right": (x1, "r")}[L["title_at"]]
    text(pos[0], y, L["title"], T, pos[1])
    y += 80
    d.line((x0, y - 14, x1, y - 14), fill=(60, 60, 60), width=2)
    text(x0, y, f["supplier"], N)
    y += 46
    for s in f["_sa"]:
        text(x0, y, s)
        y += lh
    text(x0, y, f"{L['gst']}: {f['supplier_gstin']}", B)
    if L["party"] == "side":
        text(760, y - 2 * lh, f"{L['inv']}: {f['invoice_no']}", B)
        text(760, y - lh, f"{L['date']}: {date}")
        y += lh + 24
    else:
        y += lh + 16
        text(x0, y, f"{L['inv']} : {f['invoice_no']}")
        text(x1, y, f"{L['date']} : {date}", F, "r")
        y += lh + 20
    text(x0, y, r.choice(["Bill To:", "Buyer:", "Billed To", "Customer Details"]), B)
    y += lh
    for s in [f["buyer"], *f["_ba"], f"{L['gst']}: {f['buyer_gstin']}"]:
        text(x0, y, s)
        y += lh
    y += 26
    cols = [("#", 60, "l"), ("Description", 410, "l")] + ([("HSN", 100, "l")] if L["hsn"] else []) + [("Qty", 90, "r"), ("Rate", 150, "r"), ("GST %", 90, "r"), ("Amount", 0, "r")]
    left = x0
    spans = []
    for n, w, al in cols:
        w = w or (x1 - left)
        spans.append((n, left, left + w, al))
        left += w
    top = y - 8

    def row(vals, f_):
        for (_n, a, b, al), v in zip(spans, vals):
            text(b - 10 if al == "r" else a + 10, y, v, f_, al)
    row([c[0] for c in cols], B)
    y += lh + 6
    lines = [top, y - 6]
    for i, it in enumerate(f["items"], 1):
        row([str(i), it["name"]] + ([it["hsn"]] if L["hsn"] else []) + [str(it["qty"]), inr(it["rate"]), f"{it['gst']}%", inr(it["amount"])], F)
        y += lh + 8
        lines.append(y - 6)
    if L["grid"] != "none":
        for yy in (lines if L["grid"] == "full" else (lines[0], lines[1], lines[-1])):
            d.line((x0, yy, x1, yy), fill=(70, 70, 70), width=2)
    if L["grid"] == "full":
        for a in [s[1] for s in spans] + [x1]:
            d.line((a, lines[0], a, lines[-1]), fill=(70, 70, 70), width=2)
    y += 16 if L["totals_at"] == "right" else 4
    rows = [(L["taxable"], f["taxable"], F)]
    for k in ("cgst", "sgst", "igst"):
        if f[k]:
            rows.append((k.upper(), f[k], F))
    if f["round_off"]:
        rows.append(("Round Off", f["round_off"], F))
    rows.append((L["total"], f["total"], B))
    lx = 700 if L["totals_at"] == "right" else 560
    for name, v, f_ in rows:
        cur = r.choice(["", "", "Rs. ", "₹ "]) if name == L["total"] else ""
        if cur == "₹ " and L["font"] not in (BOOK,):
            cur = "Rs. "
        text(lx, y, name, f_)
        text(x1 - 10, y, cur + inr(v), f_, "r")
        y += lh + 4
        if L["totals_at"] == "table":
            d.line((lx - 10, y - 6, x1, y - 6), fill=(120, 120, 120), width=1)
    y += 20
    if r.random() < 0.7:
        text(x0, y, f"Amount in words: Rupees {words(int(f['total']))} Only")
        y += lh * 2
    text(x0, y, r.choice(["Goods once sold will not be taken back.", "Payment due within 30 days.", "Subject to local jurisdiction. E. & O.E."]))
    text(x1, y + 60, f"For {f['supplier']}", F, "r")
    text(x1, y + 150, "Authorised Signatory", F, "r")
    return im.crop((0, 0, W, min(H, y + 230)))


def scan(im: Image.Image, r: random.Random, level: str) -> Image.Image:
    """Make a clean page look like a scan or a phone photo."""
    npr = np.random.default_rng(r.randrange(1 << 30))
    amt = {"clean": 0.3, "scan": 1.0, "poor": 2.0}[level]
    paper = tuple(int(c) for c in npr.integers(238, 254, 3))
    im = im.rotate(r.uniform(-0.9, 0.9) * amt, expand=True, fillcolor=(255, 255, 255), resample=Image.BICUBIC)
    a = np.asarray(im, np.float32) * (np.array(paper, np.float32) / 255)
    h, w = a.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    ang = r.uniform(0, 2 * math.pi)
    shade = 1 - 0.10 * amt * ((math.cos(ang) * xx / w + math.sin(ang) * yy / h + 1) / 2)
    a = a * shade[..., None] + npr.normal(0, 4 * amt, (h, w, 1))
    im = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(0.45 * amt))
    scale = {"clean": 1, "scan": 0.8, "poor": 0.62}[level]
    return im.resize((int(w * scale), int(h * scale)), Image.LANCZOS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--n", type=int, default=50)
    ap.add_argument("--seed", type=int, default=2026)
    ap.add_argument("--layouts", choices=GROUPS, default="test")
    ap.add_argument("--planted", type=int, default=0, help="how many invoices get a deliberate sum mistake")
    a = ap.parse_args()
    (a.out / "img").mkdir(parents=True, exist_ok=True)
    (a.out / "key").mkdir(parents=True, exist_ok=True)
    r = random.Random(a.seed)
    bad = set(r.sample(range(a.n), a.planted))
    for i in range(a.n):
        li = list(GROUPS[a.layouts])[i % len(GROUPS[a.layouts])]
        f = make_facts(r, i in bad)
        level = r.choices(["clean", "scan", "poor"], [2, 5, 3])[0]
        name = f"gst{a.seed}-{i:03d}"
        scan(draw(f, LAYOUTS[li], r), r, level).save(a.out / "img" / f"{name}.jpg", quality={"clean": 88, "scan": 70, "poor": 45}[level])
        key = {k: v for k, v in f.items() if not k.startswith("_")} | dict(layout=li, scan=level, synthetic=True)
        (a.out / "key" / f"{name}.json").write_text(json.dumps(key, default=str, indent=1))


if __name__ == "__main__":
    main()
