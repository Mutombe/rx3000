/** The picture is the rectangle that was in the box, and nothing else.
 *
 *      node qa/a-capture-is-what-was-in-the-viewfinder.mjs [--plant]
 *
 *  WHAT WENT WRONG
 *
 *  Reported from the counter: "the picture result has longer height than what
 *  I would have originally captured, it also looks too zoomed out comparing
 *  to what I was seeing when I was capturing."
 *
 *  Exactly right, and the arithmetic says why. The viewfinder is
 *  `object-fit: cover` in a tall stage, and the paper mode asks the camera
 *  for 2560x1440 — a LANDSCAPE frame in a PORTRAIT window. `cover` fills the
 *  box and throws away what will not fit, so on a handset the operator is
 *  looking at the middle 39% of the frame. The shutter then drew the WHOLE
 *  frame onto its canvas. Somebody lines a script up inside the corners,
 *  presses the button, and gets back a photograph of the counter with a
 *  script somewhere in the middle of it.
 *
 *  It is not only a surprise. It is a promise the viewfinder made and the
 *  file broke, and the thing downstream is an OCR pass whose whole difficulty
 *  is handwriting: a sheet that filled the frame arriving at a third of the
 *  width is the difference between a reading and a shrug.
 *
 *  WHAT THIS CHECKS
 *
 *  A painted canvas stands in for the camera — ten vertical bands and a red
 *  hairline down the middle — so the result can be measured rather than
 *  eyeballed. The page is served locally, paired through stubbed routes
 *  rather than a counter (this run must never touch the live service), put
 *  into Prescription mode by pressing its own button, and the shutter
 *  pressed. Then:
 *
 *    - the still's shape is the VIEWFINDER'S shape, not the camera frame's;
 *    - the red hairline is still dead centre, so the crop is centred rather
 *      than taken off one edge;
 *    - and it is checked on a handset-shaped window, because a desktop-shaped
 *      one crops the height instead and would pass a weaker test.
 *
 *  --plant puts the old full-frame capture back.
 */
import { createServer } from "node:http";
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const HERE = fileURLToPath(new URL(".", import.meta.url));
const ROOT = normalize(join(HERE, "..", "landing"));
const PAGE = join(ROOT, "scanner", "index.html");
const PLANT = process.argv.includes("--plant");
const PORT = 5197;

const failures = [];
function check(ok, said) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${said}`);
  if (!ok) failures.push(said);
}

if (!existsSync(PAGE)) {
  console.log(`cannot run: landing/scanner/index.html is not at ${ROOT}`);
  process.exit(2);
}

/* THE PLANT IS A SERVED SUBSTITUTION, not an edit on disk. The page is one
   hand-written file with no build step, so rewriting it and restoring it
   risks leaving the real thing broken if this process dies in between. */
const WHOLE_FRAME = [
  "  const seen = framedPart(video, w, h) || { sx: 0, sy: 0, sw: w, sh: h };",
  "  const seen = { sx: 0, sy: 0, sw: w, sh: h };",
];
const DRAWS = [
  "  canvas.getContext(\"2d\").drawImage(\n    video, seen.sx, seen.sy, seen.sw, seen.sh, 0, 0, cw, ch);",
  "  canvas.getContext(\"2d\").drawImage(video, 0, 0, cw, ch);",
];

let served = readFileSync(PAGE, "utf8");
const want = 'const API = "https://rx3000-api.onrender.com"';
if (!served.includes(want)) {
  console.log("cannot run: the page's API constant is not the line this "
              + "knows how to neutralise, so the run could talk to the live "
              + "service. Look for `const API =` in landing/scanner/index.html.");
  process.exit(2);
}
// Pointed at this run's own origin, where every call is answered by a route.
served = served.replace(want, `const API = "http://127.0.0.1:${PORT}"`);

if (PLANT) {
  for (const [real, old] of [WHOLE_FRAME, DRAWS]) {
    if (!served.includes(real)) {
      console.log("cannot plant: the shutter no longer crops to the "
                  + "viewfinder in the shape this knows how to undo.");
      process.exit(2);
    }
    served = served.replace(real, old);
  }
}

const TYPES = { ".html": "text/html", ".js": "text/javascript",
                ".css": "text/css", ".svg": "image/svg+xml",
                ".png": "image/png", ".json": "application/json" };

const server = createServer((req, res) => {
  const path = decodeURIComponent(req.url.split("?")[0]);
  if (path.startsWith("/api/")) {
    res.writeHead(200, { "content-type": "application/json",
                         "access-control-allow-origin": "*" });
    res.end(JSON.stringify(path.includes("capture")
      ? { sent: true }
      : { status: "live", station: "Counter 1", can_capture: true }));
    return;
  }
  const file = normalize(join(ROOT, path.endsWith("/") ? path + "index.html" : path));
  if (!file.startsWith(ROOT) || !existsSync(file) || statSync(file).isDirectory()) {
    res.writeHead(404); res.end("not here"); return;
  }
  const kind = TYPES[extname(file)] || "application/octet-stream";
  res.writeHead(200, { "content-type": kind });
  res.end(extname(file) === ".html" && file === PAGE
    ? served : readFileSync(file));
});

await new Promise((go) => server.listen(PORT, "127.0.0.1", go));

const FAKE_CAMERA = () => {
  const W = 2560, H = 1440;
  const cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const g = cv.getContext("2d");
  const paint = () => {
    for (let i = 0; i < 10; i++) {
      g.fillStyle = i % 2 ? "#eeeeee" : "#555555";
      g.fillRect(i * 256, 0, 256, H);
    }
    g.fillStyle = "#c62828"; g.fillRect(W / 2 - 10, 0, 20, H);
    requestAnimationFrame(paint);
  };
  paint();
  const stream = cv.captureStream(30);
  for (const t of stream.getVideoTracks()) {
    t.applyConstraints = async () => {};
    t.getCapabilities = () => ({});
    t.getSettings = () => ({ width: W, height: H });
  }
  Object.defineProperty(navigator, "mediaDevices", {
    configurable: true,
    get: () => ({
      getUserMedia: async () => stream,
      enumerateDevices: async () => ([{ kind: "videoinput", deviceId: "fake",
        label: "Fake back camera", groupId: "g",
        toJSON() { return { kind: this.kind }; } }]),
      addEventListener() {}, removeEventListener() {},
    }),
  });
  try {
    localStorage.setItem("rx5000_scanner_pairing", JSON.stringify(
      { token: "pretend", station: "Counter 1", id: 1 }));
  } catch { /* private mode */ }
};

let browser;
try {
  browser = await chromium.launch({ executablePath: EXE });
  // A HANDSET. The fault is a landscape frame in a tall window; a desktop
  // window crops the height instead and hides most of the difference.
  const phone = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
  });
  await phone.addInitScript(FAKE_CAMERA);
  const page = await phone.newPage();
  const broke = [];
  page.on("pageerror", (e) => broke.push(String(e).slice(0, 200)));

  await page.goto(`http://127.0.0.1:${PORT}/scanner/`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);

  console.log();
  const ready = await page.$("#modepaper");
  check(Boolean(ready), "the paired phone is offered Prescription mode");
  if (!ready) throw new Error("no mode button, so nothing below can be read");

  await page.click("#modepaper");
  await page.waitForTimeout(1500);

  const before = await page.evaluate(() => {
    const v = document.getElementById("video");
    const b = v.getBoundingClientRect();
    return { fw: v.videoWidth, fh: v.videoHeight,
             bw: b.width, bh: b.height };
  });
  check(before.fw > before.fh,
        `the camera frame is landscape (${before.fw}x${before.fh})`);
  check(before.bh > before.bw,
        `the viewfinder is portrait (${Math.round(before.bw)}x${Math.round(before.bh)}),`
        + " which is the case the fault lived in");

  await page.click("#shutter");
  const still = await page.waitForSelector(".still img", { timeout: 8000 })
                          .catch(() => null);
  check(Boolean(still), "the shutter produced a still");
  if (!still) throw new Error("nothing was captured");
  await page.waitForTimeout(600);

  const got = await page.evaluate(async () => {
    const img = document.querySelector(".still img");
    await img.decode().catch(() => {});
    const w = img.naturalWidth, h = img.naturalHeight;
    const cv = document.createElement("canvas");
    cv.width = w; cv.height = 1;
    const g = cv.getContext("2d");
    g.drawImage(img, 0, Math.round(h / 2), w, 1, 0, 0, w, 1);
    const row = g.getImageData(0, 0, w, 1).data;
    let reddest = -1, best = -1;
    for (let x = 0; x < w; x++) {
      const red = row[x * 4] - (row[x * 4 + 1] + row[x * 4 + 2]) / 2;
      if (red > best) { best = red; reddest = x; }
    }
    return { w, h, redAt: reddest / w };
  });

  const boxAspect = before.bw / before.bh;
  const frameAspect = before.fw / before.fh;
  const stillAspect = got.w / got.h;
  console.log(`\n  the viewfinder was showing ${boxAspect.toFixed(3)} wide-to-tall;`
              + ` the camera frame is ${frameAspect.toFixed(3)};`
              + ` the picture is ${stillAspect.toFixed(3)} (${got.w}x${got.h})\n`);

  check(Math.abs(stillAspect - boxAspect) < 0.03,
        "the picture is the shape the viewfinder was showing");
  check(Math.abs(stillAspect - frameAspect) > 0.03,
        "the picture is NOT the whole camera frame, which is what was "
        + "surprising people: everything in it smaller and further away than "
        + "the sheet they had just lined up");
  check(Math.abs(got.redAt - 0.5) < 0.03,
        "what was in the middle of the viewfinder is in the middle of the "
        + `picture (found at ${(got.redAt * 100).toFixed(1)}% across)`);
  check(broke.length === 0,
        broke.length ? `the page threw: ${broke[0]}` : "the page threw nothing");
} finally {
  await browser?.close();
  server.close();
}

console.log();
if (PLANT) {
  if (failures.length) {
    console.log("The plant was caught: with the shutter drawing the whole "
                + `camera frame again, ${failures.length} check(s) failed.`);
    process.exit(0);
  }
  console.log("THE PLANT WAS NOT CAUGHT. The shutter kept the whole frame and "
              + "every check above still passed.");
  process.exit(1);
}
if (failures.length) {
  console.log(`${failures.length} check(s) failed.`);
  process.exit(1);
}
console.log("The picture a phone sends is the rectangle its viewfinder was "
            + "showing: same shape, same centre, nothing extra.");
