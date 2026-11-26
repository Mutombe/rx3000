"""Load a Debtors Age Analysis out of the incumbent's system.

WHAT THE FILE IS. One row per debtor carrying the name, the initials, the
account number, a stated total, six ageing buckets, a credit limit and the
last payment; then one to three rows UNDER it, indented into other columns,
carrying `Address[HOME]`, `Tel[MOBILE]` and `Tel[WORK]`. The sub-rows are not
reliably in the same columns as each other - a `Tel[WORK]` was found in
column 2 with its value in column 3 while the `Tel[MOBILE]` above it was in
column 0 - so the label is searched for across the row rather than read at a
fixed position.

THE DUE COLUMN IS THE BALANCE AND THE BUCKETS ARE OFTEN EMPTY. This was
written the other way round first - buckets loaded, Due noted - and the dry
run is what caught it: the buckets came to 28,206.07 and the Due column to
995,204.69, because 193 of 320 accounts carry a balance with NO AGEING AT
ALL. `CAREXPRESS 35 LOBE` is 581,085.00 due against six zeroes. Loading the
buckets would have recorded 3% of what this pharmacy is owed and reported it
as a clean run.

So Due is the balance. The buckets age it where they add up to it, which they
do on 127 accounts. Where they do not, the unexplained remainder goes into
`days_older` AND THE BALANCE SAYS SO IN ITS NOTE, with both figures and the
row it came from.

`days_older` rather than `current` is a judgement, and this is the argument
for it: a debtors analysis dated at a month end, loaded weeks later, cannot
have un-aged balances that are this trading period's - and `days_older` is
the bucket that prompts somebody to chase or write off, which is the right
thing to do with a balance whose age the old system has lost. Calling it
current would hide it from exactly the person who needs to see it.

WHAT IT DOES NOT DO. It does not link a debtor to a patient record. The file
gives a surname and initials - "BAROMA | H" - and this pharmacy has 91,052
patients, so matching on that would attach somebody's debt to a stranger with
the same surname. `holder_patient_id` is left null and the account stands on
its own name, which is how every one of these accounts is actually chased: by
ringing the number on it.

  python -E scripts/import_debtors.py --file "...xlsx" --pharmacy 5
  python -E scripts/import_debtors.py --file "...xlsx" --pharmacy 5 --write
"""
from __future__ import annotations

import argparse
import re
import sys
from datetime import date, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
BACKEND = HERE.parent
sys.path.insert(0, str(BACKEND))

#: The headings this report uses, and what each means here. Matched by
#: heading rather than position, for the reason written across these
#: importers: a column at the same position is not the same column.
WANTED = {
    "surname": ("surname",),
    "initials": ("init", "initials"),
    "account": ("acc no", "accno", "account no", "account number"),
    "due": ("due", "total due", "balance"),
    "current": ("current",),
    "d30": ("d30", "30", "30 days"),
    "d60": ("d60", "60", "60 days"),
    "d90": ("d90", "90", "90 days"),
    "d120": ("d120", "120", "120 days"),
    "d150": ("d150", "150", "150 days"),
    "limit": ("credit limit", "creditlimit", "limit"),
    "paid": ("last payment date", "last payment", "lastpayment"),
}
ESSENTIAL = ("surname", "account", "due", "current")

#: A cent, because the old system rounds per line and this rounds per
#: account. Anything larger is a real disagreement and gets written down.
TOLERANCE = 0.01


def clean(value) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def num(value, default: float = 0.0) -> float:
    text = re.sub(r"[^0-9.\-]", "", str(value if value is not None else ""))
    if text in ("", "-", ".", "-."):
        return default
    try:
        return float(text)
    except ValueError:
        return default


def phones(value: str) -> str:
    """The numbers out of a cell like ",0772126120" or ",+2634301495".

    They arrive with a leading comma - the old system joins a list and the
    first element is empty - and sometimes more than one.
    """
    found = [p for p in re.split(r"[,;/]", value) if re.search(r"\d", p)]
    return ", ".join(clean(p) for p in found)


def columns(row) -> dict[str, int]:
    seen: dict[str, int] = {}
    for i, cell in enumerate(row or ()):
        text = clean(cell).lower()
        if text and text not in seen:
            seen[text] = i
    found: dict[str, int] = {}
    for field, names in WANTED.items():
        for name in names:
            if name in seen:
                found[field] = seen[name]
                break
    return found


def labelled(row) -> tuple[str, str] | None:
    """A sub-row's label and its value, wherever in the row they sit.

    `Address[HOME]` was in column 0 on one debtor and `Tel[WORK]` in column 2
    on the next, each with its value in the cell after it. Read at a fixed
    position, every work number in the file would have been dropped and
    nothing would have said so.
    """
    for i, cell in enumerate(row or ()):
        text = clean(cell)
        if not text:
            continue
        got = re.match(r"^(address|tel|fax|email)\s*\[([a-z]+)\]$",
                       text, re.I)
        if got:
            rest = [clean(c) for c in (row[i + 1:] or ())]
            value = " ".join(p for p in rest if p)
            return f"{got.group(1).lower()}:{got.group(2).lower()}", value
    return None


def read(path: Path) -> tuple[list[dict], list[str]]:
    import openpyxl

    book = openpyxl.load_workbook(path, read_only=True, data_only=True)
    sheet = book.worksheets[0]
    at: dict[str, int] = {}
    rows: list[dict] = []
    notes: list[str] = []
    header_at = -1

    for n, row in enumerate(sheet.iter_rows(values_only=True)):
        if not at:
            found = columns(row)
            if all(f in found for f in ESSENTIAL):
                at, header_at = found, n
                missing = [f for f in WANTED if f not in found]
                notes.append(f"headings on row {n + 1}"
                             + (f"; not in this file: {', '.join(missing)}"
                                if missing else ""))
            continue
        if not row:
            continue

        def cell(field: str) -> str:
            i = at.get(field, -1)
            return clean(row[i]) if 0 <= i < len(row) else ""

        # A SUB-ROW BELONGS TO THE DEBTOR ABOVE IT.
        tag = labelled(row)
        if tag is not None:
            if not rows:
                notes.append(f"row {n + 1}: {tag[0]} with no debtor above it")
                continue
            kind, value = tag
            if kind.startswith("address"):
                was = rows[-1]["address"]
                rows[-1]["address"] = f"{was}\n{value}".strip() if was else value
            elif kind.startswith("tel") or kind.startswith("fax"):
                got = phones(value)
                was = rows[-1]["phone"]
                if got and got not in was:
                    rows[-1]["phone"] = f"{was}, {got}".strip(", ") if was else got
            elif kind.startswith("email"):
                rows[-1]["email"] = value[:160]
            continue

        account = cell("account")
        surname = cell("surname")
        if not account or not surname:
            continue
        if surname.lower() in ("surname", "total", "totals", "grand total"):
            continue

        d120 = num(cell("d120"))
        d150 = num(cell("d150"))
        rows.append({
            "row": n + 1,
            "account": account.upper()[:30],
            "surname": surname,
            "initials": cell("initials"),
            "due": num(cell("due")),
            "current": num(cell("current")),
            "d30": num(cell("d30")),
            "d60": num(cell("d60")),
            "d90": num(cell("d90")),
            #: D120 AND D150 FOLD TOGETHER, because `days_older` is where the
            #: schema stops ageing. Nothing is lost that is ever acted on -
            #: a debt over 120 days is chased or written off the same way.
            "older": d120 + d150,
            #: WHAT THE DUE COLUMN SAYS LESS WHAT THE BUCKETS EXPLAIN.
            #: Zero on an account whose ageing adds up, and the whole balance
            #: on the 193 that carry no ageing at all.
            "unaged": 0.0,
            #: What the pharmacy owes THEM, where the Due column is negative.
            "credit": 0.0,
            "limit": num(cell("limit")),
            "paid": cell("paid"),
            "address": "",
            "phone": "",
            "email": "",
        })

    book.close()
    for r in rows:
        explained = r["current"] + r["d30"] + r["d60"] + r["d90"] + r["older"]
        # A NEGATIVE DUE IS A CREDIT, NOT A ZERO.
        #
        # This was `max(0.0, due - explained)`, written to stop an account
        # whose buckets exceed its total from going negative. It also
        # flattened every account IN CREDIT - 17 of them here, 6,597.74, one
        # customer 3,723.10 in credit recorded as owing nothing. That is not
        # a data fault: it is somebody who paid in advance, and it is money
        # the pharmacy owes THEM. Lose it and the first time they spend it
        # the till does not know it is there.
        r["credit"] = round(-r["due"], 2) if r["due"] < -TOLERANCE else 0.0
        r["unaged"] = (0.0 if r["credit"]
                       else max(0.0, round(r["due"] - explained, 2)))
    if header_at < 0:
        notes.append("NO HEADING ROW FOUND - nothing was read")
    return rows, notes


def name_of(row: dict) -> str:
    """What to call this account.

    The initials go after the surname where they are initials and in front of
    it where the cell holds a whole first name - "BANDA | NYASHA" is a person
    called Nyasha Banda and "BAROMA | H" is Baroma, H. Guessing the other way
    round produces "H Baroma", which is nobody's name as they would say it,
    on a statement they are meant to recognise.
    """
    surname = row["surname"].strip()
    initials = row["initials"].strip()
    if not initials:
        return surname[:160]
    bare = initials.replace(".", "").replace(" ", "")
    if len(bare) <= 3 and bare.isalpha() and bare.isupper():
        return f"{surname}, {initials}"[:160]
    return f"{initials} {surname}"[:160]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", required=True)
    parser.add_argument("--pharmacy", type=int, required=True)
    parser.add_argument("--as-at", default="",
                        help="the day the figures were true, YYYY-MM-DD. "
                             "Defaults to the report's own trading period "
                             "where the file name carries one.")
    parser.add_argument("--source", default="",
                        help="where it came from, in the words somebody "
                             "would use arguing about it a year from now")
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)

    path = Path(args.file)
    if not path.is_file():
        parser.error(f"{path} is not a file")

    rows, notes = read(path)
    for note in notes:
        print(f"  {note}")
    if not rows:
        print("Nothing was read, so nothing can be loaded.")
        return 2

    # THE TRADING PERIOD OUT OF THE FILE NAME, which is where it is stated.
    as_at: date
    if args.as_at:
        as_at = date.fromisoformat(args.as_at)
    else:
        got = re.search(r"(20\d{2})(0[1-9]|1[0-2])", path.name)
        if got:
            year, month = int(got.group(1)), int(got.group(2))
            nxt = date(year + (month == 12), (month % 12) + 1, 1)
            as_at = date.fromordinal(nxt.toordinal() - 1)
        else:
            print("  the file name carries no trading period and --as-at was "
                  "not given, so there is no date these figures were true on")
            return 2

    print(f"\n{len(rows):,} debtor(s), figures as at {as_at}")

    # ---- what is actually in it -------------------------------------
    aged = sum(r["current"] + r["d30"] + r["d60"] + r["d90"] + r["older"]
               for r in rows)
    owed = sum(r["due"] for r in rows)
    disagree = [r for r in rows if r["unaged"] > TOLERANCE]
    #: THE GROUP'S OWN BRANCHES, which is most of this money and is not
    #: third-party debt at all. Central Avenue bills the other CareXpress
    #: shops, so a figure quoted to a bank or a buyer has to say which part
    #: of it the group owes itself.
    internal = [r for r in rows
                if "carexpress" in f"{r['surname']} {r['initials']}".lower()]
    with_phone = sum(1 for r in rows if r["phone"])
    with_address = sum(1 for r in rows if r["address"])
    limits = sum(1 for r in rows if r["limit"] > 0)
    dupes = {a for a in (r["account"] for r in rows)
             if [r["account"] for r in rows].count(a) > 1}

    print(f"  {owed:,.2f} owed in all, of which {aged:,.2f} is aged by "
          f"this report's own buckets")
    print(f"  {len(disagree):,} account(s) carry a balance the old system "
          f"could not age; it goes to 'older' and the balance says so")
    if internal:
        inside = sum(r["due"] for r in internal)
        print(f"  {len(internal)} of these are the group's OWN branches, "
              f"{inside:,.2f} of the {owed:,.2f} - Central Avenue billing "
              f"the other CareXpress shops, not third-party debt")
        print(f"  so {owed - inside:,.2f} is owed by "
              f"{len(rows) - len(internal)} outside account(s)")
    if disagree:
        worst = sorted(disagree, key=lambda r: r["unaged"],
                       reverse=True)[:5]
        for r in worst:
            total = r["current"] + r["d30"] + r["d60"] + r["d90"] + r["older"]
            print(f"    {r['account']:<10} {name_of(r)[:26]:<26} "
                  f"due {r['due']:>11,.2f}  aged {total:>10,.2f}  "
                  f"un-aged {r['unaged']:>11,.2f}")
    in_credit = [r for r in rows if r["credit"]]
    if in_credit:
        print(f"  {len(in_credit)} account(s) are IN CREDIT, "
              f"{sum(r['credit'] for r in in_credit):,.2f} the pharmacy owes "
              f"THEM rather than the other way round - recorded as a "
              f"negative current balance, not as nothing owed")
        for r in sorted(in_credit, key=lambda x: x["credit"],
                        reverse=True)[:4]:
            print(f"    {r['account']:<10} {name_of(r)[:26]:<26} "
                  f"{r['credit']:>10,.2f} in hand")
    print(f"  {with_phone:,} with a telephone number, {with_address:,} with "
          f"an address, {limits:,} with a credit limit")
    if dupes:
        print(f"  {len(dupes)} account number(s) appear twice: "
              f"{', '.join(sorted(dupes)[:6])}")

    from app.database import job_session
    from app.models import AccountOpeningBalance, CreditAccount
    from app.tenancy import set_current_pharmacy

    set_current_pharmacy(args.pharmacy)
    made = updated = balanced = 0
    with job_session() as db:
        db.expire_on_commit = False
        have = {c.account_number.upper(): c
                for c in db.query(CreditAccount)
                .filter(CreditAccount.pharmacy_id == args.pharmacy).all()}
        print(f"\n  this tenant already holds {len(have):,} credit "
              f"account(s)")
        if not args.write:
            fresh = sum(1 for r in rows if r["account"] not in have)
            print(f"  {fresh:,} would be opened, {len(rows) - fresh:,} "
                  f"already exist and would have their contact details and "
                  f"credit limit filled in where they are blank")
            print("\nNOTHING WAS WRITTEN. Add --write to do it.")
            return 0

        source = args.source or f"{path.name}, as at {as_at}"
        clashed: list[tuple] = []
        for r in rows:
            account = have.get(r["account"])
            if account is None:
                account = CreditAccount(
                    pharmacy_id=args.pharmacy,
                    name=name_of(r),
                    account_number=r["account"],
                    credit_limit=(r["limit"] or None),
                    contact_phone=r["phone"][:40],
                    contact_email=r["email"][:160],
                    address=r["address"],
                    notes=f"Loaded from {path.name}.",
                    active=True)
                db.add(account)
                db.flush()
                have[r["account"]] = account
                made += 1
            else:
                # FILLED IN WHERE IT IS BLANK, never overwritten. What is on
                # file here may have been corrected since the old system was
                # read, and a load must not undo somebody's correction.
                touched = False
                if not (account.contact_phone or "").strip() and r["phone"]:
                    account.contact_phone = r["phone"][:40]
                    touched = True
                if not (account.address or "").strip() and r["address"]:
                    account.address = r["address"]
                    touched = True
                if not (account.contact_email or "").strip() and r["email"]:
                    account.contact_email = r["email"][:160]
                    touched = True
                if not account.credit_limit and r["limit"] > 0:
                    account.credit_limit = r["limit"]
                    touched = True
                updated += int(touched)

            explained = (r["current"] + r["d30"] + r["d60"] + r["d90"]
                         + r["older"])
            # THE UN-AGED REMAINDER GOES TO `older`, not to `current`.
            #
            # An analysis dated at a month end and loaded weeks later cannot
            # have un-aged balances that are this trading period's, and
            # `older` is the bucket that prompts somebody to chase or write
            # off - which is the right thing to do with a balance whose age
            # the old system has lost. Calling it current would hide it from
            # exactly the person who needs to see it.
            older = r["older"] + r["unaged"]
            total = explained + r["unaged"]
            # AN ACCOUNT IN CREDIT IS RECORDED AS ONE, in `current` and
            # negative, because a credit has no age - nobody chases a credit
            # after 90 days - and `current` is the bucket that means this
            # trading period's position.
            if r["credit"]:
                total = -r["credit"]
                older = 0.0
            elif total <= 0 and r["due"] <= 0:
                continue
            # ONE OPENING BALANCE PER ACCOUNT, FULL STOP.
            #
            # `uq_opening_balance_account` is on `account_id` alone, not on
            # the pair. This matched on `as_at` as well, found nothing for an
            # account that already had a balance on another date, inserted,
            # and took the whole load down with a unique violation - 320
            # accounts rolled back because of 4.
            already = (db.query(AccountOpeningBalance)
                       .filter(AccountOpeningBalance.account_id == account.id)
                       .first())
            if already is not None and (already.source or "") != source:
                # NOT OURS TO OVERWRITE. The balances already on file came
                # in with another branch's load, and an account held at both
                # has ONE row for both - so writing this figure over it
                # would delete that debt and the constraint leaves nowhere to
                # put a second. Reported instead, with both figures.
                clashed.append((account, already, r))
                continue
            note = ""
            if r["credit"]:
                note = (f"IN CREDIT: this report shows {r['credit']:,.2f} "
                        f"held on this account, which the pharmacy owes them "
                        f"rather than the other way round. Row {r['row']} of "
                        f"{path.name}.")
            elif r["unaged"] > TOLERANCE:
                note = (f"{r['due']:,.2f} was due and this report aged only "
                        f"{explained:,.2f} of it, so {r['unaged']:,.2f} is "
                        f"recorded as older than 90 days because its real "
                        f"age is not in the file. Row {r['row']} of "
                        f"{path.name}.")
            if r["paid"]:
                note = (note + " " if note else "") + f"Last payment: {r['paid']}."
            if already is not None:
                already.current = -r["credit"] if r["credit"] else r["current"]
                already.days_30 = 0.0 if r["credit"] else r["d30"]
                already.days_60 = 0.0 if r["credit"] else r["d60"]
                already.days_90 = 0.0 if r["credit"] else r["d90"]
                already.days_older = older
                already.source = source[:120]
                already.note = note
            else:
                db.add(AccountOpeningBalance(
                    pharmacy_id=args.pharmacy,
                    account_id=account.id, as_at=as_at,
                    current=(-r["credit"] if r["credit"] else r["current"]),
                    days_30=(0.0 if r["credit"] else r["d30"]),
                    days_60=(0.0 if r["credit"] else r["d60"]),
                    days_90=(0.0 if r["credit"] else r["d90"]),
                    days_older=older,
                    source=source[:120], note=note))
            balanced += 1
        # job_session DOES NOT COMMIT ON ITS OWN.
        db.commit()

    print(f"\n  {made:,} account(s) opened, {updated:,} filled in, "
          f"{balanced:,} opening balance(s) recorded as at {as_at}")
    if clashed:
        held = sum(r["due"] for _a, _b, r in clashed)
        print(f"\n  {len(clashed)} account(s) ALREADY CARRY A BALANCE from "
              f"another load, and an account has room for only one. "
              f"{held:,.2f} from this report was NOT written, and nothing "
              f"that was there has been changed:")
        for account, was, r in clashed:
            old_total = round((was.current or 0) + (was.days_30 or 0)
                              + (was.days_60 or 0) + (was.days_90 or 0)
                              + (was.days_older or 0), 2)
            print(f"    {account.account_number:<10} "
                  f"{account.name[:26]:<26} on file {old_total:>10,.2f} "
                  f"({was.as_at}, {(was.source or 'no source')[:28]})  "
                  f"this report {r['due']:>10,.2f}")
        print("    these need somebody to decide whether the two are the "
              "same debt or two debts on one account number")
    print(f"  {owed:,.2f} owed in all, {aged:,.2f} of it aged by the "
          f"report and the rest recorded as over 90 days")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
