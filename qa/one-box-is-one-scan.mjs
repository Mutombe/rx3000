/**
 * One box, moved past the lens, is one scan. Run, not read.
 *
 * WHAT THIS IS FOR
 *
 * The scanner had three faults and all three were the same misunderstanding:
 * that a camera reports a barcode ONCE. It reports it on every frame, twenty
 * or thirty times a second, for as long as you hold it there.
 *
 *   A product barcode scanned before pairing was posted to the pairing
 *   endpoint on every frame, each one refused, each refusal buzzing the
 *   phone. It vibrated without stopping, which is how it was reported.
 *
 *   A barcode held still at the counter was sent again every 2.5 seconds. One
 *   tin, counted four times, and nothing on the phone said so because the
 *   phone is told only that each one arrived.
 *
 *   Two identical boxes scanned one after the other, which is what receiving
 *   a delivery IS, counted as one.
 *
 * A timer cannot tell those apart. The rule has to be physical: a code is
 * spent while it is still in front of the lens, and it is a new box when it
 * has gone and come back.
 *
 * WHY THIS GUARD RUNS THE CODE
 *
 * Every other guard in this folder that touches the app reads source, because
 * there is no cheap way to run a React screen. This rule is not a screen: it
 * is a pure object with a clock passed into it, so it can be compiled and
 * exercised with a fake clock, and a behaviour guard that actually calls the
 * thing beats any amount of pattern matching. esbuild is already here for the
 * web build; it turns the one TypeScript file into JavaScript in milliseconds.
 *
 * Run: node qa/one-box-is-one-scan.mjs [--plant]
 */
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { readSource } from "./normalise.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "..");
const RULE = join(ROOT, "mobile", "apps", "rx5000", "lib", "oneScan.ts");
const TWIN = join(ROOT, "frontend", "src", "utils", "oneScan.ts");

//: esbuild's own JS API rather than its command line. The `.bin` entry on
//: Windows is a .cmd shim, which cannot be spawned without a shell, and
//: reaching for a shell to compile one file is how a guard becomes a thing
//: that only runs on one machine.
const esbuild = await import(
  pathToFileURL(join(ROOT, "frontend", "node_modules", "esbuild",
                     "lib", "main.js")).href);

/** Compile the rule to a module this script can import. */
async function load(source) {
  const { code } = await esbuild.transform(source, {
    loader: "ts",
    format: "esm",
  });
  // A data URL, so nothing is written to disk and two runs cannot collide.
  return import("data:text/javascript;base64," +
                Buffer.from(code, "utf8").toString("base64"));
}

function check(source) {
  return load(source).then(({ OneScan, GONE_MS, PAIRING_SHAPE }) => {
    const bad = [];
    const say = (m) => bad.push(m);

    // ---- one box, held still, is one scan ------------------------------
    {
      const s = new OneScan();
      let t = 0;
      let sent = 0;
      // Thirty frames a second for four seconds, the same tin throughout.
      for (let i = 0; i < 120; i++, t += 33) if (s.offer("6001234567890", t)) sent++;
      if (sent !== 1) {
        say(`a tin held in front of the lens for four seconds was sent ` +
            `${sent} times, not once. The counter counts boxes that are not ` +
            `there`);
      }
    }

    // ---- take it away and bring it back: that is a second box ----------
    {
      const s = new OneScan();
      let t = 0;
      let sent = 0;
      for (let i = 0; i < 30; i++, t += 33) if (s.offer("6001234567890", t)) sent++;
      t += GONE_MS + 100;                       // out of shot, then back
      for (let i = 0; i < 30; i++, t += 33) if (s.offer("6001234567890", t)) sent++;
      if (sent !== 2) {
        say(`two identical boxes scanned one after the other counted as ` +
            `${sent}. Receiving a delivery of twelve of the same tin is the ` +
            `commonest thing this is used for`);
      }
    }

    // ---- a different box in between is not confused with it ------------
    {
      const s = new OneScan();
      let t = 0;
      const sent = [];
      for (const code of ["AAA", "BBB", "AAA"]) {
        for (let i = 0; i < 20; i++, t += 33) if (s.offer(code, t)) sent.push(code);
        t += GONE_MS + 50;
      }
      if (sent.join(",") !== "AAA,BBB,AAA") {
        say(`three boxes in a row came out as ${sent.join(",") || "nothing"}`);
      }
    }

    // ---- a refused code is NEVER offered again -------------------------
    {
      const s = new OneScan();
      let t = 0;
      let sent = 0;
      if (s.offer("JUNK", t)) sent++;
      s.refuse("JUNK", "not a pairing code");
      // Keep it in shot for ten seconds, and take it away and bring it back.
      for (let i = 0; i < 300; i++, t += 33) if (s.offer("JUNK", t)) sent++;
      t += GONE_MS * 5;
      for (let i = 0; i < 60; i++, t += 33) if (s.offer("JUNK", t)) sent++;
      if (sent !== 1) {
        say(`a refused code was acted on ${sent} times. Each one is a request ` +
            `and a buzz, which is the phone vibrating without stopping`);
      }
      if (s.refusedFor("JUNK") !== "not a pairing code") {
        say("a refused code does not remember why, so the screen cannot say");
      }
    }

    // ---- the pairing shape keeps a tin of beans out of the door --------
    {
      const no = ["6001234567890", "012345678905", "RX-00041", "ABC",
                  "ACDEFGH", "acdefg0"];
      for (const code of no) {
        if (PAIRING_SHAPE.test(code.toUpperCase())) {
          say(`${code} is accepted as a pairing code, so it will be posted ` +
              `to the pairing endpoint on every frame`);
        }
      }
      // Six characters of the server's own alphabet, which is what a counter
      // actually shows. See services/scanner_link.py.
      for (const code of ["ACDEFG", "2345679", "MNPQRT"].slice(0, 1)
                          .concat(["HJKLMN", "PQRTUV"])) {
        if (!PAIRING_SHAPE.test(code)) {
          say(`${code} is a real pairing code and was rejected, so a counter ` +
              `cannot pair at all`);
        }
      }
    }

    // ---- clearing starts again -----------------------------------------
    {
      const s = new OneScan();
      s.offer("AAA", 0);
      s.refuse("AAA", "no");
      s.clear();
      if (!s.offer("AAA", 1)) {
        say("unpairing did not clear what the scanner remembers, so the next " +
            "counter inherits the last one's refusals");
      }
    }

    return bad;
  });
}

const source = readSource(RULE);
const planting = process.argv.includes("--plant");

/**
 * The two copies must not drift.
 *
 * They are the same rule for two cameras, and a counter cannot be told that
 * the app counts boxes differently from the browser. Only the headers may
 * differ, because each one names the other; everything from the first line of
 * code onwards has to match character for character.
 */
function drift() {
  const bodyOf = (text) => text.slice(text.indexOf("export const GONE_MS"));
  const mine = bodyOf(source);
  const theirs = bodyOf(readSource(TWIN));
  if (mine === theirs) return [];
  // Say WHERE, because "they differ" is not something anybody can act on.
  const a = mine.split("\n");
  const b = theirs.split("\n");
  const at = a.findIndex((line, i) => line !== b[i]);
  const show = (line) => (line ?? "(nothing)").trim();
  return [
    "the app's rule and the web's have drifted, from line " + (at + 1) +
    " of the code:" +
    "\n      app: " + show(a[at]) +
    "\n      web: " + show(b[at]),
  ];
}

if (planting) {
  // The bug exactly: a clock instead of the lens. Ignore a code for a fixed
  // window after sending it, which lets a held box through every 2.5 seconds.
  const broken = source.replace(
    /    const gone = now - had\.seen >= GONE_MS;\n    had\.seen = now;/,
    "    const gone = now - had.seen >= GONE_MS;\n" +
    "    had.seen = had.seen;  // planted: the clock, not the lens",
  );
  if (broken === source) {
    console.log("FAIL  could not plant: the rule has moved, so this guard " +
                "may be reading the wrong thing");
    process.exit(1);
  }
  const bad = await check(broken);
  if (!bad.length) {
    console.log("FAIL  the rule was put back on a timer and this said nothing");
    process.exit(1);
  }
  console.log(`ok  planted fault caught: ${bad[0]}`);
  process.exit(0);
}

const bad = [...drift(), ...(await check(source))];
if (!bad.length) {
  console.log("ok  one box held in front of the lens is one scan, two of the " +
              "same in a row are two, a refused code is never offered again, " +
              "a product barcode is not mistaken for a pairing code, and the " +
              "app and the web scanner carry the same rule character for " +
              "character");
  process.exit(0);
}
console.log(`\nFAIL  ${bad.length} thing(s) wrong with how scans are counted\n`);
for (const line of bad) console.log("  " + line);
process.exit(1);
