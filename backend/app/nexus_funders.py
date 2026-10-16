"""The funds NH263 Nexus will accept a claim for, as they publish them.

Transcribed from "NX FUNDER LIST AUG 2026", which is the register NH263 issues
to vendors: sixty-one funds under sixteen administrators, thirty-three of them
in US dollars and twenty-eight in ZiG. Checked back against their spreadsheet
row by row rather than read over, because a mistyped code is a rejection
somebody has to trace from the other end.

WHY THIS IS A FILE AND NOT A TABLE SOMEBODY FILLS IN

A claim carries the fund's code, not its name, and a claim sent with the wrong
code is adjudicated against the wrong fund or refused outright. Asking a
pharmacy to type sixty-one codes correctly is asking for a fortnight of
rejections that nobody can explain, so the codes ship with the product and a
pharmacy only has to say which funds it deals with.

WHY THE SAME SCHEME APPEARS TWICE

Because it is two funds. Cimas USD and Cimas MAIN have different codes, claim
separately and settle separately, and a pharmacy holds a different balance with
each. Treating them as one scheme with a currency attribute is what makes a
reconciliation impossible to finish.

WHEN THEIR LIST CHANGES

It is reissued, and the heading carries a month: this is the August 2026 one,
and the sheet inside it still says June. Funds are added, administrators merge,
and a code does not change its meaning when it moves. `load()` therefore
updates what it matches and adds what is new, and never deletes: a fund that
has gone from their list is still on unsettled claims here, and the codes on
those claims have to keep resolving.

THREE CODES, AND WHICH ONE GOES WHERE

`fund` is what a claim carries as its destinationCode. `funder` is the
administrator, shared across its funds. `submission` is the route, which the
member lookup and the documents API ask for. The specification uses the words
"funderCode" and "fundCode" in places where only one of them is accepted, so
all three are kept and named for what they are.
"""
from __future__ import annotations

#: (name, currency, funder code, submission code, fund code)
#:
#: Verbatim from their register, including the capitalisation: these strings go
#: on the wire and tidying them is how a code stops matching.
FUNDS: tuple[tuple[str, str, str, str, str], ...] = (
    # Alliance Health Administrator
    ("Alliance Health Options, Multimed, Select (USD)", "USD", "AHA", "ALHUZWA", "ALHUZW"),
    ("Alliance Health Options, Multimed, Select ZWG", "ZWG", "AHA", "ALHMZWA", "ALHMZW"),
    ("Northern, Northern Alliance (USD)", "USD", "AHA", "NMAUZWA", "NMAUZW"),
    ("Northern, Northern Alliance ZWG", "ZWG", "AHA", "NMASZWA", "NMASZW"),
    # Budget Health
    ("Budget Health Medical Aid Society", "USD", "BH", "BDGHZWA", "BDGHZW"),
    # Bonvie Medical Aid Scheme
    ("BonVie Medical Aid Scheme", "ZWG", "BONVMA", "BONVZWA", "BONVZW"),
    ("Bonvie Providence Fund", "ZWG", "BONVMA", "PROVZWA", "PROVZW"),
    ("BonVie MCZ Fund USD", "USD", "BONVMA", "CMCFZWA", "CMCFZW"),
    ("BonVie Nyaradzo Fund USD", "USD", "BONVMA", "NYARZWA", "NYARZW"),
    ("BonVie Platinum USD", "USD", "BONVMA", "BPLUZWA", "BPLUZW"),
    ("BonVie Midlands State-Uni Fund USD", "USD", "BONVMA", "BARTZWA", "BARTZW"),
    ("Bonvie Universities", "ZWG", "BONVMA", "BUNIZWA", "BUNIZW"),
    ("Health4U", "ZWG", "BONVMA", "BH4UZWA", "BH4UZW"),
    # Cellmed Health Medical Fund
    ("Cellmed Conventional", "ZWG", "CHMF", "CLMDZWA", "CLMDZW"),
    ("Cellmed CMED", "ZWG", "CHMF", "CMEDZWA", "CMEDZW"),
    ("Cellmed Premium USD", "USD", "CHMF", "CMPUZWA", "CMPUZW"),
    ("Cellmed Zimplats USD", "USD", "CHMF", "CLZUZWA", "CLZUZW"),
    ("Cellmed Zesa Group", "ZWG", "CHMF", "CZGMZWA", "CZGMZW"),
    ("Cellmed Diaspora Plan", "USD", "CHMF", "CLDPZWA", "CLDPZW"),
    # Cimas Medical Aid Society
    ("Cimas USD", "USD", "CIMAS", "CIMUZWA", "CIMUZW"),
    ("Cimas MAIN", "ZWG", "CIMAS", "CIMSZWA", "CIMSZW"),
    ("Cimas Healthguard International Limited", "USD", "CIMAS", "CHINZWA", "CHINZW"),
    ("Cimas Tongaat Hulett", "USD", "CIMAS", "CTHUZWA", "CTHUZW"),
    # Engineering Medical Aid Fund
    ("Engineering Medical Aid Fund (ZWG)", "ZWG", "EMAF", "EMAFZWA", "EMAFZW"),
    ("Engineering Medical Aid Fund (USD)", "USD", "EMAF", "EMAUZWA", "EMAUZW"),
    # Emerald Medical Aid Society
    ("Emerald Medical Aid Society", "USD", "EMAS", "EMRDZWA", "EMRDZW"),
    # Generation Health Medical Aid
    ("Generation Health", "ZWG", "GHMA", "GNHLZWA", "GNHLZW"),
    ("Generation Health USD", "USD", "GHMA", "GENHZWA", "GENHZW"),
    ("Generation Health Family", "USD", "GHMA", "GFAMZWA", "GFAMZW"),
    ("Generation Health Fund", "USD", "GHMA", "GSTDZWA", "GSTDZW"),
    ("Generation Health Lite", "USD", "GHMA", "GLITZWA", "GLITZW"),
    ("Generation Health SME", "USD", "GHMA", "GSMEZWA", "GSMEZW"),
    ("Generation Health 5Plus", "USD", "GHMA", "GFPLZWA", "GFPLZW"),
    # FBC Health Insurance
    ("FBC Health Insurance USD", "USD", "FHI", "FBCUZWA", "FBCUZW"),
    ("FBC Holdings Self - Managed Fund - USD", "USD", "FHI", "FBCMZWA", "FBCMZW"),
    # Fidelity Life Medical Aid Society
    ("FLIMAS - Fidelity Life Medical Aid Society", "ZWG", "FLIMAS", "FLMSZWA", "FLMSZW"),
    ("FLIMAS Managed Fund", "USD", "FLIMAS", "FMFUZWA", "FMFUZW"),
    ("FLIMAS USD", "USD", "FLIMAS", "FLMUZWA", "FLMUZW"),
    # First Mutual Health
    ("First Mutual Health", "ZWG", "FMH", "FMHZWA", "FMHZW"),
    ("FMH Chitungwiza Council", "ZWG", "FMH", "FCHIZWA", "FCHIZW"),
    ("FMH Gold Indexed Insurer", "ZWG", "FMH", "FMGIZWA", "FMGIZW"),
    ("FMH Gold USD", "USD", "FMH", "FMGUZWA", "FMGUZW"),
    ("FMH MSU Staff", "ZWG", "FMH", "FMSFZWA", "FMSFZW"),
    ("FMH MSU Student", "USD", "FMH", "FMSSZWA", "FMSSZW"),
    ("FMH MSUAS Staff", "ZWG", "FMH", "FMSAZWA", "FMSAZW"),
    ("FMH Micromed", "ZWG", "FMH", "FMICZWA", "FMICZW"),
    ("FMH Nust Staff", "ZWG", "FMH", "FNUSZWA", "FNUSZW"),
    ("FMH UZ Staff and Students", "ZWG", "FMH", "FUZSZWA", "FUZSZW"),
    ("FMH ZAOGA", "USD", "FMH", "FZAOZWA", "FZAOZW"),
    ("FMH ZINWA", "ZWG", "FMH", "FZINZWA", "FZINZW"),
    ("FMH ZOU Staff", "ZWG", "FMH", "FZOUZWA", "FZOUZW"),
    # Ultra-Med Health Medical aid Society
    ("Ultra-Med Health Medical aid Society", "USD", "UMHMAS", "ULTMZWA", "ULTMZW"),
    # Medical Aid Society of Central Africa
    ("MASCA USD", "USD", "MASCA", "MSCUZWA", "MSCUZW"),
    ("MASCA", "ZWG", "MASCA", "MSCAZWA", "MSCAZW"),
    # Maisha Health Fund
    ("Ecosure Health Fund FUND", "ZWG", "MHF", "MSHFZWA", "MSHFZW"),
    ("Ecosure Health Fund MAIN", "ZWG", "MHF", "MSHMZWA", "MSHMZW"),
    ("Ecosure Health Fund USD Pure", "USD", "MHF", "MHFPZWA", "MHFPZW"),
    ("Ecosure Health Fund USD Funds", "USD", "MHF", "MHFUZWA", "MHFUZW"),
    ("Ecosure Health Fund Indexed", "ZWG", "MHF", "MHFIZWA", "MHFIZW"),
    # PSMAS
    ("PSMAS: Premier Service Medical Aid Society", "ZWG", "PSMAS", "PSMAZWA", "PSMAZW"),
    # Quest Vitality
    ("QUEST VITALITY", "USD", "QVA", "QUESZWA", "QUESZW"),
)

#: The administrators, by their funder code, as their register names them.
#: Kept because a pharmacy thinks in administrators ("we claim with Cimas")
#: while a claim is sent to a fund.
ADMINISTRATORS = {
    "AHA": "Alliance Health Administrator",
    "BH": "Budget Health",
    "BONVMA": "Bonvie Medical Aid Scheme",
    "CHMF": "Cellmed Health Medical Fund",
    "CIMAS": "Cimas Medical Aid Society",
    "EMAF": "Engineering Medical Aid Fund",
    "EMAS": "Emerald Medical Aid Society",
    "GHMA": "Generation Health Medical Aid",
    "FHI": "FBC Health Insurance",
    "FLIMAS": "Fidelity Life Medical Aid Society",
    "FMH": "First Mutual Health",
    "UMHMAS": "Ultra-Med Health Medical aid Society",
    "MASCA": "Medical Aid Society of Central Africa",
    "MHF": "Maisha Health Fund",
    "PSMAS": "Premier Service Medical Aid Society",
    "QVA": "Quest Vitality",
}

#: Where the register came from, so a stale one can be recognised as stale.
PUBLISHED = "NX FUNDER LIST AUG 2026"


def funder_id(fund_code: str) -> str:
    """Our own identifier for one of their funds.

    Built from their fund code rather than from the name: a name is retyped and
    recapitalised between one issue of the register and the next, and the code
    is the thing that does not move.
    """
    return f"NX_{(fund_code or '').strip().upper()}"


def by_fund_code(code: str) -> dict | None:
    """One fund, looked up by the code a claim carries."""
    wanted = (code or "").strip().upper()
    for name, currency, funder, submission, fund in FUNDS:
        if fund.upper() == wanted:
            return {"name": name, "currency": currency, "funder_code": funder,
                    "submission_code": submission, "fund_code": fund,
                    "administrator": ADMINISTRATORS.get(funder, "")}
    return None


def load(db, *, switch_id: str = "HEALTH_263") -> dict:
    """Put their register into the funders table, and keep it there.

    Updates what it finds and adds what is new. Deletes nothing, for the reason
    in the note above. A fund somebody has switched off stays off: that is a
    decision about this pharmacy, and a reload of their register must not
    quietly reverse it.

    NEW FUNDS ARRIVE SWITCHED ON. This table is the routing table, not the list
    of schemes a dispenser picks from, and a row being present only means a
    claim for that fund knows where to go. Defaulting them off would mean the
    first patient to walk in on Quest Vitality gets "that funder is not
    registered", which is true of nothing a pharmacy did and fixable only by
    somebody who knows this table exists.
    """
    from .models import Funder

    held = {f.funder_id: f for f in db.query(Funder).all()}
    added = updated = 0
    for name, currency, funder_code, submission, fund in FUNDS:
        key = funder_id(fund)
        row = held.get(key)
        if row is None:
            row = Funder(funder_id=key, name=name, switch_id=switch_id,
                         currency_code=currency, active=True)
            db.add(row)
            added += 1
        else:
            updated += 1
        # The codes are refreshed either way: a corrected code in a reissued
        # register is the one thing a reload exists to deliver.
        row.switch_funder_code = funder_code
        row.switch_submission_code = submission
        row.switch_fund_code = fund
        if not row.currency_code:
            row.currency_code = currency
    db.commit()
    return {"added": added, "already held": updated, "register": PUBLISHED}
