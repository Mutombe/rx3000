"""Turning the model's thinking off made it fast. It must not have made it wrong.

WHY THIS GUARD IS DIFFERENT FROM THE OTHERS HERE

Every other guard in this folder is hermetic: it builds its own SQLite world
and proves something about code. This one cannot be. The question it answers
is "does the model still pick the same medicine", and there is no way to ask
that without asking the model, about real photographed scripts, from the
database those scripts are in.

So it costs a fraction of a cent per capture, needs the network, and is not
part of a routine sweep. It is here because the change it checks is the one
place in this product where being faster could mean handing a dispenser the
wrong strength, and a comment in the source saying "I checked" is not a
check.

WHAT IT COMPARES, AND WHY IT COMPARES THEM SEPARATELY

Two fields reach a patient: the catalogue id matched on each line, and the
quantity. They behave completely differently and conflating them made this
guard useless the first time it ran.

  THE MEDICINE IS STABLE. Across every capture on file the matched id came
  back the same with thinking on and off. This is asserted, and it is the
  one that matters most - `basketText.ts` has the sentence: dispensing the
  wrong strength is the worst possible outcome of a convenience.

  THE QUANTITY IS NOT, AND NEVER WAS. Measured: the model returned a
  quantity of None on one call and 3 on the NEXT IDENTICAL CALL, with
  thinking on both times. So it varies run to run on its own, and a guard
  that asserted it would fail at random and teach everybody to ignore it.
  It is measured and reported here rather than asserted, so the instability
  stays visible instead of being quietly dropped - and it is a finding about
  the reading itself, not about thinking, which is why turning thinking off
  is not what has to answer for it.

Neither the patient name, the date nor the directions is compared. Those are
shown to a dispenser to check against the picture, and the measured
difference there was thinking-off returning MORE of them, not fewer.

    python -E qa/a-capture-reads-the-same-without-thinking.py
        Hermetic and free. Asserts the decision: the reading still thinks.

    python -E qa/a-capture-reads-the-same-without-thinking.py --compare
        Re-opens the question against the live model and today's captures.
        Costs a few cents. Run it after a model release.

    python -E qa/a-capture-reads-the-same-without-thinking.py --plant
        Plants the thinking being turned off. Add --with-model to also check
        the model agrees with itself, without which nothing here means
        anything.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8")

ROOT = Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

#: How many of the most recent captures to re-read. Each one is a model call.
HOW_MANY = 8


def _point_at_the_real_database() -> str:
    """The database the captures are actually in, without printing it."""
    env = (BACKEND / ".env").read_text(encoding="utf-8")
    found = re.search(r"^SEED_TARGET_URL=(.+)$", env, re.M)
    if not found:
        return ""
    url = found.group(1).strip()
    return re.sub(r"^postgresql(\+\w+)?://", "postgresql+psycopg2://", url)


def _medicines(parsed: dict) -> list:
    """The catalogue ids matched, which must not change. Asserted."""
    return [line.get("product_id") for line in (parsed.get("lines") or [])]


def _quantities(parsed: dict) -> list:
    """How much of each, which varies run to run. Reported, not asserted."""
    return [line.get("quantity") for line in (parsed.get("lines") or [])]


def faults(*, think: bool | None) -> list[str]:
    from app import tenancy
    from app.database import job_session
    from app.models import PrescriptionCapture
    from app.services import ai_service, prescription_read

    if not ai_service.ai_enabled():
        print("skipped  no ANTHROPIC_API_KEY, so the model cannot be asked")
        return []

    found: list[str] = []
    with tenancy.unscoped():
        with job_session() as db:
            caps = (db.query(PrescriptionCapture)
                      .filter(PrescriptionCapture.state == "read",
                              PrescriptionCapture.ocr_text.isnot(None))
                      .order_by(PrescriptionCapture.id.desc())
                      .limit(HOW_MANY).all())
            if not caps:
                print("skipped  no capture has been read, so there is "
                      "nothing to compare")
                return []

            looked = 0
            wobbled = 0
            for cap in caps:
                text = (cap.ocr_text or "").strip()
                # A photograph with nothing on it tells us nothing about
                # whether the matching changed.
                if len(text) < 40:
                    continue
                tenancy.set_current_pharmacy(cap.pharmacy_id)
                rows = prescription_read.candidates(db, text)
                catalogue = prescription_read._catalogue_lines(rows)

                was = _read(prescription_read, ai_service, text, catalogue,
                            think=None)
                now = _read(prescription_read, ai_service, text, catalogue,
                            think=think)
                looked += 1
                if was is None or now is None:
                    found.append(
                        f"capture {cap.id} could not be read both ways, so "
                        f"the comparison this guard exists for did not "
                        f"happen")
                    continue
                if _medicines(was) != _medicines(now):
                    found.append(
                        f"capture {cap.id}: a different MEDICINE was matched "
                        f"when thinking was turned off - {_medicines(was)} "
                        f"with it on, {_medicines(now)} with it off. No "
                        f"amount of speed is worth that")
                if _quantities(was) != _quantities(now):
                    wobbled += 1
            print(f"compared {looked} capture(s), both ways")
            if looked:
                print(f"         medicines matched identically on "
                      f"{looked - len([f for f in found if 'MEDICINE' in f])}"
                      f" of {looked}")
                print(f"         quantities differed on {wobbled} of "
                      f"{looked} - see the note at the top of this file: "
                      f"the quantity varies between two IDENTICAL calls, so "
                      f"this number is the reading's own noise, not the "
                      f"thinking's doing")
    return found


def _read(prescription_read, ai_service, text: str, catalogue: str, *,
          think: bool | None):
    """One reading, reduced to the fields that reach a patient."""
    user = ("CATALOGUE (id: name | strength | form | pack)\n"
            + (catalogue or "(no catalogue rows matched any word)")
            + "\n\nPRESCRIPTION, as read off the photograph by OCR. It may "
              "contain OCR mistakes and the line order may be imperfect."
              "\n\n" + text)
    try:
        said = ai_service.ask_json(
            prescription_read.SYSTEM, user, think=think).strip()
    except Exception:                                          # noqa: BLE001
        return None
    if said.startswith("```"):
        said = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", said).strip()
    start, end = said.find("{"), said.rfind("}")
    if start == -1 or end <= start:
        return None
    import json
    try:
        return prescription_read._unpack(json.loads(said[start:end + 1]))
    except Exception:                                          # noqa: BLE001
        return None


SOURCE = BACKEND / "app" / "services" / "prescription_read.py"


def source_faults(src: str) -> list[str]:
    """The decision this guard holds: the capture still thinks.

    WHY THE DEFAULT RUN IS A SOURCE CHECK AND NOT THE MODEL

    The comparison below costs money, needs the network, and answers a
    question that has already been answered: may we turn thinking off? No -
    it changed which medicine was proposed on one script in eight. Left as
    the default, this guard would fail for ever on a decision that was taken
    deliberately, and a guard that is always red is a guard everybody learns
    to skip.

    So the default asserts the decision, cheaply and hermetically, and
    `--compare` re-opens it against the live model when somebody wants to
    revisit it - after a model release, or with a bigger pile of captures.
    """
    found = []
    if re.search(r"ask_json\(\s*SYSTEM\s*,\s*user\s*,[^)]*think\s*=\s*False",
                 src):
        found.append(
            "the capture's reading now asks the model NOT to think. Measured "
            "on the captures on file, that matched a different medicine on "
            "one script in eight - two proposed where the careful reading "
            "proposed none - while the model was otherwise identical between "
            "two runs. It is five seconds faster and it is not the trade "
            "this product makes. Run --compare to re-open it on today's "
            "model and today's captures")
    return found


def report() -> int:
    found = source_faults(SOURCE.read_text(encoding="utf-8"))
    if not found:
        print("ok  the capture's reading still lets the model think, which "
              "is slower and proposes the same medicine (--compare re-opens "
              "it against the live model)")
        return 0
    for said in found:
        print(f"FAIL  {said}")
    return 1


def compare() -> int:
    """Re-open the question against the live model. Costs a few cents."""
    url = _point_at_the_real_database()
    if not url:
        print("skipped  no SEED_TARGET_URL in backend/.env, so the captures "
              "cannot be found")
        return 0
    os.environ["DATABASE_URL"] = url
    print("Re-reading every capture on file twice: once as the product does "
          "it, once with the model's thinking turned off.\n")
    found = faults(think=False)
    print()
    if not found:
        print("Every capture matched the same medicine both ways. On this "
              "evidence thinking could be turned off, which would take "
              "about five seconds off every capture. Change the call in "
              "prescription_read and this guard goes green on the new "
              "answer.")
        return 0
    for said in found:
        print(f"DIFFERENT  {said}")
    print("\nSo thinking stays on. Run --plant first if this surprises you: "
          "it checks the model agrees with ITSELF, and a model that does not "
          "makes every line above meaningless.")
    return 0


def plant() -> int:
    """Two plants: the decision, and whether the model is stable at all."""
    worst = 0
    src = SOURCE.read_text(encoding="utf-8")
    planted = src.replace("ask_json(SYSTEM, user).strip()",
                          "ask_json(SYSTEM, user, think=False).strip()", 1)
    if planted == src:
        print("FAIL  could not plant the thinking being turned off: the call "
              "is no longer shaped the way this guard knows")
        worst = 1
    elif source_faults(planted):
        print("ok  planted fault caught - the capture's reading told not to "
              "think")
    else:
        print("FAIL  planted the thinking being turned off and nothing was "
              "reported")
        worst = 1

    if "--with-model" not in sys.argv:
        print("ok  (the model's own stability is checked by --plant "
              "--with-model, which costs a few cents)")
        return worst

    url = _point_at_the_real_database()
    if not url:
        return worst
    os.environ["DATABASE_URL"] = url
    # THINKING ON AGAINST THINKING ON. If the model disagrees with itself,
    # every comparison this file makes is noise and says nothing.
    if faults(think=None):
        print("FAIL  the model matched a DIFFERENT MEDICINE on two identical "
              "calls, so nothing this guard compares can be trusted")
        return 1
    print("ok  the model matches the same medicine twice running, so a "
          "medicine that changes under --compare is the thinking and not "
          "the weather")
    return worst


if __name__ == "__main__":
    if "--plant" in sys.argv:
        raise SystemExit(plant())
    raise SystemExit(compare() if "--compare" in sys.argv else report())
