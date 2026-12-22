"""Give every dispensing the branch that actually handed it over.

WHY THIS EXISTS.

`dispensings.branch_id` has been a column in the database for a long time and
was never declared on the `Dispensing` model, so nothing in the product wrote
it and nothing read it. The dispensary history was therefore the one list in
the product that every branch saw whole, which is what the pharmacy reported:
a dispenser at a shop opened three days ago was reading two years of another
town's scripts.

The column was not empty, though. Something stamped it once from the default
branch of an UNSCOPED session, so 264,998 of one pharmacy's dispensings
carried a branch belonging to a DIFFERENT pharmacy. Switching the branch
filter on over that would not have separated anything - it would have hidden a
quarter of a million rows from the shop that dispensed them and shown them to
nobody. So the column is made true here, and the filter is switched on after.

WHERE THE TRUE ANSWER COMES FROM, in order:

  1. THE SALE.  A dispensing made in this product is written beside a sale,
     and the sale is already stamped with the shop that rang it up. That is
     the authority: the money and the medicine must not be able to disagree
     about where they were, so the dispensing takes the sale's answer rather
     than working the question out a second time.

  2. THE SCRIPT NUMBER'S PREFIX.  History carried over from the system a
     pharmacy used before has no sale, no stock movement and nothing on the
     prescription that names a shop - but `importers/carexpress_scripts`
     loads ONE EXPORT PER BRANCH and says why: "the numbers in these exports
     are the incumbent's own counters and they restart per branch", so each
     import was given a letter prefix to keep them apart. The prefix IS the
     branch, and it is the only surviving record of it.

  3. NOTHING.  Left NULL, which `branch_scope` reads as "every branch may see
     this". Honest, and better than a confident wrong shop.

Never guesses from the dispenser's placement. People move between shops - two
were moved this month - so where somebody is placed today is not evidence of
where they stood two years ago.

HOW THE PREFIXES WERE ESTABLISHED, because a mapping nobody can check is a
mapping nobody should trust. Each was corroborated four ways before being
written down; run with `--evidence` to re-print the measurements.

    LB -> Lobengula     the importer's own docstring names it ("Lobengula is
                        LB"); of its dispensings whose recorded dispenser
                        matches a member of staff placed today, 83,589 are at
                        Lobengula against 7,469 anywhere else; and its
                        patients cluster on Sally Mugabe Central Hospital,
                        which Lobengula Avenue adjoins.
    CH -> Chinamano     23,847 against 3,921 by the same staff test, and its
                        scripts begin 2025-04-28, the newest of the three.
    CA -> Central Ave   the oldest export by three years (from 2021-12-02),
                        which is the group's original shop and its default
                        branch - and the last of three prefixes once the
                        other two are settled. The staff test is inconclusive
                        here and is expected to be: five years is long enough
                        for most of these people to have moved, and two were
                        moved this month.

A prefix this does not know about is left alone rather than guessed at.

    python -E fix_dispensing_branches.py            # dry run, every pharmacy
    python -E fix_dispensing_branches.py --evidence # re-print the workings
    python -E fix_dispensing_branches.py --write
"""
import io
import os
import sys


def _target() -> str:
    for line in io.open(".env", encoding="utf-8", newline=""):
        if line.startswith("SEED_TARGET_URL="):
            return line.split("=", 1)[1].strip()
    raise SystemExit("No SEED_TARGET_URL in backend/.env")


os.environ["DATABASE_URL"] = _target()

from sqlalchemy import text                                    # noqa: E402

from app.database import SessionLocal                          # noqa: E402

#: Script-number prefix -> branch CODE, per pharmacy. Codes rather than ids,
#: because an id is a number nobody can check and a code is on the branch.
PREFIXES: dict[int, dict[str, str]] = {
    5: {"CA": "CX-CEN", "CH": "CX-CHI", "LB": "CX-LOB"},
}

WRITE = "--write" in sys.argv
EVIDENCE = "--evidence" in sys.argv


def evidence(db) -> None:
    print("\n  THE WORKINGS, re-measured now\n")
    print("  dispensings whose recorded dispenser matches a member of staff")
    print("  placed at a branch today:\n")
    for r in db.execute(text(r"""
      select pfx, branch_id, count(*) n from (
        select substring(p.rx_number from '^[A-Za-z]+') pfx, u.branch_id
        from prescriptions p
        join prescription_items pi on pi.prescription_id = p.id
        join dispensings d on d.prescription_item_id = pi.id
        join users u on u.pharmacy_id = p.pharmacy_id
             and u.branch_id is not null
             and upper(split_part(u.full_name, ' ', 1))
                 = trim(upper(d.pharmacist_initial))
        where length(trim(coalesce(d.pharmacist_initial, ''))) > 2
      ) t group by 1, 2 order by pfx, n desc""")).all():
        print(f"      {str(r[0]):5s} branch {str(r[1]):5s} {r[2]:>8,}")
    print("\n  when each export's scripts were written:\n")
    for r in db.execute(text(r"""
      select substring(rx_number from '^[A-Za-z]+') pfx,
             min(date_prescribed), max(date_prescribed), count(*)
        from prescriptions
       where substring(rx_number from '^[A-Za-z]+') is not null
       group by 1 having count(*) > 500 order by 2""")).all():
        print(f"      {str(r[0]):5s} {r[1]} .. {r[2]}   {r[3]:>8,}")


def main() -> int:
    db = SessionLocal()
    try:
        if EVIDENCE:
            evidence(db)

        pairs = [(ph, pfx, code)
                 for ph, m in PREFIXES.items() for pfx, code in m.items()]

        print("\n  BEFORE")
        before = db.execute(text("""
            select count(*) total,
                   count(*) filter (where branch_id is null) blank,
                   count(*) filter (
                       where branch_id is not null
                         and branch_id not in (
                             select b.id from branches b
                              where b.pharmacy_id = dispensings.pharmacy_id)
                   ) foreign_branch
              from dispensings""")).first()
        print(f"    dispensings                 {before.total:>9,}")
        print(f"    with no branch              {before.blank:>9,}")
        print(f"    on ANOTHER pharmacy's shop  "
              f"{before.foreign_branch:>9,}   (wrong by construction)")

        print("\n  WHAT EACH RULE CAN ACCOUNT FOR")
        from_sale = db.execute(text("""
            select count(*) from dispensings d join sales s on s.id = d.sale_id
             where s.branch_id is not null""")).scalar()
        print(f"    1. from its sale            {from_sale:>9,}")
        by_prefix = 0
        for ph, pfx, code in pairs:
            n = db.execute(text("""
                select count(*) from dispensings d
                  join prescription_items pi on pi.id = d.prescription_item_id
                  join prescriptions p on p.id = pi.prescription_id
                 where d.pharmacy_id = :ph and p.rx_number like :like
                   and d.sale_id is null"""),
                {"ph": ph, "like": f"{pfx}%"}).scalar()
            by_prefix += n
            print(f"    2. prefix {pfx} -> {code:8s}   {n:>9,}")
        rest = before.total - from_sale - by_prefix
        print(f"    3. nothing, left blank      {rest:>9,}")

        if not WRITE:
            print("\n  Nothing written. Pass --write to do it.")
            return 0

        # 1. THE SALE, which is the authority wherever there is one.
        took_sale = db.execute(text("""
            update dispensings d
               set branch_id = s.branch_id
              from sales s
             where s.id = d.sale_id
               and s.branch_id is not null
               and d.branch_id is distinct from s.branch_id""")).rowcount

        # 2. THE PREFIX, for history that predates this product.
        took_prefix = 0
        for ph, pfx, code in pairs:
            took_prefix += db.execute(text("""
                update dispensings d
                   set branch_id = b.id
                  from prescription_items pi, prescriptions p, branches b
                 where pi.id = d.prescription_item_id
                   and p.id = pi.prescription_id
                   and b.pharmacy_id = :ph and b.code = :code
                   and d.pharmacy_id = :ph
                   and d.sale_id is null
                   and p.rx_number like :like
                   and d.branch_id is distinct from b.id"""),
                {"ph": ph, "code": code, "like": f"{pfx}%"}).rowcount

        # 3. ANYTHING STILL STAMPED AND UNACCOUNTED FOR IS CLEARED. A row the
        #    two rules above could not place is a row nothing knows the shop
        #    for, and the value sitting in it came from the bad stamp.
        cleared = db.execute(text("""
            update dispensings d
               set branch_id = null
             where d.branch_id is not null
               and not exists (select 1 from sales s
                                where s.id = d.sale_id
                                  and s.branch_id is not null)
               and not exists (
                   select 1 from branches b
                    where b.id = d.branch_id
                      and b.pharmacy_id = d.pharmacy_id)""")).rowcount
        db.commit()

        print(f"\n  AFTER")
        print(f"    took their sale's branch    {took_sale:>9,}")
        print(f"    placed by script prefix     {took_prefix:>9,}")
        print(f"    cleared to no branch        {cleared:>9,}")
        after = db.execute(text("""
            select count(*) filter (where branch_id is null) blank,
                   count(*) filter (
                       where branch_id is not null
                         and branch_id not in (
                             select b.id from branches b
                              where b.pharmacy_id = dispensings.pharmacy_id)
                   ) foreign_branch
              from dispensings""")).first()
        print(f"    with no branch              {after.blank:>9,}")
        print(f"    on another pharmacy's shop  "
              f"{after.foreign_branch:>9,}   (must be 0)")
        for r in db.execute(text("""
            select b.code, b.name, count(*) from dispensings d
              join branches b on b.id = d.branch_id
             where d.pharmacy_id = 5 group by 1, 2 order by 3 desc""")).all():
            print(f"      {r[0]:8s} {r[1][:26]:28s} {r[2]:>9,}")
        return 0 if not after.foreign_branch else 1
    finally:
        db.close()


if __name__ == "__main__":
    raise SystemExit(main())
