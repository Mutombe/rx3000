"""Forget every fund that was drawn rather than named, so it is asked again.

WHY ALL OF THEM AND NOT ONLY THE 404.

`the_fund_they_answer_on` trusted whichever fund NH263 volunteered when asked
with the administrator alone. Every value it wrote is a lottery ticket. The
404 whose currency contradicts their scheme row are only the ones where the
lottery is VISIBLE - a draw that happened to land on a fund in the same
currency is still quite possibly the wrong vault, which is what makes a
fingerprint verify come back "failed" about a member whose cover is live.

WHAT CLEARING DOES, AND WHY IT IS SAFE.

`funder_fund_code` is derived, not entered: `member_standing` re-asks when it
is empty, and the next lookup at the counter fills it in - now by naming each
of the administrator's funds. Until then `named_fund` returns None and the
money falls back to the patient's own scheme row, which is what the counter
already believes and what the screen already shows. So the interim state is
the screen telling the truth, which is strictly better than the lottery.

RUN THE READ-ONLY PASS FIRST. It contacts no funder either way.

    python -E forget_the_drawn_funds.py            # says what it would do
    python -E forget_the_drawn_funds.py --write    # does it

DO NOT RUN --write UNTIL THE NAMED WALK IS DEPLOYED. On the old code the next
lookup writes another drawn fund straight back.
"""
import io, os, pathlib, sys


def _target() -> str:
    env = pathlib.Path(__file__).resolve().parent / ".env"
    for line in io.open(env, encoding="utf-8", newline=""):
        if line.strip().startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no SEED_TARGET_URL")


os.environ["DATABASE_URL"] = _target()
import sqlalchemy as sa  # noqa: E402
from app.database import engine  # noqa: E402

WRITE = "--write" in sys.argv

with engine.begin() as cx:
    held = cx.execute(sa.text(
        "select count(*) from patients "
        "where coalesce(funder_fund_code,'') <> ''")).scalar_one()
    contradicts = cx.execute(sa.text("""
        with named as (
          select distinct on (p.id) p.id, a.currency_code as label,
                 f.currency_code as settles_in
          from patients p
          join medical_aids a on a.id = p.medical_aid_id
          join funders f on upper(f.switch_fund_code) = upper(p.funder_fund_code)
                        and f.active
          where coalesce(p.funder_fund_code,'') <> ''
          order by p.id, f.id)
        select count(*) from named
        where label is not null and settles_in is not null and label <> settles_in
    """)).scalar_one()

    print(f"patients holding a fund that was drawn : {held:,}")
    print(f"  of those, the money contradicts the scheme : {contradicts:,}")
    print(f"  (the rest drew a fund in the same currency, which is still a")
    print(f"   draw - it can be the wrong vault of the right money)")
    print()
    if not WRITE:
        print("READ ONLY. Nothing was changed. Re-run with --write to clear")
        print("them, and only once the named walk is live.")
        raise SystemExit(0)

    done = cx.execute(sa.text(
        "update patients set funder_fund_code = '', funder_fund_seen_at = null "
        "where coalesce(funder_fund_code,'') <> ''")).rowcount
    print(f"cleared {done:,} - each will be asked again, by name, at the next "
          f"lookup")
