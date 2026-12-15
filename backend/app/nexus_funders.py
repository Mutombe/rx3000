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

#: WHAT A COUNTER CALLS THE ADMINISTRATOR, which is not quite what NH263's
#: own list calls them. Their names are legal ones - "Alliance Health
#: Administrator", "Bonvie Medical Aid Scheme" - and a dispensary says
#: "Alliance" and "BonVie". This is the one place the two are reconciled.
#:
#:     "I DONT THINK WE EVEN BE SEEING THE USD, ZIG bla bla in the drop
#:      down, we just want to see ALLIANCE, FIRST MUTUAL, etc fullstop,
#:      everything else gets abstracted"
#:
#: EVERY FUND A SOCIETY RUNS SHARES ITS ADMINISTRATOR'S CODE, and that code
#: is what answers a membership enquiry - so the administrator IS the main
#: medical aid, and the currency and the mechanism underneath it are things
#: the aid decides, never a question for a counter holding somebody's card.
MAIN_NAME = {
    "AHA": "Alliance Health",
    "BH": "Budget Health",
    "BONVMA": "BonVie Medical Aid",
    "CHMF": "Cellmed Health",
    "CIMAS": "Cimas Medical Aid",
    "EMAF": "Engineering Medical Aid",
    "EMAS": "Emerald Medical Aid",
    "GHMA": "Generation Health",
    "FHI": "FBC Health",
    "FLIMAS": "Fidelity Life Medical Aid",
    "FMH": "First Mutual Health",
    "UMHMAS": "Ultra-Med Health",
    "MASCA": "MASCA",
    "MHF": "Maisha Health",
    "PSMAS": "PSMAS",
    "QVA": "Quest Vitality",
}


def the_main_medical_aid(funder_code: str) -> str:
    """What a counter should see for one of their administrator codes."""
    code = str(funder_code or "").strip().upper()
    return MAIN_NAME.get(code) or ADMINISTRATORS.get(code, "")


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


def suggest(name: str, currency: str = "", limit: int = 3) -> list[dict]:
    """Their funds whose names most resemble a scheme's, for a human to pick.

    This exists so that a scheme nobody has coded produces a sentence naming
    the two or three codes it is probably one of, rather than "not registered"
    and nothing to go on. It OFFERS and never decides: see the note in `load`
    about why a name is not allowed to make the link by itself.

    Scored on the words the two names share, because the shapes differ in every
    direction - "Cimas Usd Manual" against "Cimas USD", "Fmh Zwl Manual"
    against "First Mutual Health" - and a word in common survives all of it
    where a prefix or an edit distance does not. Currency agreeing is worth a
    word of its own, and disagreeing rules a fund out: their ZWG and USD funds
    settle separately and a pharmacy choosing between them is choosing which
    currency it is paid in.
    """
    def words(text: str) -> set:
        out = set()
        # A COLON HID PSMAS. Their register names that fund "PSMAS: Premier
        # Service Medical Aid Society", so the first word compared was
        # "psmas:" against a scheme plainly called "PSMAS" - no word in
        # common, no candidate, and one of the largest societies in the
        # country read as absent from a register it is in. Punctuation is not
        # part of a name, so it goes before anything is compared.
        cleaned = text or ""
        for mark in "():,;.-/&'\"":
            cleaned = cleaned.replace(mark, " ")
        for part in cleaned.split():
            part = part.strip().lower()
            # "Manual" is how this installation's imported schemes are named
            # and says nothing about which fund they are; the currency words
            # are scored separately below.
            if part in {"manual", "medical", "aid", "society", "health",
                        "fund", "scheme", "the", "and", "usd", "zwl", "zwg",
                        "us", "$"}:
                continue
            if len(part) > 2:
                out.add(part)
        return out

    wanted = words(name)
    cur = (currency or "").strip().upper()
    # Their register writes US dollars as USD and Zimbabwe gold as ZWG; a
    # scheme imported here may say ZWL for the same thing. `currency.tidy_code`
    # is the one place that knows, so this asks it rather than keeping the
    # third copy of the table.
    from .services.currency import tidy_code

    cur = tidy_code(cur)

    scored = []
    for fund_name, fund_currency, funder, submission, fund in FUNDS:
        if cur and fund_currency.upper() != cur:
            continue
        shared = wanted & words(fund_name)
        if not shared:
            continue
        score = len(shared) + (1 if cur and fund_currency.upper() == cur else 0)
        # The plainest name wins a tie. All three of their Cimas USD funds
        # share the word "cimas", but "Cimas USD" carries nothing else while
        # "Cimas Tongaat Hulett" names one employer's group - so the extra
        # words are what makes it the less likely answer for a scheme that
        # named no employer.
        spare = len(words(fund_name) - shared)
        scored.append(((score, -spare), {
            "name": fund_name, "currency": fund_currency,
            "submission_code": submission, "fund_code": fund,
            "administrator": ADMINISTRATORS.get(funder, "")}))
    scored.sort(key=lambda pair: (-pair[0][0], -pair[0][1], pair[1]["name"]))
    return [item for _, item in scored[:limit]]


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
    from .models import Funder, MedicalAid

    held = {f.funder_id: f for f in db.query(Funder).all()}

    # A SCHEME IS LINKED BY ITS CODE AND NEVER BY ITS NAME.
    #
    # `claim_switch.route` finds the fund by `Funder.medical_aid_id`, so a
    # register row that is not linked to the scheme a patient is actually on
    # routes nothing - which is how this installation came to hold NH263's
    # whole register and still answer "not registered with a claims switch" for
    # every patient in the shop.
    #
    # The link is made where a scheme's own code IS one of their codes, and not
    # otherwise. The temptation is to match on the name, because the names very
    # nearly line up: a scheme called "Cimas Usd Manual" is obviously their
    # "Cimas USD". But "obviously" is doing real work in that sentence, and the
    # cost of being wrong is not a blank screen - it is a claim filed with the
    # wrong fund, in the wrong currency, settled to the wrong account and
    # discovered a month later on a remittance. A scheme nobody has coded stays
    # unrouted, and `route` says which code to put on it.
    with_code = {}
    for scheme in db.query(MedicalAid).all():
        code = (scheme.scheme_code or "").strip().upper()
        if code:
            with_code.setdefault(code, []).append(scheme)

    added = updated = linked = 0
    # Scheme rows whose own label contradicts the fund they are linked to.
    # Not a refusal - see below.
    contradicted: list[str] = []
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
        # THE NAME IS REFRESHED TOO, AND IT WAS NOT.
        #
        # Only the codes were, so a row created once kept whatever name it
        # was created with for ever - and on 17 November 2026 fifty-seven of
        # these rows were renamed on the live estate into "one readable
        # style", which meant appending "(USD)" and "(ZWG)" to names that
        # already said it, or did not need to. Reported from the counter:
        #
        #     "could you have not named some funders correctly, like in terms
        #     of their literal display name, we dont want to mislead the
        #     pharmacists"
        #
        # Right, and one of those renames was plainly wrong rather than
        # merely noisy: their "Health4U" became "Bonvie Health4U (ZWG)",
        # which is a fund a pharmacist cannot find in their own register
        # under H.
        #
        # So the register is the authority for the name as it is for the
        # codes. All 61 of their names are distinct, so nothing becomes
        # ambiguous by dropping a suffix we added; the currency is a column
        # of its own and the screens that need it read it from there.
        row.name = name
        # The codes are refreshed either way: a corrected code in a reissued
        # register is the one thing a reload exists to deliver.
        row.switch_funder_code = funder_code
        row.switch_submission_code = submission
        row.switch_fund_code = fund

        # THE CURRENCY IS THE REGISTER'S TOO, AND IT WAS THE ONE FIELD LEFT OUT.
        #
        # `if not row.currency_code` meant a row that already carried a
        # currency kept it for ever, and `Funder.currency_code` defaults to
        # "USD" in the model - so any row that existed before it was pointed
        # at one of their funds holds US dollars whatever fund it became.
        # `seed.py` creates eight such rows.
        #
        # AND THIS COLUMN DECIDES MONEY. `currency.for_a_patient` reads it,
        # not the register, so a row the register contradicts prices every
        # claim on that scheme in the wrong currency - silently, and no
        # reload corrects it, because the reload was the thing not correcting
        # it. Measured on the live estate on 15 December 2026: 68 rows carry
        # a fund code the register publishes and 0 of them disagree. That is
        # a fact that happens to be true, and this is what makes it stay
        # true. On today's data this line changes nothing, which is the
        # point.
        row.currency_code = currency

        # Their submission code first, then their fund code: the submission
        # code is what their member lookup and their documents API ask for, so
        # it is the one a pharmacy is most likely to have been given and typed
        # in. A scheme already pointed at another fund is left alone - that is
        # somebody's decision, and a reload does not overrule it.
        for candidate in (submission, fund):
            schemes = with_code.get(candidate.strip().upper()) or []
            if len(schemes) != 1:
                continue
            scheme = schemes[0]
            if row.medical_aid_id == scheme.id:
                break
            if row.medical_aid_id:
                break
            row.medical_aid_id = scheme.id
            linked += 1

            # A LABEL THAT CONTRADICTS THE FUND IS REPORTED, NEVER OBEYED AND
            # NEVER A REFUSAL.
            #
            # `MedicalAid.currency_code` is a label beside the fund, and the
            # fund decides the money - `currency.for_a_patient` says so and
            # `claim_switch.decide` matches on `Funder.currency_code`. So a
            # row labelled ZWG linked to a US dollar fund is not a claim in
            # the wrong money: it is a screen telling a dispenser something
            # the claim does not do.
            #
            # It is not refused here. Refusing the link holds every claim on
            # that scheme over a label, which is a wall where a sentence
            # would do - see `a-hold-is-a-prediction-not-a-rule`. And the
            # label is not nothing either: `_administrator` passes it to
            # `suggest`, which filters the candidate funds BY CURRENCY, so a
            # stale label narrows the fund walk to the wrong half of an
            # administrator's register.
            #
            # Measured on the live estate on 15 December 2026: 64 of 68
            # linked rows agree with their label, 0 disagree, and 4 carry no
            # label at all. Nothing was enforcing that. This is what notices
            # when it stops being true.
            ours = (scheme.currency_code or "").strip().upper()
            if ours == "ZWL" or ours == "ZIG":
                ours = "ZWG"
            if ours and ours != (currency or "").strip().upper():
                contradicted.append(
                    f"{scheme.name} is labelled {ours} and is linked to "
                    f"{name} ({fund}), which settles in {currency}. The fund "
                    f"decides the money, so claims on this scheme go in "
                    f"{currency}; the label is what is wrong.")
            break

    db.commit()
    return {"added": added, "already held": updated, "schemes linked": linked,
            "register": PUBLISHED, "labels contradicted": contradicted}
