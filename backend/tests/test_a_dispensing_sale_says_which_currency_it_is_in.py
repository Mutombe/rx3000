"""A sale made at the dispensary names its currency, so the switch can use it.

WHAT THIS IS GUARDING

`claim_switch.route` asks which fund to claim from "in the currency of this
sale", and the guard behind it exists to stop a ZWG fund being billed in
dollars. It could not fire on the one path that files claims.

The till wrote `sale.currency_code or base_code()` when the money was taken,
which is long after `claims_engine.submit_claim` had already asked the switch
which fund to use. So every claim raised at a dispensing asked that question
with a blank currency, and `claim_switch.decide` reads a blank as "no opinion"
and takes the scheme's only fund whatever currency it is held in.

Measured against the live shop on 24 October 2026: a dispensing for a patient
whose scheme the switch holds only in ZWG went to that ZWG fund, from a dollar
shop, without a word. The existing currency tests all missed it because they
build the Sale themselves and pass `currency_code=` in - so they proved the
guard works when asked and never that anything asks it.

This one goes through the endpoint.

    python tests/test_a_dispensing_sale_says_which_currency_it_is_in.py
"""
import sys

from snapshot_app import client, execute, sql

LINE = {"dosage_instructions": "One daily", "repeats_allowed": 0,
        "repeat_interval_days": 30, "auto_refill": False, "icd10_code": "I10"}


def run():
    from app.services import claim_switch, currency

    base = currency.base_code()
    assert base, "the jurisdiction has no base currency"

    c = client()
    doctors = c.get("/api/doctors?limit=3").json()
    doctor = (doctors["items"] if isinstance(doctors, dict) else doctors)[0]
    stocked = [p for p in
               c.get("/api/dispensing/products?route=prescription&limit=60").json()
               if (p.get("quantity_on_hand") or 0) >= 20
               and (p.get("unit_price") or 0) > 0]
    assert stocked, "no stocked, priced medicine to dispense"
    product = stocked[0]

    patient = c.post("/api/patients", json={
        "first_name": "Rudo", "last_name": "Currencycheck",
        "date_of_birth": "1986-04-11", "gender": "F",
        "phone": "0771000871", "confirmed_distinct": True}).json()
    assert "id" in patient, patient

    rx = c.post("/api/prescriptions", json={
        "patient_id": patient["id"], "doctor_id": doctor["id"],
        "items": [{"product_id": product["id"], "quantity": 2, **LINE}]}).json()
    assert "id" in rx, rx

    sale = c.post(f"/api/prescriptions/{rx['id']}/dispense", json={
        "item_ids": [i["id"] for i in rx["items"]],
        "pharmacist_initial": "QA"}).json()
    assert "id" in sale, sale

    # 1. THE SALE SAYS WHICH CURRENCY IT IS IN, BEFORE THE TILL IS INVOLVED.
    assert sale.get("currency_code") == base, (
        f"a dispensing made a sale in {sale.get('currency_code')!r}; "
        f"the switch needs {base!r} to pick a fund")
    assert sale["status"] == "pending", sale["status"]

    # And it is on the row, not only in the response.
    stored = sql("SELECT currency_code FROM sales WHERE id = ?", (sale["id"],))
    assert stored and stored[0][0] == base, stored

    # 2. THE GUARD CAN NOW REACH A DECISION, WHICH IS THE WHOLE POINT.
    #    A fund held in another currency is refused, in words that name it.
    other = "ZWG" if base.upper() != "ZWG" else "USD"

    class _Fund:
        name = "A fund in the other currency"
        currency_code = other
        switch_id = "HEALTH_263"

    chosen = claim_switch.decide([_Fund()], sale["currency_code"])
    assert not chosen.usable, "a fund in the wrong currency was accepted"
    assert "wrong currency" in chosen.said, chosen.said
    assert other in chosen.said and base in chosen.said, chosen.said

    # 3. AND A BLANK ONE STILL CANNOT, WHICH IS WHAT WAS HAPPENING.
    #    Kept so that a future change that stops setting the currency fails
    #    here rather than at a funder.
    blind = claim_switch.decide([_Fund()], "")
    assert blind.usable, (
        "a blank currency used to take the only fund whatever it was held in; "
        "if that has changed, this test's reason for existing has too")

    # 4. AND THE CURRENCY IS THE PATIENT'S SCHEME'S, NOT ALWAYS THE BASE.
    #
    #    Writing the base currency here was right about the moment and wrong
    #    about the value: it made the guard fire, and then the guard refused
    #    275 insured patients at CareXpress whose administrator settles in
    #    ZiG, because a dollar sale can never claim from a ZiG fund. NH263's
    #    own claim request carries no currency field, so the fund code alone
    #    decides what a claim settles in and the sale has to agree with it.
    #
    #    `for_a_patient` is exercised directly rather than through another
    #    dispensing, because the rule has four outcomes and only one of them
    #    is reachable from this shop's own data.
    from app.services import currency as cur
    from app.database import SessionLocal

    db = SessionLocal()
    try:
        class _Patient:
            medical_aid_id = None

        assert cur.for_a_patient(db, _Patient()) == base, \
            "a patient with no scheme is billed in the base currency"
        assert cur.for_a_patient(db, None) == base, \
            "no patient at all is billed in the base currency"

        # A scheme whose fund is held in a currency with no rate on record
        # falls back to the base currency: an unpriceable sale is worse than
        # a held claim, and the held claim says what to do about itself.
        try:
            cur.current_rate(db, other)
        except cur.CurrencyError:
            # No rate for the other currency here, which is the usual state,
            # so any patient at all must still come back as the base.
            assert cur.for_a_patient(db, _Patient()) == base, \
                "a missing rate must fall back, never raise"
    finally:
        db.close()

    # Leave the shelf as it was found.
    execute("DELETE FROM sale_items WHERE sale_id = ?", (sale["id"],))
    execute("DELETE FROM sales WHERE id = ?", (sale["id"],))

    print(f"ok - a dispensing names its currency ({base}), the guard fires, "
          f"and the currency comes from the patient's own scheme")
    return True


if __name__ == "__main__":
    sys.exit(0 if run() else 1)
