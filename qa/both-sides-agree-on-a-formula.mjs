/** The dialog and the server work a formula out to the same answer.
 *
 *  WHY THE SUM EXISTS TWICE
 *
 *  What is saved is always what the server calculated. But a pharmacist typing
 *  a strength has to see the weight move as they type: a dialog that needs a
 *  round trip to say what 1% of 50g is ends up with a Calculate button on it,
 *  and a Calculate button is a thing somebody forgets to press while a queue
 *  waits. So the arithmetic runs in the browser for immediacy and on the server
 *  for the record.
 *
 *  THAT IS A DUPLICATED SUM, WHICH IS A REAL RISK
 *
 *  The failure it invites is quiet and nasty: the screen shows 0.5g, the record
 *  says something else, and the difference is only ever found by somebody
 *  reading a batch record months later. Rounding is where it would start — one
 *  side rounding at four places and the other at six — and a tenth of a gram of
 *  a steroid is not a rounding argument.
 *
 *  So the honest way to carry two copies is to check they agree rather than to
 *  hope. This runs the same formulas through both and fails on any difference
 *  in a quantity, in whether the formula is blocked, or in which notes come
 *  back.
 *
 *  Run: node qa/both-sides-agree-on-a-formula.mjs [--plant]
 */
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { join, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const root = join(here, "..");
const plant = process.argv.includes("--plant");

/** The formulas both sides must agree about, awkward ones included.
 *
 *  A line is [name, percent, qs] or [name, percent, qs, counted]. A counted
 *  line is a number of whole units - tablets crushed into a syrup - and the
 *  rule both sides have to share is that it does NOT come off the q.s. base:
 *  a 100ml syrup made from ten tablets still takes 100ml of base. Getting
 *  that wrong on one side only is how the screen and the batch record end up
 *  disagreeing about how much syrup went in.
 */
const CASES = [
  { says: "the worked example", target: 50, unit: "g", basis: "w/w",
    lines: [["Hydrocortisone", 1, false], ["Base", null, true]] },
  { says: "three actives", target: 50, unit: "g", basis: "w/w",
    lines: [["A", 2, false], ["B", 5, false], ["C", 10, false],
            ["Base", null, true]] },
  { says: "a liquid by volume", target: 100, unit: "ml", basis: "w/v",
    lines: [["Paracetamol", 2.4, false], ["Syrup", null, true]] },
  { says: "a third that does not divide", target: 30, unit: "g", basis: "w/w",
    lines: [["Active", 1 / 3, false], ["Base", null, true]] },
  { says: "no basis at all", target: 50, unit: "g", basis: "",
    lines: [["Hydrocortisone", 1, false]] },
  { says: "more than fits", target: 10, unit: "g", basis: "w/w",
    lines: [["A", 60, false], ["B", 70, false], ["Base", null, true]] },
  { says: "two bases", target: 50, unit: "g", basis: "w/w",
    lines: [["A", 1, false], ["B1", null, true], ["B2", null, true]] },
  { says: "grams asked of a w/v formula", target: 100, unit: "g", basis: "w/v",
    lines: [["Paracetamol", 2, false]] },
  { says: "a very small strength", target: 500, unit: "ml", basis: "w/v",
    lines: [["Active", 0.0125, false], ["Water", null, true]] },
  // ---- counted lines ------------------------------------------------
  { says: "tablets crushed into a syrup", target: 100, unit: "ml",
    basis: "w/v",
    lines: [["Paracetamol tabs", null, false, true], ["Syrup", null, true]],
    quantities: [10, null] },
  { says: "tablets and a weighed active together", target: 200, unit: "ml",
    basis: "w/v",
    lines: [["Tabs", null, false, true], ["Active", 1, false],
            ["Syrup", null, true]],
    quantities: [6, null, null] },
  { says: "a percentage on something counted", target: 100, unit: "ml",
    basis: "w/v",
    lines: [["Tabs", 5, false, true], ["Syrup", null, true]],
    quantities: [4, null] },
  { says: "counted, with nothing said", target: 100, unit: "ml", basis: "w/v",
    lines: [["Tabs", null, false, true], ["Syrup", null, true]] },
];

const SERVER = `
import json, sys
sys.path.insert(0, ${JSON.stringify(join(root, "backend")).replace(/\\/g, "/")})
from app.services.formulation import Ingredient, work_out
out = []
for case in json.load(sys.stdin):
    # A line is [name, percent, qs] or [name, percent, qs, counted].
    given = case.get("quantities") or []
    lines = []
    for n, row in enumerate(case["lines"]):
        name, percent, qs = row[0], row[1], row[2]
        counted = bool(row[3]) if len(row) > 3 else False
        start = given[n] if n < len(given) else None
        lines.append(Ingredient(name=name, percent=percent, qs=qs,
                                counted=counted,
                                final=(None if start is None
                                       else float(start))))
    f = work_out(case["target"], case["unit"], case["basis"], lines)
    out.append({
        "blocked": f.blocked,
        "weighed": f.weighed,
        "codes": sorted(n.code for n in f.notes),
        "quantities": [None if i.final is None else round(i.final, 6)
                       for i in f.ingredients],
    })
print(json.dumps(out))
`;

async function main() {
  // ---- the server's answers -------------------------------------------
  const script = join(mkdtempSync(join(tmpdir(), "formula-")), "ask.py");
  writeFileSync(script, SERVER, "utf8");
  const theirs = JSON.parse(execFileSync("python", ["-I", script], {
    input: JSON.stringify(CASES), encoding: "utf8",
    env: { ...process.env, PYTHONIOENCODING: "utf-8" },
  }));

  // ---- and the dialog's ------------------------------------------------
  const mod = await import(pathToFileURL(
    join(root, "frontend", "src", "formulation.ts")).href).catch(async () => {
      // The browser copy is TypeScript; strip the types rather than add a
      // build step to a guard.
      const src = readFileSync(
        join(root, "frontend", "src", "formulation.ts"), "utf8");
      const js = src
        .replace(/^import .*$/gm, "")
        .replace(/^export interface [\s\S]*?^}/gm, "")
        .replace(/: Record<string, \[string, string, string\]>/g, "")
        .replace(/\s*:\s*(Formula|Ingredient\[\]|Ingredient|Note\[\]|Note|string|number|boolean|void)(\s*\|\s*null)?(?=[),=;])/g, "")
        .replace(/<Formula>|<Ingredient>/g, "")
        .replace(/ as Formula| as Ingredient/g, "");
      const tmp = join(dirname(script), "mirror.mjs");
      writeFileSync(tmp, js, "utf8");
      return import(pathToFileURL(tmp).href);
    });

  let ours = CASES.map((c) => {
    const given = c.quantities || [];
    const lines = c.lines.map(([name, percent, qs, counted], n) => ({
      name, percent, qs, counted: !!counted, calculated: null,
      final: given[n] === undefined || given[n] === null ? null : given[n],
      unit: "",
    }));
    const f = mod.workOut(c.target, c.unit, c.basis, lines);
    return {
      blocked: f.blocked,
      weighed: f.weighed,
      codes: [...new Set(f.notes.map((n) => n.code))].sort(),
      quantities: f.ingredients.map(
        (i) => (i.final === null ? null : Math.round(i.final * 1e6) / 1e6)),
    };
  });

  if (plant) {
    // THE FAULT THIS INVITES: one side rounding somewhere the other does not.
    ours = ours.map((r) => ({
      ...r,
      quantities: r.quantities.map(
        (q) => (q === null ? null : Math.round(q * 100) / 100)),
    }));
  }

  const faults = [];
  CASES.forEach((c, i) => {
    const a = ours[i], b = theirs[i];
    if (a.blocked !== b.blocked) {
      faults.push(`${c.says}: the dialog says blocked=${a.blocked} and the `
        + `server says ${b.blocked}. One of them would let this be prepared`);
    }
    const codesA = a.codes.filter((x) => b.codes.includes(x) === false);
    const codesB = b.codes.filter((x) => a.codes.includes(x) === false);
    if (codesA.length || codesB.length) {
      faults.push(`${c.says}: only the dialog says [${codesA}], only the `
        + `server says [${codesB}]`);
    }
    a.quantities.forEach((q, n) => {
      const them = b.quantities[n];
      if (q === null && them === null) return;
      if (q === null || them === null || Math.abs(q - them) > 1e-6) {
        faults.push(`${c.says}: ${c.lines[n][0]} is ${q} on screen and `
          + `${them} in the record. A pharmacist weighs what the screen says `
          + `and the batch record keeps the other figure`);
      }
    });
  });

  if (plant) {
    if (faults.length) {
      console.log("ok  planted fault caught: one side rounded where the other "
        + "did not, and the screen stopped matching the record");
      return 0;
    }
    console.log("FAIL  a difference between the two sums went unreported");
    return 1;
  }
  if (!faults.length) {
    console.log(`ok  all ${CASES.length} formulas work out the same in the `
      + `dialog and on the server, to the quantity and to the warning`);
    return 0;
  }
  console.log(`\nFAIL  ${faults.length} disagreement(s)\n`);
  for (const f of faults) console.log("  " + f);
  return 1;
}

process.exit(await main());
