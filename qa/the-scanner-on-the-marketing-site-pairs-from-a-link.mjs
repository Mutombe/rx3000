/** The page production actually serves pairs a phone from a link.
 *
 *      ALLOWED_ORIGINS=http://localhost:5199 \
 *        python -m uvicorn app.main:app --port 8177     # in backend/
 *      node qa/the-scanner-on-the-marketing-site-pairs-from-a-link.mjs
 *
 *  WHY THIS PAGE NEEDS A GUARD OF ITS OWN
 *
 *  `rx5000.com/scanner/` is not the application. It is a single hand-written
 *  file on the marketing site — no framework, no build step, and no
 *  typechecker — and it exists for a good reason: a patient's phone on a
 *  Zimbabwean mobile connection should not download the dispensary to show one
 *  viewfinder. The application's own `/scanner` route is the fallback.
 *
 *  So the page with no safety net is the one almost every phone will open, and
 *  a typo in it is invisible until somebody is standing at a counter. Its twin
 *  in the application is covered by
 *  `qa/a-camera-is-pointed-at-a-link-not-a-code.mjs`; this is the other half,
 *  and the two pages share no code at all, which is exactly why one passing
 *  says nothing about the other.
 *
 *  WHAT IT DOES
 *
 *  Serves `landing/` over HTTP for real, rewriting one constant: the page
 *  names the production API, and this run must not talk to it. Then it asks
 *  the dev API for a pairing the way a counter does, opens the page on the
 *  address that pairing hands out, and checks the phone ends up paired with
 *  nothing tapped — and that the counter can see it.
 *
 *  WHY IT MAY SAY IT CANNOT RUN
 *
 *  A static file server cannot be the dev UI's own port, so this serves on
 *  5199, and the API allows 5180 and the desktop shell and nothing else. A run
 *  without that origin allowed fails at the browser with a CORS preflight and
 *  nothing reaches the server — which looks exactly like the page being
 *  broken. It is detected and reported as "cannot run", with the command.
 */
import { createServer } from "node:http";
import { existsSync, readFileSync, statSync } from "node:fs";
import { extname, join, normalize } from "node:path";
import { chromium } from "file:///C:/Users/PC/AppData/Roaming/npm/node_modules/openclaw/node_modules/playwright-core/index.mjs";

const EXE = "C:/Users/PC/AppData/Local/ms-playwright/chromium_headless_shell-1228/chrome-headless-shell-win64/chrome-headless-shell.exe";
const ROOT = normalize("C:/Users/PC/documents/rx3000/landing");
const API = process.env.RX_API || "http://localhost:8177";
const PORT = 5199;
const BASE = `http://localhost:${PORT}`;

/** With --plant the code is stripped out of the address, which is the state
 *  this page was in before any of it existed: it loads, it offers a
 *  viewfinder, and somebody has to go and find the counter's code. The run
 *  must then fail, or this guard is only testing that the page loads. */
const PLANT = process.argv.includes("--plant");

const TYPES = {
  ".html": "text/html; charset=utf-8", ".js": "text/javascript",
  ".mjs": "text/javascript", ".wasm": "application/wasm", ".css": "text/css",
  ".png": "image/png", ".svg": "image/svg+xml", ".json": "application/json",
};

const failures = [];
function check(ok, said) {
  console.log(`  ${ok ? "ok  " : "FAIL"} ${said}`);
  if (!ok) failures.push(said);
}

if (!existsSync(join(ROOT, "scanner", "index.html"))) {
  console.log(`cannot run: landing/scanner/index.html is not at ${ROOT}`);
  process.exit(2);
}

const server = createServer((req, res) => {
  let path = decodeURIComponent(req.url.split("?")[0]);
  if (path.endsWith("/")) path += "index.html";
  const file = normalize(join(ROOT, path));
  // Nothing outside the landing directory, however the request is spelled.
  if (!file.startsWith(ROOT) || !existsSync(file) || statSync(file).isDirectory()) {
    res.writeHead(404);
    res.end("not here");
    return;
  }
  let body = readFileSync(file);
  if (extname(file) === ".html") {
    // THE ONE SUBSTITUTION, AND IT IS CHECKED RATHER THAN HOPED FOR.
    //
    // The page names the production API in a constant. A test run that talked
    // to it would write pairings into the live service, so if that line ever
    // changes shape this must stop rather than quietly serve the page
    // unmodified and start claiming codes in production.
    const text = body.toString("utf8");
    const want = 'const API = "https://rx3000-api.onrender.com"';
    if (!text.includes(want)) {
      console.log("cannot run: the page's API constant is not the line this "
                  + "knows how to redirect, so the run would talk to the live "
                  + "service. Look for `const API =` in "
                  + "landing/scanner/index.html.");
      process.exit(2);
    }
    body = Buffer.from(text.replace(want, `const API = "${API}"`));
  }
  res.writeHead(200, {
    "content-type": TYPES[extname(file)] ?? "application/octet-stream",
  });
  res.end(body);
});
await new Promise((ok) => server.listen(PORT, ok));

try {
  // A session, and a pairing asked for the way a counter asks for one.
  const demo = await fetch(`${API}/api/auth/demo`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ full_name: "Shamiso Dube" }),
  }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  if (!demo?.access_token) {
    console.log("cannot run: a demo session could not be started against " + API
      + ". Demonstrations are closed by default now; start the dev API with "
      + "DEMOS_OPEN=1 to run this.");
    process.exit(2);
  }
  const counter = {
    authorization: `Bearer ${demo.access_token}`,
    "content-type": "application/json",
  };
  const pairing = await fetch(`${API}/api/scanner/pair`, {
    method: "POST", headers: counter, body: JSON.stringify({ station: "Receiving" }),
  }).then((r) => r.json());

  console.log(`\n  the counter shows ${pairing.code} and points at `
              + `${pairing.url || "nowhere"}\n`);
  check(Boolean(pairing.url),
        "the pairing comes with an address for the phone to open");

  const browser = await chromium.launch({
    executablePath: EXE,
    args: ["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
  });
  const phone = await browser.newContext({
    viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true,
  });
  const page = await phone.newPage();

  // CORS is the one failure that must not read as a broken page.
  let blocked = false;
  page.on("console", (m) => {
    if (m.type() === "error" && /CORS|Access-Control/i.test(m.text())) blocked = true;
  });
  const broke = [];
  page.on("pageerror", (e) => broke.push(e.message));

  // The address the counter hands out, served from this run's own host: a
  // deployment's `scanner.base_url` names the real site, and whether THAT is
  // up is not what this is about.
  const here = new URL(`${BASE}/scanner/`);
  if (!PLANT) here.search = new URL(pairing.url).search;
  await page.goto(here.toString(), { waitUntil: "domcontentloaded" });

  let headed = "";
  for (let waited = 0; waited < 20000; waited += 500) {
    await page.waitForTimeout(500);
    headed = (await page.locator("#where").textContent() ?? "").trim();
    if (/^Paired to/i.test(headed)) break;
  }

  if (blocked) {
    console.log(`\ncannot run: the browser blocked this page's calls to ${API} `
                + "by CORS, so nothing reached the server. Restart the API "
                + `with ALLOWED_ORIGINS=${BASE}`);
    await browser.close();
    process.exit(2);
  }

  check(broke.length === 0,
        `the page runs without a script error (${broke[0] ?? "none"})`);
  check(/^Paired to/i.test(headed),
        `the phone is paired by arriving, with nothing tapped `
        + `(the header says "${headed || "nothing"}")`);
  check(!/pair=/.test(page.url()),
        `the code is taken out of the address bar (${page.url()})`);

  const station = (await page.locator("#title").textContent() ?? "").trim();
  check(station === "Receiving",
        `the phone names the counter it is attached to (${station || "nothing"})`);

  // The other end. A pairing the counter cannot see is not a pairing.
  const links = await fetch(`${API}/api/scanner/links`, {
    headers: { authorization: `Bearer ${demo.access_token}` },
  }).then((r) => r.json()).catch(() => ({ links: [] }));
  const live = (links.links ?? []).find((l) => l.id === pairing.id);
  check(live?.status === "live",
        `the counter sees it as live (${live?.status ?? "it sees nothing"})`);
  check(Boolean(live?.device_said),
        `the counter can say what took it (${live?.device_said || "nothing"})`);

  if (live) {
    await fetch(`${API}/api/scanner/close/${live.id}`, {
      method: "POST", headers: counter, body: "{}",
    }).catch(() => {});
  }
  await browser.close();
} finally {
  server.close();
}

console.log();
if (PLANT) {
  if (failures.length) {
    console.log(`The plant was caught: ${failures.length} check(s) failed with `
                + "the code taken out of the address.");
    process.exit(0);
  }
  console.log("THE PLANT WAS NOT CAUGHT. The page was opened with no code in "
              + "the address, which is somebody who still has to go and find "
              + "the counter's code, and every check above passed anyway.");
  process.exit(1);
}
if (failures.length) {
  console.log(`${failures.length} check(s) failed.`);
  process.exit(1);
}
console.log("The marketing site's scanner pairs from a link and the counter "
            + "sees it.");
