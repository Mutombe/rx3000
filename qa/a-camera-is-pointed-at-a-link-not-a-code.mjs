/** The symbol on the counter screen is a link, and arriving on it pairs.
 *
 *      node qa/a-camera-is-pointed-at-a-link-not-a-code.mjs
 *      (needs the app on 5180 and its api behind it)
 *
 *  THE STEP THIS FEATURE EXISTS TO REMOVE
 *
 *  Pairing a phone to a counter was: find the scanner page on the phone, open
 *  it, then point the camera at the counter. The symbol was a Code 128 of six
 *  characters, which the scanner page could read and a phone's OWN camera app
 *  could not act on at all — a barcode of "K7M2PQ" is not somewhere to go, and
 *  a camera app will not surface a Code 128 in the first place. So the finding
 *  came first and no symbol could remove it.
 *
 *  It is now a QR of an address carrying the code. Point the phone's camera at
 *  the counter, open what it offers, and the page pairs as it loads.
 *
 *  WHY THIS GUARD DECODES THE SCREEN RATHER THAN READING THE SOURCE
 *
 *  Because every interesting way to break this leaves the source looking
 *  right. `qrSvg` used to uppercase its payload, which is correct for a
 *  pairing code and corruption for a URL — a path is case sensitive and
 *  `HTTPS://RX5000.COM/SCANNER/` is a 404 on every static host there is. The
 *  symbol still drew, still scanned, and sent every phone to nothing. So this
 *  rasterises what the browser actually painted and decodes it with zxing,
 *  which is a different decoder from the one that drew it.
 *
 *  THREE CLAIMS, IN THE ORDER THEY MATTER
 *
 *    1. What is on the screen decodes to an absolute http(s) URL carrying the
 *       pairing code, and to the code shown beneath it.
 *    2. Opening that URL pairs the phone, with no tap after the arrival.
 *    3. The code rotates while the panel is open, AND the code it replaced
 *       still works — because between a camera reading the symbol and a person
 *       tapping the banner their phone put up there is a human delay, and a
 *       rotation landing inside it must not refuse the one scan.
 */
import { readFileSync } from "node:fs";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const BASE = process.env.RX_BASE || "http://localhost:5180";
const API = process.env.RX_API || "http://localhost:8177";
const ROOT = "C:/Users/PC/documents/rx3000";

/** With --plant, the address the server offers is thrown away and the symbol
 *  carries the bare six characters, which is what it carried before this
 *  existed. The run must then fail: a guard about a link has to be shown
 *  failing when the payload is not one, or it is only testing that a QR
 *  encodes something. */
const PLANT = process.argv.includes("--plant");

const failures = [];
function check(ok, said) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${said}`);
  if (!ok) failures.push(said);
}

// ---------------------------------------------------------------- the decoder
//
// zxing's reader, deliberately not the encoder in this repository. A symbol
// checked by the thing that wrote it proves the two agree and nothing else.

const DIST = `file:///${ROOT}/frontend/node_modules/zxing-wasm/dist`;
let zx;
try {
  zx = await import(`${DIST}/es/reader/index.js`);
  zx.setZXingModuleOverrides({
    wasmBinary: readFileSync(
      `${ROOT}/frontend/node_modules/zxing-wasm/dist/reader/zxing_reader.wasm`),
  });
} catch (e) {
  console.log("cannot run: zxing-wasm is not installed under frontend/ "
              + `(${e.message})`);
  process.exit(2);
}

/** A session. The demonstration tenant, because this writes pairings. */
const started = await fetch(`${API}/api/auth/demo`, {
  method: "POST",
  headers: { "content-type": "application/json" },
  body: JSON.stringify({ full_name: "Rudo Chiwara" }),
}).then((r) => (r.ok ? r.json() : null)).catch(() => null);

if (!started?.access_token) {
  console.log("cannot run: a demo session could not be started against " + API
    + ". Self-service demonstrations are closed by default now, so start the "
    + "dev API with DEMOS_OPEN=1 to run this.");
  process.exit(2);
}
const token = started.access_token;

const browser = await chromium.launch({
  executablePath: EXE,
  // So `cameraSupported()` is true and the scanner page renders its
  // viewfinder rather than its "this phone has no camera" card.
  args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
});

try {
  const page = await browser.newPage({ viewport: { width: 1400, height: 900 } });
  await page.goto(`${BASE}/login`);
  await page.evaluate((t) => {
    try { localStorage.setItem("rx5000_token", t); } catch { /* private mode */ }
  }, token);

  if (PLANT) {
    // The server's answer, with the address removed, which is exactly the
    // shape an older API returns.
    await page.route("**/api/scanner/pair", async (route) => {
      const got = await route.fetch();
      const said = await got.json();
      delete said.url;
      await route.fulfill({ response: got, json: said });
    });
  }

  await page.goto(`${BASE}/dispense`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2500);

  // ------------------------------------------------- 1. what is on the screen

  const chip = page.locator(".sc-chip-btn");
  if (!await chip.count()) {
    console.log("cannot run: the workstation scanner control is not on this "
                + "page, so there is nothing to pair from");
    process.exit(2);
  }
  await chip.click();
  await page.waitForSelector(".sc-pop-symbol svg", { timeout: 15000 });

  /** The symbol as the browser painted it, and the characters under it.
   *
   *  BOTH IN ONE EVALUATE, WHICH IS NOT FUSSINESS.
   *
   *  Read in two calls, they can straddle a rotation, and the first run of
   *  this guard did exactly that: it reported the characters and the symbol
   *  disagreeing, which looked like the encoder being handed the wrong
   *  payload. It was not. It was two reads a second apart either side of a
   *  rotation — but a rotation that should not have happened at all, and
   *  chasing it found a real fault. See `secondsLeft` in `ScannerChip.tsx`.
   *
   *  The symbol goes through an <img> and a canvas and comes back as pixels,
   *  rather than being read out of the SVG's path data. Reading the path data
   *  would be this guard reimplementing the encoder it is checking; pixels are
   *  what a camera gets.
   */
  async function painted() {
    return await page.evaluate(async () => {
      const svg = document.querySelector(".sc-pop-symbol svg");
      if (!svg) return null;
      const said = (document.querySelector(".sc-pop-code")?.textContent ?? "")
        .trim();
      const text = new XMLSerializer().serializeToString(svg);
      const url = "data:image/svg+xml;base64," + btoa(text);
      const img = new Image();
      await new Promise((ok, no) => {
        img.onload = ok;
        img.onerror = () => no(new Error("the symbol would not rasterise"));
        img.src = url;
      });
      // Ten pixels a module at the largest version this encoder draws, which
      // is more than a phone gets and enough that the decode is about the
      // symbol rather than about the resolution.
      const span = 480;
      const canvas = document.createElement("canvas");
      canvas.width = span;
      canvas.height = span;
      const ctx = canvas.getContext("2d");
      ctx.fillStyle = "#fff";
      ctx.fillRect(0, 0, span, span);
      ctx.drawImage(img, 0, 0, span, span);
      const got = ctx.getImageData(0, 0, span, span);
      return { said, data: Array.from(got.data), width: span, height: span };
    });
  }

  /** What is on the counter screen: the symbol's payload and the characters. */
  async function onScreen() {
    const shot = await painted();
    if (!shot) return { read: null, said: "" };
    const got = await zx.readBarcodesFromImageData({
      data: new Uint8ClampedArray(shot.data),
      width: shot.width,
      height: shot.height,
      colorSpace: "srgb",
    }, { formats: ["QRCode"], tryHarder: true });
    return { read: got[0]?.text ?? null, said: shot.said };
  }

  const { read, said: shown } = await onScreen();
  check(/^[ACDEFGHJKLMNPQRTUVWXY2345679]{6}$/.test(shown),
        `a six character code is printed under the symbol (${shown || "nothing"})`);
  check(read !== null, `an independent decoder reads the symbol (${read ?? "it read nothing"})`);

  let address = null;
  try { address = new URL(read ?? ""); } catch { /* not a URL, which is the point */ }
  check(address !== null && /^https?:$/.test(address.protocol),
        `the symbol carries an absolute web address (${read ?? "nothing"})`);
  check(address?.searchParams.get("pair") === shown,
        `the address carries the code printed under the symbol `
        + `(${address?.searchParams.get("pair") ?? "nothing"} against ${shown})`);

  // ------------------------------------------- 2. arriving on it is the pairing

  if (address) {
    // The phone. Its own context, because it holds a pairing token of its own
    // and shares nothing with the counter.
    const phone = await browser.newContext({
      viewport: { width: 390, height: 844 },
      isMobile: true,
      hasTouch: true,
    });
    const handset = await phone.newPage();
    // The address as decoded, but served from the host this run is testing.
    // A deployment's `scanner.base_url` points at the real site, and whether
    // THAT host is up is not what this is about.
    const here = new URL(`${BASE}/scanner`);
    here.search = address.search;
    await handset.goto(here.toString(), { waitUntil: "domcontentloaded" });

    // No click. That is the claim being tested.
    let said = "";
    for (let waited = 0; waited < 20000; waited += 500) {
      await handset.waitForTimeout(500);
      said = (await handset.locator("body").textContent() ?? "");
      if (/scan.{0,3}sent|Paired to|sent to/i.test(said)) break;
    }
    check(/scan.{0,3}sent|sent to/i.test(said),
          "the phone is paired by arriving, with nothing tapped");
    check(!/pair=/.test(handset.url()),
          `the code is taken out of the address bar (${handset.url()})`);

    // The counter is told, which is the other half of a pairing.
    await page.waitForTimeout(1500);
    const counter = (await page.locator(".sc-pop").textContent() ?? "");
    check(/scanning|land in/i.test(counter),
          "the counter says a phone is scanning into it");
    await phone.close();
  } else {
    check(false, "the phone could not be sent anywhere, so pairing was not tried");
  }

  // --------------------------------------------- 3. it does not go stale, and
  //                                                  the one it replaced works

  // A second pairing, left on screen, to watch rotate.
  //
  // THE LIVE ONE HAS TO BE ENDED FIRST, and it was not, which is why this
  // section timed out on the first run looking for a symbol. The counter is
  // paired now: the chip opens the "phone scanning" panel, which has no
  // symbol in it and should not, because there is nothing left to scan.
  const ended = await fetch(`${API}/api/scanner/links`, {
    headers: { authorization: `Bearer ${token}` },
  }).then((r) => r.json()).catch(() => ({ links: [] }));
  for (const live of ended.links ?? []) {
    await fetch(`${API}/api/scanner/close/${live.id}`, {
      method: "POST",
      headers: { authorization: `Bearer ${token}`, "content-type": "application/json" },
      body: "{}",
    }).catch(() => {});
  }

  await page.goto(`${BASE}/dispense`, { waitUntil: "domcontentloaded" });
  await page.waitForTimeout(2000);
  await page.locator(".sc-chip-btn").click();
  await page.waitForSelector(".sc-pop-symbol svg", { timeout: 15000 });
  const first = (await page.locator(".sc-pop-code").textContent() ?? "").trim();

  let second = first;
  // One rotation is 30 seconds on both sides. 40 gives it room without
  // waiting out a second one, which would retire `first` from its grace.
  for (let waited = 0; waited < 40000 && second === first; waited += 1000) {
    await page.waitForTimeout(1000);
    second = (await page.locator(".sc-pop-code").textContent() ?? "").trim();
  }
  check(second !== first && /^[ACDEFGHJKLMNPQRTUVWXY2345679]{6}$/.test(second),
        `the code on an open panel refreshes itself (${first} then ${second})`);

  // THE GRACE WINDOW, WHICH IS THE WHOLE REASON ROTATION IS SAFE TO DO.
  //
  // A camera reads the symbol and then a PERSON reads the banner their phone
  // put up and taps it. That is seconds. Without the replaced code going on
  // working, a rotation landing in that gap refuses the scan with "that code
  // is not one this pharmacy is showing" at the first thing a new user is
  // ever asked to do.
  const late = await fetch(`${API}/api/scanner/claim`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ code: first, device: "a late iPhone" }),
  });
  check(late.ok,
        `the code a rotation replaced is still claimable a moment later `
        + `(${late.status})`);

  const now = await onScreen();
  check(now.read !== null && now.read.includes(now.said),
        "the symbol and the characters under it stay in step through a "
        + `rotation (${now.read ?? "nothing"} against ${now.said || "nothing"})`);
} finally {
  await browser.close();
}

console.log();
if (PLANT) {
  if (failures.length) {
    console.log(`The plant was caught: ${failures.length} check(s) failed with `
                + "the address stripped out of the server's answer.");
    process.exit(0);
  }
  console.log("THE PLANT WAS NOT CAUGHT. With the address removed the symbol "
              + "carries six characters that no camera app can act on, and "
              + "every check above passed anyway.");
  process.exit(1);
}
if (failures.length) {
  console.log(`${failures.length} check(s) failed.`);
  process.exit(1);
}
console.log("The counter shows a link, a phone that opens it is paired by "
            + "arriving, and the code refreshes without refusing a late scan.");
