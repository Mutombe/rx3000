"""Lightweight SQLite schema migration.

`Base.metadata.create_all` creates new tables but never alters existing ones.
This adds any missing columns on tables that predate a feature, so upgrading
an existing database file never requires deleting it.
"""
import logging

import re
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine

log = logging.getLogger("rx5000.migrate")

# table -> column -> DDL type (must be nullable / have a default for ALTER TABLE)
ADDED_COLUMNS: dict[str, dict[str, str]] = {
    # A NOTIFICATION CAN NOW BE FINISHED, not merely read. `NotificationSeen`
    # is per person and answers "did you look"; these answer "was it done",
    # which is one fact about the world and clears the bell for everybody.
    # Nullable, and null means outstanding - every row that exists today was
    # written before the distinction and is correctly still open.
    "notifications": {
        "settled_at": "DATETIME",
        "settled_by_id": "INTEGER",
        "settled_said": "VARCHAR(200)",
    },
    # A delivery can now be booked in with no purchase order behind it, and
    # the figure it is checked against is the supplier's own invoice total.
    # Nullable: a delivery note without an invoice is ordinary trade, and a
    # zero would read as an invoice for nothing rather than for nothing yet.
    "goods_receipts": {
        "invoice_total": "FLOAT",
    },
    # A QUOTATION SHIPPED BEFORE THESE TWO WERE ON IT. The table is created by
    # create_all, so a fresh database gets them with everything else - but
    # production already has a `quotations` table from the release that
    # introduced it, and a table that exists is never rebuilt.
    #
    # `subject` is what the quotation is for, in a few words, because a
    # procurement office files by subject. `tax_percent` is nullable rather
    # than defaulted to a rate: most medicines here are zero-rated, so a
    # default would print VAT on quotations that should carry none.
    "quotations": {
        "subject": "VARCHAR(160) DEFAULT ''",
        "tax_percent": "FLOAT",
        # A deposit already taken, and how it was taken. See the note on
        # `Quotation.amount_paid`: the document has to be able to say "you
        # have paid this much and this is what is left".
        "amount_paid": "FLOAT DEFAULT 0",
        "paid_note": "VARCHAR(120) DEFAULT ''",
    },
    # WHETHER A QUOTED LINE IS PACKS OR SINGLE UNITS. See
    # `QuotationItem.sold_as`: it decides which of the two catalogue prices
    # was copied onto the line, and they differ by the pack size. Defaulted
    # to 'pack' because that is what every line written before this column
    # existed meant - the old code had no other option.
    "quotation_items": {
        "sold_as": "VARCHAR(8) DEFAULT 'pack'",
    },
    # Where a shorthand code is read two ways, said beside the code.
    "dosage_abbreviations": {
        "caution": "VARCHAR(200) DEFAULT ''",
    },
    # A COMPOUND IS PRESCRIBED AS A STRENGTH, NOT AS A WEIGHT. "Hydrocortisone
    # 1% cream, make 50g" is what is written and 0.5g is what somebody works
    # out from it. A formula holding only the 0.5 can be made up at fifty grams
    # and at no other size, because the percentage it came from was thrown
    # away. Nullable throughout: every preparation already on file predates
    # these, and a basis in particular has to be answered deliberately rather
    # than defaulted into a wrong one — one per cent is 1g in 100g of a cream
    # and 1g in 100ml of a solution.
    "mixtures": {
        "basis": "VARCHAR(8)",
        # Where the preparation goes, which decides whether it has to be
        # sterile. A different question from what it is: the same solution is
        # a bench job for the mouth and a licensed-unit job for the eye.
        "route": "VARCHAR(20)",
    },
    "mixture_ingredients": {
        "percent": "FLOAT",
        "qs": "BOOLEAN DEFAULT 0",
        "calculated_quantity": "FLOAT",
    },
    # Authority in a pharmacy is bounded, and the bound is the point.
    "user_permissions": {
        "limit_value": "FLOAT DEFAULT 0",
        "daily_limit": "FLOAT DEFAULT 0",
        "escalates": "BOOLEAN DEFAULT 1",
        "dual_approval": "BOOLEAN DEFAULT 0",
        "hours": "VARCHAR(20) DEFAULT ''",
        "days": "VARCHAR(7) DEFAULT ''",
    },
    # Which tenants are demonstrations rather than pharmacies.
    "pharmacies": {
        "is_demo": "BOOLEAN DEFAULT 0",
        # WHAT MAKES A SLIP A TAX INVOICE. Read off a real CareXpress till
        # slip rather than a specification: it prints the shop's VAT number
        # under the address and the customer's TIN under that. Ours printed
        # neither, and there was nowhere to put them.
        "vat_number": "VARCHAR(30) DEFAULT ''",
        "tin": "VARCHAR(30) DEFAULT ''",
        # When this shop stopped rehearsing. DELIBERATELY NO DEFAULT: NULL
        # means nobody has said, which `going_live` reads as "all of it is
        # real" - the only answer that leaves every pharmacy already on this
        # system exactly as it was the day before this column appeared.
        "went_live_at": "DATETIME",
    },
    # A branch head office can stop dead, and where it sits on a map.
    "branches": {
        "frozen": "BOOLEAN DEFAULT 0",
        "frozen_at": "DATETIME",
        "frozen_by_id": "INTEGER",
        "frozen_reason": "VARCHAR(300) DEFAULT ''",
        "latitude": "FLOAT",
        "longitude": "FLOAT",
        # The number a funder pays, where a group holds one per premises.
        "ahfoz_number": "VARCHAR(40) DEFAULT ''",
    },
    # Who was REALLY doing it. Without this, an action taken by head office
    # while signed in as a branch user is recorded against that user, so the
    # trail says a cashier voided a sale at two in the morning.
    "audit_logs": {
        # Where the action was taken. An audit log a branch manager
        # cannot read per shop is one they cannot use.
        "branch_id": "INTEGER",
        "acted_as_id": "INTEGER",
        "acted_as": "VARCHAR(50) DEFAULT ''",
        # Who was STANDING at the keyboard, which on a shared till is not
        # who signed in. See models.AuditLog and services/at_the_counter.py.
        "actor_id": "INTEGER",
        "actor_name": "VARCHAR(80) DEFAULT ''",
        "actor_basis": "VARCHAR(12) DEFAULT ''",
        # WHAT IT WAS WORTH, and under which bounded authority. No default
        # and no backfill: history carries no figure, and null here reads as
        # "not recorded" rather than as nought. A daily allowance cannot be
        # enforced without these, which is why `PermissionGrant.daily_limit`
        # has never bound. See models.AuditLog.amount.
        "amount": "FLOAT",
        "capability": "VARCHAR(50)",
        # Which machine it was done on, for the notice that tells somebody
        # their own code was used and where. Null is "not recorded", which is
        # the honest reading for every row written before this existed and
        # for every browser.
        "terminal_id": "INTEGER",
    },
    # Suppliers and prescribers could be created and listed and never changed
    # or retired. Bank details that cannot be corrected, and a struck-off
    # prescriber who stays in the picker forever.
    "suppliers": {
        # What a creditors ledger needs: their own code, their tax numbers,
        # where they are, and who the bank account belongs to. See
        # `models.Supplier` for why a number without a name is not a bank
        # detail anybody can check.
        "vendor_number": "VARCHAR(40) DEFAULT ''",
        "vat_number": "VARCHAR(40) DEFAULT ''",
        "tin_number": "VARCHAR(40) DEFAULT ''",
        "address": "TEXT DEFAULT ''",
        "bank_account_name": "VARCHAR(120) DEFAULT ''",
        "bank_name": "VARCHAR(120) DEFAULT ''",
        "bank_branch": "VARCHAR(120) DEFAULT ''",
        "account_number": "VARCHAR(60) DEFAULT ''",
        "payment_terms": "VARCHAR(60) DEFAULT ''",
        "notes": "TEXT DEFAULT ''",
        "active": "BOOLEAN DEFAULT 1",
        # The portal's own four digits, hashed. A link that is forwarded is
        # a link the code does not travel with. See services/portal_pins.py.
        "portal_pin_hash": "VARCHAR(255) DEFAULT ''",
        "portal_pin_set_at": "DATETIME",
        "portal_failed": "INTEGER DEFAULT 0",
        "portal_locked_until": "DATETIME",
        "portal_last_seen": "DATETIME",
    },
    # A driver reads their round off their own phone, and proves it is theirs
    # the same way everybody else on a portal does.
    "drivers": {
        # The portal's own four digits, hashed. A link that is forwarded is
        # a link the code does not travel with. See services/portal_pins.py.
        "portal_pin_hash": "VARCHAR(255) DEFAULT ''",
        "portal_pin_set_at": "DATETIME",
        "portal_failed": "INTEGER DEFAULT 0",
        "portal_locked_until": "DATETIME",
        "portal_last_seen": "DATETIME",
    },
    # Which EcoCash, which bank. Used to be parsed back out of the front of the
    # tender's free-text reference, which is not a data model.
    "sale_tenders": {
        "instrument": "VARCHAR(30) DEFAULT ''",
        # Which drawer this payment went into, which is not always the drawer
        # the sale was rung up on: a part payment is collected twice, often by
        # two different people on two different days. NULL on every row written
        # before this, and the cash-up falls back to the sale's drawer there.
        "shift_id": "INTEGER",
    },
    # Money the driver collects at the door, and what the round is worth.
    "waybills": {
        "delivery_fee": "FLOAT DEFAULT 0",
        "cod_amount": "FLOAT DEFAULT 0",
        "cod_collected": "FLOAT DEFAULT 0",
        "cod_instrument": "VARCHAR(30) DEFAULT ''",
        "cod_reference": "VARCHAR(60) DEFAULT ''",
        "cod_settled_at": "DATETIME",
        "cod_shift_id": "INTEGER",
        "driver_profile_id": "INTEGER",
        "branch_id": "INTEGER",
        # The recipient's own mark, drawn on the driver's phone at the door.
        # A typed name is the driver's claim about who took the parcel; this
        # is what a disputed delivery is actually argued from.
        "signature": "TEXT DEFAULT ''",
        # WHERE THE PARCEL WAS ACTUALLY HANDED OVER, read off the driver's
        # phone at the moment they pressed Delivered.
        #
        # Not geocoded, because a Zimbabwean delivery address does not
        # geocode: "222 Second Street Epworth" comes back from any geocoder
        # as somewhere approximate or as nothing. The driver stood there and
        # their handset knew exactly where that was, which is better data
        # than any service would have sold us, free, and already correct.
        "delivered_latitude": "FLOAT",
        "delivered_longitude": "FLOAT",
    },
    # `external_code` is what the pharmacy's accountant calls this account in
    # Pastel. Ours and theirs are both right and are rarely the same number,
    # and an export that assumes they are is one their bookkeeper has to
    # re-key line by line, which is the work the export existed to remove.
    "accounts": {"section": "VARCHAR(24)", "is_cash": "BOOLEAN DEFAULT 0",
                 "external_code": "VARCHAR(20)"},
    # Which shop an entry belongs to. See JournalEntry.branch_id: NULL is the
    # group, and is the right answer for a bank charge as well as for every
    # entry posted before this column existed.
    "journal_entries": {"branch_id": "INTEGER"},
    # WHICH BRANCH A DEBTOR BELONGS TO.
    #
    # A debtor had no place at all until now, so all 416 on the live account
    # showed at every branch - and the 316 of them loaded from "Debtors Age
    # Analysis for Trading period 202609, Care Xpress Cen" are Central
    # Avenue's book, which is what Lobengula was being shown.
    #
    # NULL is the group, exactly as it is for a journal entry: a head-office
    # account that any branch may bill, and the right answer for every row
    # written before this column existed. Nothing disappears from a screen on
    # the day this ships, which matters on fifteen other pharmacies that never
    # asked for branch debtors at all.
    "credit_accounts": {"branch_id": "INTEGER"},
    # WHICH SHOP A BILL WAS SENT TO.
    #
    # 46 opening balances keyed off "Care Xpress Chinamano" were showing at
    # Central Avenue and Lobengula as well, because a supplier invoice had no
    # place at all. The SUPPLIER deliberately does not get this column: one
    # wholesaler delivers to all three shops, and a supplier that belonged to
    # Chinamano would disappear from the next shop that ordered from them.
    #
    # NULL is the group, exactly as for a journal entry and a debtor, and
    # here it is the ordinary case rather than a leftover: a wholesaler's
    # monthly statement, an insurance premium, an accountant's fee. Note that
    # `SupplierInvoice` carries `__branch_optional__` for that reason - the
    # boot backfill would otherwise brand every one of them Central Avenue's
    # on the first start after this lands.
    # THE PAPER BEHIND THE MONEY, both ways round: the invoice as the
    # supplier issued it, and the receipt proving it was paid. Points
    # at `script_documents`, the one file store, exactly as a transfer
    # note's photographed sheet does.
    "supplier_invoices": {"branch_id": "INTEGER",
                          "document_id": "INTEGER"},
    "supplier_payments": {"document_id": "INTEGER"},
    # Till PINs. Nullable throughout: every user that existed before this has no
    # PIN, and the password path has to keep working for them rather than
    # locking them out of a prompt they have always answered with a password.
    "users": {
        # When somebody last looked at where their own code has been used.
        # Null means never, and the notice then shows the most recent few
        # rather than a career. See models.User.code_uses_seen_at.
        "code_uses_seen_at": "TIMESTAMP",
        # Starts at nought for everybody, which is what every token already
        # signed carries by omission - see `at_the_counter.read_actor`, which
        # reads a missing counter as nought. So no backfill, and no live
        # confirmation is invalidated by the upgrade.
        "actor_epoch": "INTEGER DEFAULT 0",
        # The drawn avatar this person chose. See User.avatar_seed.
        "avatar_seed": "VARCHAR(64) DEFAULT ''",
        # Which door somebody arrives by. Staff, patient or prescriber.
        "user_type": "VARCHAR(16) DEFAULT 'staff'",
        "patient_id": "INTEGER",
        "doctor_id": "INTEGER",
        "is_platform_admin": "BOOLEAN DEFAULT 0",
        "pin_hash": "VARCHAR(255)",
        "pin_set_at": "TIMESTAMP",
        "pin_failures": "INTEGER DEFAULT 0",
        "pin_locked_until": "TIMESTAMP",
        "is_demo": "BOOLEAN DEFAULT 0",
        "demo_expires_at": "TIMESTAMP",
        # Which shop somebody works in. Nullable, and read as "every branch"
        # while it is null: every user in every existing database predates
        # this, and a narrowing that empties the product on the morning it
        # ships is one that gets switched off by lunchtime. See branch_scope.
        "branch_id": "INTEGER",
        "all_branches": "BOOLEAN DEFAULT 0",
    },
    "shifts": {
        "till_no": "VARCHAR(10)", "run_number": "INTEGER DEFAULT 0",
        "draw_no": "VARCHAR(10)", "branch_id": "INTEGER",
        "cashup_json": "TEXT", "counted_by_id": "INTEGER",
        "counted_at": "TIMESTAMP",
    },
    # Branches. Nullable on purpose: every row written before branches existed
    # is backfilled to the default branch by the seed rather than guessed at
    # here, and a column that arrives NOT NULL on a populated table cannot be
    # added at all on SQLite.
    "stock_batches": {"branch_id": "INTEGER",
                      "status": "VARCHAR(16) DEFAULT 'available'",
                      "quarantined_at": "TIMESTAMP",
                      "quarantined_by_id": "INTEGER",
                      "quarantine_reason": "VARCHAR(20) DEFAULT ''",
                      "quarantine_note": "VARCHAR(200) DEFAULT ''"},
    # branch_id: which shelf moved. prescription_id: what the person was
    # doing when they moved it, where that was a script.
    "stock_movements": {"branch_id": "INTEGER", "prescription_id": "INTEGER",
                        "reason_code": "VARCHAR(20) DEFAULT ''",
                        # WHICH LOT MOVED, AS A NUMBER RATHER THAN A SENTENCE.
                        #
                        # The batch has been known at the moment every one of
                        # these is written since FEFO was added, and it was
                        # flattened into `notes`: "batch OPENING exp
                        # 2028-01-26". 99% of movements carry it that way and
                        # none of them can be asked about it.
                        #
                        # So "a batch is recalled, what happened to it" could
                        # only be answered for the part that went out through a
                        # sale, because `batch_allocations` is joined through
                        # `sale_item_id`. A write-off, a transfer, a stock take
                        # and a compounding draw all left no trace at all, and
                        # those are the movements a recall is most about.
                        #
                        # Exactly the fault `reason_code` above was pulled out
                        # of free text to fix, in the same column, for the same
                        # reason.
                        "batch_id": "INTEGER"},
    "stock_categories": {
        # Per-department expiry warning. See StockCategory.
        "expiry_alert_days": "INTEGER",
        # Whether the dispensary offers what is filed here. Seeded from what is
        # actually in each department; see _departments_that_dispense.
        "dispensable": "BOOLEAN DEFAULT 1",
    },
    "doctors": {
        # A prescriber who has retired, moved abroad or been struck off should
        # leave the picker while every script they wrote still names them.
        "active": "BOOLEAN DEFAULT 1",
        # Prescriber portal sign-in. Null and false on every existing row, so an
        # upgrade never silently grants a prescriber the ability to write in.
        "portal_password_hash": "VARCHAR(255)",
        "portal_active": "BOOLEAN DEFAULT 0",
        # The portal's own four digits, hashed. A link that is forwarded is
        # a link the code does not travel with. See services/portal_pins.py.
        "portal_pin_hash": "VARCHAR(255) DEFAULT ''",
        "portal_pin_set_at": "DATETIME",
        "portal_failed": "INTEGER DEFAULT 0",
        "portal_locked_until": "DATETIME",
        "portal_last_seen": "DATETIME",

        # What a Zimbabwean funder adjudicates on, beside the practice number
        # the prescriber prints on their own stationery.
        "ahfoz_number": "VARCHAR(40) DEFAULT ''",
        "hpa_number": "VARCHAR(40) DEFAULT ''",
        "speciality": "VARCHAR(80) DEFAULT ''",

        # Which entry in the national register this prescriber came off, where
        # they came off it at all. Null on every existing row and on anybody
        # typed in at a counter, which is deliberate: the register makes a
        # prescriber findable and a pharmacy may still have one it is not on.
        #
        # No FOREIGN KEY in the ALTER. SQLite cannot add a constraint to an
        # existing table without rebuilding it, and the column is read as a
        # plain id either way; `create_all` builds the proper constraint on a
        # fresh database.
        "prescriber_id": "INTEGER",
    },
    "claim_events": {
        # Which shop the claim was worked from.
        "branch_id": "INTEGER",
    },
    "register_entries": {
        # Which shop's S5/S6 register this line belongs to. An
        # inspector asks one shop and a group answer is not one.
        "branch_id": "INTEGER",
    },
    "sample_movements": {
        # Where the sample went or came from.
        "branch_id": "INTEGER",
    },
    "consent_events": {
        # Where the patient gave it. Recorded, never used to hide
        # the consent from another shop.
        "branch_id": "INTEGER",
    },
    # A count can now propose what a product's cost and price ought to be,
    # applied when the count is committed. Nullable: null is "nobody said",
    # which is not the same as proposing nought.
    "stock_take_lines": {
        "new_cost_price": "FLOAT",
        "new_unit_price": "FLOAT",
        "priced_at": "DATETIME",
        "priced_by_id": "INTEGER",

        # The shop the line was counted in.
        "branch_id": "INTEGER",
        # A recount is evidence. Counting a line again overwrote the first
        # figure, so a 400 corrected to 40 left no trace that anybody had
        # been wrong - and that is the most interesting line on the count.
        "first_counted": "INTEGER",
        "recounted_at": "DATETIME",
        "recounted_by_id": "INTEGER",
        # Found out of date on the shelf. INSIDE the counted figure, because
        # the boxes are physically there and the count has to agree with the
        # shelf; taking them off it is somebody else's decision and nothing
        # in the count takes it.
        "expired_units": "INTEGER DEFAULT 0",
    },
    "price_overrides": {
        # Where the price was changed. Null on every row written before
        # branches reached this table, which the branch filter keeps rather
        # than hides - an override with no shop on it is older than the
        # question, not missing an answer to it.
        "branch_id": "INTEGER",
        # Which figure was set by hand: the line's price, or what the scheme is
        # asked to pay for it. Older rows are all prices.
        "kind": "VARCHAR(10) DEFAULT 'price'",
        # The script it was done on. An override is authorised while the line
        # is still being typed, so it can only ever name the script and never
        # the item, which is why prescription_item_id was null on every row
        # ever written. See the column's own note on the model.
        "prescription_id": "INTEGER",
    },
    "branch_transfers": {
        # Which batches physically left, so the receiving branch can put the
        # same boxes on its shelf. Without it a transfer created one undated
        # batch at the far end and erased the expiry off everything it moved.
        "drawn_json": "TEXT",
        # A transfer can now be asked for before it is agreed, and received in
        # parts. See BranchTransfer.status.
        "requested_by_id": "INTEGER",
        "approved_by_id": "INTEGER",
        "approved_at": "TIMESTAMP",
        "quantity_received": "INTEGER DEFAULT 0",
        # A transfer is now a LINE on a document rather than a document of its
        # own. Nullable, and the backfill below gives every older row its own
        # one-line note, which is honestly what each of them was.
        "note_id": "INTEGER",
        # What somebody SAID they counted, which is a different fact from
        # `quantity_received`, which is what went on the shelf. See
        # BranchTransfer.counted_quantity: on the line that matters they are
        # the two halves of a disagreement, and one column cannot hold both.
        # No default: null means nobody has counted yet, and 0 is a count.
        "counted_quantity": "INTEGER",
    },
    "transfer_notes": {
        # The photograph of the handwritten IBT sheet, where somebody took
        # one. Optional, and never the record: the counts and the names live
        # in these columns, and the picture carries the wet signatures that
        # they cannot. Points at `script_documents`, which already holds
        # files. See TransferNote.paper_document_id.
        "paper_document_id": "INTEGER",
        # WHEN IT WAS ASKED FOR, where it began life as a request.
        #
        # A note raised by the holding shop IS the despatch, and one asked
        # for by the receiving shop waits until the holding shop agrees. The
        # two then look identical afterwards - same table, same status,
        # `despatched_at` set - so "where did this transfer come from" could
        # only be guessed at from whether the raiser happened to work at the
        # other end. NULL means it was never a request, which is most of
        # them and is the honest reading of a column that did not exist.
        "requested_at": "TIMESTAMP",
    },
    "petty_cash": {
        # THE ROW THIS ONE UNDOES. A movement out of the drawer is never
        # deleted - the cash-up that counted it would be left explaining a
        # figure with no entry behind it - so an equal and opposite row is
        # written and this says which it cancels.
        #
        # It has to be a column: `till_register` counts the negative side
        # only, which is right about a float put back into the tin and
        # wrong about a reversal, and nothing in the amount tells the two
        # apart. NULL on every row that is not a reversal, which is nearly
        # all of them.
        "reverses_id": "INTEGER",
    },
    "sales": {
        # WHY A SALE WAS TAKEN BACK, in the words of whoever took it back.
        #
        # A claim reversal has carried `Claim.reversal_reason` since the day
        # it existed, and a till void carried nothing at all - so "why is
        # this invoice void" was answered by asking whoever was on that
        # morning. Empty on every sale that was not voided, and on the ones
        # voided before there was anywhere to put it: that is a sale with no
        # reason recorded, which is a different fact from one voided for no
        # reason, and the screen says so in words rather than printing a
        # blank.
        "void_reason": "TEXT DEFAULT ''",
        # WHETHER THE SHELF WAS ACTUALLY TOUCHED FOR THIS SALE.
        #
        # 1 for everything that already exists, and for everything ordinary:
        # dispensing takes the medicine off the shelf and into a bag, which is
        # what happened. It goes to 0 only where the goods were NOT taken -
        # a claim the funder refused, where the bag is as likely to come back
        # as to be paid for - and back to 1 when the till bills it.
        #
        # Default 1 rather than null, because "nobody has said" and "the stock
        # is still on the shelf" must never look alike on a column that
        # decides whether to deduct it a second time.
        "stock_taken": "BOOLEAN DEFAULT 1",
        # WHO IS BILLED, where that is not who took the goods: a
        # hospital or a monthly account. Null on every sale that
        # exists, which is what makes this safe to add.
        "account_id": "INTEGER",
        # Who actually took the money, as against who rang the sale up. A
        # dispensary sale is created by the dispenser and paid at the till.
        "settled_by_id": "INTEGER",
        # How the patient said they would pay, taken at the dispensary. Not
        # `payment_method`, which the till writes when the money is real.
        "agreed_payment": "VARCHAR(20) DEFAULT ''",
        # A receipt that must not name the medicines on it.
        "receipt_private": "BOOLEAN DEFAULT 0",
        "settled_at": "TIMESTAMP",
        # Which branch sold it. Drives branch takings and the branch VAT return.
        "branch_id": "INTEGER",
        # The till's own reference, so a sale replayed from the offline queue is
        # recognised rather than posted twice.
        "client_ref": "VARCHAR(64)",
        "taken_offline_at": "TIMESTAMP",
        "transferred_at": "TIMESTAMP",
        "transferred_by_id": "INTEGER",
        "shift_id": "INTEGER",
        "card_auth_code": "VARCHAR(20) DEFAULT ''",
        "card_reference": "VARCHAR(40) DEFAULT ''",
        "card_last4": "VARCHAR(4) DEFAULT ''",
        "card_scheme": "VARCHAR(20) DEFAULT ''",
        "terminal_id": "VARCHAR(30) DEFAULT ''",
        "card_batch": "VARCHAR(30) DEFAULT ''",
        "currency_code": "VARCHAR(5) DEFAULT ''",
        # What the counter was asked for, less what the claim left. Nobody can
        # take 7.37 at a till with no coins in it; the dispenser settles on
        # 7.40 or 7.00 and this carries that to the front. See
        # services/rounding.py — it moves nothing else on the sale.
        "rounding": "FLOAT DEFAULT 0",
        "rounding_by_id": "INTEGER",
        "rounding_at": "TIMESTAMP",
    },
    "patients": {
        # The profile number the blueprint asks for (§3 step 1). Filled for
        # existing patients by `_number_the_patients`, below.
        "profile_number": "VARCHAR(20)",
        # Registered despite a possible match; see services/patient_duplicates.py.
        "possible_duplicate_of_id": "INTEGER",
        # The funder's own word on whether this beneficiary has prints with
        # them, kept so the claim can use their section 6.3 linking rule - the
        # claim is built long after the lookup that answers it. See the column
        # note on `models.Patient.biometric_enrolment`.
        "biometric_enrolment": "VARCHAR(20) DEFAULT ''",
        # WHICH OF THE ADMINISTRATOR'S FUNDS THEY SAY THIS MEMBER IS ON.
        # Their answer, kept because the fund decides both the vault a print
        # is matched against and the account a claim settles into, and our
        # own table can only guess between a society's funds. See the column
        # note on `models.Patient.funder_fund_code`.
        "funder_fund_code": "VARCHAR(20) DEFAULT ''",
        "funder_fund_seen_at": "DATETIME",
        # The portal's own second factor, replacing date of birth, which a
        # forwarded message usually reaches somebody who already knows.
        "portal_code": "VARCHAR(8) DEFAULT ''",
        "portal_code_set_at": "DATETIME",
        # The customer's side of a tax invoice. Blank for almost every walk-in,
        # and the reason it exists is the one that is not: a business buying
        # from a pharmacy claims the VAT back and cannot without its own number
        # on the invoice, so the shop is asked for a re-issue it cannot produce.
        "tin": "VARCHAR(30) DEFAULT ''",
        "vat_number": "VARCHAR(30) DEFAULT ''",
        # Hashed, from here on. `_hash_the_portal_codes` moves the plaintext
        # ones across; nothing writes `portal_code` any more.
        "portal_pin_hash": "VARCHAR(255) DEFAULT ''",
        "portal_pin_set_at": "DATETIME",
        "portal_failed": "INTEGER DEFAULT 0",
        "portal_locked_until": "DATETIME",
        "portal_last_seen": "DATETIME",
        "marketing_opt_in": "BOOLEAN DEFAULT 1",
        "caregiver_name": "VARCHAR(120)",
        "caregiver_phone": "VARCHAR(30)",
        "caregiver_relationship": "VARCHAR(40)",
        "contact_caregiver_first": "BOOLEAN DEFAULT 0",
    },
    "prescriptions": {
        "status": "VARCHAR(12) DEFAULT 'active'",
        "draft_ref": "VARCHAR(30) DEFAULT ''",
        "started_by_id": "INTEGER",
        "updated_at": "DATETIME",
        "finalised_at": "DATETIME",
    },
    "sale_items": {
        # A customer bringing one of four things back. Void and the fiscal
        # credit note both take back the whole sale, so this was done on paper
        # and the stock drifted.
        "quantity_returned": "INTEGER DEFAULT 0",
        "unit_cost": "FLOAT DEFAULT 0",
        "prescription_item_id": "INTEGER",
    },
    "funders": {
        "biometric_required": "BOOLEAN DEFAULT 0",
        # Whether this funder takes NH263's documented override. Defaults to
        # yes, which is what every claim assumed, and is set to no from the
        # funder's own refusal. See the note on `models.Funder`.
        "accepts_override": "BOOLEAN DEFAULT 1",
        # Whether the funder has enabled that override for THIS pharmacy,
        # which their 6.3.2 says is not a default. No for every fund until
        # one of them allows a bypass in its own words; the funds that
        # already allowed one are turned back on from their own stored
        # answers by the advisory pass below, rather than by hand.
        "override_enabled": "BOOLEAN DEFAULT 0",
        "requires_diagnosis": "BOOLEAN DEFAULT 0",
        # The 12/24/36 hour linking window this funder has approved, or 0 for
        # none, which is where every funder starts. It defaulted to 24 and
        # nothing ever wrote to it, so the column recorded sixty-nine
        # approvals that nobody had given. See the note on `models.Funder`.
        #
        # THE ROWS ALREADY IN THE FIELD ARE NOT CORRECTED HERE, deliberately.
        # An UPDATE in this file runs on every boot, and "24 because nobody
        # set it" and "24 because a funder approved the middle window" are
        # the same integer - so a repeating statement would wipe the first
        # approval anybody ever records. The rows that exist were corrected
        # once by `tools/no_funder_approved_a_linking_rule.py`, which says
        # what it changed and leaves a deliberate figure alone.
        "linking_hours": "INTEGER DEFAULT 0",
        # What the switch calls this fund: the administrator, the submission
        # route and the fund itself. See the note on `models.Funder`.
        "switch_funder_code": "VARCHAR(20) DEFAULT ''",
        "switch_submission_code": "VARCHAR(20) DEFAULT ''",
        "switch_fund_code": "VARCHAR(20) DEFAULT ''",
    },
    "prescription_items": {
        "icd10_code": "VARCHAR(12) DEFAULT ''",
        "supply_days": "INTEGER DEFAULT 30",
        "no_claim": "BOOLEAN DEFAULT 0",
        "not_dispensed": "BOOLEAN DEFAULT 0",
        # Null means "price it off the shelf", which is what almost every line
        # wants. A figure means somebody set this line's price by hand.
        "unit_price_override": "FLOAT",
        # What the scheme is asked for on this line, set by hand. The
        # patient covers the difference, so the line total is unchanged.
        "claim_override": "FLOAT",
    },
    "remittance_lines": {
        "resolution_note": "VARCHAR(300) DEFAULT ''",
        # What the advice said before somebody converted it, and the rate
        # they chose. `amount_paid` carries the figure credited to the claim;
        # these carry what the funder will quote back at you.
        "amount_as_advised": "FLOAT",
        "rate_used": "FLOAT",
        # Why this line left a decision queue without being matched, so it
        # does not come back to the top of the same list tomorrow.
        "set_aside": "VARCHAR(30) DEFAULT ''",
        # How this line found its claim. It was being written into the gateway
        # transaction id, which means the switch's own reference.
        "matched_by": "VARCHAR(40) DEFAULT ''",
    },
    "stock_takes": {
        # Count the controlled cabinet on its own cycle, and count what has
        # not been counted for three months rather than the easy aisle again.
        "scope_schedule": "VARCHAR(20) DEFAULT ''",
        "scope_stale_days": "INTEGER DEFAULT 0",
    },
    "medical_aids": {
        # WHICH SOCIETY THIS ROW BELONGS TO, so a counter picks a medical aid
        # and not a currency. Thirty-eight rows in the live register are
        # about fourteen societies: "Cimas Usd Manual", "Cimas Zwl Manual",
        # "Cimas Usd Biometric" and "Cimas Main Biometric" are one aid in
        # four costumes, and a dispenser was being made to choose between
        # them with no way of knowing which.
        #
        # IT IS A COLUMN AND NOT A RULE because no rule is right. Grouping by
        # name misses "Fmh Usd Manual" under First Mutual Health; grouping by
        # administrator merges Alliance with Northern, which share AHA and
        # are different societies. Two rows also carry another society's
        # scheme code. So it is seeded from the evidence, shown, and
        # corrected by somebody who knows the register.
        #
        # BLANK MEANS UNGROUPED, and an ungrouped row still appears on its
        # own. Four societies - Cellmed, Northern, Maisha, Masca - exist in
        # this register ONLY as variants, so hiding every variant would take
        # a patient's medical aid away entirely.
        "society": "VARCHAR(120) DEFAULT ''",
        # The claiming agreement: when a month's claims are due in, and when
        # the funder pays. A pharmacy plans its float around both.
        "claim_cutoff_day": "INTEGER DEFAULT 0",
        "settlement_day": "INTEGER DEFAULT 0",
        "settlement_days": "INTEGER DEFAULT 0",
        "agreement_reference": "VARCHAR(60) DEFAULT ''",
        "agreement_note": "TEXT DEFAULT ''",
        "credit_limit": "FLOAT DEFAULT 0",
        "pay_office_id": "INTEGER",
        "fee_model_id": "INTEGER",
        "currency_code": "VARCHAR(5) DEFAULT ''",
        "biometric_required": "BOOLEAN DEFAULT 0",
        "realtime": "BOOLEAN DEFAULT 0",
        "levy_fixed": "FLOAT DEFAULT 0",
        "levy_percent": "FLOAT DEFAULT 0",
        "discount_percent": "FLOAT DEFAULT 0",
        "extra_markup_percent": "FLOAT DEFAULT 0",
        "formulary_id": "INTEGER",
        "active": "BOOLEAN DEFAULT 1",
    },
    # Every call to a switch, and whether the switch was told it was a test.
    # The table itself is created by the model; this is here so an install
    # that already has it gains the column rather than silently reading every
    # historical call as real the day live claims are turned on.
    "gateway_transactions": {
        "filed_as_test": "BOOLEAN DEFAULT 1",
    },
    "claims": {
        # THE CURRENCY THE AMOUNTS ARE IN.
        #
        # `amount_claimed` and `amount_approved` were bare numbers and the
        # currency was read off the sale behind the claim. That join works for
        # one claim and is a step somebody forgets the moment claims are
        # summed — and the short-payments screen did forget, reporting USD 15
        # short and ZWG 2,000 short as 2,015, printed as "US$2,015.00".
        #
        # Empty rather than "USD": a claim whose currency nobody has
        # established should say so rather than assert the common case.
        # `_claims_know_their_currency` fills it from the sale.
        "currency_code": "VARCHAR(5) DEFAULT ''",
        # When a claim was last put back to the scheme and asked about,
        # so a claim nobody has chased can be told from one chased three
        # times and still unpaid.    
        "queried_at": "DATETIME",
        "query_reference": "VARCHAR(40) DEFAULT ''",
        "deferred_reason": "VARCHAR(200) DEFAULT ''",
        "deferred_at": "DATETIME",
        # The funder's whole answer, kept the way it arrived, and the gateway
        # transaction that holds the request behind it. Everything the capture
        # result shows used to be read once for a toast and dropped.
        "capture_json": "TEXT",
        "capture_transaction_id": "VARCHAR(40) DEFAULT ''",
        # Whether the funder was told this was a test. Written down rather
        # than worked out later: the setting behind it changes, and a claim
        # filed as a rehearsal must not start reading as real the day it is
        # turned off. 1 for everything raised before this existed, which is
        # the truth - nothing had been filed for real.
        "filed_as_test": "BOOLEAN DEFAULT 1",
        # When the claim was taken back off the funder, and on whose word.
        "reversed_at": "DATETIME",
        "reversal_reason": "VARCHAR(200) DEFAULT ''",
        # Raised on the funder's own platform and typed in here, so a figure
        # nobody in this system verified can be told from one the switch got
        # back. 0 for everything before this, which is the truth: every claim
        # up to now either went through the switch or was never answered.
        "recorded_by_hand": "BOOLEAN DEFAULT 0",
        "submitted_at": "DATETIME",
        "submit_attempts": "INTEGER DEFAULT 0",
        "gross": "FLOAT DEFAULT 0",
        "discount": "FLOAT DEFAULT 0",
        "levy": "FLOAT DEFAULT 0",
        "dispensing_fee": "FLOAT DEFAULT 0",
        "icd10_code": "VARCHAR(12) DEFAULT ''",
        "authorisation": "VARCHAR(40) DEFAULT ''",
        "batch_id": "INTEGER",
        "settled_amount": "FLOAT DEFAULT 0",
        "settled_at": "DATETIME",
    },
    "purchase_orders": {
        "branch_id": "INTEGER",
        # WHAT ACTUALLY LEFT THE BUILDING, AND WHEN.
        #
        # "Send to supplier" flipped a status string and did nothing else. The
        # order never went anywhere, `Supplier.email` was stored and never
        # used, and afterwards nobody could tell an order that had been sent
        # from one somebody had merely clicked. These three say so: when it
        # went, who sent it, and the address it was actually delivered to,
        # which is the only one worth having when a wholesaler says they never
        # received it.
        "sent_at": "TIMESTAMP",
        "sent_by_id": "INTEGER",
        "sent_to": "VARCHAR(200)",
        # A second signature, which no order has ever needed at any value.
        "created_by_id": "INTEGER",
        "approved_by_id": "INTEGER",
        "approved_at": "TIMESTAMP",
        "approved_value": "FLOAT DEFAULT 0",
        # What the wholesaler said back, on their own portal link.
        "acknowledged_at": "TIMESTAMP",
        "promised_date": "DATE",
        "supplier_note": "TEXT DEFAULT ''",
    },
    "purchase_order_items": {
        # What they say they will actually send. NULL until they say, which
        # is not the same as nought.
        "quantity_confirmed": "INTEGER",
    },
    "products": {
        "category_id": "INTEGER",
        # What it is and what it is called, as two facts rather than one
        # free-text `name` carrying both plus the strength and the pack.
        # Empty on every product that predates them, which is the truth:
        # nobody has said which part of its name is the brand. `name` keeps
        # whatever it already held - see `Product.compose_name`.
        "generic_name": "VARCHAR(160) DEFAULT ''",
        "brand_name": "VARCHAR(160) DEFAULT ''",
        # The ceiling to go with the reorder level's floor. A floor alone
        # answers "order now" and never catches the opposite mistake: a line
        # nobody is selling, reordered to the same level every month.
        "max_level": "INTEGER DEFAULT 0",
        # The pharmacy's own code for the line, and what the shelf actually cost
        # on average — both come straight off their stock export.
        "stock_code": "VARCHAR(40) DEFAULT ''",
        # The MCAZ letter, where the rank alone cannot say which category it
        # is. Blank on every existing row, which reads as "derive it from the
        # rank" and leaves every medicine classified exactly as it was.
        "schedule_code": "VARCHAR(10) DEFAULT ''",
        "average_cost": "FLOAT DEFAULT 0",
        # DEFAULT '' matters on both of these. Without it every existing row is
        # NULL, and the API declares them as plain strings, which took
        # GET /api/products down with a 500 for all 545 products.
        "bin_location": "VARCHAR(20) DEFAULT ''",
        # Up to three places one line is kept. See Product.bins().
        "bin_location_2": "VARCHAR(20) DEFAULT ''",
        "bin_location_3": "VARCHAR(20) DEFAULT ''",
        # THESE FIVE SPENT A WHILE UNDER "bin_moves", WHICH IS A TABLE OF
        # SHELF MOVES AND HAS NO OPINION ABOUT A MANUFACTURER. A closing brace
        # landed one line early, so five product columns were declared against
        # the wrong table: `bin_moves` grew them and `products` never did.
        #
        # Nothing broke, because every database in service was built by
        # `create_all` from the model, which has them. It would have broken the
        # first time one of these ran against a database old enough to predate
        # them, and the symptom would have been GET /api/products answering 500
        # for every product — the exact failure the note on `bin_location`
        # above was written about.
        "manufacturer": "VARCHAR(120) DEFAULT ''",
        "sep_price": "DOUBLE PRECISION DEFAULT 0",
        "mmap_price": "FLOAT DEFAULT 0",
        "active_ingredient": "VARCHAR(160) DEFAULT ''",
        # How many tablets are in the tub. DEFAULT 1 is doing real work: it
        # means every existing row prices and stocks exactly as it did before
        # this column arrived, so the migration alone changes nothing.
        "units_per_pack": "INTEGER DEFAULT 1",
        # Where it goes, kept apart from what it is. `dosage_form` held both
        # for a long time and a label printed "1 TOPICAL" on a tube of cream
        # because of it. Empty on every existing row, which is right: the
        # form implies the usual route, and this is for when it is not that.
        "route": "VARCHAR(40) DEFAULT ''",
    },
    "bin_moves": {
        # Which of the three shelves a move was about. 1 on every row written
        # before there were three, which is what they all were.
        "slot": "INTEGER DEFAULT 1",
    },
    "product_barcodes": {
        # Whether the product's main barcode is this row's code, lent rather
        # than typed. See ProductBarcode.adopted_primary: it is what lets the
        # code be taken back when the row is removed, without deleting a
        # barcode a person entered themselves.
        "adopted_primary": "BOOLEAN DEFAULT 0",
    },
    "rfqs": {
        # Whether the nightly job raised it or a person did. 0 on every
        # existing row, which is what they all were.
        "raised_automatically": "BOOLEAN DEFAULT 0",
        # A second signature on who won, which no award has ever needed.
        "awarded_by_id": "INTEGER",
        "awarded_at": "TIMESTAMP",
        "award_reason": "TEXT DEFAULT ''",
        "approved_by_id": "INTEGER",
        "approved_at": "TIMESTAMP",
        "approved_value": "FLOAT DEFAULT 0",
        "award_refused_reason": "TEXT DEFAULT ''",
        "award_refused_by_id": "INTEGER",
        "award_refused_at": "TIMESTAMP",
    },
    "rfq_lines": {
        # Which wholesaler won this line, written when the award is proposed
        # so that what is approved is what gets raised.
        "chosen_rfq_supplier_id": "INTEGER",
    },
    "rfq_suppliers": {
        # WHO ACTUALLY TYPED THE PRICE.
        #
        # `recorded_by_id` answers which member of staff wrote down what they
        # were told on the telephone. It cannot answer the more useful
        # question, because a NULL there means both "the supplier entered it
        # themselves" and "we do not know". Those are opposite levels of
        # confidence in a figure somebody is about to spend money on, so they
        # get their own column. 0 on every existing row, which is what they
        # all were: every quote on file was transcribed by somebody here.
        "self_quoted": "BOOLEAN DEFAULT 0",
        # When their own link was last opened, so "asked, no reply yet" can
        # tell a wholesaler who never saw it from one who read it and is
        # thinking about it. The first needs re-sending; the second needs
        # ringing.
        "opened_at": "TIMESTAMP",
    },
    "scanner_scans": {
        # How the phone read it. Every row written before this column
        # existed came off a barcode decoder, which is what the default says.
        "source": "VARCHAR(12) DEFAULT 'barcode'",
    },
    "scanner_links": {
        # The code this pairing showed before the last rotation, and how long
        # it goes on working. A camera reads the symbol, then a PERSON taps
        # the banner their phone put up, and that gap is seconds: without a
        # grace window a rotation landing inside it refuses the scan.
        # Null on every existing row, which is correct — none of them rolled.
        "prior_code": "VARCHAR(16)",
        "prior_until": "DATETIME",
    },
    "messages": {"campaign_id": "INTEGER"},
    "deals": {"campaign_id": "INTEGER"},
    "dispensings": {
        # WHICH SHOP HANDED IT OVER. Nullable on purpose and never
        # backfilled: see `Dispensing.branch_id`. A dispensing carried over
        # from the system a pharmacy used before has no branch anywhere to
        # recover one from, and NULL is read by `branch_scope` as "every
        # branch may see this", which is the right answer for history that
        # predates branches.
        "branch_id": "INTEGER",
        # How it reached them, how it was paid, and what they thought.
        # Columns rather than a JSON bag because every question anybody asks
        # of these is "how many", "which ones" or "against last month", and a
        # blob answers none of them. Backfilled by `_how_it_was_supplied`.
        "supply_type": "VARCHAR(12) DEFAULT ''",
        "payment_type": "VARCHAR(24) DEFAULT ''",
        # Supplied and then returned — a ward sending back what it over-ordered.
        # No backfill: every dispensing already on file was supplied and not
        # returned, which is what these defaults say.
        "returned_quantity": "INTEGER DEFAULT 0",
        "reversed_at": "TIMESTAMP",
        "reversed_by_id": "INTEGER",
        "reversal_reason": "VARCHAR(200) DEFAULT ''",
        "reversal_restocked": "BOOLEAN DEFAULT 1",
        "rating": "INTEGER DEFAULT 0",
        "review_note": "TEXT DEFAULT ''",
        "reviewed_at": "DATETIME",
        "pharmacist_initial": "VARCHAR(8)",
        "dispense_type": "VARCHAR(20) DEFAULT 'prescription'",
        "schedule": "INTEGER DEFAULT 0",
        "collected_at": "TIMESTAMP",
        "collected_by_id": "INTEGER",
        "collected_name": "VARCHAR(120) DEFAULT ''",
        "id_verified": "BOOLEAN DEFAULT 0",
        "id_number_seen": "VARCHAR(30) DEFAULT ''",
        "script_sighted": "BOOLEAN DEFAULT 0",
        "prescriber_verified": "BOOLEAN DEFAULT 0",
        "witness_id": "INTEGER",
        "compliance_notes": "TEXT DEFAULT ''",
        # What the patient was told (services/counselling.py).
        "counselling_points": "TEXT DEFAULT ''",
        "counselling_notes": "TEXT DEFAULT ''",
        "counselled_by_id": "INTEGER",
        # The pack scanned against the script (blueprint §5, §8).
        "scan_code": "VARCHAR(64) DEFAULT ''",
        "scan_verified": "BOOLEAN DEFAULT 0",
    },
}


# SQLite cannot relax a NOT NULL constraint with ALTER TABLE — the only way is
# to rebuild the table. This is the documented dance: build the new shape, copy
# the rows, swap. Listed explicitly rather than done generically, because a
# table rebuild is destructive if it is wrong and should never happen by
# accident.
RELAXED_NULLABLE = {
    # An unfinished script has no Rx number yet (it must not burn one from a
    # numbered register) and often no prescriber (that is usually the thing
    # still being chased when the pharmacist is interrupted).
    "prescriptions": ("rx_number", "doctor_id"),
}


def _portable(ddl: str, dialect: str) -> str:
    """Translate a column definition into something the target database accepts.

    The definitions in ADDED_COLUMNS are written the way SQLite thinks, because
    that is what development runs on. SQLite has no boolean type and no opinion
    about `DATETIME`, so it accepts `BOOLEAN DEFAULT 0` and `DATETIME` happily.
    Postgres accepts neither: a boolean column cannot take an integer default,
    and `DATETIME` is not a type it has.

    Every such definition in this file was a live landmine, and only one of them
    went off. The rest survived because their columns were created by
    `create_all` on a fresh Postgres database, so the ALTER that would have
    failed never ran. `is_cash` was genuinely new, the ALTER ran, and production
    would not start.

    Translating here rather than rewriting the table means the entries stay
    readable in the dialect they were written in, and any future one is fixed
    before it reaches a database that cares.
    """
    if not dialect.startswith("postgres"):
        return ddl

    out = ddl
    # A boolean default of 0/1 is an integer to Postgres.
    out = re.sub(r"\bBOOLEAN\s+DEFAULT\s+0\b", "BOOLEAN DEFAULT FALSE", out, flags=re.I)
    out = re.sub(r"\bBOOLEAN\s+DEFAULT\s+1\b", "BOOLEAN DEFAULT TRUE", out, flags=re.I)
    # Postgres has no DATETIME.
    out = re.sub(r"\bDATETIME\b", "TIMESTAMP", out, flags=re.I)
    return out


def _assert_portable_defaults() -> None:
    """Refuse to start if a definition cannot be translated for Postgres.

    Cheap, and it turns the next occurrence of this class of bug into a failure
    on a developer's machine rather than a production deploy that will not boot.
    """
    # Each entry is a pattern that survives translation and that Postgres will
    # reject at ALTER time, which on Render means a deploy that never boots.
    unsafe = (
        (r"\bBOOLEAN\s+DEFAULT\s+\d",                 "boolean column with an integer default"),
        (r"\bDATETIME\b",                             "DATETIME is not a Postgres type"),
        # A quoted default on a numeric column is the same mistake in the other
        # direction, and was not previously checked for.
        (r"\b(?:INTEGER|FLOAT|DOUBLE PRECISION|NUMERIC)\b[^,]*DEFAULT\s+''",
                                                      "number column with a text default"),
        (r"\bAUTOINCREMENT\b",                        "AUTOINCREMENT is SQLite-only"),
    )
    bad = []
    for table, columns in ADDED_COLUMNS.items():
        for column, ddl in columns.items():
            translated = _portable(ddl, "postgresql")
            for pattern, why in unsafe:
                if re.search(pattern, translated, re.I):
                    bad.append(f"{table}.{column} = {ddl!r} ({why})")
    if bad:
        raise RuntimeError(
            "These column definitions are not valid on Postgres even after "
            "translation: " + "; ".join(bad)
        )


_assert_portable_defaults()


def _assert_no_shadowed_tables() -> None:
    """Fail loudly if a table is listed twice in ADDED_COLUMNS.

    A duplicate key in a dict literal is not an error in Python: the later one
    silently wins and the earlier one's columns are never created. That has
    already happened here once — `sales` was listed twice and `branch_id` was
    never added, which surfaced much later as a column present in the model and
    absent from the database.

    The literal is read back from the source file because by the time the dict
    object exists the evidence is gone: the duplicate has already collapsed.
    """
    import pathlib as _pathlib
    import re as _re

    text = _pathlib.Path(__file__).read_text(encoding="utf-8")
    body = text.split("ADDED_COLUMNS", 1)[-1]
    # Stop at the closing brace of this literal, so other dicts below are not
    # counted. Nesting here is only one level deep, so counting braces is enough.
    depth, cut = 0, len(body)
    for index, char in enumerate(body):
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                cut = index
                break
    listed = _re.findall(r'^    "(\w+)":', body[:cut], _re.M)
    dupes = sorted({t for t in listed if listed.count(t) > 1})
    if dupes:
        raise RuntimeError(
            "ADDED_COLUMNS lists these tables more than once, so the earlier "
            "entries are silently ignored: " + ", ".join(dupes) + ". Merge them."
        )


_assert_no_shadowed_tables()


def _relax_not_null(conn, inspector, table: str, columns: tuple) -> int:
    cols = inspector.get_columns(table)
    if not any(c["name"] in columns and not c["nullable"] for c in cols):
        return 0

    names = [c["name"] for c in cols]
    defs = []
    for c in cols:
        ddl = f'"{c["name"]}" {c["type"]}'
        if c.get("primary_key"):
            ddl += " PRIMARY KEY"
        elif not c["nullable"] and c["name"] not in columns:
            ddl += " NOT NULL"
        defs.append(ddl)

    joined = ", ".join(f'"{n}"' for n in names)
    # Without `legacy_alter_table`, SQLite rewrites every foreign key in every
    # OTHER table to follow the rename, so the children end up pointing at
    # `<table>__old`, and dropping it orphans them. It is the documented
    # behaviour and the reason a naive rebuild quietly destroys referential
    # integrity. Foreign keys are also disabled for the duration, because the
    # intermediate state is legitimately inconsistent.
    conn.execute(text("PRAGMA legacy_alter_table=ON"))
    conn.execute(text("PRAGMA foreign_keys=OFF"))
    conn.execute(text(f"ALTER TABLE {table} RENAME TO {table}__old"))
    conn.execute(text(f"CREATE TABLE {table} ({', '.join(defs)})"))
    conn.execute(text(f"INSERT INTO {table} ({joined}) SELECT {joined} FROM {table}__old"))
    copied = conn.execute(text(f"SELECT COUNT(*) FROM {table}")).scalar()
    original = conn.execute(text(f"SELECT COUNT(*) FROM {table}__old")).scalar()
    if copied != original:
        # Leave the old table in place rather than drop it. A rebuild that lost
        # rows must be recoverable, and the half-done state is the evidence.
        raise RuntimeError(
            f"Rebuild of {table} copied {copied} of {original} rows. "
            f"{table}__old has been kept, do not drop it.")
    conn.execute(text(f"DROP TABLE {table}__old"))
    conn.execute(text("PRAGMA foreign_keys=ON"))
    conn.execute(text("PRAGMA legacy_alter_table=OFF"))
    log.info("Relaxed NOT NULL on %s.%s (%d rows preserved)",
             table, ", ".join(columns), copied)
    return 1


def _name_the_nameless(conn) -> int:
    """Give a name to any product that has none.

    `ProductBase.name` gained a `min_length=1` constraint after a blank name had
    already been allowed through, and `ProductOut` inherits it. That combination
    is worse than either half: writes are correctly rejected, but every existing
    blank row now fails *response* validation, so one bad record from months ago
    turns the whole product list into a 500, which reaches the browser as a
    wordless failure on a screen that has nothing to do with that product.

    Naming them makes them readable again and, more to the point, makes them
    visible: an operator can find "Unnamed product #544" in the catalogue and
    correct or retire it, which is impossible while it is an empty string.
    """
    rows = conn.execute(text(
        "SELECT id FROM products WHERE name IS NULL OR TRIM(name) = ''"
    )).fetchall()
    for (pid,) in rows:
        conn.execute(
            text("UPDATE products SET name = :name WHERE id = :id"),
            {"name": f"Unnamed product #{pid}", "id": pid},
        )
        log.info("Named product %s, which had no name", pid)
    return len(rows)


def _mark_cash_accounts(conn) -> int:
    """Flag the obvious cash accounts on a chart that predates the column.

    Only run where nothing is flagged yet, so a pharmacy that has classified its
    own accounts is never overwritten by a guess. The guess itself is narrow on
    purpose: an account is cash if it is named like cash, not if it merely sits
    near cash in the numbering.
    """
    # TRUE, not 1.
    #
    # SQLite has no boolean type and treats them as integers, so `is_cash = 1`
    # works locally and always will. PostgreSQL refuses it outright — "operator
    # does not exist: boolean = integer", and because this runs inside the
    # startup lifespan, that refusal is not a failed migration but a server that
    # will not boot. It took the production API down while every local check
    # stayed green, which is the shape of every SQLite-versus-Postgres bug: the
    # dialect that accepts more is the one you develop against.
    already = conn.execute(text(
        "SELECT COUNT(*) FROM accounts WHERE is_cash = TRUE"
    )).scalar()
    if already:
        return 0
    result = conn.execute(text(
        "UPDATE accounts SET is_cash = TRUE "
        "WHERE type = 'asset' AND ("
        "  LOWER(name) LIKE '%cash%' OR LOWER(name) LIKE '%bank%'"
        "  OR LOWER(name) LIKE '%petty%' OR LOWER(name) LIKE '%till%')"
    ))
    count = result.rowcount or 0
    if count:
        log.info("Marked %d account(s) as cash for the cash flow statement", count)
    return count


# Columns that are filtered or ordered by, and were not indexed. Every one of
# these is cheap on a demo database and decisive on a real one: a pharmacy's
# claims table grows faster than anything else here, and every claims report
# filters it by status and date.
#
# Composite where the query uses the columns together — the outstanding-shortfall
# query asks for all three at once, and three separate indexes make the database
# choose one and scan for the rest.
WANTED_INDEXES: list[tuple[str, str, tuple[str, ...]]] = [
    ("claims", "ix_claims_status", ("status",)),
    ("claims", "ix_claims_medical_aid_id", ("medical_aid_id",)),
    ("claims", "ix_claims_created_at", ("created_at",)),
    ("claims", "ix_claims_batch_id", ("batch_id",)),
    ("sales", "ix_sales_status", ("status",)),
    ("sales", "ix_sales_shift_id", ("shift_id",)),
    # Every figure on a cash-up is now selected by the drawer, and a tender
    # carries its own: a part payment collected on a later shift belongs to the
    # drawer that took it, not to the one the sale was rung up on.
    ("sale_tenders", "ix_sale_tenders_shift_id", ("shift_id",)),
    ("branch_transfers", "ix_branch_transfers_status", ("status",)),
    ("branch_transfers", "ix_branch_transfers_despatched_at", ("despatched_at",)),
    ("branch_transfers", "ix_branch_transfers_note_id", ("note_id",)),
    # The bell reads these on every poll, so both halves of the question it
    # asks - what am I addressed in, and what have I already read - are
    # indexed. Without the second one the unread count is a full scan of
    # every notification anybody has ever read.
    ('notifications', 'ix_notifications_dedupe_key', ('dedupe_key',)),
    ('notification_seen', 'ix_notification_seen_user', ('user_id',)),
    ("remittance_lines", "ix_remittance_lines_open",
     ("status", "written_off", "patient_billed")),
    ("authorisations", "ix_authorisations_patient_id", ("patient_id",)),

    # The clinical tables had no indexes at all — not one, on any of the three.
    # That was survivable while a demo pharmacy held a few thousand rows and
    # stopped being so the moment sixteen months of a real pharmacy's history
    # was loaded: 55,741 dispensings, every one of them scanned by a patient's
    # own record, the repeat book, the churn analysis and the controlled
    # register. Each of these is a column those queries join or filter on.
    ("dispensings", "ix_dispensings_prescription_item_id", ("prescription_item_id",)),
    ("dispensings", "ix_dispensings_dispensed_at", ("dispensed_at",)),
    ("dispensings", "ix_dispensings_sale_id", ("sale_id",)),
    # Will-call reads "dispensed, never collected", which is this column being
    # null across the whole table.
    ("dispensings", "ix_dispensings_collected_at", ("collected_at",)),
    ("prescription_items", "ix_prescription_items_prescription_id", ("prescription_id",)),
    ("prescription_items", "ix_prescription_items_product_id", ("product_id",)),
    # The repeat book is this column, filtered by date, on every screen that
    # asks what is due.
    ("prescription_items", "ix_prescription_items_next_repeat", ("next_repeat_date",)),
    ("prescriptions", "ix_prescriptions_patient_id", ("patient_id",)),
    ("prescriptions", "ix_prescriptions_status", ("status",)),
    ("prescriptions", "ix_prescriptions_date", ("date_prescribed",)),
    # THE WORKLIST, WHICH IS THE FIRST THING THE DISPENSARY DRAWS.
    #
    # It asks for one shop's scripts, newest first, fifty of them. Nothing
    # here could answer the "newest first" part, so the database found the
    # shop's rows through the rx-number index and then SORTED ALL 26,542 OF
    # THEM to hand back fifty - `USE TEMP B-TREE FOR ORDER BY`, on every draw
    # of the screen.
    #
    # Said in the order the query asks it, the sort disappears: the database
    # walks this index from the newest end and stops at fifty. Measured on the
    # real statement at 11.7ms before and 0.1ms after.
    #
    # TWO INDEXES WERE TRIED BEFORE THIS ONE AND BOTH WERE WORSE. `(pharmacy_id,
    # status, id)` reads like the obvious one and is wrong twice over: this
    # query does not filter on status at all, and it orders by `created_at`,
    # not by id - so the status column only pushed `created_at` out of reach
    # and the temp b-tree stayed. It measured 70ms against 100ms, slower than
    # no index. The lesson is in the file, not just the index: the statement
    # the application actually sends is the only thing worth indexing for.
    ("prescriptions", "ix_prescriptions_shop_newest",
     ("pharmacy_id", "created_at")),

    # AND THE TILL'S OWN TWO LISTS, WHICH ARE THE SAME FAULT ONE FLOOR DOWN.
    #
    # `pos_router.register_query` asks for one shop's sales of one status,
    # newest first, twenty of them - and it draws on opening the till and
    # again after every sale. `ix_sales_status` could answer the status half
    # and nothing could answer "newest first", so the database found EVERY
    # PAID SALE IN THE SHOP through the status index and then sorted all of
    # them to hand back twenty: `USE TEMP B-TREE FOR ORDER BY`, 51,297 rows,
    # on every draw.
    #
    # Measured on the statement captured off the wire with a
    # before_cursor_execute listener, against a copy of a real 51,297-sale
    # database, five runs each, and run again in the reverse order so the
    # page cache could not be what was being measured:
    #
    #     the page            204.5ms -> 0.9ms   (396.8ms -> 1.9ms reversed)
    #     the pager's count    11.2ms -> 0.1ms
    #     the header's total   11.9ms -> 1.3ms
    #
    # Said in the order the query asks it, so the database walks the index
    # from the newest end and stops at twenty.
    #
    # `(status, pharmacy_id, created_at)` measured identically; the tenant
    # goes first to match `uq_sales_tenant_sale_number` and because a
    # pharmacy-only ask can then use it too. ANALYZE was tried and made it
    # WORSE (0.9ms -> 3.7ms), so it is not run.
    ("sales", "ix_sales_shop_status_newest",
     ("pharmacy_id", "status", "created_at")),

    # AND THE DRAWER'S OWN TAKINGS, which `/api/shifts/current` asks for and
    # the till draws on opening. `ix_sales_shift_id` existed and the planner
    # would not use it: asked for one drawer's paid sales it took the status
    # index instead and read every paid sale in the shop, 37.8ms a time.
    # Said as one key: 21.2ms -> 0.0ms, and the plan becomes a single seek.
    ("sales", "ix_sales_shop_shift_status",
     ("pharmacy_id", "shift_id", "status")),

    # AND THE DISPENSARY HISTORY, which is the same fault on the clinical
    # side: 56,922 dispensings, `SCAN dispensings`, every draw of the screen.
    #
    # Measured on the statement captured off the wire, against a copy of a
    # real database, five runs each and again in reverse order: counting one
    # shop's dispensings goes 15.6ms -> 0.8ms, and the page walk stops being
    # a full scan of the date index.
    #
    # It does NOT fix that screen's 330ms count on its own - that count drags
    # the sale and the claim through all 56,922 rows, which is a question
    # about the query and not about any index. See the note in
    # `_history_base`.
    ("dispensings", "ix_dispensings_shop_newest",
     ("pharmacy_id", "dispensed_at")),

    # NOT SHIPPED, AND MEASURED BEFORE BEING LEFT OUT: `shifts (pharmacy_id,
    # user_id, status, opened_at)`. It turns that lookup into a covering
    # index and removes a `USE TEMP B-TREE FOR ORDER BY`, and it measured
    # 0.0ms against 0.0ms, because a pharmacy has one drawer open at a time
    # and the table is tiny. An index with no measured gain is weight on
    # every write for nothing; the same rule left `products (pharmacy_id,
    # name)` out. Worth revisiting the day that table is large.

    # ---- FOREIGN KEYS THAT WERE NEVER INDEXED ----------------------------
    #
    # A foreign key is not an index. SQLite and Postgres both index the
    # PARENT side, because that is the primary key, and neither indexes the
    # child — so `sale.items` reads "every row in sale_items whose sale_id is
    # this one", and with no index that is a scan of the whole table.
    #
    # It was 81,935 rows here and 21ms a time, TWICE in a single dispense:
    # 38ms of the 52ms that dispensing a script spends in the database, to
    # fetch the four lines of one sale. And it gets worse on its own — the
    # scan is linear in the shop's whole trading history, so a pharmacy that
    # is quick in its first month is six times slower in its second year and
    # nothing in the software has changed. That is the shape of complaint
    # that makes somebody leave, because it reads as the system wearing out.
    #
    # Every one below was found by walking the schema's own foreign keys and
    # asking which had no index on the child column, on tables over 500 rows.
    ("sale_items", "ix_sale_items_sale_id", ("sale_id",)),
    ("sales", "ix_sales_patient_id", ("patient_id",)),
    ("sales", "ix_sales_cashier_id", ("cashier_id",)),
    ("dispensings", "ix_dispensings_dispensed_by_id", ("dispensed_by_id",)),
    ("batch_allocations", "ix_batch_allocations_batch_id", ("batch_id",)),
    ("batch_allocations", "ix_batch_allocations_sale_item_id", ("sale_item_id",)),
    ("stock_alerts", "ix_stock_alerts_batch_id", ("batch_id",)),
    ("stock_movements", "ix_stock_movements_product_id", ("product_id",)),
    ("audit_logs", "ix_audit_logs_user_id", ("user_id",)),
    # A daily allowance is read as "this person, this capability, since
    # midnight", on the hot path of every bounded act.
    ("audit_logs", "ix_audit_logs_capability", ("capability",)),
    ("products", "ix_products_supplier_id", ("supplier_id",)),
    ("patients", "ix_patients_medical_aid_id", ("medical_aid_id",)),
    ("remittance_lines", "ix_remittance_lines_claim_id", ("claim_id",)),
    ("messages", "ix_messages_patient_id", ("patient_id",)),
    ("ticket_messages", "ix_ticket_messages_ticket_id", ("ticket_id",)),
    ("journal_entries", "ix_journal_entries_created_by", ("created_by_id",)),

    # The scan history grows by one row per scan, which is the fastest-growing
    # table in a busy shop, and both questions asked of it are narrow slices of
    # it: the misses, newest first, and everything one product answered to.
    ("scan_events", "ix_scan_events_found_created", ("found", "created_at")),
    ("scan_events", "ix_scan_events_product_created", ("product_id", "created_at")),
]


def _untangle_account_codes(conn, inspector, existing_tables: set) -> int:
    """Make an account code unique per pharmacy rather than per database.

    The original index was UNIQUE on accounts(code) alone. On one pharmacy that
    is right; on a shared database it means the first tenant to boot claims
    "1000" and no other tenant can ever seed a chart of accounts. Sixteen of
    seventeen pharmacies here had none, and the only symptom was an empty ledger.

    Dropping a unique index is safe in a way that adding one is not: nothing
    that was legal becomes illegal. The composite that replaces it is created
    only if the data allows — if two rows in one pharmacy really do share a
    code, that is a data problem to be seen rather than a migration to fail the
    boot on, so it is logged and the plain index stands.
    """
    if "accounts" not in existing_tables:
        return 0
    columns = {c["name"] for c in inspector.get_columns("accounts")}
    if "pharmacy_id" not in columns:
        return 0

    indexes = {i["name"]: i for i in inspector.get_indexes("accounts")}
    old = indexes.get("ix_accounts_code")
    if not (old and old.get("unique")):
        return 0

    conn.execute(text("DROP INDEX ix_accounts_code"))
    conn.execute(text(
        "CREATE INDEX IF NOT EXISTS ix_accounts_code ON accounts (code)"))
    log.info("Account codes are no longer unique across every pharmacy")

    clash = conn.execute(text(
        "SELECT COUNT(*) FROM (SELECT pharmacy_id, code FROM accounts "
        "GROUP BY pharmacy_id, code HAVING COUNT(*) > 1) d")).scalar()
    if clash:
        log.warning(
            "%d account code(s) are duplicated within one pharmacy; the "
            "per-pharmacy unique index was not created", clash)
        return 1

    conn.execute(text(
        "CREATE UNIQUE INDEX IF NOT EXISTS uq_accounts_tenant_code "
        "ON accounts (pharmacy_id, code)"))
    log.info("Account codes are now unique within each pharmacy")
    return 1


#: Document numbers that belong to one pharmacy, not to the estate.
#:
#: Every one of these is scoped to that pharmacy's OWN rows, so two pharmacies
#: reaching the same point in the same month both generate `INV260800001`.
#:
#: THIS NOTE USED TO SAY `helpers.next_number` DOES `count() + 1`. IT DOES NOT.
#:
#: That was true when this was written and stopped being true when the helper
#: was fixed to read back the highest number already issued. The stale sentence
#: then did real damage: four services — claims, authorisations, to-follows and
#: branch transfers — kept their own `count() + 1`, and to anybody reading this
#: note they looked consistent with the shared helper rather than left behind by
#: it. They were converted months later, after a dispensing to a medical aid
#: failed at a counter. A comment that has gone stale is worse than no comment,
#: because it is evidence.
#:
#: Because the index was unique across the whole database, the second pharmacy
#: to reach a number was refused. Two brand-new pharmacies making their first
#: sale in the same month is not an edge case; it is opening week, and the
#: failure lands at the till in the middle of serving somebody.
#:
#: `users.username` is deliberately absent: signing in names a user without
#: naming a pharmacy, so it has to stay unique everywhere. So are the switch's
#: own transaction id and a step-up token, which are allocated elsewhere.
PER_TENANT_NUMBERS: list[tuple[str, str]] = [
    ("sales", "sale_number"),
    ("prescriptions", "rx_number"),
    ("purchase_orders", "order_number"),
    ("claims", "claim_number"),
    ("claim_batches", "batch_number"),
    ("waybills", "waybill_number"),
    ("laybys", "layby_number"),
    ("quotes", "quote_number"),
    ("tickets", "ticket_number"),
    ("stock_takes", "reference"),
    ("remittances", "remittance_number"),
    ("authorisations", "reference"),
    ("branch_transfers", "reference"),
    ("sample_receipts", "reference"),
    ("owed_items", "reference"),
    ("branches", "code"),
    ("trading_periods", "code"),
    ("journal_entries", "reference"),
    ("mixtures", "code"),
    # Both of these take a number from `next_number` and neither was listed
    # here, so nothing refused a second document carrying the first one's
    # reference. The index is what makes the numbering safe rather than merely
    # usually right: two people booking deliveries in at once is not an exotic
    # case at a back door, and a credit claim quoting a reference that names
    # two different returns is one a wholesaler is entitled to refuse.
    ("supplier_returns", "reference"),
    ("goods_receipts", "grv_number"),
    ("rfqs", "reference"),
]


def _unique_constraints(inspector, table: str) -> list[dict]:
    """A table's named UNIQUE constraints, or nothing where the driver cannot say.

    `get_unique_constraints` is optional in SQLAlchemy's dialect contract and
    raises NotImplementedError rather than returning empty on drivers that do
    not implement it. Asked in two places here, so the try sits in one.
    """
    try:
        return list(inspector.get_unique_constraints(table))
    except NotImplementedError:                       # pragma: no cover
        return []


def _per_tenant_numbers(conn, inspector, existing_tables: set) -> int:
    """Move each document number's uniqueness from the estate to the pharmacy.

    Dropping a unique index is safe in the way that adding one is not: nothing
    that was legal becomes illegal. The composite that replaces it is created
    only where the data allows — if one pharmacy really does hold the same
    number twice, that is a data problem to be seen rather than a migration to
    fail the boot on, so it is logged and the plain index stands.
    """
    moved = 0
    for table, column in PER_TENANT_NUMBERS:
        if table not in existing_tables:
            continue
        columns = {c["name"] for c in inspector.get_columns(table)}
        if column not in columns or "pharmacy_id" not in columns:
            continue

        indexes = {i["name"]: i for i in inspector.get_indexes(table)}
        composite = f"uq_{table}_tenant_{column}"
        #: Whether the old estate-wide uniqueness is still on this column, as
        #: either a constraint or a plain unique index.
        estate_wide = any(
            i.get("unique") and i["column_names"] == [column]
            for i in indexes.values()
        ) or any(
            u["column_names"] == [column]
            for u in _unique_constraints(inspector, table)
        )
        # HAVING THE NEW ONE IS NOT THE SAME AS BEING RID OF THE OLD ONE.
        #
        # This read "if composite in indexes: continue", and that is true of
        # every database where the composite was created but the single-column
        # constraint could not be dropped — which is every SQLite file, because
        # SQLite cannot drop a table constraint without rebuilding the table.
        #
        # So on exactly the files where the estate-wide unique survives, this
        # pass decided it had already done its work and returned, and the
        # warning below — written for this case, naming this failure — was
        # never reached. Measured on the demonstration database: claims carried
        # both uq_claims_tenant_claim_number AND a table-level
        # UNIQUE (claim_number), and nothing said so.
        if composite in indexes and not estate_wide:
            continue                                  # genuinely already moved

        # A UNIQUE constraint and a unique index are the same thing to read and
        # different things to drop, and which one you have depends on whether
        # the model said `index=True` beside `unique=True`.
        #
        # Postgres reports a constraint's backing index in get_indexes() as
        # well, and then refuses to drop it: "cannot drop index … because
        # constraint … requires it". So the constraint is looked for FIRST and
        # dropped by name; only a plain index is dropped as an index.
        constraint = next(
            (u["name"] for u in _unique_constraints(inspector, table)
             if u["column_names"] == [column] and u.get("name")), None)

        dropped = False
        if constraint and conn.dialect.name.startswith("postgres"):
            conn.execute(text(f'ALTER TABLE {table} DROP CONSTRAINT "{constraint}"'))
            dropped = True
        elif constraint:
            # SQLite cannot drop a table constraint without rebuilding the
            # table. It is left alone on purpose: a SQLite file here is a
            # developer's or a desktop install serving one pharmacy, and a
            # number unique across a database holding one pharmacy is unique
            # within that pharmacy. Rebuilding a live table at startup to fix
            # something that cannot happen there is the riskier choice.
            #
            # AND WHEN THE ASSUMPTION IS FALSE, SAY SO RATHER THAN LEAVE IT.
            #
            # A developer's file accumulates pharmacies — every demonstration
            # sign-up makes one — and then the sentence above is simply untrue
            # of that file. What follows is a dispensing to a medical aid
            # answering 500 with "Something went wrong at our end", because a
            # claim number free in THIS pharmacy is taken in another one, and
            # nothing anywhere connects the failure to this decision. That
            # cost an afternoon once.
            shops = conn.execute(text("SELECT COUNT(*) FROM pharmacies")).scalar()
            if (shops or 0) > 1:
                log.warning(
                    "%s.%s stays unique across the WHOLE of this SQLite file, "
                    "which holds %d pharmacies. A number free in one of them "
                    "may be taken in another, and the insert will be refused. "
                    "This does not happen on Postgres, where the estate-wide "
                    "constraint is dropped. Use a fresh file per pharmacy, or "
                    "run against Postgres.", table, column, shops)
            else:
                log.info("%s.%s stays estate-wide on SQLite; it is a table "
                         "constraint, and one file holds one pharmacy",
                         table, column)
            continue
        else:
            plain = next((n for n, i in indexes.items()
                          if i.get("unique") and i.get("column_names") == [column]),
                         None)
            if plain:
                conn.execute(text(f"DROP INDEX {plain}"))
                dropped = True

        # A TABLE THAT NEVER HAD AN ESTATE-WIDE INDEX STILL NEEDS THE TENANT ONE.
        #
        # This returned here unless something had just been dropped, which was
        # right while every numbered document predated the change and wrong the
        # moment a new one was added: `goods_receipts` and `supplier_returns`
        # were listed above, carried a number from `next_number`, had no unique
        # index to drop, and so quietly got no index at all. Nothing refused a
        # second document carrying the first one's reference.
        #
        # There is nothing to drop and nothing to be careful about: creating
        # the composite is the whole job.
        if not dropped:
            clash = conn.execute(text(
                f"SELECT COUNT(*) FROM (SELECT pharmacy_id, {column} FROM {table} "
                f"WHERE {column} IS NOT NULL "
                f"GROUP BY pharmacy_id, {column} HAVING COUNT(*) > 1) d")).scalar()
            if clash:
                log.warning("%s.%s is duplicated %d time(s) within one "
                            "pharmacy; left as it is", table, column, clash)
                continue
            conn.execute(text(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {composite} "
                f"ON {table} (pharmacy_id, {column})"))
            log.info("%s.%s is now unique within each pharmacy", table, column)
            moved += 1
            continue

        conn.execute(text(
            f"CREATE INDEX IF NOT EXISTS ix_{table}_{column} ON {table} ({column})"))

        clash = conn.execute(text(
            f"SELECT COUNT(*) FROM (SELECT pharmacy_id, {column} FROM {table} "
            f"WHERE {column} IS NOT NULL "
            f"GROUP BY pharmacy_id, {column} HAVING COUNT(*) > 1) d")).scalar()
        if clash:
            log.warning("%s.%s is duplicated %d time(s) within one pharmacy; "
                        "left indexed but not unique", table, column, clash)
            moved += 1
            continue

        conn.execute(text(
            f"CREATE UNIQUE INDEX IF NOT EXISTS {composite} "
            f"ON {table} (pharmacy_id, {column})"))
        log.info("%s.%s is now unique within each pharmacy", table, column)
        moved += 1
    return moved


def _name_the_instruments(conn, inspector, existing_tables: set) -> int:
    """Give every pharmacy the instrument list, and name the tenders already on file.

    Two things, both one-off.

    The list itself: without it the cash-up has no columns and every pharmacy
    that upgrades sees a blank sheet. Seeded per pharmacy rather than globally
    because one banks with CBZ and one with Stanbic, and the list is theirs to
    change afterwards.

    Then the history. Years of tenders carry the wallet in the front of their
    reference, "EcoCash 0779…", "Stanbic ••4417", because that is where the
    till had to put it. Those are read once, here, and written into the column
    where they belong. Anything that cannot be read confidently is **left
    empty**: it shows in the cash-up under its family, which is what it did
    before, rather than being assigned to a wallet it may never have been on.
    A wrong attribution is worse than a missing one — somebody goes looking for
    money in a statement it was never in.
    """
    if "payment_instruments" not in existing_tables or "pharmacies" not in existing_tables:
        return 0
    from .services.instruments import DEFAULTS

    applied = 0
    pharmacies = [r[0] for r in conn.execute(text("SELECT id FROM pharmacies")).all()]
    have = {(r[0], r[1]) for r in conn.execute(
        text("SELECT pharmacy_id, code FROM payment_instruments")).all()}
    for pharmacy_id in pharmacies:
        for code, name, method, currencies, drawer, delivery, order in DEFAULTS:
            if (pharmacy_id, code) in have:
                continue
            conn.execute(text(
                "INSERT INTO payment_instruments "
                "(pharmacy_id, code, name, method, currencies, settles_to, "
                " is_cash_drawer, is_delivery, active, sort_order) "
                "VALUES (:p, :c, :n, :m, :cur, '', :d, :dl, :a, :o)"),
                {"p": pharmacy_id, "c": code, "n": name, "m": method,
                 "cur": currencies, "d": _true(conn, drawer),
                 "dl": _true(conn, delivery), "a": _true(conn, True), "o": order})
            applied += 1

    if "sale_tenders" not in existing_tables:
        return applied
    columns = {c["name"] for c in inspector.get_columns("sale_tenders")}
    if "instrument" not in columns:
        return applied

    # Only rows that have not been named yet, and only where the reference
    # begins with something that matches an instrument this pharmacy has.
    named = 0
    rows = conn.execute(text(
        "SELECT id, pharmacy_id, method, currency_code, reference "
        "FROM sale_tenders "
        "WHERE (instrument IS NULL OR instrument = '') "
        "  AND reference IS NOT NULL AND reference != ''")).all()
    lookup: dict[int, dict] = {}
    for pharmacy_id, code, name in conn.execute(text(
            "SELECT pharmacy_id, code, name FROM payment_instruments")).all():
        lookup.setdefault(pharmacy_id, {})[code.replace("_", "")] = code
        lookup[pharmacy_id][name.lower().replace(" ", "")] = code
    for tender_id, pharmacy_id, method, code, reference in rows:
        first = (reference or "").strip().split(" ")[0].strip("-:").lower()
        squashed = first.replace("-", "").replace("_", "")
        found = lookup.get(pharmacy_id, {}).get(squashed)
        if not found and method == "cash" and code:
            found = lookup.get(pharmacy_id, {}).get(f"cash{code.lower()}")
        if not found:
            continue
        conn.execute(text("UPDATE sale_tenders SET instrument = :i WHERE id = :t"),
                     {"i": found, "t": tender_id})
        named += 1
    if named:
        log.info("Named the instrument on %s existing tenders", named)
    return applied + named


def _true(conn, value: bool):
    """TRUE and 1 are not the same thing to Postgres, and 1 is what broke it."""
    if conn.dialect.name == "sqlite":
        return 1 if value else 0
    return bool(value)


def _index_name(name: str, conn) -> str:
    """An index name, quoted the way this database wants it dropped."""
    return f'"{name}"' if conn.dialect.name.startswith("postgres") else name


def _settings_belong_to_a_pharmacy(conn, inspector, existing_tables: set) -> int:
    """Give every settings row an owner, and stop one pharmacy owning them all.

    `settings` was the only configuration table with no pharmacy on it, and its
    `key` was globally unique. On a database serving more than one pharmacy
    that means there was one `company.trading_name`, one `company.vat_no`, one
    `company.bank_account` and one `company.logo` between them: whichever
    tenant saved last owned the letterhead, and every other pharmacy printed
    statements carrying that pharmacy's banking details, logo and VAT number.
    Nothing looked wrong on any screen.

    The column itself arrives with the automatic tenant pass above. Two things
    are left, and they are not the same job:

      - the old unique index on `key` has to go, or the second pharmacy to save
        `company.city` collides with the first and the save simply fails.

      - the rows already there have to be given to somebody, and WHICH somebody
        depends on what the row is. A `company.*` row is an identity: a name, a
        tax number, an account to be paid into. Copying one to every tenant
        would be writing the leak into the schema on purpose, so those go to
        the oldest pharmacy on the install, the one that wrote them, and every
        other pharmacy starts with a blank profile it must fill in. Everything
        else is policy - a minimum lay-by deposit, a default diagnosis code -
        and those are copied to every pharmacy, because that is what each has
        been running on, and quietly resetting them to a built-in default would
        change how the software behaves on a Monday morning for a reason nobody
        could see.
    """
    if "settings" not in existing_tables or "pharmacies" not in existing_tables:
        return 0

    # A FRESH inspector, not the one passed in. That one was built at the top of
    # run_migrations, before the automatic pass a few lines above added
    # settings.pharmacy_id, so it still reports a table without the column and
    # this whole migration silently does nothing. The patient numbering pass
    # hit the same trap and says so in its own words.
    live = inspect(conn)
    columns = {c["name"] for c in live.get_columns("settings")}
    if "pharmacy_id" not in columns:
        return 0                       # the tenant pass did not run; nothing to do

    done = 0

    # ---- the old uniqueness, which is now the wrong rule --------------------
    #
    # Which SHAPE that rule has depends on the database. Postgres may hold it
    # as a table constraint, reports the constraint's backing index in
    # get_indexes() as well, and then refuses to drop that index: "cannot drop
    # index ... because constraint ... requires it". So the constraint is
    # looked for first and dropped by name, and only a plain index is dropped
    # as an index. The per-tenant numbering pass above learned this the same
    # way and says so there.
    try:
        constraints = [u["name"] for u in live.get_unique_constraints("settings")
                       if list(u.get("column_names") or []) == ["key"] and u.get("name")]
    except NotImplementedError:                       # pragma: no cover
        constraints = []

    for name in constraints:
        if conn.dialect.name.startswith("postgres"):
            conn.execute(text(f'ALTER TABLE settings DROP CONSTRAINT "{name}"'))
            log.info("Dropped the global unique constraint on settings.key")
            done += 1
        else:
            # SQLite cannot drop a table constraint without rebuilding the
            # table. Left alone deliberately: it would block a second pharmacy
            # from saving its own profile, and a SQLite file here is a desktop
            # install serving one pharmacy, which never has a second one.
            log.info("settings.key stays unique on SQLite; it is a table "
                     "constraint and one file holds one pharmacy")

    if not constraints:
        for index in live.get_indexes("settings"):
            if not index.get("unique"):
                continue
            if list(index.get("column_names") or []) != ["key"]:
                continue
            name = index["name"]
            conn.execute(text(f'DROP INDEX {_index_name(name, conn)}'))
            log.info("Dropped the global unique index on settings.key")
            done += 1

    # ---- who owns what is already there -------------------------------------
    orphans = conn.execute(text(
        "SELECT id, key FROM settings WHERE pharmacy_id IS NULL")).fetchall()
    if not orphans:
        # Nothing to give an owner to, which is the ordinary case on a fresh
        # install AND on production, where settings was empty. It is not a
        # reason to skip the new uniqueness: returning here dropped the old
        # index and created nothing in its place, leaving the table with no
        # rule at all. Found on production, where exactly that had happened.
        _one_value_per_key_per_pharmacy(conn, live)
        return done

    pharmacies = [r[0] for r in conn.execute(text(
        "SELECT id FROM pharmacies ORDER BY id")).fetchall()]
    if not pharmacies:
        return done
    first = pharmacies[0]

    for row_id, key in orphans:
        conn.execute(text("UPDATE settings SET pharmacy_id = :p WHERE id = :i"),
                     {"p": first, "i": row_id})
        done += 1
        if str(key or "").startswith("company."):
            continue                   # an identity belongs to one pharmacy only
        got = conn.execute(text(
            "SELECT value, updated_at FROM settings WHERE id = :i"),
            {"i": row_id}).fetchone()
        if not got:
            continue
        value, updated = got
        for other in pharmacies[1:]:
            already = conn.execute(text(
                "SELECT 1 FROM settings WHERE pharmacy_id = :p AND key = :k"),
                {"p": other, "k": key}).fetchone()
            if already:
                continue
            conn.execute(text(
                "INSERT INTO settings (pharmacy_id, key, value, updated_at) "
                "VALUES (:p, :k, :v, :u)"),
                {"p": other, "k": key, "v": value, "u": updated})
            done += 1

    _one_value_per_key_per_pharmacy(conn, live)
    log.info("Settings now belong to a pharmacy (%s change(s))", done)
    return done


def _one_value_per_key_per_pharmacy(conn, live) -> None:
    """The uniqueness the old index was reaching for, said correctly.

    create_all builds __table_args__ only for a table it creates, so an
    install that already has `settings` gets the column and the backfill from
    the pass above and no constraint at all. Without this, two rows saying
    `company.vat_no` for one pharmacy is a state the database would accept,
    and which of them a document printed would be luck.

    Created only once every row has an owner, and only if no pharmacy already
    holds the same key twice; otherwise it is logged and skipped, because a
    server that will not start is a worse outcome than a duplicate nobody has
    noticed yet.
    """
    name = "uq_settings_pharmacy_key"
    if any(i["name"] == name for i in live.get_indexes("settings")):
        return
    clash = conn.execute(text(
        "SELECT pharmacy_id, key, COUNT(*) c FROM settings "
        "GROUP BY pharmacy_id, key HAVING c > 1 LIMIT 1")).fetchone()
    if clash:
        log.warning("settings holds %s twice for pharmacy %s; "
                    "uniqueness not enforced", clash[1], clash[0])
        return
    conn.execute(text(
        f"CREATE UNIQUE INDEX {name} ON settings (pharmacy_id, key)"))
    log.info("settings: one value per key per pharmacy is now enforced")


def _batches_out_of_the_notes(conn, inspector, existing_tables: set) -> int:
    """Read the lot back out of the sentence it was written into.

    Every movement `consume_stock_fefo` wrote carries "| batch NUMBER exp DATE"
    in its notes, and 99% of the movements in a working pharmacy came from
    there. The number is exact, it is the batch's own, and it is sitting in the
    same row as the product, so the pair identifies one lot.

    Matched on (product_id, batch_number) and only where that pair names EXACTLY
    ONE batch. A pharmacy that has received the same batch number twice for one
    product has two lots the sentence cannot tell apart, and guessing between
    them would put a recall on the wrong delivery. Those keep a null, which is
    honest: the movement says which batch in words and this column says it does
    not know.

    Runs once. Afterwards the column is written directly and there is nothing
    left in the notes that is not already beside them.
    """
    if "stock_movements" not in existing_tables or "stock_batches" not in existing_tables:
        return 0
    # NOT through `inspector`. It was built before ADDED_COLUMNS ran, so on the
    # very run that adds `batch_id` it still reports the old shape and this
    # would skip itself exactly once: on the one run where there is anything to
    # backfill. Asked of the connection instead, which has just added it.
    try:
        conn.execute(text("SELECT batch_id FROM stock_movements LIMIT 1"))
    except Exception:  # noqa: BLE001 - the column is not there yet
        return 0
    try:
        todo = conn.execute(text(
            "SELECT COUNT(*) FROM stock_movements "
            "WHERE batch_id IS NULL AND notes LIKE '%batch %'")).scalar() or 0
    except Exception:  # noqa: BLE001 - a fresh database has nothing to read
        return 0
    if not todo:
        return 0

    # The batch number is what sits between "batch " and " exp", which is how
    # the sentence has always been built. Done in SQL rather than in Python so
    # a pharmacy with a million movements does not load them all to read a
    # substring, and written to run the same on both engines.
    #
    # `position`/`instr` differ between Postgres and SQLite, so the match is
    # made the portable way: join on the batch number appearing in the notes
    # between the two markers the writer put there.
    sql = text("""
        UPDATE stock_movements
           SET batch_id = (
               SELECT b.id FROM stock_batches b
                WHERE b.product_id = stock_movements.product_id
                  AND b.batch_number <> ''
                  AND stock_movements.notes LIKE '%batch ' || b.batch_number || ' exp %'
                )
         WHERE batch_id IS NULL
           AND notes LIKE '%batch %'
           AND (SELECT COUNT(*) FROM stock_batches b2
                 WHERE b2.product_id = stock_movements.product_id
                   AND b2.batch_number <> ''
                   AND stock_movements.notes LIKE '%batch ' || b2.batch_number || ' exp %') = 1
    """)
    done = conn.execute(sql).rowcount or 0
    log.info("Named the batch on %d stock movement(s) from their notes", done)
    return 1 if done else 0


def _create_indexes(conn, inspector, existing_tables: set) -> int:
    """Add the indexes the queries actually need.

    `create_all` builds indexes for tables it creates and leaves existing tables
    alone, so an index added to a model after the first run never appears on a
    database that predates it. IF NOT EXISTS makes this idempotent on both SQLite
    and Postgres.
    """
    made = 0
    for table, name, columns in WANTED_INDEXES:
        if table not in existing_tables:
            continue
        present = {c["name"] for c in inspector.get_columns(table)}
        if not set(columns) <= present:
            continue
        existing = {i["name"] for i in inspector.get_indexes(table)}
        if name in existing:
            continue
        conn.execute(text(
            f"CREATE INDEX IF NOT EXISTS {name} ON {table} ({', '.join(columns)})"))
        log.info("Created index %s on %s(%s)", name, table, ", ".join(columns))
        made += 1
    return made


def _unmix_remittance_notes(conn, existing_tables: set) -> int:
    """Take our working notes back out of the funder's stated reason.

    `resolve_line` used to append its note to `line.reason`, so every resolution
    rewrote what the scheme had said, and a line resolved repeatedly ended up
    reading "Reduced by the member's co-payment or levy. | uneconomic |
    uneconomic | uneconomic | uneconomic". The funder's reason is evidence in a
    dispute; ours is a working note. They now have separate columns, and this
    repairs the rows written before that.

    The split is safe because the funder's reason never contains a pipe: it comes
    from a fixed vocabulary. Everything before the first pipe is theirs,
    everything after is ours, de-duplicated because the same note was appended
    over and over.
    """
    if "remittance_lines" not in existing_tables:
        return 0
    rows = conn.execute(text(
        "SELECT id, reason FROM remittance_lines WHERE reason LIKE '%|%'"
    )).fetchall()
    for line_id, reason in rows:
        parts = [p.strip() for p in (reason or "").split("|")]
        funder_reason = parts[0]
        # dict.fromkeys keeps the order and drops the repeats.
        notes = list(dict.fromkeys(p for p in parts[1:] if p))
        conn.execute(
            text("UPDATE remittance_lines SET reason = :r, resolution_note = :n "
                 "WHERE id = :i"),
            {"r": funder_reason[:200], "n": " | ".join(notes)[:300], "i": line_id},
        )
    if rows:
        log.info("Unmixed notes from the funder's reason on %s remittance lines", len(rows))
    return len(rows)


def _fill_null_text(conn, inspector, existing_tables: set) -> int:
    """Turn NULLs in added text columns into empty strings.

    Adding a column leaves every existing row NULL, and the API declares these
    fields as plain strings, so one unfilled column answers 500 for every row
    in the table. Correcting the DDL fixes the next install and does nothing for
    the ones already running, which is where the outage actually is.

    Scoped to columns this file added and only where a DEFAULT '' is declared, so
    it can only ever write the value the column would have had anyway. Runs every
    startup: it is idempotent, and the same NULLs exist on any deployment that
    took the column before the default was there.
    """
    filled = 0
    for table, columns in ADDED_COLUMNS.items():
        if table not in existing_tables:
            continue
        present = {c["name"] for c in inspector.get_columns(table)}
        wanted = [
            column for column, ddl_type in columns.items()
            if column in present
            and ("CHAR" in ddl_type.upper() or "TEXT" in ddl_type.upper())
            and "DEFAULT ''" in ddl_type
        ]
        if not wanted:
            continue

        # One statement per table rather than one per column.
        #
        # This used to run an UPDATE for each column — thirty-six of them
        # across the schema, each a full scan looking for NULLs that were
        # filled the first time this ever ran. That is thirty-six round trips
        # and thirty-six scans to write nothing, and it is paid on every cold
        # start rather than once at deployment.
        #
        # The condition is the same and so is the result: a row is touched
        # only if one of these columns is NULL, and each column is set to the
        # value its DEFAULT would have given it.
        sets = ", ".join(f"{c} = COALESCE({c}, '')" for c in wanted)
        where = " OR ".join(f"{c} IS NULL" for c in wanted)
        done = conn.execute(text(
            f"UPDATE {table} SET {sets} WHERE {where}")).rowcount
        if done:
            log.info("Filled NULLs in %s row(s) of %s (%s)",
                     done, table, ", ".join(wanted))
            filled += 1
    return filled


def _add_tenant_columns(conn, inspector, existing_tables) -> int:
    """Add `pharmacy_id` to every table the models say is tenant-scoped.

    Read from the mappers rather than listed in ADDED_COLUMNS, for the same
    reason the filter itself is automatic: seventy-three hand-written entries is
    seventy-three chances to omit one, and the omission does not fail — it
    produces a table whose rows belong to nobody and are therefore invisible to
    everybody.

    Nullable on purpose. The backfill that follows fills them; a NOT NULL added
    ahead of that takes the deployment down instead of the data.
    """
    from .database import Base
    from .tenancy import TenantMixin

    added = 0
    for mapper in Base.registry.mappers:
        cls = mapper.class_
        if not issubclass(cls, TenantMixin):
            continue
        table = cls.__tablename__
        if table not in existing_tables:
            continue                      # create_all builds it complete
        present = {c["name"] for c in inspector.get_columns(table)}
        if "pharmacy_id" in present:
            continue
        conn.execute(text(f"ALTER TABLE {table} ADD COLUMN pharmacy_id INTEGER"))
        log.info("Added column %s.pharmacy_id", table)
        added += 1
    return added


from datetime import datetime  # noqa: E402  (only the numbering pass needs it)


def _hash_the_portal_codes(conn, existing_tables: set) -> int:
    """Move the patients' plaintext portal codes into a hash.

    `patients.portal_code` was a VARCHAR(8) holding the working four digits to
    every patient portal in the shop, in the clear, in every backup. The
    application already hashed staff PINs properly — this was the weaker of
    two patterns we already owned, and spreading it to the suppliers, the
    prescribers and the drivers would have made four of it.

    So each code is hashed the way a staff PIN is and written to
    `portal_pin_hash`, and the plaintext column is blanked in the same
    statement. Nothing is lost: the patient's code does not change, and the
    only thing that stops working is reading it back off a staff screen, which
    is the point.

    Idempotent — a row that already has a hash is skipped — and safe to run on
    a database where nobody has ever been issued a code.
    """
    if "patients" not in existing_tables:
        return 0
    from .services import pins

    rows = conn.execute(text(
        "SELECT id, portal_code FROM patients "
        "WHERE portal_code IS NOT NULL AND portal_code != '' "
        "AND (portal_pin_hash IS NULL OR portal_pin_hash = '')"
    )).fetchall()
    for row in rows:
        conn.execute(
            text("UPDATE patients SET portal_pin_hash = :h, portal_code = '' "
                 "WHERE id = :i"),
            {"h": pins.hash_pin(str(row[1]).strip()), "i": row[0]})
    if rows:
        log.info("Hashed %d patient portal code(s)", len(rows))
    return len(rows)


def _number_the_patients(conn, existing_tables: set) -> int:
    """Give every patient already on file a profile number, then make it unique.

    New patients are numbered as they are written (patient_numbers.py). The
    ones who were here first are numbered by the month they were registered
    and in the order they arrived, continuing from any number already issued
    that month in that pharmacy — so running this twice, or after the counter
    has issued a few, changes nothing that is already right.

    The unique index is created only after every row has a number, and only if
    no pharmacy holds the same number twice; otherwise it is left indexed and
    the clash is logged, rather than refusing to start the application.
    """
    if "patients" not in existing_tables:
        return 0
    # Read the table directly: the inspector's column list was taken before the
    # column was added a few lines up and would say it is not there.
    try:
        rows = conn.execute(text(
            "SELECT id, pharmacy_id, created_at, profile_number FROM patients "
            "ORDER BY pharmacy_id, created_at, id")).fetchall()
    except Exception:                                  # pragma: no cover
        log.warning("patients.profile_number is not readable yet; numbering skipped")
        return 0

    def month(value) -> str:
        if value is None:
            return f"{datetime.utcnow():%y%m}"
        if isinstance(value, str):
            return value[2:4] + value[5:7]             # "2026-08-26 …" -> "2608"
        return f"{value:%y%m}"

    # The highest sequence already issued, per pharmacy and month.
    highest: dict[tuple, int] = {}
    for _id, pharmacy, _created, number in rows:
        number = (number or "").strip()
        if number.startswith("PT") and len(number) > 6 and number[6:].isdigit():
            key = (pharmacy, number[2:6])
            highest[key] = max(highest.get(key, 0), int(number[6:]))

    updates = []
    for pid, pharmacy, created, number in rows:
        if (number or "").strip():
            continue
        key = (pharmacy, month(created))
        highest[key] = highest.get(key, 0) + 1
        updates.append({"n": f"PT{key[1]}{highest[key]:05d}", "id": pid})

    if updates:
        conn.execute(text("UPDATE patients SET profile_number = :n WHERE id = :id"), updates)
        log.info("Numbered %d existing patient(s)", len(updates))

    clash = conn.execute(text(
        "SELECT COUNT(*) FROM (SELECT pharmacy_id, profile_number FROM patients "
        "WHERE profile_number IS NOT NULL "
        "GROUP BY pharmacy_id, profile_number HAVING COUNT(*) > 1) d")).scalar()
    if clash:
        log.warning("patients.profile_number is duplicated %d time(s) within one "
                    "pharmacy; left indexed but not unique", clash)
    else:
        conn.execute(text(
            "CREATE UNIQUE INDEX IF NOT EXISTS uq_patients_tenant_profile_number "
            "ON patients (pharmacy_id, profile_number)"))
    return len(updates)


def _how_it_was_supplied(conn, existing_tables: set) -> int:
    """Fill in how every dispensing already on file reached the patient, and
    how it was paid for.

    Every fact here is one the database already held and could not be asked
    for: a waybill against the sale means it was driven, a gap between
    dispensing and collection means it waited on the shelf, and the sale's own
    tenders say how it was settled. Nothing is guessed and nothing is asked of
    anybody — see services/supply_facts.py.

    Done in SQL rather than through the ORM because it touches every
    dispensing in the shop, and idempotent: a row that already carries an
    answer is left alone, so a pharmacy that has been running the new code for
    a week does not have last week rewritten under it.
    """
    if "dispensings" not in existing_tables:
        return 0

    filled = 0
    # Driven: a waybill exists against the sale this dispensing was part of.
    if "waybills" in existing_tables:
        filled += conn.execute(text(
            "UPDATE dispensings SET supply_type = 'delivery' "
            "WHERE (supply_type IS NULL OR supply_type = '') "
            "AND sale_id IS NOT NULL AND sale_id IN "
            "(SELECT sale_id FROM waybills WHERE sale_id IS NOT NULL)"
        )).rowcount or 0

    # Handed over in the same visit, against waited on the shelf. Thirty
    # minutes is the line; anything in between is a queue.
    filled += conn.execute(text(
        "UPDATE dispensings SET supply_type = 'counter' "
        "WHERE (supply_type IS NULL OR supply_type = '') "
        "AND collected_at IS NOT NULL AND dispensed_at IS NOT NULL "
        "AND collected_at <= dispensed_at"
    )).rowcount or 0
    filled += conn.execute(text(
        "UPDATE dispensings SET supply_type = 'will_call' "
        "WHERE supply_type IS NULL OR supply_type = ''"
    )).rowcount or 0

    # How it was paid, from the sale's own tenders.
    if "sale_tenders" in existing_tables and "sales" in existing_tables:
        # Moved onto the customer's ledger. First, because such a sale keeps
        # its pending status and would otherwise be called "not yet paid":
        # the pharmacy is owed the money on an account rather than still
        # expecting it at the counter. Same order as
        # services/supply_facts.payment_of, so the backfill and the live code
        # cannot give one row two different answers.
        conn.execute(text(
            "UPDATE dispensings SET payment_type = 'account' "
            "WHERE (payment_type IS NULL OR payment_type = '') "
            "AND sale_id IN (SELECT id FROM sales "
            "                WHERE transferred_at IS NOT NULL)"))
        conn.execute(text(
            "UPDATE dispensings SET payment_type = 'unpaid' "
            "WHERE (payment_type IS NULL OR payment_type = '') "
            "AND sale_id IN (SELECT id FROM sales "
            "                WHERE status IN ('pending', 'part_paid'))"))
        # One method on the sale, so that is the method.
        conn.execute(text(
            "UPDATE dispensings SET payment_type = ("
            "  SELECT MIN(t.method) FROM sale_tenders t "
            "  WHERE t.sale_id = dispensings.sale_id AND NOT t.is_change) "
            "WHERE (payment_type IS NULL OR payment_type = '') "
            "AND sale_id IS NOT NULL AND ("
            "  SELECT COUNT(DISTINCT t.method) FROM sale_tenders t "
            "  WHERE t.sale_id = dispensings.sale_id AND NOT t.is_change) = 1"))
        # More than one, which is ordinary in a dual-currency market.
        conn.execute(text(
            "UPDATE dispensings SET payment_type = 'split' "
            "WHERE (payment_type IS NULL OR payment_type = '') "
            "AND sale_id IS NOT NULL AND ("
            "  SELECT COUNT(DISTINCT t.method) FROM sale_tenders t "
            "  WHERE t.sale_id = dispensings.sale_id AND NOT t.is_change) > 1"))
        # Settled with no tender against it at all.
        #
        # THIS SAID 'account', AND THAT WAS WRONG FOR MOST OF THEM.
        #
        # The reasoning was that money with no tender behind it went to the
        # patient's ledger rather than into a drawer. One sale in a hundred is
        # like that. The ordinary case — one patient paying one way, in full —
        # goes through the till's single-tender path, which stamps
        # `payment_method` on the sale and writes no tender, by design:
        # nothing asks a settled single payment to be broken down again.
        #
        # So this labelled every ordinary cash sale in the shop's history "On
        # account", on the patient's own app, on the dispensing history a
        # pharmacist answers a query from, and in the report behind "is
        # delivery worth doing". Eighteen sales on the development database
        # said `cash` on the sale and `account` on the dispensing behind it.
        #
        # The sale's own method is the record of those, and it is a true one.
        conn.execute(text(
            "UPDATE dispensings SET payment_type = ("
            "  SELECT LOWER(s.payment_method) FROM sales s "
            "  WHERE s.id = dispensings.sale_id) "
            "WHERE (payment_type IS NULL OR payment_type = '') "
            "AND sale_id IS NOT NULL "
            "AND ("
            "  SELECT LOWER(COALESCE(s.payment_method, '')) FROM sales s "
            "  WHERE s.id = dispensings.sale_id) IN "
            "  ('cash', 'card', 'mobile_money', 'medical_aid', 'loyalty', "
            "   'account', 'split')"))

        # And correcting the rows the clause above already wrote.
        #
        # Narrow on purpose. Only a row this backfill called 'account', whose
        # sale has no tender to contradict, which was never transferred to a
        # ledger, and whose sale names a different method. Anything else is
        # left exactly as it is: a row somebody has since corrected by hand,
        # or a genuine account sale, must not be rewritten by a repair.
        #
        # Safe to re-run, and safe in principle, because `payment_type` is a
        # cache of a fact the sale holds. Re-deriving a cache from its source
        # is what supply_facts.settle does every time a sale is settled.
        corrected = conn.execute(text(
            "UPDATE dispensings SET payment_type = ("
            "  SELECT LOWER(s.payment_method) FROM sales s "
            "  WHERE s.id = dispensings.sale_id) "
            "WHERE payment_type = 'account' "
            "AND sale_id IS NOT NULL "
            "AND NOT EXISTS ("
            "  SELECT 1 FROM sale_tenders t "
            "  WHERE t.sale_id = dispensings.sale_id AND NOT t.is_change) "
            "AND sale_id IN ("
            "  SELECT id FROM sales WHERE transferred_at IS NULL "
            "  AND LOWER(COALESCE(payment_method, '')) IN "
            "  ('cash', 'card', 'mobile_money', 'medical_aid', 'loyalty', "
            "   'split'))")).rowcount or 0
        if corrected:
            log.info("Corrected %d dispensing(s) recorded as paid on account "
                     "that the sale says were paid another way", corrected)

    if filled:
        log.info("Filled in how %d dispensing(s) were supplied", filled)
    return filled


def _sale_lines_follow_their_sale(conn, existing_tables: set[str]) -> int:
    """Put every sale line in the same pharmacy as its sale.

    FATAL BY DESIGN: a sale line stamped to the wrong pharmacy, or to
    none, is a row one tenant can read and another cannot account for.
    Isolation is the one thing worse to get wrong than to be down for.

    The invoice importer set the pharmacy on each sale and left it off the
    lines, so the lines took whichever pharmacy the importing session happened
    to be in. On the CareXpress import that was the wrong one for 70,305 of
    80,116 lines: the pharmacy could not see the detail of its own invoices —
    every report that reads sale lines returned nothing or the wrong figures —
    while another tenant in the same database could.

    One statement, on the join both tables already index.
    """
    if not {"sale_items", "sales"} <= existing_tables:
        return 0
    cols = {c["name"] for c in inspect(conn).get_columns("sale_items")}
    if "pharmacy_id" not in cols:
        return 0
    result = conn.execute(text("""
        UPDATE sale_items SET pharmacy_id = (
            SELECT s.pharmacy_id FROM sales s WHERE s.id = sale_items.sale_id)
        WHERE sale_id IN (
            SELECT si.sale_id FROM sale_items si JOIN sales s2 ON s2.id = si.sale_id
            WHERE COALESCE(si.pharmacy_id, -1) <> COALESCE(s2.pharmacy_id, -1))
    """))
    moved = result.rowcount or 0
    if moved:
        log.info("Moved %s sale line(s) to the pharmacy of their sale", moved)
    return 1 if moved else 0


def _entries_follow_their_sale(conn, existing_tables: set[str]) -> int:
    """Give every posted sale entry the branch the sale was rung up at.

    FATAL BY DESIGN: a ledger entry belonging to no pharmacy is money
    that reconciles for nobody. Same reasoning as the sale lines above.

    `journal_entries.branch_id` is new, so without this every entry a pharmacy
    already holds is unallocated and a branch income statement starts empty on
    the morning this ships — which reads as "this branch has never sold
    anything" rather than as "the column is new", and is the kind of zero
    somebody escalates.

    Only the entries whose source document names a branch can be placed. A bank
    charge has no branch and must stay NULL; guessing one would put group costs
    in whichever shop the guess landed on and quietly make four branch
    statements that do not add up to the group's.

    Sales only, deliberately. Receipts, credit notes and stock entries each name
    their branch on a different table, and one join per source document type is
    a migration that can only be verified one source at a time. Sales are the
    volume, and the rest arrive branched from today because `ledger.post` now
    takes the branch from the document it is posting.
    """
    if not {"journal_entries", "sales"} <= existing_tables:
        return 0
    entry_cols = {c["name"] for c in inspect(conn).get_columns("journal_entries")}
    sale_cols = {c["name"] for c in inspect(conn).get_columns("sales")}
    if "branch_id" not in entry_cols or "branch_id" not in sale_cols:
        return 0
    result = conn.execute(text("""
        UPDATE journal_entries SET branch_id = (
            SELECT s.branch_id FROM sales s WHERE s.id = journal_entries.source_id)
        WHERE source = 'sale' AND branch_id IS NULL
          AND source_id IN (SELECT id FROM sales WHERE branch_id IS NOT NULL)
    """))
    placed = result.rowcount or 0
    if placed:
        log.info("Placed %s journal entr(ies) at the branch of their sale", placed)
    return 1 if placed else 0


def _nobody_works_at_another_pharmacy(conn, existing_tables: set[str]) -> int:
    """Take away a branch that belongs to somebody else's pharmacy.

    FATAL BY DESIGN: this is who may see whose data. A server that comes
    up with staff attached to the wrong pharmacy is worse than one that
    does not come up.

    A user's branch narrows what they see: their shop's takings, their shop's
    shelves, their shop's paperwork. Tenancy narrows it first, to their own
    pharmacy. Hold a branch belonging to ANOTHER pharmacy and the two filters
    have no overlap at all, so every branch scoped screen and every branch
    scoped report comes back empty. Nothing errors. Nothing looks broken. The
    person simply signs in to a product with no data in it and concludes the
    import did not work.

    Found on eleven production users across three tenants, including nine
    staff of one pharmacy who all pointed at the first pharmacy's only branch.
    How they got there is not recoverable from the data and does not change
    what has to happen to them.

    THE BRANCH IS CLEARED RATHER THAN GUESSED

    Moving them to their own pharmacy's default branch would assert which shop
    a person works in, and nothing here knows that. A null branch is already
    defined as "every branch of their own pharmacy" (see User.branch_id and
    branch_scope), which is what every user had before the column existed. It
    is the honest answer and it is the one that cannot put somebody at the
    wrong counter. Whoever runs the pharmacy can then place them, and now has
    a screen to do it on.

    It cannot leak anything: tenancy still holds, so "every branch" means every
    branch of the pharmacy they belong to and no other.
    """
    if not {"users", "branches"} <= existing_tables:
        return 0
    cols = {c["name"] for c in inspect(conn).get_columns("users")}
    if not {"branch_id", "pharmacy_id"} <= cols:
        return 0
    result = conn.execute(text("""
        UPDATE users SET branch_id = NULL
        WHERE branch_id IS NOT NULL
          AND branch_id IN (SELECT b.id FROM branches b
                            WHERE COALESCE(b.pharmacy_id, -1)
                               <> COALESCE(users.pharmacy_id, -2))
    """))
    freed = result.rowcount or 0
    if freed:
        log.info("Cleared a branch belonging to another pharmacy from %s user(s)",
                 freed)
    return 1 if freed else 0


def _batch_costs_are_per_unit(conn, existing_tables: set[str]) -> int:
    """Divide a batch cost that is plainly a PACK cost by the pack size.

    `stock_batches.unit_cost` sits beside `quantity_received` and
    `quantity_remaining`, both of which count dispensable units, and its own
    name says per unit. Three writers put `product.cost_price` in it, which is
    what a PACK cost, so the column ended up holding both meanings: on this
    client's data 488 rows read as per unit, 73 as per pack, and 101 as
    neither. Every reader that multiplies quantity by cost was over by the
    pack size on that second group.

    The writers are fixed. This is the rows already written.

    ONLY THE ONES THAT CANNOT BE ANYTHING ELSE

    Not "equals the catalogue's pack cost". That was the first rule and it was
    too weak, because a price loaded last year no longer matches the column it
    was copied from: it left a product page reading a margin of minus seven
    hundred per cent.

    The test is magnitude, which cannot be argued with. Where a pack holds
    four units or more, a PER UNIT cost is at most a quarter of the pack cost.
    So a stored figure of half the pack cost or more cannot be a unit cost at
    all, whatever has happened to prices since. One of these rows holds 11.50
    against a product whose whole pack of a hundred costs 8.25; that is not a
    unit price that has drifted, it is a pack price in the wrong column.

    Packs of two or three are left alone deliberately. There the two meanings
    are only two or three times apart, the test would have no margin of
    safety, and the money at stake is the smallest of any group.

    Rows that are neither are left alone too. They are most likely genuine
    costs from a delivery at a different price, and a heuristic that rewrites
    them would be guessing at money to make a column tidier.

    The divisor is floored at one so a row whose product says zero units to a
    pack cannot divide by zero, which matches how the model floors it.
    """
    if not {"stock_batches", "products"} <= existing_tables:
        return 0
    cols = {c["name"] for c in inspect(conn).get_columns("stock_batches")}
    if "unit_cost" not in cols:
        return 0
    result = conn.execute(text("""
        UPDATE stock_batches SET unit_cost = unit_cost / p.per_pack
        FROM (SELECT id,
                     CASE WHEN COALESCE(units_per_pack, 1) > 1
                          THEN units_per_pack ELSE 1 END AS per_pack,
                     COALESCE(cost_price, 0) AS cost_price
              FROM products) AS p
        WHERE p.id = stock_batches.product_id
          AND p.per_pack >= 4
          AND p.cost_price > 0
          AND COALESCE(stock_batches.unit_cost, 0) >= p.cost_price * 0.5
    """) if conn.dialect.name != "sqlite" else text("""
        UPDATE stock_batches SET unit_cost = unit_cost / (
            SELECT CASE WHEN COALESCE(p.units_per_pack, 1) > 1
                        THEN p.units_per_pack ELSE 1 END
            FROM products p WHERE p.id = stock_batches.product_id)
        WHERE COALESCE(unit_cost, 0) > 0
          AND EXISTS (SELECT 1 FROM products p
                      WHERE p.id = stock_batches.product_id
                        AND COALESCE(p.units_per_pack, 1) >= 4
                        AND COALESCE(p.cost_price, 0) > 0
                        AND stock_batches.unit_cost >= p.cost_price * 0.5)
    """))
    fixed = result.rowcount or 0
    if fixed:
        log.info("Divided %s batch cost(s) that held a pack price by the pack size",
                 fixed)
    return 1 if fixed else 0


def _departments_that_dispense(conn, existing_tables: set[str]) -> int:
    """Decide, once, which departments the dispensary should offer.

    Every department arrived switched on, which is the safe default for a
    column being added — nothing disappears from anybody's screen on upgrade.
    It is the wrong answer for a real catalogue: CareXpress's sixteen thousand
    lines are one pharmacy's whole shop, and a dispenser searching for a
    medicine was offered Minute Maid, hair food and phone credit.

    So each department is judged on what is actually filed in it: a department
    that is mostly medicine dispenses, one that is mostly shop does not. Run
    once, on the upgrade that adds the column, and never again — after that the
    switch belongs to the pharmacy.
    """
    if not {"stock_categories", "products"} <= existing_tables:
        return 0
    cols = {c["name"] for c in inspect(conn).get_columns("stock_categories")}
    if "dispensable" not in cols:
        return 0
    # Only on the upgrade that adds the column: a row that has been decided
    # already is left alone.
    # Bound, never written as `= 0`. SQLite has no boolean type and compares it
    # to an integer happily; PostgreSQL refuses — "operator does not exist:
    # boolean = integer" — and refuses it during startup, so the whole service
    # fails to boot on a migration that every local check passed. That is the
    # second time this exact shape has stopped production; the parameter is
    # adapted by the driver, which is the only spelling both databases read.
    already = conn.execute(
        text("SELECT COUNT(*) FROM stock_categories WHERE dispensable = :off"),
        {"off": False}).scalar()
    if already:
        return 0
    rows = conn.execute(text("""
        SELECT c.id,
               COUNT(p.id) AS total,
               SUM(CASE WHEN p.category = 'medicine' OR COALESCE(p.schedule, 0) > 0
                        THEN 1 ELSE 0 END) AS medicines
        FROM stock_categories c
        LEFT JOIN products p ON p.category_id = c.id
        GROUP BY c.id
    """)).all()
    switched = 0
    for category_id, total, medicines in rows:
        # An empty department is left on: there is nothing in it to judge, and
        # a pharmacy that has just created one is about to file medicines there.
        if not total:
            continue
        if (medicines or 0) / total >= 0.3:
            continue
        conn.execute(text("UPDATE stock_categories SET dispensable = :off WHERE id = :i"),
                     {"off": False, "i": category_id})
        switched += 1
    if switched:
        log.info("%s department(s) taken out of the dispensary's medicine search", switched)
    return 1 if switched else 0


def _imported_dispensings_are_not_on_the_shelf(conn, existing_tables: set[str]) -> int:
    """Take imported history off the will-call shelf.

    A will-call bag is medicine dispensed and not yet handed over. The script
    importer left `collected_at` empty on every row it wrote, so a year and a
    half of CareXpress's history — 53,205 dispensings — became bags apparently
    waiting on a shelf, and the screen a dispenser uses to find today's three
    could not show them.

    Matched on the import's own mark rather than on age: a real bag can be
    months old, and guessing by date would hand over somebody's medicine on
    paper. They are collected as at the moment they were dispensed, which is
    what happened.
    """
    if not {"dispensings", "prescription_items", "prescriptions"} <= existing_tables:
        return 0
    result = conn.execute(text("""
        UPDATE dispensings SET collected_at = dispensed_at
        WHERE collected_at IS NULL
          AND sale_id IS NULL
          AND prescription_item_id IN (
              SELECT pi.id FROM prescription_items pi
              JOIN prescriptions p ON p.id = pi.prescription_id
              WHERE p.notes LIKE 'Imported from %')
    """))
    cleared = result.rowcount or 0
    if cleared:
        log.info("Took %s imported dispensing(s) off the will-call shelf", cleared)
    return 1 if cleared else 0


def _demos_say_so(conn) -> int:
    """Mark the demonstration tenants, which until now were known by name.

    demo_tenant.py calls the demo "RX5000 Demonstration Pharmacy" and renames
    it to "... (abandoned <when>)" when a demo ends, so anything wanting to
    exclude it was matching a string somebody else owned. The patient app's
    directory is the first screen in this product that lists the estate, and a
    prospect's practice shop turning up in a real patient's pharmacy picker is
    exactly what a name match stops catching the day the name changes.

    Advisory: the column exists either way, and until this runs the directory
    simply shows one row it should not.
    """
    done = conn.execute(text(
        "SELECT COUNT(*) FROM pharmacies WHERE is_demo = TRUE")).scalar()
    if done:
        return 0
    result = conn.execute(text(
        "UPDATE pharmacies SET is_demo = TRUE "
        "WHERE name LIKE 'RX5000 Demonstration Pharmacy%'"))
    marked = result.rowcount or 0
    if marked:
        log.info("Marked %s demonstration tenant(s)", marked)
    return 1 if marked else 0


def _codes_say_what_they_lent(conn) -> int:
    """Mark the taught codes a product is wearing as its main barcode.

    Adoption is older than the flag that records it. Any product with no
    barcode took the first code it was taught, and nothing wrote down that the
    code had been borrowed rather than entered, so removing the taught code
    left the product still answering to it with no row to show why.

    Reconstructed rather than guessed: `link` has always been the only writer
    of this table and `product.barcode = scan.code` the only adoption, and it
    only ever happened for a single-unit code onto a product whose barcode was
    blank. A row whose code is now its product's main barcode, at pack size
    one, is that adoption and nothing else.

    Advisory. Until it runs, the codes already adopted behave as they did
    before: removing one leaves the main barcode behind.
    """
    result = conn.execute(text("""
        UPDATE product_barcodes
           SET adopted_primary = TRUE
         WHERE adopted_primary <> TRUE
           AND pack_size = 1
           AND EXISTS (SELECT 1 FROM products p
                        WHERE p.id = product_barcodes.product_id
                          AND p.barcode = product_barcodes.code
                          AND p.barcode <> '')
    """))
    marked = result.rowcount or 0
    if marked:
        log.info("Marked %s taught code(s) as the product's main barcode", marked)
    return 1 if marked else 0


def _the_bypass_stays_on_where_a_funder_allowed_it(conn, existing_tables) -> int:
    """Turn the override back on for the funds that already allowed one.

    The column it fills starts at no for every fund, which is their 6.3.2
    ("must not be allowed by default and should only be enabled for specific
    providers"). Taken literally on a live database that would withdraw the
    bypass from the funds whose claims it is currently carrying - Generation
    Health among them - and those claims would come back NX1233, no biometric
    data and nothing accepted in place of it.

    The permission is already in the database, in the funder's own words: a
    claim this provider sent with WRKFW on it that they answered NX1222.
    Nothing else counts, and a reply that said NX1222 and refused the override
    in the same breath - which is what First Mutual's looks like - counts for
    nothing.

    Advisory, and the live rule is the same one: a funder that allows the next
    one is recorded by `claim_switch.learn_their_override_rule` whether this
    ever runs or not. Until it does, those funds send no override, which is
    the safe way round - a claim refused for missing biometrics can be sent
    again, and a provider that bypasses where it may not is the thing their
    sentence forbids.
    """
    if "gateway_transactions" not in existing_tables:
        return 0
    result = conn.execute(text("""
        UPDATE funders
           SET override_enabled = :yes
         WHERE override_enabled <> :yes
           AND accepts_override <> :no
           AND funder_id <> ''
           AND EXISTS (SELECT 1 FROM gateway_transactions g
                        WHERE g.funder_id = funders.funder_id
                          AND g.kind = 'claim'
                          AND g.request_json LIKE '%WRKFW%'
                          AND g.response_json LIKE '%NX1222%'
                          AND g.response_json NOT LIKE '%overrides not allowed%')
    """), {"yes": _true(conn, True), "no": _true(conn, False)})
    turned = result.rowcount or 0
    if turned:
        log.info("The biometric bypass stays enabled at %s fund(s) that "
                 "allowed one in their own answer", turned)
    return 1 if turned else 0


def _a_funder_that_asked_for_a_diagnosis_is_recorded_as_wanting_one(
        conn, existing_tables) -> int:
    """Read the requirement out of the refusals already in the trail.

    BonVie Medical Aid Scheme refused CLM261000048 and CLM261000049 whole on
    25 October 2026 - "Diagnosis is required for each service item" - having
    accepted the member, the provider, the print and every NAPPI code on
    them. Nothing said so before either claim went, and the medicine had
    already gone out.

    The answer is in the database, in the funder's own words, so the flag is
    set from it rather than from a list somebody has to keep. One-way: a
    funder is never recorded as not minding, because every claim that goes
    from here carries a diagnosis and so none of them could prove it.

    Advisory, and the live rule is the same one:
    `claim_switch.learn_their_diagnosis_rule` records the next funder to say
    it whether this ever runs or not.
    """
    if "gateway_transactions" not in existing_tables:
        return 0
    result = conn.execute(text("""
        UPDATE funders
           SET requires_diagnosis = :yes
         WHERE requires_diagnosis <> :yes
           AND funder_id <> ''
           AND EXISTS (SELECT 1 FROM gateway_transactions g
                        WHERE g.funder_id = funders.funder_id
                          AND g.kind = 'claim'
                          AND LOWER(g.response_json) LIKE '%diagnosis is required%')
    """), {"yes": _true(conn, True)})
    asked = result.rowcount or 0
    if asked:
        log.info("%s fund(s) have refused a claim for want of a diagnosis, so "
                 "a dispensing with no ICD-10 is held at the counter for them",
                 asked)
    return 1 if asked else 0


def run_migrations(engine: Engine) -> int:
    applied = 0

    with engine.begin() as conn:
        # THE INSPECTOR READS DOWN THIS CONNECTION, NOT DOWN THE ENGINE.
        #
        # `inspect(engine)` looks like the same thing and is not: it borrows a
        # second connection from the pool for every question it is asked, so
        # it is outside the transaction this function is doing its work in. Two
        # consequences, and both of them have bitten.
        #
        # It cannot see what this transaction has done. DDL is transactional on
        # Postgres, so a column added at the top of this block does not exist
        # as far as another connection is concerned until the COMMIT — which
        # means an inspector on the engine answers about the database as it was
        # before the migration started, however late it is asked.
        #
        # And it is a second session talking at the same time. Seventy-six
        # index checks are a hundred and fifty-two short transactions on that
        # other connection while this one holds its locks open; through a
        # transaction-mode pooler those land on whatever server connection is
        # free, and the result stream of the connection doing the real work
        # came back out of step — `received 2 results from command 'COMMIT'`,
        # on every boot, which is a shop that cannot open.
        inspector = inspect(conn)
        existing_tables = set(inspector.get_table_names())


        for table, columns in RELAXED_NULLABLE.items():
            if table in existing_tables:
                applied += _relax_not_null(conn, inspector, table, columns)

        for table, columns in ADDED_COLUMNS.items():
            if table not in existing_tables:
                continue  # create_all will build it with every column
            present = {c["name"] for c in inspector.get_columns(table)}
            for column, ddl_type in columns.items():
                if column in present:
                    continue
                conn.execute(text(
                    f"ALTER TABLE {table} ADD COLUMN {column} "
                    f"{_portable(ddl_type, conn.dialect.name)}"
                ))
                log.info("Added column %s.%s", table, column)
                applied += 1

        applied += _add_tenant_columns(conn, inspector, existing_tables)
        applied += _fill_null_text(conn, inspector, existing_tables)
        applied += _number_the_patients(conn, existing_tables)
        applied += _untangle_account_codes(conn, inspector, existing_tables)
        applied += _per_tenant_numbers(conn, inspector, existing_tables)
        applied += _sale_lines_follow_their_sale(conn, existing_tables)
        applied += _nobody_works_at_another_pharmacy(conn, existing_tables)
        applied += _entries_follow_their_sale(conn, existing_tables)
        applied += _settings_belong_to_a_pharmacy(conn, inspector, existing_tables)
        applied += _batches_out_of_the_notes(conn, inspector, existing_tables)
        # A FRESH INSPECTOR, ON THIS CONNECTION.
        #
        # Fresh, because the one above has been answering questions since
        # before the columns at the top of this function existed and keeps
        # what it learned. `_create_indexes` skips any index whose columns it
        # cannot see, so an index on a column added in the same pass was
        # silently postponed to the NEXT boot — and a production API restarts
        # rarely enough for "next boot" to mean weeks. The index on
        # sale_tenders.shift_id is on the cash-up's path, which is the query a
        # manager waits for at the end of a shift.
        #
        # On this connection for the reason given where `inspector` is made:
        # asking the engine instead asks a session that cannot see this
        # transaction's work, so the postponement it was written to fix
        # carried on happening, and the asking itself took the server down.
        applied += _create_indexes(conn, inspect(conn), existing_tables)

    # The tidying passes run in their own transactions, and a failure in one is
    # logged rather than raised.
    #
    # These are advisory: naming a product that has no name, guessing which
    # accounts are cash. None of them is a schema change and nothing downstream
    # is broken if one is skipped. Inside the block above they were fatal, and
    # because migrations run in the startup lifespan, "fatal" means the API does
    # not boot at all, which is what `is_cash = 1` did to production while
    # every local check stayed green, SQLite having no opinion about comparing a
    # boolean to an integer.
    #
    # Schema changes stay in the block above and stay fatal, deliberately: a
    # server running against a table that is missing a column should stop, not
    # answer 500 to one screen in nine.
    for label, needs, fix in [
        ("naming unnamed products", "products", _name_the_nameless),
        ("classifying cash accounts", "accounts", _mark_cash_accounts),
        # Filling in how existing dispensings were supplied and paid for.
        # ADVISORY, and it was not, which took production down: it ran inside
        # the fatal block and a boolean compared to an integer — the very
        # fault the note above describes, made a second time — stopped the
        # API booting at all. Nothing downstream breaks if this is skipped:
        # the columns exist, they are simply empty, and the screens that read
        # them say "Not recorded" until it succeeds on a later boot.
        ("filling in how dispensings were supplied", "dispensings",
         lambda conn: _how_it_was_supplied(conn, existing_tables)),
        ("naming the payment instruments", "sale_tenders",
         lambda conn: _name_the_instruments(
             conn, inspect(conn), existing_tables)),
        ("hashing the patients' portal codes", "patients",
         lambda conn, _f=_hash_the_portal_codes: _f(conn, existing_tables)),
        ("untangling remittance notes", "remittances",
         lambda conn, _f=_unmix_remittance_notes: _f(conn, existing_tables)),
        ("correcting per-unit batch costs", "stock_batches",
         lambda conn, _f=_batch_costs_are_per_unit: _f(conn, existing_tables)),
        ("marking dispensing departments", "stock_categories",
         lambda conn, _f=_departments_that_dispense: _f(conn, existing_tables)),
        ("taking imported dispensings off the shelf", "dispensings",
         lambda conn, _f=_imported_dispensings_are_not_on_the_shelf: _f(conn, existing_tables)),
        ("marking the demonstration tenants", "pharmacies", _demos_say_so),
        ("marking which taught codes were adopted", "product_barcodes",
         _codes_say_what_they_lent),
        # BOTH OF THESE WERE IN THE FATAL BLOCK, and neither belonged there.
        #
        # `qa/a-migration-runs-on-postgres-too.py` is the guard for exactly
        # this and it could not see them: it reads each function by matching up
        # to the NEXT `def`, so whichever backfill happened to be last in the
        # file was never checked at all. The currency one had been sitting
        # there since it was written. The guard now anchors on the end of the
        # file as well, and the two came out together.
        ("filling claim currencies from their sale", "claims",
         lambda conn, _f=_claims_know_their_currency: _f(conn, existing_tables)),
        ("clearing the verdict on drawers nobody counted", "shifts",
         lambda conn, _f=_an_uncounted_drawer_has_no_verdict:
             _f(conn, existing_tables)),
        ("keeping the bypass on where a funder allowed one", "funders",
         lambda conn, _f=_the_bypass_stays_on_where_a_funder_allowed_it:
             _f(conn, existing_tables)),
        ("recording which funders ask for a diagnosis", "funders",
         lambda conn,
         _f=_a_funder_that_asked_for_a_diagnosis_is_recorded_as_wanting_one:
             _f(conn, existing_tables)),
        ("naming the session as the actor on older audit rows", "audit_logs",
         lambda conn, _f=_an_audit_row_without_an_actor_was_the_session:
             _f(conn, existing_tables)),
        ("giving older transfers a note of their own", "branch_transfers",
         lambda conn, _f=_every_transfer_was_its_own_note:
             _f(conn, existing_tables)),
        ("making room to record a refusal in full", "step_up_grants",
         lambda conn, _f=_a_refusal_needs_room_for_a_sentence:
             _f(conn, existing_tables)),
        ("forgetting a fund that was only our own guess echoed back",
         "patients",
         lambda conn, _f=_a_fund_we_asked_under_is_not_a_fund_they_named:
             _f(conn, existing_tables)),
        ("grouping the scheme rows into the societies they belong to",
         "medical_aids",
         lambda conn, _f=_a_scheme_row_belongs_to_a_society:
             _f(conn, existing_tables)),
    ]:
        if needs not in existing_tables:
            continue
        try:
            with engine.begin() as conn:
                applied += fix(conn)
        except Exception:  # noqa: BLE001 - advisory, never worth the server
            log.exception("Skipped %s; the server is starting anyway", label)

    _say_if_sqlite_holds_an_estate(engine)
    return applied


def _say_if_sqlite_holds_an_estate(engine: Engine) -> None:
    """Warn when this file breaks the assumption the numbering rests on.

    `PER_TENANT_NUMBERS` above moves every document number to a per-pharmacy
    index, and on SQLite it cannot drop the estate-wide one that was there
    first: a table constraint needs the table rebuilt, and the reasoning for
    leaving it is that a SQLite file here serves one pharmacy.

    A developer's file does not. Every demonstration sign-up makes another
    pharmacy, and after a few dozen the file holds an estate while still
    carrying constraints that are unique across all of it. What follows is a
    dispensing to a medical aid answering 500 with "Something went wrong at our
    end", because a claim number free in THIS pharmacy is taken in another —
    and nothing connects that failure to this decision, which is how it cost an
    afternoon.

    Said on every boot rather than during the migration that made the choice,
    because that migration runs once and this stays true afterwards.
    """
    if not engine.dialect.name.startswith("sqlite"):
        return
    try:
        with engine.begin() as conn:
            shops = conn.execute(text("SELECT COUNT(*) FROM pharmacies")).scalar()
            if (shops or 0) <= 1:
                return
            # WHICH ONES, AND ONLY IF ANY.
            #
            # This warned on every boot of every multi-pharmacy SQLite file,
            # whatever its tables actually carried. Once the constraints have
            # been taken off — tools/estate_wide_numbers.py does that — the
            # sentence is simply untrue, and a warning that is untrue on every
            # boot is a warning nobody reads on the boot it matters.
            #
            # So it asks. `sqlite_master` holds each table's CREATE statement
            # verbatim, and a single-column UNIQUE is in that text.
            inspector = inspect(conn)
            stuck = []
            for table, column in PER_TENANT_NUMBERS:
                sql = conn.execute(text(
                    "SELECT sql FROM sqlite_master WHERE type='table' "
                    "AND name = :t"), {"t": table}).scalar()
                if not sql:
                    continue
                if re.search(r"UNIQUE\s*\(\s*[\"`\[]?"
                             + re.escape(column) + r"[\"`\]]?\s*\)",
                             sql, re.IGNORECASE):
                    stuck.append(f"{table}.{column}")
                    continue
                if any(i.get("unique") and i["column_names"] == [column]
                       and not i["name"].startswith(f"uq_{table}_tenant_")
                       for i in inspector.get_indexes(table)):
                    stuck.append(f"{table}.{column}")
    except Exception:  # noqa: BLE001 - a fresh file has no table yet
        return
    if stuck:
        log.warning(
            "This SQLite file holds %d pharmacies and %d document number(s) "
            "are still unique across the WHOLE file: %s. SQLite cannot drop an "
            "estate-wide constraint without rebuilding the table, so a number "
            "free in one pharmacy may be refused because another holds it, and "
            "a dispensing to a scheme answers 500 for that reason and no "
            "other. It does not happen on Postgres. Run "
            "tools/estate_wide_numbers.py, use one file per pharmacy, or run "
            "against Postgres.", shops, len(stuck), ", ".join(stuck))


def _claims_know_their_currency(conn, existing_tables: set[str]) -> int:
    """Fill a claim's currency from the sale it was raised against.

    ADVISORY, NOT FATAL. A claim with no currency is readable — every screen
    that shows one claim gets the currency from the sale behind it, as they all
    did before this column existed. What the column fixes is SUMMING claims,
    where forgetting that join silently adds USD to ZWG. So a backfill that
    cannot run leaves the product exactly where it was rather than refusing to
    start.

    Written as one UPDATE against the sale rather than a loop: a pharmacy with
    four hundred thousand claims is a four hundred thousand round trip
    migration otherwise, run while the till is waiting to open.
    """
    if "claims" not in existing_tables or "sales" not in existing_tables:
        return 0
    try:
        done = conn.execute(text(
            "UPDATE claims SET currency_code = ("
            "  SELECT UPPER(s.currency_code) FROM sales s"
            "  WHERE s.id = claims.sale_id AND s.currency_code IS NOT NULL"
            "    AND s.currency_code <> ''"
            ") "
            "WHERE (claims.currency_code IS NULL OR claims.currency_code = '')"
            "  AND claims.sale_id IS NOT NULL"
            "  AND EXISTS ("
            "    SELECT 1 FROM sales s WHERE s.id = claims.sale_id"
            "      AND s.currency_code IS NOT NULL AND s.currency_code <> ''"
            "  )"
        )).rowcount or 0
        if done:
            log.info("Filled the currency on %d claim(s) from their sale", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not fill claim currencies from their sales (%s). Claims "
            "still read their currency from the sale behind them, as they "
            "always have; what is missing is the ability to add two claims up "
            "without that join.", exc)
        return 0


def _a_refusal_needs_room_for_a_sentence(conn,
                                         existing_tables: set[str]) -> int:
    """Widen `step_up_grants.reason`, which was too narrow for what it stores.

    It holds a sentence written for a person to read, and the longest one
    `stepup.request` writes is 193 characters PLUS THE NAME IT NAMES,
    against `varchar(200)` - so it overflowed for anybody called more than
    seven characters, which is almost everybody. A cashier who typed a
    colleague's code at the authorisation prompt - the ordinary mistake that
    message exists to explain - got "Something went wrong at our end. Quote
    08874886" instead of the explanation. The refusal was correct; recording
    it is what failed, and the 500 replaced it.

    WHY NOTHING CAUGHT IT. SQLite ignores a column's declared width entirely,
    so every local test and every guard inserted the 266 characters happily.
    It can only fail on Postgres, which is where the pharmacies are. That is
    the whole reason the portability guard exists.

    ADVISORY, and the code clamps to 1000 either way, so if this never runs
    the worst case is a refusal recorded with its tail cut off rather than a
    500. On SQLite there is nothing to do: the width was never enforced.
    """
    if "step_up_grants" not in existing_tables:
        return 0
    if not conn.dialect.name.startswith("postgres"):
        return 0
    try:
        # Idempotent: ask what it is now rather than assuming.
        narrow = conn.execute(text(
            "SELECT character_maximum_length FROM information_schema.columns "
            "WHERE table_name = 'step_up_grants' AND column_name = 'reason'"
        )).scalar()
        if narrow is None:
            return 0          # already TEXT, or the column is gone
        conn.execute(text("ALTER TABLE step_up_grants "
                          "ALTER COLUMN reason TYPE TEXT"))
        log.info("Widened step_up_grants.reason from varchar(%s) to text, so "
                 "a refusal can be recorded in full", narrow)
        return 1
    except Exception:  # noqa: BLE001 - advisory
        log.exception("Could not widen step_up_grants.reason")
        return 0


def _an_audit_row_without_an_actor_was_the_session(conn,
                                                   existing_tables: set[str]) -> int:
    """Say who was standing there on rows written before anybody could be named.

    `audit_logs.actor_id` is new, so every historical row has none. Left empty
    it would read as "nobody", and a trail that says nobody did something is
    worse than one that says something honest: a manager scanning a list of
    actions would see a column of blanks and conclude the column is broken.

    Before the acting person existed, the signed-in user genuinely WAS the
    person at the keyboard as far as anything could tell. That is exactly what
    `actor_basis = 'session'` means, so this is not inventing a fact - it is
    writing down the one the row already carried, with its provenance attached.

    `actor_name` is deliberately left empty rather than copied from
    `username`: the screens resolve a name from the id, and a stale copy of a
    name somebody has since changed is the thing that makes two columns
    disagree.

    ADVISORY. If it does not run, the audit screen says "the person signed in"
    for those rows, which is true but less useful.
    """
    if "audit_logs" not in existing_tables:
        return 0
    try:
        done = conn.execute(text(
            "UPDATE audit_logs SET actor_id = user_id, actor_basis = 'session' "
            "WHERE actor_id IS NULL AND user_id IS NOT NULL"
        )).rowcount or 0
        if done:
            log.info("Named the session as the actor on %d historical audit "
                     "row(s)", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not fill in who was standing at the keyboard on audit rows "
            "written before that could be recorded (%s). Those rows show the "
            "signed-in user instead, which is what they always meant; rows "
            "written from here on carry both.", exc)
        return 0


def _every_transfer_was_its_own_note(conn, existing_tables: set[str]) -> int:
    """Give each transfer raised before notes existed a note of its own.

    A transfer used to be one product and one quantity with its own
    reference, so fourteen products travelling in one van were fourteen
    unrelated rows. The document arrived later. Every one of those older rows
    was, honestly, a one-line note - so each gets one, carrying its own
    reference, branches, people and dates.

    WHY NOT LEAVE THEM UNATTACHED

    Every screen that reads a transfer now reads it through its note. A line
    with no note would render with no branches, no dates and no document
    number - a row of blanks where history used to be - and the alternative,
    making every reader fall back to the line's own columns, is the same
    condition handled in nine places instead of once.

    GROUPED BY NOTHING, DELIBERATELY. It is tempting to gather rows that share
    a despatch time and two branches into one note, on the grounds that they
    probably did travel together. They probably did. "Probably" is not a thing
    to write into a document number that a dispute will later be argued from,
    and a note claiming fourteen lines left together when they did not is
    worse than fourteen honest notes saying nobody recorded it that way.

    ADVISORY, as every backfill here is. If it does not run, older transfers
    keep their own columns and show up on the new screens as notes with
    nothing on them; nothing is lost and the next boot tries again.
    """
    if not {"branch_transfers", "transfer_notes"} <= existing_tables:
        return 0
    try:
        done = conn.execute(text(
            "INSERT INTO transfer_notes "
            "  (pharmacy_id, reference, from_branch_id, to_branch_id, status, "
            "   notes, despatched_by_id, despatched_at, counted_by_id, "
            "   counted_at, raised_by_id, created_at) "
            "SELECT t.pharmacy_id, t.reference, t.from_branch_id, "
            "       t.to_branch_id, "
            "       CASE WHEN t.status = 'received' THEN 'closed' "
            "            ELSE t.status END, "
            "       t.notes, t.despatched_by_id, t.despatched_at, "
            "       t.received_by_id, t.received_at, "
            "       COALESCE(t.requested_by_id, t.despatched_by_id), "
            "       t.despatched_at "
            "  FROM branch_transfers t "
            " WHERE t.note_id IS NULL"
        )).rowcount or 0
        if done:
            # Matched back on the reference, which is unique per pharmacy and
            # is the only thing the two rows are guaranteed to share.
            conn.execute(text(
                "UPDATE branch_transfers SET note_id = ("
                "  SELECT n.id FROM transfer_notes n "
                "   WHERE n.reference = branch_transfers.reference "
                "     AND n.pharmacy_id = branch_transfers.pharmacy_id "
                "   LIMIT 1) "
                "WHERE note_id IS NULL"))
            log.info("Gave %d older transfer(s) a note of their own", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not give older transfers a note of their own (%s). They "
            "keep their own columns and will show on the transfer screens "
            "without a document number until this runs.", exc)
        return 0


def _an_uncounted_drawer_has_no_verdict(conn, existing_tables: set[str]) -> int:
    """Clear the zero that said a drawer nobody counted was exactly right.

    `shifts.counted_cash`, `shifts.expected_cash` and `shifts.variance`
    carried a column default of 0.0, so a shift read "counted 0.00, expected
    0.00, out by 0.00" from the moment it opened. That is not an absent figure; it is the figure a drawer gets when
    it HAS been counted and found exact, and it was being reported as such -
    in the cash office list as a green balanced badge, on the till session
    page as "balanced", and on the Z read as "the drawer counted to exactly
    what was expected", which is the sheet that goes in the book.

    `counted_at` is what says a count happened, so where there is no
    `counted_at` there is no verdict and both columns are cleared. Where there
    is one, nothing is touched: those figures were written by the cash-up and
    are real.

    ADVISORY, as every backfill here is. If it cannot run the product is
    exactly where it was; the new code puts nothing more in these columns
    until somebody counts.
    """
    if "shifts" not in existing_tables:
        return 0
    try:
        done = conn.execute(text(
            "UPDATE shifts SET expected_cash = NULL, variance = NULL, "
            "                  counted_cash = NULL "
            "WHERE counted_at IS NULL "
            "  AND (expected_cash IS NOT NULL OR variance IS NOT NULL "
            "       OR counted_cash IS NOT NULL)"
        )).rowcount or 0
        if done:
            log.info("Cleared a false 'balanced' from %d uncounted drawer(s)", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not clear the expected cash and variance on drawers that "
            "were never counted (%s). Those two columns may still read 0.00 "
            "on a shift nobody counted, which a screen reads as a drawer that "
            "balanced. A cash-up from here on writes nothing to them until a "
            "count is committed.", exc)
        return 0


def _a_scheme_row_belongs_to_a_society(conn, existing_tables: set[str]) -> int:
    """Fill `medical_aids.society` where nobody has said otherwise.

    THE COMPLAINT THIS ANSWERS: "you're still displaying funders instead of
    just main medical aid names ... why am I still seeing funders in all
    modal outlets for selecting the medical aid".

    Thirty-eight rows in the live register are about fourteen societies. Six
    of them are Cimas - "Cimas Usd Manual", "Cimas Zwl Manual", "Cimas Usd
    Biometric", "Cimas Main Biometric", "Cimas Healthguard Biometric" and
    "CIMAS Medical Aid" - and a dispenser was choosing between them with no
    way of knowing which one a claim would be paid on. The currency and the
    mechanism are what the funder decides, so they were never a question.

    ONLY BLANKS ARE FILLED. A society somebody has typed is a correction, and
    a backfill that overwrites a correction is a backfill that argues with the
    person who knows the register. Run it as often as you like.

    ADVISORY, as every step here is. Left undone, every picker still lists
    every row, exactly as it did before - which is a worse list, not a broken
    one.
    """
    if "medical_aids" not in existing_tables:
        return 0
    try:
        from .services import aid_societies
    except Exception as exc:                                   # noqa: BLE001
        log.warning("Could not load the society grouping (%s); the scheme "
                    "pickers will go on listing every row.", exc)
        return 0
    try:
        rows = conn.execute(text(
            "SELECT id, name, scheme_code FROM medical_aids "
            "WHERE society IS NULL OR society = ''")).fetchall()
        if not rows:
            return 0

        # WHO ANSWERS FOR EACH ROW, READ OFF ITS FUNDER RATHER THAN ITS NAME.
        #
        # Measured on the live estate: 98 scheme rows, 48 of them with no
        # society at all, so the picker offered 62 entries and most of them
        # were funder rows - "BONVIE HEALTH4U (ZWG)", "CELLMED ZIMPLATS USD
        # BIOMETRIC". The grouping code was right the whole time and had
        # nothing to group with, because the only rule here stemmed names
        # and those names resemble nothing.
        #
        # NH263's own register answers it: 61 funds under 16 administrators,
        # every fund of a society sharing its administrator's code, and that
        # code is what answers an enquiry. So the administrator IS the main
        # medical aid, and this reads it from the funder row where there is
        # one - a fact, not a reading of a name.
        answers: dict[int, str] = {}
        if "funders" in existing_tables:
            try:
                for one in conn.execute(text(
                        "SELECT medical_aid_id, switch_funder_code, active "
                        "FROM funders")).fetchall():
                    if one[0] is None or not one[1] or not bool(one[2]):
                        continue
                    answers.setdefault(int(one[0]), str(one[1]).strip())
            except Exception:                                  # noqa: BLE001
                log.warning("Could not read the funder rows; the society "
                            "grouping falls back to names alone.")

        done = 0
        for row in rows:
            society, _why = aid_societies.the_main_medical_aid(
                row[1], row[2], answers.get(int(row[0]), ""))
            # AND THE OLD RULE STILL RUNS LAST. A row belonging to a society
            # NH263 does not administer - HMMAS is seventeen patients here -
            # has no administrator to be grouped under, and lumping it
            # anywhere would be worse than leaving it alone.
            if not society:
                society = aid_societies.society_of(row[1], row[2])
            if not society:
                continue
            conn.execute(text("UPDATE medical_aids SET society = :s "
                              "WHERE id = :i"), {"s": society, "i": row[0]})
            done += 1
        # AND THE SAME SOCIETY UNDER TWO SPELLINGS IS STILL TWO ENTRIES.
        #
        # "Cellmed" and "Cellmed Health" are one administrator, and so are
        # "MASCA" and "Masca"; "Northern" and "Nyaradzo Medical Aid" are
        # labels for funds that NH263 administer under Alliance and BonVie.
        # Left alone, the new rows group correctly and land BESIDE the old
        # ones, which is a picker that has gained entries rather than lost
        # them - the opposite of the point.
        #
        # ONLY WHERE BOTH SPELLINGS MEAN THE SAME ADMINISTRATOR. That makes
        # this a spelling fix and not an argument: a society somebody set
        # that resolves somewhere ELSE is their opinion about the register
        # and is left exactly as they typed it.
        for row in conn.execute(text(
                "SELECT id, name, scheme_code, society FROM medical_aids "
                "WHERE society IS NOT NULL AND society <> ''")).fetchall():
            theirs, _why = aid_societies.the_main_medical_aid(
                row[1], row[2], answers.get(int(row[0]), ""))
            if not theirs or theirs == row[3]:
                continue
            held, _why = aid_societies.the_main_medical_aid(row[3])
            if held != theirs:
                continue
            conn.execute(text("UPDATE medical_aids SET society = :s "
                              "WHERE id = :i"), {"s": theirs, "i": row[0]})
            done += 1

        if done:
            log.info("Grouped %d scheme row(s) into the society they belong "
                     "to, so the pickers can offer a medical aid rather than "
                     "a currency", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not group the scheme rows into societies (%s). Every "
            "picker will list all of them, which is how it was before: a "
            "dispenser choosing between 'Cimas Usd Manual' and 'Cimas Zwl "
            "Manual' with nothing to choose on.", exc)
        return 0


def _a_fund_we_asked_under_is_not_a_fund_they_named(
        conn, existing_tables: set[str]) -> int:
    """Clear `funder_fund_code` where it is indistinguishable from our guess.

    WHAT WAS WRITTEN THERE WAS NOT ALWAYS AN ANSWER.

    An ordinary member lookup sends `fundCode` - whichever fund the scheme row
    points at - and NH263's platform echoes it back in the reply.
    `fund_discovery` records the measurement: "their reply then echoes it,
    which is why an ordinary lookup tells us nothing we did not already say."

    `member_standing` wrote that echoed value into `patients.funder_fund_code`,
    a column whose whole meaning is "the fund their own platform named". So a
    member sitting on a sibling fund of the same administrator could answer
    perfectly - in force, named, benefits and all - against a fund they are
    not on, and this pharmacy wrote its own guess down as their answer.
    `claim_switch.route_in` then trusted it for the fingerprint, the claim and
    the price, and their platform answers a wrong-fund verify with "Biometric
    VERIFY Failed" and three null scores:

        "the fingerprint always return the unknow reason for rjection if we
        get the funder wrong, even of the looup worked"

    WHAT IS CLEARED, AND WHAT IS KEPT. A value that MATCHES a fund the
    patient's own scheme is linked to cannot be told apart from an echo, so it
    is forgotten and asked again - one call, the next time anything needs it.
    A value that DIFFERS from every fund on that scheme could not have come
    from us, because we never asked under it: that is their answer and it
    stays.

    ADVISORY, as every backfill here is. Left undone, the fix still holds for
    every patient looked up from here on; what remains is a value written
    before the distinction existed.

    AND IT ONLY TOUCHES WHAT NOBODY HAS ASKED ABOUT SINCE.

    This is a HISTORICAL REPAIR and it is scheduled on EVERY BOOT, like
    every other backfill here - which is harmless for the rest of them and
    was not for this one. "Matches a fund on their own scheme" was a proxy
    for "we cannot tell whether anybody asked". We can tell now:
    `the_fund_before_we_need_it` asks with the funder code ALONE and lets
    their platform name the fund, and it stamps `funder_fund_seen_at`
    whether or not an answer came back. A stamped row is a question that
    was put.

    Without that condition the two fight. A backfill across this register
    on 11 December asked the funder about five thousand cards and wrote
    down 1,916 funds; the next deploy cleared roughly 1,200 of them - every
    one where their answer happened to COINCIDE with the aid row, which is
    the commonest case - and those patients went back to being routed on a
    guess. The funder calls were spent for nothing.

    Measured before the condition was added: of the rows this would still
    clear, NONE were unstamped. The historical set it was written for is
    already gone, so this costs nothing it was meant to do.
    """
    if "patients" not in existing_tables or "funders" not in existing_tables:
        return 0
    try:
        done = conn.execute(text(
            "UPDATE patients SET funder_fund_code = '', "
            "                    funder_fund_seen_at = NULL "
            "WHERE funder_fund_code IS NOT NULL "
            "  AND funder_fund_code <> '' "
            # AND NOBODY HAS ASKED SINCE. See the note below: this runs on
            # every boot, and without this line it eats the answers the
            # product has since gone and got.
            "  AND funder_fund_seen_at IS NULL "
            "  AND EXISTS (SELECT 1 FROM funders f "
            "              WHERE f.medical_aid_id = patients.medical_aid_id "
            "                AND UPPER(f.switch_fund_code) "
            "                    = UPPER(patients.funder_fund_code))"
        )).rowcount or 0
        if done:
            log.info("Forgot a fund that was our own guess echoed back on %d "
                     "patient(s); it will be asked again when needed", done)
        return 1 if done else 0
    except Exception as exc:                                   # noqa: BLE001
        log.warning(
            "Could not clear the funder fund code on patients where it only "
            "repeats a fund their scheme is already linked to (%s). Those "
            "patients may keep a fund that was this pharmacy's guess rather "
            "than the funder's answer, which reads as a fingerprint refused "
            "for no stated reason. Every lookup from here on records only a "
            "fund their platform named.", exc)
        return 0
