"""Dispense a script for a scheme patient, then settle it at the till.

The two screens are one workflow and they were only half joined. Dispensing
raised a pending sale and nothing else: no claim, one gross figure, and no way
to tell the patient what they owed. At the till, a payment split between the
scheme and cash recorded the scheme's share as collected and never billed
anybody for it.

This walks the whole thing and checks the money at each step, because every
fault in it is a fault you cannot see on a screen — the sale looks paid either
way.

    python qa/dispense-to-till.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

BASE = os.environ.get("RX5000_API", "http://127.0.0.1:8192")
failures: list[str] = []


def call(path: str, token: str = "", data: dict | None = None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if token else {})},
        method="POST" if data is not None else "GET")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()[:200]
        raise SystemExit(f"{path} -> {exc.code}: {detail}")


def check(label: str, got, want, tol=0.005):
    ok = abs(float(got) - float(want)) <= tol
    print(f"{'ok  ' if ok else 'FAIL'} {label}: {got} (expected {want})")
    if not ok:
        failures.append(label)


token = call("/api/auth/login", data={"username": "admin", "password": "admin123"})["access_token"]

# A script that is genuinely still waiting, for a patient on a scheme.
#
# Taken from the worklist rather than by guessing at the prescription list: the
# worklist is the definition of "captured and not yet dispensed", and picking a
# script that has already gone out only produces "no repeats remaining".
queue = call("/api/dispensary/worklist", token)["queue"]
patients = {p["id"]: p for p in call("/api/patients?limit=400", token)}

# EVERY CANDIDATE, NOT THE FIRST ONE.
#
# This took the first script on the worklist belonging to a scheme patient and
# dispensed it. Plenty of scripts cannot be dispensed for reasons that have
# nothing to do with what is being checked here - a PP10 with no repeats left,
# a line out of stock - and the run died on the refusal as though the money
# path were broken. Worse, each successful run uses a script up, so the guard
# worked until it had eaten all the easy ones and then failed every time.
candidates = []
for row in queue:
    person = patients.get(row.get("patient_id"))
    if not person or not person.get("medical_aid_id"):
        continue
    candidate = call(f"/api/prescriptions/{row['prescription_id']}", token)
    pending = [i for i in candidate.get("items", []) if i["id"] == row["item_id"]]
    if pending:
        candidates.append((candidate, person, pending))
if not candidates:
    raise SystemExit("nothing on the worklist belongs to a patient on a scheme")

sale = script = scheme_patient = None
refusals = []
for candidate, person, pending in candidates:
    try:
        sale = call(f"/api/prescriptions/{candidate['id']}/dispense", token, data={
            "item_ids": [i["id"] for i in pending],
            "supply": {},
            "id_verified": True, "script_sighted": True,
            "prescriber_verified": True,
            "id_number_seen": "", "pharmacist_initial": "QA",
            "compliance_notes": "",
        })
    except SystemExit as exc:
        refusals.append(f"{candidate['rx_number']}: {exc}")
        continue
    script, scheme_patient, wanted = candidate, person, pending
    break

if sale is None:
    print(f"no script on the worklist could be dispensed ({len(refusals)} tried):")
    for line in refusals[:5]:
        print(f"  · {line[:140]}")
    raise SystemExit(1)

print(f"patient {scheme_patient['id']} on scheme {scheme_patient['medical_aid_id']}, "
      f"script {script['rx_number']}\n")
print(f"dispensed as {sale['sale_number']}, total {sale['total']}, status {sale['status']}")

claim = sale.get("claim")
if not claim:
    failures.append("dispensing raised no claim for a scheme patient")
    print("FAIL dispensing raised no claim, so nobody can tell the patient what they owe")
    raise SystemExit(1)

print(f"     claim {claim['claim_number']}: scheme {claim['amount_approved']}, "
      f"patient {claim['patient_liable']}, status {claim['status']}")
check("scheme + patient equals the sale",
      round(claim["amount_approved"] + claim["patient_liable"], 2), sale["total"])

owed = claim["patient_liable"]

# ---- the till cannot bill the scheme --------------------------------------
#
# It used to be asked to, by this script and by the screen: a split whose first
# line was a tender called "medical aid" for the amount the funder had already
# accepted. Nobody hands that money over at a counter. It existed because the
# amount due was the sale's whole total, so the arithmetic would not close
# without it - the books were balanced by writing down something that had not
# happened, and the same door let a till raise a claim of its own.
refused = None
try:
    call(f"/api/pos/sales/{sale['id']}/pay", token, data={
        "payment_method": "split",
        "amount_tendered": 0,
        "tenders": [
            {"method": "medical_aid", "currency_code": "USD",
             "amount": claim["amount_approved"]},
            {"method": "cash", "currency_code": "USD", "amount": owed},
        ],
    })
except SystemExit as exc:
    refused = str(exc)
if refused and "cannot be raised at the till" in refused:
    print("ok   a scheme tender at the till is refused, and says where to claim")
else:
    failures.append("the till accepted a medical aid tender")
    print("FAIL the till billed a scheme")

# ---- settle at the till, for the patient's share and nothing else ---------
paid = call(f"/api/pos/sales/{sale['id']}/pay", token, data={
    "payment_method": "cash",
    "amount_tendered": owed,
})
print(f"\nsettled: method {paid['payment_method']}, status {paid['status']}")
# THE WHOLE POINT. The patient paid their share and the sale is done: what the
# scheme took is not the till's to collect and never was. `check` compares
# numbers, so the status is asserted here in words.
if paid["status"] == "paid":
    print("ok   the sale is settled by the patient's share alone")
else:
    failures.append(f"a settled sale is {paid['status']}, not paid")
    print(f"FAIL the patient paid their share and the sale is {paid['status']}")
check("and the till took exactly that share",
      round(float(paid.get("amount_tendered") or 0), 2), owed)

# The claim raised at dispensing must not have been raised a second time here.
claims = [c for c in call("/api/claims/deferred", token) if c["sale_id"] == sale["id"]]
after = paid.get("claim")
print(f"     claim on the settled sale: "
      f"{after['claim_number'] if after else 'none'}")
if after and after["claim_number"] != claim["claim_number"]:
    failures.append("the scheme was billed twice for one dispensing")
    print("FAIL a second claim was raised at the till")
elif after:
    print("ok   the same claim, not a second one")

print()
if failures:
    print(f"{len(failures)} FAILURE(S):")
    for f in failures:
        print(f"  · {f}")
    sys.exit(1)
print("dispensing bills the scheme, and the till collects the patient's share")
