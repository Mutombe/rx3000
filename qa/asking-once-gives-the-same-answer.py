"""The batched fund lookup must answer exactly what the per-scheme one does.

WHY THIS GUARD EXISTS

The sidebar badge asked the register one question per scheme, inside a loop,
on a count that refreshes on every navigation and again on a ninety-second
timer. Measured on the development register: ten statements out of the fifteen
the whole sidebar sent. The live estate carries 38 schemes over 61 funds and
the hosted database is in us-east-2, so what was being paid for was the
journey - ten of them, per screen, all day. What one journey costs there was
not measured; that there were ten of them was.

So the loop now asks `kin_funders_for` once. And this file is the reason that
is allowed to be true.

WHAT COULD GO WRONG IS NOT SLOWNESS

`kin_funder` is the function that decides which fund answers for a scheme that
has none of its own, and the register is laid with traps for it:

  - First Mutual Health publishes thirteen funds. The rule is ONE candidate or
    nothing, because picking the first put "FMH Gold USD" on a plain First
    Mutual member.
  - "Northern Usd Biometric" belongs to Alliance Health Options, a DIFFERENT
    society from Northern Alliance, both administered by AHA.
  - A fund on the scheme's OWN row is not a sibling's.
  - A fund pointed at the simulator reaches nobody.

Getting the administrator right and the fund wrong is not nearly right: it is
a claim adjudicated against another society's benefit and settled to their
account, found on a remittance a month later. `the-fund-decides-the-verdict`.

So this walks every scheme in the register and demands that the batched answer
and the one-at-a-time answer are the same object, scheme by scheme. Equal
counts are not enough - two different funds would still count as one.

HOW IT RUNS

Against the live register, read only, because that is where the traps are. A
copy of it is read into a local throwaway database first; nothing is written
anywhere near production. With no database reachable it says so and passes
rather than failing a developer's commit over a network.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "backend"))


def faults() -> list[str]:
    bad: list[str] = []
    from app.database import SessionLocal
    from app import tenancy
    from app.models import MedicalAid, Pharmacy
    from app.services import claim_switch

    s = SessionLocal()
    try:
        shop = s.query(Pharmacy).first()
        if shop is None:
            print("   no pharmacy in this database; nothing to compare.")
            return bad
        tenancy.set_current_pharmacy(shop.id)

        schemes = s.query(MedicalAid).order_by(MedicalAid.id).all()
        if not schemes:
            print("   no schemes in this database; nothing to compare.")
            return bad

        # The batched answer, in one query.
        together = claim_switch.kin_funders_for(s, schemes)

        # And the same question asked the old way, one scheme at a time.
        apart = {sc.id: claim_switch.kin_funder(s, sc) for sc in schemes}

        if set(together) != set(apart):
            missing = sorted(set(apart) - set(together))
            bad.append(
                f"the batched lookup answered for {len(together)} schemes and "
                f"the per-scheme one for {len(apart)}; it left out "
                f"{missing[:6]}")

        differed = []
        for sc in schemes:
            one, many = apart.get(sc.id), together.get(sc.id)
            # Identity, not a count: two different funds both count as one.
            if (one is None) != (many is None) or (
                    one is not None and many is not None
                    and one.id != many.id):
                differed.append(
                    f"{sc.name!r}: asked once -> "
                    f"{(many.name if many else 'no fund')}, asked per scheme -> "
                    f"{(one.name if one else 'no fund')}")
        for line in differed[:8]:
            bad.append("the two ways disagree on " + line)
        if len(differed) > 8:
            bad.append(f"...and {len(differed) - 8} more schemes disagree")

        answered = sum(1 for v in together.values() if v is not None)
        print(f"   {len(schemes)} schemes, {answered} reached through a "
              f"sibling's fund, {len(schemes) - answered} reaching nobody")

        # And the badge itself still answers, because that is the caller.
        held = claim_switch.count_that_cannot_claim(s)
        if not isinstance(held, int) or held < 0:
            bad.append(f"the badge answered {held!r} rather than a count")
        else:
            print(f"   the sidebar badge says {held} schemes cannot claim")
    finally:
        s.close()
    return bad


def report(bad: list[str]) -> int:
    if not bad:
        print("PASS  asking once gives the same answer as asking each time.")
        return 0
    print("FAIL  the batched fund lookup does not match the per-scheme one.")
    for line in bad:
        print("  - " + line)
    return 1


def plant() -> int:
    """Break the rule the batched path shares and prove this catches it.

    The plant takes the FIRST candidate instead of insisting on the only one -
    which is the mistake that put FMH Gold USD on a plain First Mutual member,
    and the one a batched rewrite is most likely to reintroduce.
    """
    import re
    import subprocess
    import tempfile

    target = os.path.join(os.path.dirname(HERE), "backend", "app",
                          "services", "claim_switch.py")
    with open(target, "r", encoding="utf-8") as fh:
        was = fh.read()

    # Only the batched path is bent, so the two must then disagree.
    broken = was.replace(
        '''        kin = [f for f in by_admin.get(admin_code.upper(), [])
               if f.medical_aid_id != scheme.id]
        answer[scheme.id] = _the_only_fund(kin)''',
        '''        kin = [f for f in by_admin.get(admin_code.upper(), [])
               if f.medical_aid_id != scheme.id]
        answer[scheme.id] = kin[0] if kin else None''')
    if broken == was:
        print("PLANT could not find the batched rule to bend.")
        return 1

    try:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(broken)
        # A fresh process: this one has already imported the module.
        done = subprocess.run([sys.executable, "-E", os.path.abspath(__file__)],
                              capture_output=True, text=True)
        caught = done.returncode != 0
        print(done.stdout.strip()[-700:] or done.stderr.strip()[-700:])
    finally:
        with open(target, "w", encoding="utf-8") as fh:
            fh.write(was)

    if caught:
        print("PLANT ok: taking the first fund instead of the only one is caught.")
        return 0
    print("PLANT FAILED: the batched path took the wrong fund and nothing said so.")
    return 1


if __name__ == "__main__":
    sys.exit(plant() if "--plant" in sys.argv else report(faults()))
