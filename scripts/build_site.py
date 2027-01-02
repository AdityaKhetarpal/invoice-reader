"""Build web/ and the README tables from the results. Do not edit web/ by hand."""
from __future__ import annotations

import html
import json
import shutil
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
REPO = "https://github.com/AdityaKhetarpal/invoice-reader"
SETS = json.loads((ROOT / "site/words.json").read_text())
R = json.loads((ROOT / "results/results.json").read_text())
PAGES = {p["id"]: p for p in json.loads((ROOT / "results/results_pages.json").read_text())}
FIELD = {"all fields": "All fields", "company": "Shop or supplier", "address": "Address", "date": "Date", "total": "Total", "subtotal": "Subtotal", "tax": "Tax", "items": "Every item price",
         "cash": "Paid", "change": "Change", "supplier_gstin": "Supplier GST number", "buyer": "Customer", "buyer_gstin": "Customer GST number", "invoice_no": "Invoice number", "service": "Service charge", "discount": "Discount"}


def pct(a: int, b: int) -> str:
    if not b:
        return "–"
    v = 100 * a / b
    return f"{v:.0f}%" if v in (0, 100) or b < 60 else f"{v:.1f}%"


def result_table(src: str) -> str:
    r = R[src]
    who = [("rules", "Simple rules"), ("vision", "Vision model"), ("reader", "This reader")]
    who = [(k, n) for k, n in who if r.get(k)]
    rows = ""
    for f in ["all fields", *SETS[src]["show"]]:
        share = {k: r[k][f]["right"] / r[k][f]["of"] for k, _ in who if f in r[k] and r[k][f]["of"]}
        rows += f"<tr><th scope='row'>{FIELD[f]}</th>"
        for k, _ in who:
            names = " ".join(n for n, on in (("ours", k == "reader"), ("best", k in share and share[k] == max(share.values()))) if on)
            rows += f"<td{f' class={chr(39)}{names}{chr(39)}' if names else ''}>{pct(r[k][f]['right'], r[k][f]['of']) if f in r[k] else '–'}</td>"
        rows += "</tr>"
    return f"<table><thead><tr><th scope='col'>Read correctly</th>{''.join(f'<th scope=col>{n}</th>' for _, n in who)}</tr></thead><tbody>{rows}</tbody></table>"


def slips(good: int, bad: int, ask: int, size: str = "") -> str:
    """One small slip per test page, in the color of the copy it ended up on."""
    words = ((good, "", "approved and fully right"), (bad, "s-bad", "approved with a mistake"), (ask, "s-ask", "sent to a person"))
    marks = "".join(f"<i class='{c}'></i>" if c else "<i></i>" for n, c, _ in words for _ in range(n))
    key = "".join(f"<li><i class='{c}'></i><span><b>{n}</b> {w}</span></li>" for n, c, w in words)
    return f"<div class='slips {size}' role='img' aria-label='{good} approved and fully right, {bad} approved with a mistake, {ask} sent to a person'>{marks}</div><ul class='key'>{key}</ul>"


def sorted_pages(*sets: str) -> tuple[int, int, int]:
    r = [R[s]["routing"] for s in sets]
    auto, wrong = sum(x["auto"] for x in r), sum(x["auto_wrong"] for x in r)
    return auto - wrong, wrong, sum(R[s]["pages"] for s in sets) - auto


def result_block(src: str) -> str:
    w = SETS[src]
    extra = f"<p class='extra'>{w['extra']}</p>" if w.get("extra") else ""
    return f"<div class='set'><div class='set-top'><div><h3>{w['name']}</h3><p>{w['about']}</p>{extra}</div><div>{slips(*sorted_pages(src), 'big')}</div></div>{result_table(src)}</div>"


def steps(pages: list[dict]) -> dict:
    """The totals of one invoice, cut out and followed through the four steps."""
    p = next(x for x in pages if x["id"] == SETS["story"])
    x0, y0, x1, y1 = 0.53, 0.58, 0.95, 0.765
    im = Image.open(ROOT / "site/pages" / f"{p['id']}.jpg").convert("RGB")
    im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
    im.save(ROOT / "web/img/story.webp", quality=80, method=6)
    keys = ["subtotal", "cgst", "sgst", "rounding", "total"]

    def place(a, b, c, d):
        return (a - x0) / (x1 - x0), (b - y0) / (y1 - y0), (c - a) / (x1 - x0), (d - b) / (y1 - y0)

    def box(spot):
        return "<i style='left:{:.1%};top:{:.1%};width:{:.1%};height:{:.1%}'></i>".format(*spot)

    found = "".join(box(place(*b)) for b in SETS["story_text"])
    boxes = tags = ""
    for k in keys:
        left, top, wide, tall = place(*p["boxes"][k])
        boxes += box((left, top, wide, tall))
        tags += f"<em style='left:{left:.1%};top:{top + tall / 2:.1%}'>{FIELD.get(k) or k.upper() if k != 'rounding' else 'Rounding'}</em>"
    img = f"<img src='img/story.webp' width='{im.width}' height='{im.height}' alt='The last lines of the invoice, from the subtotal to the total' loading='lazy'>"
    v = {k: float(p["fields"][k]) for k in keys}
    made = sum(v[k] for k in keys[:-1])
    rows = "".join(f"<div><span>{n}</span><span>{v[k]:,.2f}</span></div>" for k, n in zip(keys, ("Subtotal", "CGST", "SGST", "Rounding")))
    return {"STEP1": f"<div class='crop'>{img}{found}</div>", "STEP2": f"<div class='crop'>{img}{boxes}{tags}</div>",
            "STEP3": f"<div class='tape'>{rows}<div class='sum'><span>The parts make</span><span>{made:,.2f}</span></div><div class='off'><span>The total says</span><span>{v['total']:,.2f}</span></div></div>",
            "STEP4": f"<div class='mini'><b>Needs a person</b><p>{html.escape(p['reasons'][0])}</p></div>"}


def shown_pages() -> list[dict]:
    out = []
    (ROOT / "web/img").mkdir(parents=True, exist_ok=True)
    for ex in SETS["examples"]:
        p = PAGES[ex["id"]]
        src = ROOT / "site/pages" / f"{ex['id']}.jpg"
        im = Image.open(src).convert("RGB")
        im.thumbnail((1100, 1300), Image.LANCZOS)
        im.save(ROOT / "web/img" / f"{ex['id']}.webp", quality=72, method=6)
        small = im.copy()
        small.thumbnail((104, 400), Image.LANCZOS)
        small.save(ROOT / "web/img" / f"{ex['id']}-small.webp", quality=70, method=6)
        out.append(dict(id=p["id"], thumb=f"img/{ex['id']}-small.webp", source=p["source"], title=ex["title"], caption=ex["caption"], img=f"img/{ex['id']}.webp", w=im.width, h=im.height, auto=p["auto"], reasons=p["reasons"],
                        sums=any(c[1] == "pass" and c[0] not in ("Date makes sense",) for c in p["checks"]),
                        fields={k: v for k, v in p["read"].items() if k in ex.get("fields", p["read"])}, boxes=p["boxes"], items=p["items"], line_discounts=[float(x) for x in p["line_discounts"]]))
    return out


def readme_table() -> str:
    lines = ["| Test set | Pages | Fields read correctly | Pages fully right | No human check needed | Of those, with a mistake |", "|---|---:|---:|---:|---:|---:|"]
    for s in ("sroie", "cord", "gst"):
        a, w, r = R[s]["reader"]["all fields"], R[s]["reader"]["whole page"], R[s]["routing"]
        lines.append(f"| {SETS[s]['name']} | {R[s]['pages']} | **{pct(a['right'], a['of'])}** | {w['right']} | **{r['auto']}** ({pct(r['auto'], R[s]['pages'])}) | {r['auto_wrong']} |")
    return "\n".join(lines)


def main():
    web = ROOT / "web"
    web.mkdir(exist_ok=True)
    t = (ROOT / "site/template.html").read_text()
    pages = shown_pages()
    fill = {"style.css": (ROOT / "site/style.css").read_text(), "app.js": (ROOT / "site/app.js").read_text(), "MARK": SETS["mark"], "REPO": REPO, "LEDE": SETS["lede"],
            "RESULTS": f"<h2>{SETS['results_head']}</h2><p class='sub'>{SETS['results_sub']}</p>" + "".join(result_block(s) for s in ("sroie", "cord", "gst")) + "<div class='reads'>" + "".join(f"<p><b>{a}</b>{b}</p>" for a, b in SETS["results_reads"]) + "</div>",
            "ALLPAGES": f"<p class='each'>{sum(R[s]['pages'] for s in R)} test pages. Each slip is one page.</p>" + slips(*sorted_pages("sroie", "cord", "gst")), **steps(pages),
            "NTRAIN": SETS["ntrain"], "NOTES": "\n".join(f"<li>{n}</li>" for n in SETS["notes"]), "PAGES": json.dumps(pages, ensure_ascii=False).replace("</", "<\\/")}
    for k, v in fill.items():
        t = t.replace(f"[[{k}]]", v)
    (web / "index.html").write_text(t)
    (web / "favicon.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{SETS["mark"]}</svg>')
    (web / "vercel.json").write_text('{ "cleanUrls": true }\n')
    shutil.copy(ROOT / "site/og.png", web / "og.png")
    shutil.copytree(ROOT / "site/fonts", web / "fonts", dirs_exist_ok=True)
    readme = ROOT / "README.md"
    s = readme.read_text()
    if "<!-- results -->" in s:
        a, b = s.index("<!-- results -->") + 16, s.index("<!-- /results -->")
        readme.write_text(s[:a] + "\n" + readme_table() + "\n" + s[b:])
    assert "[[" not in t.split("<script>")[0], "a blank was not filled"
    print("built", html.escape(str(web)))


if __name__ == "__main__":
    main()
