// Opens the site at 11 screen sizes (--og also takes the link preview picture) and fails if anything runs off the side, or a page of the demo breaks.
const { chromium } = require("playwright");
const path = require("path");
const http = require("http");
const fs = require("fs");
const root = path.join(__dirname, "..", "web");
const TYPES = { ".html": "text/html", ".webp": "image/webp", ".svg": "image/svg+xml", ".woff2": "font/woff2" };
const SIZES = [[320, 640], [360, 740], [375, 667], [390, 844], [430, 932], [600, 960], [768, 1024], [860, 1100], [1024, 768], [1440, 900], [1920, 1080]];
(async () => {
  const srv = http.createServer((q, r) => {
    const f = path.join(root, q.url === "/" ? "index.html" : decodeURI(q.url.split("?")[0]));
    if (!f.startsWith(root) || !fs.existsSync(f)) { r.writeHead(404); return r.end(); }
    r.writeHead(200, { "Content-Type": TYPES[path.extname(f)] || "text/plain" }); r.end(fs.readFileSync(f));
  }).listen(0);
  const url = `http://127.0.0.1:${srv.address().port}/`;
  const b = await chromium.launch();
  let bad = 0;
  for (const [width, height] of SIZES) {
    const p = await b.newPage({ viewport: { width, height } });
    p.on("pageerror", (e) => { console.log("script error", e.message); bad++; });
    p.on("response", (r) => { if (r.status() >= 400) { console.log(r.status(), r.url()); bad++; } });
    await p.goto(url, { waitUntil: "networkidle" });
    const n = await p.locator("#picker button").count();
    for (let i = 0; i < n; i++) {
      await p.locator("#picker button").nth(i).click();
      const over = await p.evaluate(() => {
        const w = document.documentElement.clientWidth;
        return [...document.querySelectorAll("body *")].filter((e) => { const r = e.getBoundingClientRect(); return r.width && r.right > w + 1 && !e.closest(".skip") && !e.closest("#picker"); }).slice(0, 3).map((e) => e.tagName + "." + e.className);
      });
      if (over.length) { console.log(width, "page", i, "runs off the side:", over.join(", ")); bad++; }
    }
    // the result must come before the photo on a phone
    if (width <= 900 && !(await p.evaluate(() => document.getElementById("verdict").getBoundingClientRect().top < document.getElementById("sheet").getBoundingClientRect().top && document.documentElement.scrollWidth <= innerWidth))) { console.log(width, "the result sits below the photo, or the page scrolls sideways"); bad++; }
    // changing the total must change the verdict
    await p.locator("#picker button").nth(0).click();
    await p.fill("#f-total", "1");
    if (!(await p.locator("#verdict").textContent()).includes("do not agree")) { console.log(width, "editing the total did not trip the sums"); bad++; }
    if (process.argv[2] && process.argv[2] !== "--og" && [390, 1440].includes(width)) { await p.click("#reset"); await p.evaluate(() => scrollTo(0, 0)); await p.screenshot({ path: `${process.argv[2]}/${width}.png`, fullPage: true }); }
    await p.close();
  }
  if (process.argv[2] === "--og") { const p = await b.newPage({ viewport: { width: 1200, height: 630 } }); await p.emulateMedia({ reducedMotion: "reduce" }); await p.goto(url, { waitUntil: "networkidle" }); await p.evaluate(() => document.fonts.ready); await p.addStyleTag({ content: "nav{display:none!important}.hero .wrap{padding-top:36px!important}.try{visibility:hidden}" }); await p.screenshot({ path: path.join(root, "..", "site", "og.png") }); }
  await b.close(); srv.close();
  console.log(bad ? `${bad} problems` : `ok at ${SIZES.length} sizes`);
  process.exit(bad ? 1 : 0);
})();
