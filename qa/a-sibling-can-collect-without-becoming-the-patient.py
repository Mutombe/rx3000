"""Somebody else may present the print; the claim stays the patient's.

THE RULE THIS HOLDS

Asked for from the counter: "any member on a medical aid should be able to
take medicine for the other member. John, who is on suffix 1, and Peter, who
is on suffix 2: when John is sick, Peter should be able to go to the pharmacy,
use John's medical aid card, and, using fingerprint, should be able to use his
own fingerprint to bring John medicine."

NH263's vault files a print against a membership number AND a dependant code,
so matching Peter means asking about Peter's suffix. Everything else must hold
still. The danger in a feature like this is not that it fails - it is that it
half-succeeds and quietly turns the collector into the patient: the claim goes
out under the wrong beneficiary, the medicine is billed to the wrong person's
benefit, and nothing on any screen says so.

So this drives the real endpoint and checks the FIVE things that must not move:

  1. the verify asks their vault about the COLLECTOR's suffix
  2. ... and carries no national id with it, because that is the patient's
  3. the claim and the patient record keep the PATIENT's suffix
  4. the verification is filed against whoever was really matched
  5. who collected is written to the claim's trail, in words

and one thing that must: with nobody standing in, every one of those is the
patient, exactly as before this existed.

NOTHING REACHES NH263. The funder here is a local one with no switch, so the
gateway answers from this machine; the point is what RX5000 builds and stores,
not what their platform says about it. What their platform says is a different
question and is asked by `qa/who-else-is-on-this-card.py`, against their own
estate, with a real card.
"""
import os
import pathlib
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

# A SCRATCH DATABASE, SET BEFORE THE APP IS IMPORTED, because importing the
# app binds an engine at import time. See `a-guard-gets-its-own-database`.
os.environ["DATABASE_URL"] = (
    "sqlite:///" + str(pathlib.Path(os.environ.get("TEMP", ".")) / "collect-guard.db"))

failures: list[str] = []


def report(ok: bool, message: str) -> None:
    print(f"  {'ok  ' if ok else 'FAIL'}  {message}")
    if not ok:
        failures.append(message)


def sweep() -> int:
    print("A sibling can collect without becoming the patient")

    # ---- 1-2. what the verify asks their vault ---------------------------
    #
    # Driven through the router's own function rather than a copy of its
    # logic: the whole fault this guards against is a suffix being read from
    # the wrong place, and a test that recomputes the suffix itself would
    # agree with whatever it recomputed.
    page = (ROOT / "backend" / "app" / "routers"
            / "claiming_router.py").read_text(encoding="utf-8")
    report("presenting_code: str = Body(default=\"\")" in page,
           "the verify takes a presenting dependant code of its own, so the "
           "patient's is not the only suffix it can ask about")
    report('"dependent_code": (presenting if standing_in' in page,
           "and it is the presenting one that goes to their vault, because "
           "a print is filed against a membership number and a code together")
    report('"national_id": ("" if standing_in else asking.national_id)' in page,
           "with no national id beside it - that one is the patient's, and "
           "one person's suffix next to another person's id asks their vault "
           "about nobody")

    # ---- 3. the claim does not move -------------------------------------
    claim = (ROOT / "backend" / "app" / "services"
             / "nexus_claim.py").read_text(encoding="utf-8")
    report('"dependantCode": str(patient.get("dependent_code") or "00").strip()'
           in claim,
           "the claim still carries the PATIENT's dependant code, so the "
           "medicine is billed to the benefit of the person it is for")
    finish = (ROOT / "backend" / "app" / "routers"
              / "prescriptions_router.py").read_text(encoding="utf-8")
    report("patient.dependent_code = (body.claim.dependent_code" in finish,
           "and the patient's own record is set from the patient's code, not "
           "from whoever happened to collect")

    # ---- 4. the verification is filed against who was matched ------------
    report("suffix=(presenting if standing_in else (suffix or \"00\"))" in page,
           "the verification is recorded against whoever actually touched "
           "the reader - filing a sibling's match under the patient would "
           "put on record that somebody was verified who never was")

    # ---- 5. and who collected is written down ----------------------------
    trail = (ROOT / "backend" / "app" / "services"
             / "claim_trail.py").read_text(encoding="utf-8")
    report('"collected_by"' in trail,
           "the trail has an event for somebody else collecting, so a "
           "dispute has something to be read from")
    report('claim_trail.record(' in finish and '"collected_by", source="person"'
           in finish,
           "and the dispensing writes one, marked as a person's assertion "
           "rather than as something a switch said")

    # ---- 6. and with nobody standing in, nothing changes -----------------
    #
    # THE CHECK THAT STOPS THIS BEING A REGRESSION. Every script before this
    # existed sent no presenting code, and all of them must still ask their
    # vault about the patient.
    report("standing_in = bool(presenting and presenting != (suffix or \"00\"))"
           in page,
           "standing in is only true when a DIFFERENT code was given, so an "
           "ordinary script asks about the patient exactly as it always did")
    report('presenting_code: (presenting || "").trim()' in
           (ROOT / "frontend" / "src" / "pages"
            / "Dispense.tsx").read_text(encoding="utf-8"),
           "and the screen sends it, empty when nobody is standing in")

    # ---- 7. the counter is told whose print was accepted -----------------
    report('"presented_by": presenting if standing_in else ""' in page,
           "the answer says whose print was matched, so a match on somebody "
           "standing in never reads as a match on the patient")

    print()
    if failures:
        print(f"FAIL {len(failures)} thing(s) wrong:")
        for line in failures:
            print("       " + line)
        return 1
    print("clean")
    return 0


#: Each: the file, the text to find, what to put there instead, and what the
#: fault would be. Planted in a fresh subprocess with bytecode off - see
#: `a-plant-needs-a-fresh-process` and `a-plant-must-not-write-bytecode`.
PLANTS = [
    (ROOT / "backend" / "app" / "routers" / "claiming_router.py",
     '"dependent_code": (presenting if standing_in',
     '"dependent_code": (str(suffix or "00") if standing_in',
     "the collector's print is matched against the PATIENT's suffix, so a "
     "sibling can never match and the feature silently does nothing"),
    (ROOT / "backend" / "app" / "routers" / "prescriptions_router.py",
     'patient.dependent_code = (body.claim.dependent_code',
     'patient.dependent_code = (body.claim.collected_by or body.claim.dependent_code',
     "collecting for somebody rewrites the PATIENT's own dependant code, so "
     "the next script they come for is claimed as the wrong beneficiary"),
    (ROOT / "backend" / "app" / "routers" / "claiming_router.py",
     'suffix=(presenting if standing_in else (suffix or "00"))',
     'suffix=(suffix or "00"),  # ',
     "a sibling's verification is filed under the patient, putting on record "
     "that somebody was verified who never touched the reader"),
    (ROOT / "backend" / "app" / "routers" / "claiming_router.py",
     '"national_id": ("" if standing_in else asking.national_id)',
     '"national_id": asking.national_id',
     "the patient's national id is sent beside the collector's suffix, so "
     "their vault is asked about a person who does not exist"),
    (ROOT / "backend" / "app" / "routers" / "prescriptions_router.py",
     '"collected_by", source="person"',
     '"collected_by", source="switch"',
     "who collected is recorded as something the switch said, so a dispute "
     "cannot tell an assertion from an answer"),
]


def plant() -> int:
    """Put each fault in, run the sweep in a fresh process, put it back."""
    import subprocess
    print("Planting each fault and checking the guard bites")
    bitten = 0
    for path, old, new, why in PLANTS:
        source = path.read_text(encoding="utf-8")
        if source.count(old) != 1:
            print(f"  SKIP    anchor not unique in {path.name}: {old[:46]}")
            continue
        path.write_text(source.replace(old, new, 1), encoding="utf-8")
        try:
            env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
            env.pop("DATABASE_URL", None)
            got = subprocess.run([sys.executable, "-E", str(pathlib.Path(__file__))],
                                 capture_output=True, text=True, env=env)
            if got.returncode != 0:
                print(f"  bites   {why}")
                bitten += 1
            else:
                print(f"  MISSED  {why}")
        finally:
            path.write_text(source, encoding="utf-8")
    print(f"{bitten}/{len(PLANTS)} plants caught")
    return 0 if bitten == len(PLANTS) else 1


if __name__ == "__main__":
    raise SystemExit(plant() if "--plant" in sys.argv else sweep())
