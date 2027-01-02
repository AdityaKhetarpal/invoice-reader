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


def result_block(src: str) -> str:
    r, w = R[src]["routing"], SETS[src]
    n = R[src]["pages"]
    good, bad, ask = r["auto"] - r["auto_wrong"], r["auto_wrong"], n - r["auto"]
    bars = "".join(f"<i class='{c}' style='flex:{v}'></i>" for c, v in (("f-auto", good), ("f-bad", bad), ("f-ask", ask)) if v)
    legend = (f"<li><i class='f-auto'></i><span><b>{good}</b> approved and fully right</span></li>"
              f"<li><i class='f-bad'></i><span><b>{bad}</b> approved with a mistake</span></li>"
              + f"<li><i class='f-ask'></i><span><b>{ask}</b> sent to a person</span></li>")
    extra = f"<p class='extra'>{w['extra']}</p>" if w.get("extra") else ""
    return (f"<div class='set'><div><h3>{w['name']}</h3><p>{w['about']}</p>"
            f"<div class='flow' role='img' aria-label='{good} right, {bad} wrong, {ask} sent to a person'>{bars}</div><ul class='legend'>{legend}</ul>{extra}</div>"
            f"<div>{result_table(src)}</div></div>")


def shown_pages() -> list[dict]:
    out = []
    (ROOT / "web/img").mkdir(parents=True, exist_ok=True)
    for ex in SETS["examples"]:
        p = PAGES[ex["id"]]
        src = ROOT / "site/pages" / f"{ex['id']}.jpg"
        im = Image.open(src).convert("RGB")
        im.thumbnail((1100, 1300), Image.LANCZOS)
        im.save(ROOT / "web/img" / f"{ex['id']}.webp", quality=72, method=6)
        out.append(dict(id=p["id"], source=p["source"], title=ex["title"], caption=ex["caption"], img=f"img/{ex['id']}.webp", w=im.width, h=im.height, auto=p["auto"], reasons=p["reasons"],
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
    fill = {"style.css": (ROOT / "site/style.css").read_text(), "app.js": (ROOT / "site/app.js").read_text(), "MARK": SETS["mark"], "REPO": REPO, "LEDE": SETS["lede"],
            "RESULTS": f"<h2>{SETS['results_head']}</h2><p class='sub'>{SETS['results_sub']}</p>" + "".join(result_block(s) for s in ("sroie", "cord", "gst")) + f"<p class='sub'>{SETS['results_note']}</p>",
            "NTRAIN": SETS["ntrain"], "NOTES": "\n".join(f"<li>{n}</li>" for n in SETS["notes"]), "PAGES": json.dumps(shown_pages(), ensure_ascii=False).replace("</", "<\\/")}
    for k, v in fill.items():
        t = t.replace(f"[[{k}]]", v)
    (web / "index.html").write_text(t)
    (web / "favicon.svg").write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">{SETS["mark"]}</svg>')
    (web / "vercel.json").write_text('{ "cleanUrls": true }\n')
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
