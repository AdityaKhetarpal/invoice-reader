const $ = (id) => document.getElementById(id);
const LABEL = {company: "Shop or supplier", address: "Address", buyer: "Customer", supplier_gstin: "Supplier GST number", buyer_gstin: "Customer GST number", invoice_no: "Invoice number", date: "Date", subtotal: "Subtotal", discount: "Discount", service: "Service charge", tax: "Tax", cgst: "CGST", sgst: "SGST", igst: "IGST", rounding: "Rounding", total: "Total", cash: "Paid", change: "Change"};
const ORDER = Object.keys(LABEL);
const MONEY = new Set(["subtotal", "discount", "service", "tax", "cgst", "sgst", "igst", "rounding", "total", "cash", "change"]);
const WIDE = new Set(["company", "buyer", "address"]);
let page, now, focused = null;

const num = (s) => {
  const v = Math.round(parseFloat(String(s ?? "").replace(/[^\d.-]/g, "")) * 100);
  return Number.isNaN(v) ? null : v;
};
const show = (c) => {
  const v = c / 100, whole = c % 100 === 0 && Math.abs(v) >= 1000;
  return v.toLocaleString(page.source === "gst" ? "en-IN" : "en", {minimumFractionDigits: whole ? 0 : 2, maximumFractionDigits: 2});
};
const get = (k) => (k in now.fields && now.fields[k].trim() !== "" ? num(now.fields[k]) : null);
const slack = (t) => (t % 100 !== 0 || t < 100000 ? 6 : 100);

/* The same sums as invoicereader/checks.py, in hundredths so nothing is lost to rounding. */
function checks() {
  const inv = page.source === "gst", out = [];
  const add = (name, state, text) => out.push({name, state, text});
  const total = get("total"), sub = get("subtotal"), disc = Math.abs(get("discount") || 0), svc = get("service") || 0, rnd = get("rounding") || 0;
  const taxes = (inv ? ["cgst", "sgst", "igst"] : ["tax"]).map(get).filter((v) => v !== null);
  const tax = taxes.reduce((a, b) => a + b, 0);
  const goal = sub || total, amounts = now.items.map((i) => num(i.amount)).filter((v) => v !== null);
  if (amounts.length && goal) {
    const s = amounts.reduce((a, b) => a + b, 0), less = s - page.line_discounts.reduce((a, b) => a + Math.round(b * 100), 0);
    const goals = [goal, goal + disc];
    if (!sub) goals.push(goal - tax - svc, goal + disc - tax - svc);
    const word = sub ? "subtotal" : "total", ok = [s, less].some((x) => goals.some((g) => Math.abs(x - g) <= slack(goal)));
    add("Items add up", ok ? "pass" : "fail", ok ? `${amounts.length} item${amounts.length > 1 ? "s" : ""} add up to ${show(s)}, which fits the ${word}.` : `The items add up to ${show(s)} but the ${word} says ${show(goal)}. The gap is ${show(Math.abs(s - goal))}.`);
  }
  if (sub !== null && total !== null) {
    const ways = [];
    if (inv) ways.push([1, 1, 0, 1]);
    else for (let m = 15; m >= 0; m--) ways.push([m >> 3 & 1, m >> 2 & 1, m >> 1 & 1, m & 1]);
    const tol = inv ? 2 : slack(total);
    const hit = ways.find(([a, b, c, d]) => [1, inv ? 1 : -1].some((sg) => Math.abs(sub + a * tax + b * svc - c * disc + sg * d * rnd - total) <= tol));
    const s = sub + tax + svc - disc + rnd;
    if (hit) {
      const [a, b, c, d] = hit, bits = [show(sub)];
      if (a && tax) bits.push(`tax ${show(tax)}`);
      if (b && svc) bits.push(`service ${show(svc)}`);
      if (c && disc) bits.push(`less discount ${show(disc)}`);
      if (d && rnd) bits.push(`rounding ${show(rnd)}`);
      add("Subtotal and tax make the total", "pass", bits.join(" + ") + ` = ${show(total)}.`);
    } else add("Subtotal and tax make the total", "fail", `The parts make ${show(s)} but the total says ${show(total)}. The gap is ${show(Math.abs(s - total))}.`);
  }
  const cash = get("cash"), chg = get("change");
  if (cash !== null && total !== null && (chg !== null || Math.abs(cash - total) <= slack(total))) {
    const left = cash - Math.abs(chg || 0), ok = Math.abs(left - total) <= slack(total);
    add("Paid less change is the total", ok ? "pass" : "fail", `${show(cash)} paid less ${show(Math.abs(chg || 0))} change is ${show(left)}` + (ok ? "." : `, but the total says ${show(total)}.`));
  }
  const rows = now.items.filter((i) => num(i.qty) && num(i.rate) && num(i.amount) !== null);
  if (rows.length) {
    const bad = rows.find((i) => Math.abs(num(i.qty) * num(i.rate) / 100 - num(i.amount)) > 2 + (inv ? 0 : slack(num(i.amount))));
    add("Quantity times rate", bad ? "fail" : "pass", bad ? `${bad.name || "One line"}: ${+bad.qty} x ${show(num(bad.rate))} is ${show(num(bad.qty) * num(bad.rate) / 100)}, not ${show(num(bad.amount))}.` : `Quantity times rate matches on ${rows.length} line${rows.length > 1 ? "s" : ""}.`);
  }
  if (inv) {
    const nums = ["supplier_gstin", "buyer_gstin"].map((k) => (now.fields[k] || "").trim().toUpperCase()), bad = nums.filter((g) => !gstOk(g));
    add("GST numbers are valid", bad.length ? "fail" : "pass", bad.length ? `The check character is wrong on ${bad.map((b) => b || "a missing number").join(", ")}.` : "Both GST numbers have the right check character.");
    const same = nums[0].slice(0, 2) === nums[1].slice(0, 2), [c, s, i] = ["cgst", "sgst", "igst"].map(get);
    const ok = same ? i === null && c !== null && s !== null && Math.abs(c - s) <= 1 : i !== null && c === null && s === null;
    add("Right kind of GST", ok ? "pass" : "fail", ok ? (same ? "Same state, so CGST and SGST are charged in equal parts." : "Different states, so IGST is charged.") : same ? "Same state needs equal CGST and SGST." : "Different states need IGST only.");
  }
  return out;
}
function gstOk(g) {
  if (!/^\d{2}[A-Z]{5}\d{4}[A-Z][0-9A-Z]Z[0-9A-Z]$/.test(g)) return false;
  const C = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  let t = 0;
  for (let i = 0; i < 14; i++) { const p = C.indexOf(g[i]) * (i % 2 ? 2 : 1); t += Math.floor(p / 36) + p % 36; }
  return C[(36 - t % 36) % 36] === g[14];
}

const MARK = (ok) => ok
  ? '<svg width="20" height="20" viewBox="0 0 20 20" role="img" aria-label="Agrees"><circle cx="10" cy="10" r="10" style="fill:var(--blue)"/><path d="M5.5 10.5l3 3 6-7" fill="none" stroke="#fff" stroke-width="2.2"/></svg>'
  : '<svg width="20" height="20" viewBox="0 0 20 20" role="img" aria-label="Does not agree"><circle cx="10" cy="10" r="10" style="fill:var(--red)"/><path d="M6.5 6.5l7 7m0-7l-7 7" stroke="#fff" stroke-width="2.2"/></svg>';
/* Each check is written on the bill next to the lines it is about. */
const PLACE = {"GST numbers are valid": "gst", "Quantity times rate": "items", "Items add up": "sub", "Right kind of GST": "tax", "Subtotal and tax make the total": "total", "Paid less change is the total": "paid"};
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };

function judge() {
  const list = checks(), failed = list.filter((c) => c.state === "fail");
  document.querySelectorAll(".note").forEach((n) => n.replaceChildren());
  for (const c of list) {
    const li = el("li", {className: c.state});
    li.innerHTML = MARK(c.state === "pass");
    li.append(el("span", {textContent: c.text}));
    const spot = document.querySelector(`.note[data-for=${PLACE[c.name]}]`) || document.querySelector(".note[data-for=total]");
    spot.append(li);
  }
  if (!list.length) document.querySelector(".note[data-for=total]").append(el("li", {textContent: "This page has no sums to check."}));
  const v = $("verdict");
  let ask, head, say;
  if (!now.touched) {
    ask = !page.auto;
    head = ask ? "Needs a person" : "Approved";
    say = ask ? page.reasons[0] : page.sums ? "The sums agree and every reading is clear." : "Every reading is clear. This page has no sums to check.";
  } else {
    ask = failed.length > 0;
    head = ask ? "The sums do not agree" : "The sums agree";
    say = ask ? failed[0].text : "With your changes, this page can be approved.";
  }
  $("bench").dataset.copy = !ask ? "white" : now.touched ? "pink" : "canary";
  v.replaceChildren(el("b", {textContent: head}), el("p", {textContent: say}));
  $("reset").hidden = !now.touched;
  drawMarks();
}
function drawMarks() {
  const m = $("marks");
  m.replaceChildren();
  const put = (key, box) => {
    if (!box) return;
    const i = el("i", {className: focused === key ? "on" : ""}), pad = 0.004;
    Object.assign(i.style, {left: (box[0] - pad) * 100 + "%", top: (box[1] - pad / 2) * 100 + "%", width: (box[2] - box[0] + 2 * pad) * 100 + "%", height: (box[3] - box[1] + pad) * 100 + "%"});
    m.append(i);
  };
  Object.keys(page.fields).forEach((k) => put(k, page.boxes[k]));
  page.items.forEach((it, i) => put("item" + i, it.box));
}
function field(id, value, onset) {
  const input = el("input", {id, value, autocomplete: "off", spellcheck: false});
  input.addEventListener("focus", () => { focused = id.replace("f-", ""); drawMarks(); });
  input.addEventListener("blur", () => { focused = null; drawMarks(); });
  input.addEventListener("input", () => { onset(input.value); now.touched = true; input.classList.toggle("edited", input.value !== value); judge(); });
  return input;
}
function open(i) {
  page = PAGES[i];
  const fields = Object.fromEntries(Object.entries(page.fields).map(([k, v]) => [k, MONEY.has(k) ? show(num(v)) : v]));
  now = {touched: false, fields: {...fields}, items: page.items.map((x) => ({...x, amount: show(num(x.amount))}))};
  focused = null;
  document.querySelectorAll("#picker button").forEach((b, j) => b.setAttribute("aria-pressed", j === i));
  const img = $("shot");
  img.width = page.w; img.height = page.h; img.src = page.img; img.alt = `${page.title}. The values read from it are listed next to it.`;
  $("cap").textContent = page.caption;
  const note = (spot) => { const n = el("ul", {className: "note"}); n.dataset.for = spot; return n; };
  const has = (k) => k in page.fields;
  const entry = (k) => {
    const inp = field("f-" + k, fields[k], (v) => { now.fields[k] = v; });
    if (MONEY.has(k)) inp.inputMode = "decimal";
    return [el("label", {htmlFor: "f-" + k, textContent: LABEL[k]}), inp];
  };
  const line = (k) => el("div", {className: "line" + (k === "total" ? " total" : "")}, ...entry(k));
  $("fields").replaceChildren(...ORDER.filter((k) => has(k) && !MONEY.has(k)).map((k) => el("div", {className: WIDE.has(k) ? "wide" : ""}, ...entry(k))));
  $("items").replaceChildren(...page.items.map((it, j) => {
    const id = "f-item" + j, inp = field(id, now.items[j].amount, (v) => { now.items[j].amount = v; });
    inp.inputMode = "decimal";
    const name = el("label", {htmlFor: id, textContent: it.name || "Item " + (j + 1)});
    if (it.qty && it.rate) name.append(el("small", {textContent: `${+it.qty} at ${show(num(it.rate))}`}));
    return el("div", {className: "line"}, name, inp);
  }), note("items"));
  const sums = [];
  const put = (keys, spot) => { const k = keys.filter(has); sums.push(...k.map(line)); if (k.length) sums.push(note(spot)); };
  put(["subtotal"], "sub");
  put(["discount", "service", "tax", "cgst", "sgst", "igst", "rounding"], "tax");
  put(["total"], "total");
  put(["cash", "change"], "paid");
  $("sums").replaceChildren(...sums);
  $("gst").replaceChildren(note("gst"));
  judge();
}
PAGES.forEach((p, i) => {
  const b = el("button", {type: "button", className: p.auto ? "" : "ask"}, el("img", {src: p.thumb, alt: "", width: 104, height: 144}), el("span", {}, p.title, el("small", {textContent: p.auto ? "Approved" : "Needs a person"})));
  b.addEventListener("click", () => { open(i); b.scrollIntoView({block: "nearest", inline: "nearest"}); });
  $("picker").append(b);
});
$("reset").addEventListener("click", () => open(PAGES.indexOf(page)));
open(0);
