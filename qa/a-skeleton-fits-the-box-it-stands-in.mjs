/** A loading skeleton is shaped like the thing it stands in for.
 *
 * REPORTED: "why is it also loading using some lines and boxes instead of
 * skeletons, out design etiquite specifically says we should use skeleton
 * for loading ... another page that facing that loading problem is the
 * stuff page and other pages in the poeple section. WTF should we do with
 * a grid as a loading mechanisme".
 *
 * IT WAS NOT A GRID ANYBODY CHOSE. The three table skeletons differ only
 * in what they wrap their rows in:
 *
 *   TableSkeleton    a whole <table>, with its own <thead>
 *   GhostRows        a <tbody>
 *   GhostTableRows   the <tr>s alone  (added for this)
 *
 * Put the first two INSIDE a <tbody> - a table within a tbody, a tbody
 * within a tbody - and the markup is invalid. A browser does not refuse
 * it: it builds ANONYMOUS TABLE BOXES around the stray element, and what
 * a dispenser sees is a grid of lines and boxes where a skeleton should
 * be. Eleven screens did this, including Staff and the People list, and
 * one of them was the dispensary rail I had just written.
 *
 * The same mistake the other way: `GhostRows` dropped into a <div> or a
 * <Panel> is a <tbody> with no table at all, which the browser wraps the
 * same way. Those want `ListSkeleton` or `StatsSkeleton`.
 *
 * WHAT THIS CHECKS is placement, not taste: a skeleton that brings its
 * own container must not be rendered inside that container.
 */
import { readFileSync, writeFileSync, readdirSync, statSync } from "node:fs";
import { execFileSync } from "node:child_process";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const ROOT = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(ROOT, "frontend/src");

function everyTsx(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    const full = join(dir, name);
    if (statSync(full).isDirectory()) out.push(...everyTsx(full));
    else if (name.endsWith(".tsx")) out.push(full);
  }
  return out;
}

/** Skeletons that bring their own container, and what that container is. */
const BRINGS = { TableSkeleton: "table", GhostRows: "tbody" };

function offences() {
  const insideTbody = [];
  const loose = [];
  for (const file of everyTsx(SRC)) {
    if (file.endsWith("Skeleton.tsx")) continue;   // the definitions
    const lines = readFileSync(file, "utf8").split("\n");
    let openTables = 0;
    for (let i = 0; i < lines.length; i++) {
      const ln = lines[i];
      if (/<table[\s>]/.test(ln)) openTables += 1;
      if (/<\/table>/.test(ln)) openTables = Math.max(0, openTables - 1);
      const hit = /<(TableSkeleton|GhostRows)[\s/>]/.exec(ln);
      if (!hit) continue;
      // Directly inside an open <tbody>: the line above opens one.
      let j = i - 1;
      while (j >= 0 && !lines[j].trim()) j -= 1;
      const prev = j >= 0 ? lines[j].trim() : "";
      const where = `${file.slice(ROOT.length + 1)}:${i + 1}`;
      if (/<tbody[^>]*>$/.test(prev)) {
        insideTbody.push(`${where} ${hit[1]} inside a <tbody>`);
      } else if (openTables === 0 && hit[1] === "GhostRows") {
        loose.push(`${where} GhostRows with no <table> round it`);
      }
    }
  }
  return { insideTbody, loose };
}

function checks() {
  const wrong = [];
  const say = (ok, what) => {
    console.log((ok ? "  OK   " : "   X   ") + what);
    if (!ok) wrong.push(what);
  };

  const { insideTbody, loose } = offences();

  say(insideTbody.length === 0,
      `no skeleton brings a container into one it is already inside `
      + `(${insideTbody.length}: ${insideTbody.slice(0, 3).join("; ") || "none"})`);

  say(loose.length === 0,
      `no <tbody> skeleton is rendered outside a table - those want `
      + `ListSkeleton or StatsSkeleton `
      + `(${loose.length}: ${loose.slice(0, 3).join("; ") || "none"})`);

  const sk = readFileSync(join(SRC, "components/Skeleton.tsx"), "utf8");
  // ANCHORED ON THE BRACKET. Unanchored, this matches
  // `GhostTableRowsGone` and reads a renamed-away primitive as present.
  // The fourth check in one day to be fooled by a substring.
  say(/export function GhostTableRows\(/.test(sk),
      "there is a rows-only skeleton to reach for, so a caller that "
      + "already has the table is not forced to pick a wrong one");

  // The three must share one row, or they drift apart and a table loads at
  // a different height from the one that replaces it.
  const bare = sk.indexOf("export function GhostTableRows(");
  const body = sk.slice(bare, sk.indexOf("export function GhostRows"));
  say(/var\(--dt-row-h\)/.test(body),
      "and it stands on the same row height as a real table row, so the "
      + "page does not jump when the answer lands");

  return wrong;
}

const PLANTS = {
  tbodyintbody: [join(SRC, "pages/Leave.tsx"),
                 "<GhostTableRows cols={7} rows={6} />",
                 "<GhostRows cols={7} rows={6} />"],
  looserows: [join(SRC, "pages/System.tsx"),
              "<ListSkeleton rows={3} />",
              "<GhostRows cols={2} rows={3} />"],
  noprimitive: [join(SRC, "components/Skeleton.tsx"),
                "export function GhostTableRows",
                "export function GhostTableRowsGone"],
};

function plant(which) {
  const [file, before, after] = PLANTS[which] || [];
  if (!file) { console.log(`PLANT NOT KNOWN: ${which}`); return 1; }
  const raw = readFileSync(file);
  const flat = raw.toString("utf8").replace(/\r\n/g, "\n");
  if (!flat.includes(before)) {
    console.log(`PLANT NOT APPLIED - what "${which}" plants against has moved`);
    return 1;
  }
  writeFileSync(file, flat.replace(before, after));
  let out = "", code = 0;
  try {
    out = execFileSync(process.execPath, [fileURLToPath(import.meta.url)],
                       { encoding: "utf8" });
  } catch (ran) { out = ran.stdout || ""; code = ran.status || 1; }
  finally { writeFileSync(file, raw); }
  if (code === 0) {
    console.log(`PLANT NOT CAUGHT - "${which}" changed nothing this measures`);
    return 1;
  }
  const said = out.split("\n").filter((l) => l.startsWith("   X"));
  console.log(`plant "${which}" caught:`);
  console.log("  " + (said[0] || "").trim());
  return 0;
}

const at = process.argv.indexOf("--plant");
if (at >= 0) {
  process.exit(plant(process.argv[at + 1]));
} else {
  const wrong = checks();
  if (wrong.length) {
    console.log(`\nFAIL a screen loads as a grid of lines rather than as a `
                + `skeleton (${wrong.length} wrong)`);
    process.exit(1);
  }
  console.log("\nok   every skeleton is shaped like the box it stands in");
}
