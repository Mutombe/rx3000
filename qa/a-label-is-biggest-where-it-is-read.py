"""The telephone number was larger than the directions. For years.

    python -E qa/a-label-is-biggest-where-it-is-read.py
    python -E qa/a-label-is-biggest-where-it-is-read.py --plant 2
    python -E qa/a-label-is-biggest-where-it-is-read.py --all-plants

ASKED FOR: "i want it to have bigger text but also fit in its label ... the
most beautiful and visible label that is both professional and good looking".

WHERE THE SPACE CAME FROM, because "make the text bigger" on a 42mm sticker
that already used 41.5mm of itself is not a setting anybody can turn up.

  THE BARCODE COULD NOT MOVE. The ask offered to put it at the far right
  instead of across the bottom. It cannot go: an RX number is 176 Code 128
  modules, and across the full 53mm of drawable width that is 0.301mm a
  module - already only just above the 0.25mm a handheld reads reliably. At
  60% of the width it is 0.181mm, which is a barcode that looks right and
  scans never, and that is worse than no barcode at all. So it keeps the
  bottom, full width, and `label-barcode-reads` holds it there.

  THE TELEPHONE NUMBER MOVED INSTEAD. The shop block was three stacked
  lines - name, address, telephone - and the telephone was set at 6.4pt,
  LARGER than the 5.9pt directions telling a patient how to take their
  medicine. It now rides on the right-hand end of the shop's name, which is
  one line rather than two, reads as a letterhead rather than a list, and
  gives about 2.5mm back.

  AND THE FILING SHRANK SO THE READING COULD GROW. A label has two
  audiences. A patient reads the medicine, the directions and the warnings,
  standing in their own kitchen, often without their glasses. A pharmacist
  or an inspector reads the batch, the manufacturer, the prescriber and the
  reference, with the pack in their hand and a reason to look. Those were
  all within 0.3pt of each other. They are not the same job and they should
  never have been the same size.

WHAT IS GUARDED. That the ordering holds - the directions are bigger than
the filing, and nothing on the label is bigger than the medicine's own name
- and that the directions stay above a floor a patient can actually read,
at the SCALE a busy label is really drawn at rather than at the nominal
size. A label that is laid out at 6.8pt and printed at 78% is printed at
5.3pt, and 5.3pt is the number that matters.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FRONTEND = ROOT / "frontend"
LABELPDF = FRONTEND / "src" / "labelPdf.ts"

#: What a patient has to be able to read off a thermal label, in points,
#: AFTER the busy-label shrink has been applied. Below about 5pt a 203dpi
#: head stops resolving the stroke and it becomes a grey smear.
DIRECTIONS_FLOOR_PT = 5.0

PROBE = r"""
import { labelPlacement, labelPlan, labelBarcode } from "SRC/labelPdf.ts";

// A busy script and a quiet one - the two the other label guards use, so a
// change that passes here and fails there is a disagreement worth seeing.
const quiet = {
  rx_number: "RX260900015", product_name: "PARACETAMOL", strength: "500MG",
  quantity: 20, dosage_form: "TABS", schedule_code: "S2",
  dosage_instructions: "TAKE TWO TABLETS FOUR TIMES A DAY",
  patient_name: "T MUCHEMWA", dispensed_at: "2026-11-25T10:00:00Z",
  dispensed_by: "V Tokonyai", doctor_name: "DR S MOYO",
  batch_number: "A1234", expiry_date: "2028-01-31",
  manufacturer: "VARICHEM", item_number: 1, item_count: 1,
  branch_name: "CARE XPRESS PHARMACIES",
  branch_address: "52 Josiah Chinamano Ave, Harare",
  branch_phone: "+263 784 354 998",
};
const busy = {
  ...quiet,
  rx_number: "RX260901234",
  product_name: "AMOXYCILLIN/CLAVULANATE POTASSIUM",
  strength: "625MG FILM COATED",
  dosage_instructions:
    "TAKE ONE TABLET THREE TIMES A DAY WITH FOOD FOR SEVEN DAYS. "
    + "COMPLETE THE COURSE EVEN IF YOU FEEL BETTER.",
  warnings: "MAY CAUSE DROWSINESS. DO NOT DRINK ALCOHOL. "
    + "KEEP OUT OF REACH OF CHILDREN.",
  doctor_practice_no: "0123456", branch_code: "CX1",
  item_number: 3, item_count: 6,
};

const out = {};
for (const [tag, label] of [["quiet", quiet], ["busy", busy]]) {
  const sticker = { wide: 58, tall: 42 };
  const plan = labelPlan(label, sticker);
  const placed = labelPlacement(label, sticker);
  const bars = labelBarcode(label, sticker);
  // Found by the TEXT each block carries, not by its position: a check that
  // counted blocks would pass happily after somebody reordered them.
  // THE LARGEST MATCH, NOT THE FIRST. A `find` returns whichever block
  // happens to come first in the array, so a SECOND telephone number set
  // twice the size slipped straight past this: the small one was found and
  // the big one was never looked at. The question is "is anything saying
  // this bigger than the directions", and that is a maximum.
  const sized = (needle) => {
    const hits = placed.filter((p) => p.text.toUpperCase().includes(needle));
    return hits.length ? Math.max(...hits.map((p) => p.size)) : null;
  };
  out[tag] = {
    scale: plan.scale, dress: plan.dress,
    name: sized("AMOXYCILLIN") ?? sized("PARACETAMOL"),
    directions: sized("TAKE "),
    warnings: sized("DROWSINESS"),
    batch: sized("BATCH."),
    doctor: sized("DOC."),
    phone: sized("TEL:"),
    patient: sized("MUCHEMWA"),
    barModuleMm: bars ? bars.moduleMm : null,
    barLeftPt: bars ? Math.min(...bars.rects.map((r) => r.x)) : null,
    barRightPt: bars ? Math.max(...bars.rects.map((r) => r.x + r.w)) : null,
  };
}
console.log(JSON.stringify(out));
"""


def drawn() -> dict:
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        probe = Path(tmp) / "probe.mjs"
        probe.write_text(PROBE.replace("SRC", (FRONTEND / "src").as_posix()),
                         encoding="utf-8")
        built = Path(tmp) / "built.mjs"
        env_json = json.dumps({"DEV": False, "PROD": True,
                               "MODE": "production", "BASE_URL": "/",
                               "SSR": False, "VITE_API_BASE": ""},
                              separators=(",", ":"))
        esbuild = FRONTEND / "node_modules" / ".bin" / "esbuild.cmd"
        if not esbuild.exists():
            raise RuntimeError("esbuild is not installed under frontend/")
        make = subprocess.run(
            [str(esbuild), str(probe), "--bundle", "--format=esm",
             "--platform=node", f"--define:import.meta.env={env_json}",
             f"--outfile={built}"],
            capture_output=True, text=True, cwd=FRONTEND)
        if make.returncode != 0:
            raise RuntimeError(f"esbuild: {make.stderr[-500:]}")
        ran = subprocess.run(["node", str(built)], capture_output=True,
                             text=True, shell=True)
        if ran.returncode != 0:
            raise RuntimeError(f"node: {ran.stderr[-500:]}")
        return json.loads(ran.stdout.strip().splitlines()[-1])


def faults() -> list[str]:
    bad: list[str] = []
    try:
        got = drawn()
    except RuntimeError as e:
        return [f"the label could not be laid out at all: {e}"]

    for tag, m in got.items():
        for field in ("name", "directions", "batch", "phone"):
            if m[field] is None:
                bad.append(f"the {tag} label has no {field} on it at all, so "
                           f"this guard is measuring nothing")
        if any(m[f] is None for f in ("name", "directions", "batch", "phone")):
            continue

        # ---- the ordering, which is the whole ask --------------------
        if m["directions"] <= m["batch"]:
            bad.append(
                f"on the {tag} label the directions are {m['directions']:.2f}"
                f"pt and the batch number is {m['batch']:.2f}pt. What a "
                f"patient has to follow is not smaller than what a filing "
                f"clerk looks up")
        if m["phone"] >= m["directions"]:
            bad.append(
                f"on the {tag} label the telephone number is {m['phone']:.2f}"
                f"pt and the directions are {m['directions']:.2f}pt. The "
                f"telephone being the biggest thing after the medicine is "
                f"the fault this change was made to fix")
        if m["name"] < m["directions"]:
            bad.append(
                f"on the {tag} label the medicine's name is {m['name']:.2f}pt "
                f"and the directions are {m['directions']:.2f}pt. The name is "
                f"what somebody checks first")
        if m["doctor"] is not None and m["doctor"] > m["directions"]:
            bad.append(f"on the {tag} label the prescriber's name is larger "
                       f"than the directions")

        # ---- AT THE SCALE IT IS ACTUALLY PRINTED ---------------------
        # A nominal size says nothing: `labelPlacement` has already applied
        # the shrink, so these ARE the printed sizes. Asserted anyway in case
        # that ever stops being true.
        shown = m["directions"]
        if shown < DIRECTIONS_FLOOR_PT:
            bad.append(
                f"on the {tag} label the directions print at {shown:.2f}pt - "
                f"below the {DIRECTIONS_FLOOR_PT}pt a 203dpi head resolves - "
                f"at {m['scale'] * 100:.0f}% size and '{m['dress']}' dressing")

        # ---- and the barcode still owns the full width ---------------
        if m["barModuleMm"] is None:
            bad.append(f"the {tag} label carries no barcode. MCAZ expects a "
                       f"dispensed script to have one")
        elif m["barModuleMm"] < 0.25:
            bad.append(
                f"on the {tag} label a barcode module is "
                f"{m['barModuleMm']:.3f}mm, under the 0.25mm a handheld "
                f"reads. A barcode that looks right and scans never is worse "
                f"than none: it was narrowed to make room for something else")
    return bad


PLANTS = {
    1: ("put the telephone back above the directions",
        "frontend/src/labelPdf.ts",
        'if (where) put(where, "plain", 5.0, 0.2);',
        'if (where) put(where, "plain", 5.0, 0.2);\n'
        '  if (tel) put(tel, "bold", 9.4, 0);'),
    2: ("shrink the directions back below the filing",
        "frontend/src/labelPdf.ts",
        '.toUpperCase(), "mono", 6.8, 1.2);',
        '.toUpperCase(), "mono", 4.6, 1.2);'),
    3: ("set the batch number larger than the directions",
        "frontend/src/labelPdf.ts",
        'if (batch) put(batch, "plain", 5.0, 0.35);',
        'if (batch) put(batch, "plain", 7.8, 0.35);'),
    4: ("narrow the barcode to make room at the bottom right",
        "frontend/src/labelPdf.ts",
        "  const unit = inner / modules;",
        "  const unit = inner * 0.45 / modules;"),
    5: ("set the medicine's name smaller than its directions",
        "frontend/src/labelPdf.ts",
        '.trim(), "bold", 7.4, 0.9,',
        '.trim(), "bold", 5.2, 0.9,'),
    6: ("blow the prescriber up to the directions' size",
        "frontend/src/labelPdf.ts",
        'if (l.doctor_name) put(`Doc. ${l.doctor_name}`, "plain", 5.0, 0.35);',
        'if (l.doctor_name) put(`Doc. ${l.doctor_name}`, "plain", 7.9, 0.35);'),
}


def plant(n: int) -> int:
    what, rel, old, new = PLANTS[n]
    path = ROOT / rel
    before = path.read_text(encoding="utf-8")
    if before.count(old) != 1:
        print(f"plant {n} ({what}): its anchor is not in {rel} exactly once "
              f"({before.count(old)}). The guard cannot be trusted until the "
              f"anchor is fixed.")
        return 1
    path.write_text(before.replace(old, new, 1), encoding="utf-8")
    try:
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        done = subprocess.run([sys.executable, "-E", str(Path(__file__))],
                              capture_output=True, text=True, env=env)
        noticed = done.returncode != 0
    finally:
        path.write_text(before, encoding="utf-8")
    print(f"plant {n} ({what}): "
          + ("caught" if noticed else "NOT CAUGHT - the guard is blind to it"))
    return 0 if noticed else 1


def report() -> int:
    seen, bad = set(), []
    for line in faults():
        if line not in seen:
            seen.add(line)
            bad.append(line)
    for line in bad:
        print(f"  {line}")
    if bad:
        print(f"\n{len(bad)} fault(s)")
        return 1
    print("ok   the label is biggest where it is read, the telephone no "
          "longer outsizes the directions, and the barcode still owns the "
          "full width")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--plant", type=int)
    ap.add_argument("--all-plants", action="store_true")
    args = ap.parse_args()
    if args.all_plants:
        raise SystemExit(sum(plant(n) for n in sorted(PLANTS)))
    if args.plant:
        raise SystemExit(plant(args.plant))
    raise SystemExit(report())
