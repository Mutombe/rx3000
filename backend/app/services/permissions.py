"""What a person may do, beyond what their role says.

A role is a good default and a bad rule. Every pharmacy has the assistant who
is trusted to void a sale, the locum pharmacist who must not touch pricing, the
manager who covers two branches on alternate weeks, and the owner's daughter
who does the banking on Fridays. None of them fits a five-word role.

What happens without a way to say so is not that those people are refused. It
is that somebody gives them an administrator's login, because that is the only
thing that works, and from that moment the audit trail says "admin" for
everything, the controlled register cannot say who checked what, and the entire
control structure is decoration. **A permission system that is too coarse does
not make a pharmacy stricter; it makes the records false.**

So: a grant is one capability, on one person, optionally at one branch, given
by somebody named, with a reason, and with an end date where it should have
one. A locum's authority should die with the locum.

DENIES BEAT GRANTS, ALWAYS

`allow=False` takes something away that the role would otherwise give. It wins
over every grant, including the role's own. That order is not a preference: a
denial is somebody deciding this specific person must not do this specific
thing, and a system where a later grant could quietly undo it is one where
nobody can rely on a denial meaning anything.
"""
from __future__ import annotations

import logging
from datetime import date, datetime

from fastapi import HTTPException, status

from .. import schedule_policy
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from ..models import User, UserPermission

log = logging.getLogger("rx5000.permissions")

#: (capability, what it lets somebody do, which roles already have it)
#:
#: Named after the act rather than the screen — "void a sale" survives the
#: screen being redesigned, "POS page button 3" does not.
CAPABILITIES: list[tuple[str, str, tuple[str, ...]]] = [
    ("sale.void", "Void or credit-note a sale after it has been rung up",
     ("admin", "manager")),
    ("sale.return", "Take part of a sale back over the counter",
     ("admin", "manager", "pharmacist", "cashier")),
    # A WARD SENDING BACK WHAT IT OVER-ORDERED is not a customer returning a
    # cough syrup, and it is not the claim-sent-in-error reversal either. The
    # medicine left, a pharmacist signed for it, and a pharmacist is who takes
    # it back in and decides whether it is still stock — so the pharmacist
    # holds this, and the cashier does not: nothing about it happens at a till.
    ("dispense.reverse", "Take back medicine that was supplied and returned",
     ("admin", "manager", "pharmacist")),
    # A BAG THE PATIENT WALKED AWAY FROM. Different act, different people.
    # The shortfall comes back at $23, the patient says no, and the medicine
    # is still on this side of the counter: nothing left, nothing was paid,
    # and the dispensing should not have happened. Whoever can dispense can
    # undo their own dispensing while the patient is still standing there -
    # requiring a manager for it means the sale sits in Awaiting payment
    # until one is found, which is the state this exists to clear. The
    # trail, not a second signature, is what makes it safe.
    ("dispense.cancel", "Undo a dispensing nobody has paid for",
     ("admin", "manager", "supervisor", "pharmacist")),
    ("sale.discount", "Change a price at the till",
     ("admin", "manager")),
        # AND NOBODY SENIOR TO THE TILL IS BELOW IT.
    #
    # Handing the counter the whole module created a worse rule than the one
    # it replaced: a cashier could price a line and a PHARMACIST could not.
    # The capability list is not a ladder, but a system that says the person
    # responsible for the dispensary may not do what the person on the till
    # may do is not expressing a judgement about either of them - it is just
    # wrong, and it is wrong in a way that gets noticed on the first day.
    #
    # So anything the till holds, the shelf and the floor hold too.
("stock.write_off", "Write off stock that is expired, damaged or recalled",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # TAKING A LINE OFF THE SHOP FLOOR WITHOUT TOUCHING THE STOCK FIGURE.
    #
    # A recalled batch, a line whose price is wrong, a shelf holding nothing
    # but expired packs: the manager wants it to stop being findable at their
    # branch today, and none of those is a write-off. A write-off destroys the
    # quantity, which is a different and much larger claim than "do not offer
    # this to anybody until I say".
    #
    # The pharmacist holds it as well as the manager, and deliberately. The
    # person who learns at nine in the morning that a batch has been recalled
    # is the pharmacist, and a hide that waits for a manager to come in is a
    # hide that did not happen. The cashier does not: a till operator taking
    # a line off the dispensary's search is a decision reaching well past
    # their own counter.
    #
    # It is branch-scoped in the data, so holding it does not let somebody at
    # one shop decide for the other two.
    ("product.hide", "Take a product off this branch's searches, and put it "
     "back", ("admin", "manager", "pharmacist")),
    # The pharmacist is the person standing at the shelf with the box in their
    # hand. Withholding this meant the one member of staff who can SEE that the
    # count is wrong had to find a manager to say so, and a correction nobody
    # can make at the moment they notice it is a correction that does not get
    # made. Every adjustment is written as a stock movement with the name of
    # whoever made it, so this widens who may correct a figure, not who may do
    # it unrecorded.
    # ...AND THE SAME ARGUMENT, A YEAR LATER, FOR THE CASHIER.
    #
    # The front shop is where stock is most volatile and least counted:
    # toothpaste, water, nappies, airtime, moved by hand, restocked from a box
    # in the back, and sold by the person who can see the gap on the shelf. The
    # till said "not enough stock" against a figure the cashier knew was wrong,
    # and the only route to correcting it ran through finding somebody with the
    # inventory screen open - with a customer holding the pack.
    #
    # What makes this safe is not withholding it. It is that an adjustment is a
    # stock movement with a reason code, a branch and a name on it, and that
    # `stock.adjust_threshold` asks a second person for anything worth real
    # money. A pharmacy that wants the till kept out of its stock figures names
    # a figure there; one that wants its shop to keep serving leaves it alone.
    ("stock.adjust", "Adjust a stock figure outside a stock take",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
        # THE TILL HOLDS THE WHOLE INVENTORY MODULE.
    #
    # Not a widening of one capability but a decision about who the inventory
    # screen is for. The front shop is where stock is most volatile and least
    # counted, and the person standing in it was given the screen to LOOK at
    # (`stock.view`, widened earlier) and then refused on almost everything it
    # offers. Half a module is worse than none: it teaches people the screen
    # cannot be trusted to do what it shows, so they stop reaching for it and
    # go back to asking somebody.
    #
    # Every act below is already recorded with a name, a branch and a reason,
    # and the ones worth real money are bounded by `stock.adjust_threshold`
    # and `permissions.BOUNDED` rather than by role. A pharmacy that wants its
    # till kept out of stock names a ceiling; the default is now that the
    # person holding the pack may act on it.
    #
    # The selling price goes too, which reverses the note under `stock.cost`
    # above: that note's reasoning still stands for what a price IS, but the
    # person who marks up the shelf in a small shop is the person on it.
("stock.price", "Change what the shop charges for something",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # WHAT WE PAID IS A FACT; WHAT WE CHARGE IS A DECISION.
    #
    # Both sat behind `stock.price`, so recording that a supplier put a line
    # up 8% needed a manager - and the person who knows it is the one holding
    # the invoice, at the hour the delivery lands. The usual outcome of a rule
    # like that is not that a manager does it; it is that the cost stays wrong
    # until somebody notices the margin, which is weeks, and every valuation,
    # reorder and margin report in between is drawn on a figure nobody updated.
    #
    # The selling price stays a manager's: it faces the public, it is a
    # judgement about what this shop charges, and there is no document that
    # settles it. The cost price is transcribed off a document, by whoever is
    # looking at it.
    ("stock.cost", "Record what a line cost us",
     ("admin", "manager", "supervisor", "pharmacist", "assistant",
      "cashier")),
    ("stock.deactivate", "Take a product code out of use across the group",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # Creating a line had no capability at all: any signed-in account could add
    # a medicine to the catalogue, price it, and have it appear in the
    # dispensary search beside the real ones. Kept off the cashier and the
    # accountant, because a new product is a master record rather than a
    # transaction, and the pharmacist is the person who knows what it is.
    # The cashier now holds it too, and the till is where it is used: a pack
    # that scans to nothing stops a sale dead. What the till creates is not
    # this form - `QuickProduct` asks for the three things somebody holding a
    # bottle can state as fact and says on the way out that the line is
    # incomplete - and it refuses to create a medicine at all, because a
    # strength, a schedule and a funder's code cannot be established at a
    # counter. The capability was already the gate on that door; it simply
    # opened for nobody.
    ("stock.create", "Add a new product to the catalogue",
     ("admin", "manager", "pharmacist", "supervisor", "cashier")),
    # Moving stock between shops had no capability at all, so any signed-in
    # account could send any branch's stock to any other and book it in again.
    # Nothing about the screen would have looked wrong.
    ("stock.transfer", "Move stock from one branch to another",
     ("admin", "manager", "supervisor", "pharmacist", "assistant", "cashier")),
    # WHO MAY DECIDE THE PHARMACY CARRIES SOMEBODY'S DEBT, and who may
    # then put a bill on it. Two different acts, deliberately split.
    #
    # Opening an account commits the pharmacy to credit it may not get
    # back, and is done once, at a desk, with a decision behind it.
    # Charging to an account already opened happens at a counter, many
    # times a day, by whoever is standing there. One question would
    # mean a cashier who can bill a hospital can also invent one.
    ("account.open", "Open a credit account, set its limit, close it",
     ("admin", "manager")),
    ("account.charge", "Put a sale on a customer's account",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # TAKING THE MONEY IS A THIRD ACT. Collecting against an account
    # is a cashier standing at a till with notes in their hand, and it
    # belongs with the other things a cashier does - not with deciding
    # who may run a balance.
    # The pharmacist too: they may put a sale ON an account and could
    # not take a payment against one, which is a line nobody drew on
    # purpose. Same counter, same notes, same act.
    ("account.collect", "Take a payment against an account",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # COUNTING A VAN IN IS NOT THE SAME ACT AS SENDING ONE OUT, and until now
    # both were `stock.transfer`. That made "may receive deliveries from our
    # other shops" and "may decide what leaves this shop" one question, so a
    # pharmacy that wanted the first had to grant the second - and every
    # branch that receives stock therefore holds the authority to send it
    # anywhere.
    #
    # Broad by default, because whoever is standing by the door when the van
    # arrives is who should be counting it. The control is not who may count;
    # it is that the count is recorded as theirs and that a difference goes
    # somewhere nobody can quietly close.
    ("stock.count_in", "Count a transfer in from another branch",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # ASKING FOR STOCK IS NOT SENDING IT, and a till operator needs the first.
    #
    # Somebody at a till with a patient in front of them and an empty shelf
    # can see that Borrowdale has six. What they could do about it was
    # nothing: `stock.transfer` draws stock off a shelf and claims what left,
    # which is the sending branch's act and deliberately not a cashier's - the
    # whole two-sided design rests on the sender's claim and the receiver's
    # count being two facts with two owners.
    #
    # So this is the third act. It moves NOTHING. It raises a note whose lines
    # are all `requested`, which is the state an over-threshold transfer
    # already waits in, and the sending branch approves it - at which point
    # the existing approval re-checks availability and the stock moves. No new
    # mechanism, and the shelf stays accountable to the shop that holds it.
    ("stock.request_transfer", "Ask another branch to send stock",
     ("admin", "manager", "supervisor", "pharmacist", "assistant",
      "cashier")),
    # THE THREE THE ROLE TABLE NEEDED AND THIS LIST COULD NOT SAY.
    #
    # A pharmacy assistant books deliveries in and enters counts, and neither
    # act had a capability: both were open to any signed-in account, so there
    # was nothing to grant an assistant and nothing to withhold from anybody
    # else either. Booking a delivery in creates stock out of nothing and a
    # count can write off thousands, so "everybody who is logged in" was never
    # the right answer to who may do them.
    ("stock.receive", "Book a supplier delivery in against an order",
     ("admin", "manager", "supervisor", "pharmacist", "assistant", "cashier")),
    # SEEING WHAT IS ON THE SHELF, WHICH EVERY JOB IN A PHARMACY NEEDS.
    #
    # The Inventory tab was gated on `stock.count` - the widest of the stock
    # capabilities and therefore the closest thing to "works on stock" - which
    # hid the shelf from the cashier, the accountant and the sales desk. All
    # three are asked what the shop has: a cashier by a customer, an accountant
    # by a stock figure that moved, a sales person by a wholesaler. None of
    # them needed to COUNT it, and the list endpoints were never gated anyway,
    # so what was being withheld was the way in rather than the data.
    #
    # Every staff role, which is every role there is: a driver is not a staff
    # account at all, they hold a `Driver` record and reach the system through
    # their own portal, so there is nothing here to withhold from them.
    ("stock.view", "See what the shop has on the shelf and what it costs",
     ("admin", "manager", "supervisor", "pharmacist", "cashier",
      "assistant", "accountant", "sales")),
    ("stock.count", "Enter a physical stock count",
     ("admin", "manager", "supervisor", "pharmacist", "assistant", "cashier")),
    # The approval half of the same work, which is the whole point of the
    # supervisor existing: the person who counts is not the person who signs
    # off the variance. It was gated on `stock.write_off` before, borrowed
    # because nothing better existed, which made "may approve a transfer" and
    # "may write stock off" the same question when they are not.
    ("stock.approve",
     "Approve an adjustment, transfer, variance or return, and release held stock",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # DECIDING WHOSE COUNT STANDS, which is a decision about money and about
    # two colleagues in different shops. Narrow on purpose: the person who
    # counted must not be the person who rules on their own count, or the
    # second pair of eyes this whole mechanism is built on is one pair.
    ("stock.settle_transfer",
     "Settle a difference between what was sent and what arrived",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # COUNTING YOUR OWN DRAWER IS NOT SIGNING OFF SOMEBODY ELSE'S, and until
    # now both were `cash.reconcile` — admin, manager and accountant.
    #
    # Which left the till operator unable to finish their own shift. They
    # count the notes, they type the count, and the server refused them: the
    # one person in the building who knows what is in that drawer had to find
    # a manager to press the button, every evening, in every shop. A control
    # that stops a shift closing is a control that gets worked around, and the
    # way it gets worked around is a manager's password being known at the
    # counter.
    #
    # What makes it safe is not withholding it. It is that a count is BLIND —
    # `submit_cashup` refuses a second one, so nobody sees the variance and
    # then adjusts their figure — that it carries the counter's name, and that
    # `cashup.variance_threshold` still sends a drawer that is out by real
    # money to a manager before the shift can close. Counting is the act;
    # ruling on what the count means is the other act, and that one is below.
    #
    # Not the accountant, deliberately, for the reason the withheld list gives:
    # they review a counter rather than stand at one, and the audit trail has
    # to be able to tell the two apart. They keep `cash.reconcile`.
    ("cash.count", "Count a drawer and commit the count",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    ("cash.reconcile",
     "Count somebody else's drawer, and sign off a variance",
     ("admin", "manager", "accountant")),
    # WHO MAY WRITE DOWN THAT MONEY LEFT THE DRAWER.
    #
    # The administrator and the manager, and nobody else - which meant the
    # person actually spending it could not record it. Reported from the
    # counter: "they make purchases and their daily expenses like food and
    # transport and then what happens is that they get variances in their
    # cashup, because they would have used some money for expenses that have
    # not been recorded."
    #
    # The money left either way. Withholding this did not withhold the
    # spending, it withheld the RECORD of it, and the cash-up then asked a
    # cashier to explain a shortfall that was a transport fare somebody
    # authorised verbally. That is the same argument `cash.nosale` below
    # makes about the drawer key, and it lands the same way: a control that
    # people have to work around is not a control.
    #
    # The controls that do work are kept and are on the same sheet: every
    # entry carries a name, a time, a category and whether a RECEIPT was
    # seen, the cash-up nets it into what the drawer should hold, and a
    # manager signs the variance off with the payouts listed beside it.
    ("cash.petty", "Pay money out of the till, and record what it was for",
     ("admin", "manager", "supervisor", "pharmacist", "cashier")),
    # WHY A CASHIER MAY DO THIS AND A CASHIER MAY NOT PAY MONEY OUT.
    #
    # Because the alternative is a key. A drawer opens twenty times a shift
    # for reasons that are not a sale — breaking a note, a coin that went on
    # the floor, a drawer that never properly shut — and a cashier with no way
    # to open it from the software is handed the drawer key, after which the
    # drawer has no lock and nothing is written down at all. This way the
    # drawer stays locked, the software opens it, and every opening carries a
    # name, a time and a note.
    #
    # It is a weak control that replaces no control, which is the only kind
    # worth adding at a counter. The cash-up sheet shows the count beside the
    # voids, so a till whose drawer came open eleven times with no sale is a
    # question a manager gets to ask on the same piece of paper.
    ("cash.nosale", "Open the cash drawer without a sale",
     ("admin", "manager", "supervisor", "cashier", "pharmacist")),
    # The three routes across the top of the dispensary, one capability each.
    #
    # Only the controlled one existed, because it was the only one anybody had
    # a reason to refuse. That made the other two unrefusable: a pharmacy that
    # wanted its till staff selling over the counter and nowhere near a script
    # had no way to say so, and the tab was there for everybody.
    #
    # Named for the act, so the rule survives the tabs being redesigned.
    ("dispense.prescription", "Dispense an ordinary prescription",
     ("admin", "manager", "pharmacist")),
    ("dispense.otc", "Sell pharmacy medicine over the counter",
     ("admin", "manager", "pharmacist", "cashier")),
    # Manager included, because a manager is a pharmacist - the reasoning
     # is written out once, beside `auth.REGISTERED_TO_DISPENSE`, which is
     # the registration half of the same question. The two must not disagree:
     # granting this to a role the law refuses would put a tick on a matrix
     # that the dispensing then rejects, which reads as a fault in the
     # software rather than as a rule.
    ("dispense.controlled",
     f"Dispense a {schedule_policy.range_for(5, 6, 'or')} medicine",
     ("admin", "manager", "pharmacist")),
    # Two decisions that were written as role lists in four places: twice in
    # Python (holds.CLEARERS, script_cancel.CANCELLERS) and twice again in
    # TypeScript on the dispensing screen. The TypeScript copies are the
    # dangerous half, because a role list in a browser cannot see ceilings,
    # hours, branch scope or a denial that beats a grant, and the way it fails
    # is a button that works until somebody is granted something by name.
    #
    # Granted to exactly the three roles the old lists named, so nobody gains
    # or loses anything by this becoming a capability.
    ("script.manage",
     "Release a dispensing hold, or cancel a script that never went out",
     ("admin", "manager", "pharmacist")),
    # READING THE DISPENSARY, WHICH IS NOT DISPENSING.
    #
    # The same shape as `stock.view` above, and added for the same reason it
    # was: fifteen dispensary screens were gated on `dispense.prescription`
    # because that was the closest thing to "works in the dispensary", which
    # hid every one of them from the accountant - including the history, the
    # controlled register and the dispensary's own performance figures. The
    # list endpoints behind them were never gated, so what was withheld was
    # the way in rather than the data.
    #
    # Asked for in these words: "accountants need to have access to
    # everything, every module, except the admin ones... they need to see all
    # the numbers."
    #
    # IT IS DELIBERATELY NOT `dispense.prescription`. The withheld list below
    # says why and the reason has not changed: an accountant is not a health
    # professional and the controlled register has to be able to say so.
    # Reading what was dispensed and being able to dispense are two different
    # claims, and until now there was no way to make only the first.
    #
    # Not the cashier, who was deliberately kept off these screens - "they
    # don't have to see the whole dispensary shenanigans" - and not the
    # driver, who is not a staff account at all.
    ("dispense.view",
     "Read the dispensary - scripts, history, repeats and the register",
     ("admin", "manager", "supervisor", "pharmacist", "accountant")),
    # READING THE SELLING SIDE, for the same reason and with the same shape.
    # Six screens behind `crm.work`, whose own note says the capability is
    # about WORKING a lead. Who is being chased is not a number the accountant
    # needs to change; what it became is one they are checking.
    ("crm.view", "Read the selling side - leads, deals, campaigns and cases",
     ("admin", "manager", "sales", "accountant")),
    ("claims.submit", "Send a claim batch to a funder",
     ("admin", "manager", "pharmacist", "accountant")),
    ("claims.write_off", "Write off a claim shortfall",
     ("admin", "manager", "accountant")),
    # RECORDING WHAT A FUNDER PAID, WITHOUT THE FUNDER HAVING TOLD US.
    #
    # A manual claim is one the pharmacy raised on NH263's own platform; the
    # figures are read off their screen and typed in here. Every one of them
    # reduces what the patient is asked for at the till, and nothing in this
    # building verifies any of it - there is no reply to check it against,
    # which is the whole reason the feature exists.
    #
    # So it sits with the reach that may already move claim money, and not
    # with dispensing. A cashier or an assistant can dispense all day and
    # still not be the person who decides a medical aid paid 40 dollars.
    # NOT folded into `claims.submit`: that sends a claim the funder then
    # answers for itself, and this is the one case where nobody does.
    ("claim.record_by_hand",
     "Record a claim already made on the funder's own platform, and what "
     "they paid for each medicine",
     ("admin", "manager", "pharmacist")),
    # SEEING WHAT IS OWED IS NOT PAYING IT, and until now one capability
    # was both. A pharmacist signing for a delivery and a cashier taking
    # a call from a wholesaler are both asked what is outstanding, and
    # the only answer either could give was to go and find a manager.
    #
    # The payables router already gates reading on nothing more than
    # being signed in and every write inside it carries its own role
    # check, so the server never needed this. The door did.
    # Reversing a posted expense. Granted to exactly the two roles the
    # old `require_role("admin", "manager")` named, so nobody gains or
    # loses anything by it becoming a capability - and now the screen
    # can ask whether to draw the button, which is why there was no
    # button and no way to correct an expense but a second one for a
    # negative amount.
    #
    # Not the accountant, on purpose: voiding reverses a journal entry,
    # and the person who keeps the books should be the one who notices
    # it was wrong rather than the one who quietly removes it. A
    # pharmacy that disagrees now has one tick to make.
    ("expenses.void", "Reverse an expense recorded in error",
     ("admin", "manager")),
    ("supplier.view", "See what the pharmacy owes its suppliers",
     ("admin", "manager", "supervisor", "pharmacist", "cashier",
      "assistant", "accountant")),
    ("supplier.pay", "Record a payment to a supplier",
     ("admin", "manager", "accountant")),
    # RECORDING WHAT A SUPPLIER BILLED, AND FILING THE PAPER.
    #
    # `create_invoice` was gated on `require_role("admin", "manager",
    # "pharmacist")` - a role list, which is the thing this module exists to
    # replace, and which left the ACCOUNTANT out of the creditors ledger
    # they are the one person employed to keep. Asked for: "for the metadata
    # of the suppliers accountants should be able to edit as well."
    #
    # Separate from `supplier.pay` on purpose: recording what is owed and
    # paying it are two acts, and a pharmacy that wants the pharmacist
    # keying deliveries and only the accountant releasing money can now say
    # so without inventing a second login.
    # KEEPING THE SUPPLIER'S OWN DETAILS RIGHT.
    #
    # `update_supplier` was `require_role("admin", "manager")` and
    # `create_supplier` was gated on nothing at all - anybody signed in
    # could add a wholesaler, and the accountant who reconciles against
    # those details could not correct them. Asked for: "for the metadata of
    # the suppliers accountants should be able to edit as well."
    ("supplier.manage",
     "Add a supplier, and correct their details and contacts",
     ("admin", "manager", "accountant")),
    ("supplier.invoice",
     "Record what a supplier billed, and file the invoice behind it",
     ("admin", "manager", "pharmacist", "accountant")),
    ("staff.manage", "Add staff, change roles, stop a login", ("admin",)),
    # ---- EMPLOYING PEOPLE, WHICH IS NOT THE SAME AS GIVING THEM A LOGIN ---
    #
    # `staff.manage` is about logins: who may sign in and as what. These two
    # are about employment, and the people who do them are not always the
    # same people - a practice manager keeps the staff file and does not
    # touch permissions, and whoever runs payroll should not be able to
    # change their own role.
    #
    # SPLIT IN TWO, because what somebody is paid is more sensitive than
    # where their next of kin lives. A manager who needs to record a sick
    # note, renew a certificate or approve leave does not need to see the
    # salaries, and giving them one in order to do the other is how a wage
    # bill ends up common knowledge.
    ("hr.manage",
     "Keep the staff file: contracts, certificates, leave, next of kin",
     ("admin", "manager")),
    ("hr.payroll",
     "See and run payroll, salaries and payslips",
     ("admin",)),
    ("branch.freeze", "Stop or restart a branch's trading", ("admin",)),
    ("hq.impersonate", "Sign in as another user to see what they see",
     ("admin",)),
    ("reports.money", "See margin, cost and profit figures",
     ("admin", "manager", "accountant")),
    # THE REPORTS THEMSELVES, AND WHAT THE SHOP SPENT - which a pharmacist
    # was locked out of along with the ledger and head office.
    #
    # Asked for: "pharmacist should have access to reports as well and
    # expenses". Eleven places gated on `reports.money`, including Ledger
    # and Head Office, so granting that would have handed over far more
    # than was asked for - and `reports.money` means something specific
    # and worth keeping narrow: margin, cost and profit.
    #
    # A pharmacist runs the dispensary. What went out, what is slow, what
    # was spent keeping the doors open - those are their questions, and
    # they were answerable only by asking a manager. The books stay where
    # they were.
    ("reports.read", "Open the reports and see what the shop spent",
     ("admin", "manager", "accountant", "pharmacist")),
    # THE SELLING SIDE OF THE BUSINESS, which had no capability at all.
    #
    # Six screens — cases, key accounts, leads, opportunities, campaigns and
    # revenue intelligence — were open to every signed-in account, so a
    # cashier's sidebar carried the pipeline and a locum could read the
    # group's whole prospect list. Nothing about that looked wrong, which is
    # the usual shape of this fault.
    #
    # It is one capability rather than six because the work is one job: the
    # person who chases a lead is the person who raises the quotation and
    # reads back how it went. Splitting it would be inventing distinctions a
    # pharmacy has not asked for, and a capability nobody can explain is a
    # toggle nobody dares move.
    #
    # The pharmacist and the accountant are deliberately not here. An
    # accountant reads what a sale became, in the ledger and the debtors,
    # which is a different question from who is being chased for it; and
    # either can be granted it by name, with a reason, which is what
    # `UserPermission` is for.
    ("crm.work",
     "Work the selling side: leads, opportunities, campaigns and key accounts",
     ("admin", "manager", "sales")),
    # READING WHAT HR HOLDS, WITHOUT BEING ABLE TO CHANGE IT.
    #
    # Asked for by the client, whose accountants need the HR numbers: the
    # payroll figures, what leave is owed, who is on the books. Every one of
    # those screens was gated on `hr.manage` - "Add staff, change roles, stop
    # a login" - so the only way to let somebody READ the staff file was to
    # let them hire and fire from it. That is the shape of fault the whole of
    # `permissions.py` exists to stop: a permission too coarse does not make a
    # pharmacy stricter, it makes somebody hand out an authority nobody
    # intended.
    #
    # It is IMPLIED by `hr.manage` and `hr.payroll` - see `IMPLIES` below -
    # so nothing an administrator or a manager could open yesterday closes
    # today, and the fourteen read endpoints ask for this one capability
    # rather than listing two.
    ("hr.view",
     "Read the staff file, leave and holidays without changing them",
     ("admin", "manager", "accountant")),
    # AND THE SALARIES SEPARATELY, which is not fussiness.
    #
    # Payroll reads were gated on `hr.payroll`, which is the administrator's
    # alone - a manager cannot see what anybody earns and that is the whole
    # design. Letting the payroll screens accept plain `hr.view` would have
    # handed every manager in the group sight of every salary, as a side
    # effect of giving an accountant the staff file. It would have shipped
    # looking like a tidy-up.
    #
    # Implied by `hr.payroll`, so the administrator loses nothing, and
    # deliberately NOT given to the manager.
    ("hr.pay_view",
     "Read the payroll figures and payslips without running payroll",
     ("admin", "accountant")),
    # DELETING, AS A THING IN ITSELF.
    #
    # There are thirty-five DELETE endpoints in this product and five of them
    # carried a capability. A CRM template, an automation rule, a deal line, a
    # driver, a doctor, a payment instrument - any signed-in account could
    # remove those, and nothing about the code that allowed it looked
    # different from the code that did not. So "this person may not delete
    # things" was not a thing a pharmacy could configure: there was nothing to
    # configure.
    #
    # It is one capability rather than thirty-five because the act is one act.
    # `middleware_delete.py` checks it for every DELETE that reaches the
    # application, which is the same argument `branch_scope` and
    # `middleware_freeze` already make in their own words: a guard added to
    # forty endpoints is a guard missing from the forty-first, and the
    # forty-first is the one somebody uses.
    #
    # EVERY ROLE BUT THE ACCOUNTANT holds it by default, which is deliberately
    # the least disruptive default that answers the question asked: the point
    # was that the people checking the figures cannot remove them, and
    # tightening it further is a decision for a pharmacy rather than for this
    # list. The role matrix moves it either way.
    ("record.delete",
     "Delete a record outright, rather than retiring or reversing it",
     ("admin", "manager", "supervisor", "pharmacist", "cashier", "assistant",
      "sales")),
]

#: WHAT HOLDING ONE CAPABILITY ALREADY SAYS ABOUT ANOTHER.
#:
#: Reading is implied by acting. Somebody who may run payroll can obviously see
#: payroll; somebody who may change a leave record can see leave. Writing that
#: down once is the alternative to either granting the read capability to every
#: role that already holds the write one - which goes stale the first time a
#: pharmacy moves `hr.manage` onto a supervisor - or gating fourteen endpoints
#: on a list of two capabilities, which the fifteenth endpoint gets wrong.
#:
#: ONLY EVER A FALLBACK, AND NEVER OVER A DENIAL. `check` consults this after
#: the person's own grants and their role's default have both come up empty.
#: A denial on the implied capability still refuses, because a denial is
#: somebody deciding this person must not do this thing, and an implication
#: that could undo it would make every denial unreliable - which is the rule
#: stated at the top of this file.
#:
#: Keep it shallow on purpose: one hop, no chains. A graph of implications is
#: a thing nobody can answer "why can she see this?" about.
IMPLIES: dict[str, tuple[str, ...]] = {
    "hr.view": ("hr.manage", "hr.payroll"),
    "hr.pay_view": ("hr.payroll",),
}

#: What an accountant is deliberately NOT given, and why it is written down.
#:
#: The absences are the whole point of the role and an absence leaves no line to
#: read, so the next person to look at this list would see only what was granted
#: and reasonably wonder whether the rest was an oversight.
#:
#:   the till          sale.void, sale.return, sale.discount, cash.petty —
#:                     these are somebody standing at a counter with money in
#:                     their hand. An accountant reviews that; they do not do it,
#:                     and an audit trail that cannot tell the two apart is the
#:                     thing this role exists to fix.
#:   dispensing        all three routes. An accountant is not a health
#:                     professional and the register has to be able to say so.
#:   stock             write-offs, adjustments, price changes. Each moves the
#:                     figures the accountant is checking, and whoever checks a
#:                     number should not be able to change it.
#:   staff and branch  staff.manage, branch.freeze, hq.impersonate.
#:
#: None of this is a ceiling. Any of it can be granted to a named person, with a
#: reason and an end date, which is what `UserPermission` is for — a pharmacy
#: whose accountant does the Friday banking says so once, about her.
ACCOUNTANT_WITHHELD = (
    "sale.void", "sale.return", "sale.discount", "cash.petty", "cash.nosale",
    #   the drawer        cash.count. Standing at a counter counting notes is
    #                     the act; reading the count afterwards and ruling on
    #                     the variance is the review, and that is theirs —
    #                     `cash.reconcile`, which they keep.
    "cash.count",
    "dispense.prescription", "dispense.otc", "dispense.controlled",
    "dispense.reverse", "dispense.cancel",
    "script.manage",
    "stock.write_off", "stock.adjust", "stock.price", "stock.deactivate",
    "stock.create", "stock.transfer", "stock.receive", "stock.count",
    "stock.approve", "stock.count_in", "stock.settle_transfer",
    "staff.manage", "branch.freeze", "hq.impersonate",
    #   selling           crm.work. Who is being chased for an order is not
    #                     the same question as what the order became, which is
    #                     the ledger and the debtors and is theirs.
    "crm.work",
    #   deleting          record.delete. THE ONE THE CLIENT ASKED FOR IN SO
    #                     MANY WORDS - "they are accountants so a lot of
    #                     things they just see/read". Whoever checks a figure
    #                     must not be able to make it disappear, and a
    #                     reversal or a retirement leaves a record where a
    #                     delete leaves a gap. They keep every reversal and
    #                     write-off their job needs: claims.write_off is
    #                     theirs, and it writes a row rather than removing
    #                     one.
    #
    #                     SAID PLAINLY, because it will be asked: this also
    #                     means they cannot drop a line from a payroll run,
    #                     which is the one deletion an accountant might
    #                     reasonably do. Grant it to her by name if that day
    #                     comes.
    "record.delete",
)

#: THE CAPABILITIES THAT REACH PAST THE PERSON'S OWN COUNTER.
#:
#: Not "the dangerous ones" - voiding a sale is dangerous and is not here.
#: These are the ones whose holder can act on the pharmacy itself rather than
#: on the work in front of them: change who may do what, stop a branch
#: trading, or become somebody else.
#:
#: What it is used for is the length of their session, not whether they may do
#: it. `auth.session_hours` gives whoever holds one of these a shorter session
#: than everybody else, because the cost of a session left open on an
#: unattended screen is whatever that session can reach, and these reach the
#: furthest. It is a different question from `check`, which asks what somebody
#: may do; this asks how long we are willing to assume they are still there.
#:
#: Read through `check` rather than off the role, so a pharmacy that moves one
#: of these onto a supervisor on the role matrix shortens that supervisor's
#: session too. A list keyed on roles would have gone stale the first time
#: somebody delegated.
GUARDED: tuple[str, ...] = (
    "staff.manage",
    "branch.freeze",
    "hq.impersonate",
)

#: THE CAPABILITIES THAT CARRY A FIGURE, and therefore the only ones a
#: ceiling or a daily allowance can ever bind on.
#:
#: `PermissionGrant` offers `limit_value` and `daily_limit` against any
#: capability, and for most of them there is no figure to weigh: "may add a
#: new product to the catalogue, up to fifty dollars" is not a sentence about
#: anything. A manager could type one, save it, and see it on the screen
#: beside a bound that could not exist - which is the same fault as a bound
#: that exists and is never checked, told from the other end.
#:
#: So the screen asks for a figure only where one is in hand at the moment of
#: the act. Each entry says what the figure IS, because "fifty" means a
#: different thing per act and a manager setting one is entitled to know
#: which: the value of a sale, the value of what is coming back, the cost of
#: what is being corrected.
#:
#: To add one: the figure must be known inside the endpoint, and the endpoint
#: must call `spend()` rather than `check()` - or the bound goes back to
#: being decoration. Listing a capability here without wiring it is the
#: fault this constant exists to prevent, and `qa/a-limit-that-is-set-is-a-
#: limit-that-binds.py` fails on exactly that.
BOUNDED: dict[str, str] = {
    "sale.void": "the total of the sale being voided",
    "dispense.reverse": "the value of the supply being taken back",
    "dispense.cancel": "the total of the bag being withdrawn",
    "sale.return": "the refund going back over the counter",
    "stock.write_off": "the cost of the stock being written off",
    "stock.adjust": "the cost value of the correction",
    "stock.settle_transfer": "the cost of the difference being settled",
    "account.charge": "the value going onto the account",
}

BY_KEY = {c[0]: c for c in CAPABILITIES}


def _a(role: str) -> str:
    """"An accountant", "A manager".

    A small thing, and the reason it is worth a function: this sentence is
    read at a counter by somebody who has just been refused, often in front of
    a customer. "A accountant may not do this" makes the software look careless
    at the exact moment it is telling somebody they lack authority, which is
    the moment it can least afford to.
    """
    article = "An" if role[:1].lower() in "aeiou" else "A"
    return f"{article} {role}"


def role_has(role: str, capability: str) -> bool:
    entry = BY_KEY.get(capability)
    if entry is None:
        # An unknown capability is refused rather than allowed. A typo in a
        # guard must fail closed: `require("stock.writeoff")` letting everybody
        # through because nothing matched is the worst possible way for a
        # permission check to be wrong.
        return False
    return role in entry[2]


#: Where a request's answers are kept while it is being served.
#:
#: ON THE SESSION, WHICH IS WHY THIS IS SAFE.
#:
#: `get_db` makes one session per request and closes it afterwards, so an
#: attribute hung on it has exactly the lifetime of the request and goes away
#: with it. Not a module-level dict: that would be shared between tenants,
#: between users and between requests, which is the kind of cache that hands
#: one pharmacy another's answer.
_MATRIX_ON_SESSION = "_rx_role_matrix"
_GRANTS_ON_SESSION = "_rx_grants"


def forget_the_permissions(db: Session) -> None:
    """Drop what this request had cached, because it has just been changed.

    Called by everything here that writes. A route that changes a permission
    and then re-reads it in the same request is rare but it exists - the
    permission screens answer with the new matrix - and a cache that outlives
    its own truth by one response is worse than no cache.
    """
    for where in (_MATRIX_ON_SESSION, _GRANTS_ON_SESSION):
        try:
            if hasattr(db, where):
                delattr(db, where)
        except Exception:                                      # noqa: BLE001
            pass


def role_matrix_rows(db: Session) -> dict[tuple[str, str], bool]:
    """The pharmacy's whole role matrix, in one query per REQUEST.

    Read once and passed down rather than queried per capability. The matrix is
    at most roles x capabilities — under a hundred rows — so fetching all of it
    costs one round trip and saves sixteen.

    AND ONCE PER REQUEST, NOT ONCE PER QUESTION, which is what it was.
    `check` calls this, and a request asks `check` several times: the medicine
    search asked it three times, so nine statements went to the database and
    six of them were these two tables being asked the identical question over
    again. Measured, on the real search: statements 2 to 7 of 9.
    That is invisible on a database on the same machine, where a statement
    costs microseconds. On the hosted estate it is not: the database is in
    us-east-2 and every statement is its own journey to it.

    HOW MUCH THAT COSTS WAS NOT MEASURED, and this comment will not pretend
    otherwise - there is no way in to the hosted API from a developer's
    machine to time it. What is measured is the COUNT: six of the medicine
    search's nine statements were these two tables answering the same
    question. Four fewer journeys per keystroke, each worth whatever one
    journey is worth there.
    """
    from ..models import RolePermission

    had = getattr(db, _MATRIX_ON_SESSION, None)
    if had is not None:
        return had
    rows = {(r.role, r.capability): bool(r.allowed)
            for r in db.query(RolePermission).all()}
    try:
        setattr(db, _MATRIX_ON_SESSION, rows)
    except Exception:                                          # noqa: BLE001
        pass                      # a session that will not hold it still works
    return rows


def role_allows(db: Session, role: str, capability: str,
                rows: dict[tuple[str, str], bool] | None = None) -> bool:
    """Does this role have this capability in THIS pharmacy?

    The built-in default from `CAPABILITIES`, unless the pharmacy has said
    otherwise on the role matrix. A missing row means "use the default", which
    keeps a pharmacy that has never opened that screen behaving exactly as it
    did, and means a capability added in a later version arrives with its
    default rather than switched off for everybody.

    `rows` is the whole matrix already read. Passed in by the caller that needs
    every answer at once, so seventeen questions cost one query rather than
    seventeen.

    `role_has` remains for the callers that only have a role and no session —
    it answers with the built-in default, which is the right answer to the
    question it can actually ask.
    """
    if rows is None:
        rows = role_matrix_rows(db)
    if (role, capability) in rows:
        return rows[(role, capability)]
    return role_has(role, capability)


def role_matrix(db: Session) -> list[dict]:
    """Every capability against every role, as this pharmacy has it.

    Sent with both the effective answer and the built-in default, so the screen
    can show what has been changed from standard. A grid of toggles with no
    indication of which ones somebody moved is a grid nobody dares touch.
    """
    from ..auth import ROLES

    return [{
        "capability": key,
        "name": name,
        "roles": {
            role: {
                "allowed": role_allows(db, role, key),
                "default": role in default_roles,
                # Admin is not editable. A pharmacy that can switch off its own
                # administrator's authority is a pharmacy one click from
                # needing somebody else's engineer to get back in.
                "fixed": role == "admin",
            }
            for role in ROLES
        },
        # What a figure would mean here, or empty where none would mean
        # anything. The screen asks for a ceiling only where this is set.
        "bounded_by": BOUNDED.get(key, ""),
    } for key, name, default_roles in CAPABILITIES]


def set_role_capability(db: Session, role: str, capability: str,
                        allowed: bool, *, actor: User) -> None:
    """Move the floor for a role. The per-person grants still sit on top."""
    from ..auth import ROLES
    from ..models import RolePermission

    if role == "admin":
        raise ValueError(
            "An administrator's authority cannot be reduced here. A pharmacy "
            "that can switch off its own administrator is one click from "
            "needing somebody else to get back in.")
    if capability not in BY_KEY:
        raise ValueError(f"{capability} is not a capability.")
    if role not in ROLES:
        raise ValueError(f"{role} is not a role.")

    row = (db.query(RolePermission)
           .filter(RolePermission.role == role,
                   RolePermission.capability == capability).first())
    if row is None:
        row = RolePermission(role=role, capability=capability)
        db.add(row)
    row.allowed = bool(allowed)
    row.set_by_id = actor.id
    row.set_at = datetime.utcnow()
    db.commit()
    # What this request had cached is now wrong.
    forget_the_permissions(db)


def grants_for(db: Session, user_id: int) -> list[UserPermission]:
    """This person's own grants, once per request. See `role_matrix_rows`.

    Keyed by user id rather than cached flat, because a request may ask about
    more than one person: the permission screens read somebody else's
    authority, and answering that from the signed-in user's row would be the
    worst possible bug in this file.
    """
    held = getattr(db, _GRANTS_ON_SESSION, None)
    if held is None:
        held = {}
        try:
            setattr(db, _GRANTS_ON_SESSION, held)
        except Exception:                                      # noqa: BLE001
            held = {}
    if user_id in held:
        return held[user_id]

    today = date.today()
    rows = (db.query(UserPermission)
            .filter(UserPermission.user_id == user_id,
                    UserPermission.active.is_(True)).all())
    # An expired grant is not a grant. Filtered here rather than in SQL so a
    # row with no end date is kept — most are standing.
    live = [g for g in rows if not g.expires_on or g.expires_on >= today]
    held[user_id] = live
    return live


DAY_INITIALS = "MTWTFSS"


def _within_hours(grant: UserPermission, at: datetime) -> bool:
    """Is this grant awake right now?

    A locum who covers Saturdays should not carry Saturday's authority into
    Tuesday, and an authority that only exists during somebody's shift is one
    that cannot be used with their card after they have gone home.
    """
    if grant.days:
        # "M  T F  " — a blank in a slot means not that day.
        index = at.weekday()
        if index < len(grant.days) and grant.days[index] in (" ", "-", "_"):
            return False
    if grant.hours:
        try:
            start, _, end = grant.hours.partition("-")
            sh, sm = (int(x) for x in start.strip().split(":"))
            eh, em = (int(x) for x in end.strip().split(":"))
        except (ValueError, AttributeError):
            # An unreadable window is not a licence. Fail closed: a permission
            # whose hours nobody can parse must not become a permission with no
            # hours at all.
            return False
        minutes = at.hour * 60 + at.minute
        return sh * 60 + sm <= minutes <= eh * 60 + em
    return True


def check(db: Session, user: User, capability: str, *,
          branch_id: int | None = None, amount: float = 0.0,
          at: datetime | None = None,
          grants: list[UserPermission] | None = None,
          role_rows: dict[tuple[str, str], bool] | None = None,
          _implied: bool = False) -> dict:
    """May this person do this, here, now, for this much.

    `grants` and `role_rows` are the two tables this needs. Passed in by
    `everything`, which reads them once for all seventeen capabilities; read
    here when a caller asks about one.

    Returns a decision rather than a boolean, because "no" is rarely the whole
    answer. A ceiling that is exceeded is not a refusal — it is a request for
    somebody senior, and a system that says only "denied" there is one where
    the assistant rings the manager and the manager reads out their password.

        allowed        may proceed on their own
        needs_approval may proceed with a second named person
        why            the sentence to put on the screen
        limit          the ceiling that was hit, where one was
    """
    at = at or datetime.utcnow()
    if grants is None:
        grants = grants_for(db, user.id)
    mine = [g for g in grants if g.capability == capability
            and (g.branch_id is None or g.branch_id == branch_id)]

    # Denies first and always. A denial that a later grant could undo is a
    # denial nobody can rely on.
    for grant in mine:
        if not grant.allow:
            return _no(capability,
                       f"{user.full_name} is specifically prevented from this"
                       + (f": {grant.reason}" if grant.reason else "")
                       + ". A denial is not overridden by a role or by a grant.")

    awake = [g for g in mine if g.allow and _within_hours(g, at)]
    asleep = [g for g in mine if g.allow and not _within_hours(g, at)]

    # The pharmacy's own answer for this role, which defaults to the
    # built-in one until somebody changes it on the role matrix.
    from_role = role_allows(db, user.role, capability, role_rows)
    if not from_role and not awake:
        if asleep:
            g = asleep[0]
            return _no(capability,
                       f"{user.full_name} may do this"
                       + (f" on {g.days}" if g.days else "")
                       + (f" between {g.hours}" if g.hours else "")
                       + ", and it is outside those hours now.")
        # IMPLIED BY SOMETHING STRONGER THEY ALREADY HOLD. See `IMPLIES`:
        # whoever may run payroll may obviously look at it. Asked AFTER the
        # denial loop above, so a denial still refuses, and asked with
        # `_implied` set so this is one hop and can never become a chain.
        if not _implied:
            for stronger in IMPLIES.get(capability, ()):
                verdict = check(db, user, stronger, branch_id=branch_id,
                                at=at, grants=grants, role_rows=role_rows,
                                _implied=True)
                if verdict["allowed"]:
                    # The stronger capability's own description, uncapitalised
                    # so it reads as the middle of a sentence rather than the
                    # start of one: "Allowed, because they may Keep the staff
                    # file" is what happens if you forget.
                    says = (BY_KEY.get(stronger) or ("", stronger))[1]
                    says = says[:1].lower() + says[1:]
                    return _yes(capability, f"Allowed, because they may {says}.")
        entry = BY_KEY.get(capability)
        who = ", ".join(entry[2]) if entry else "an administrator"
        return _no(capability,
                   f"{_a(user.role)} may not do this. It belongs to: {who}.")

    # The bounds only come from a grant. A role grants a capability outright —
    # if it should be bounded for somebody, that is a grant with a ceiling
    # rather than a role with a footnote.
    bounded = [g for g in awake if g.limit_value or g.daily_limit
               or g.dual_approval]
    if not bounded:
        return _yes(capability, "Allowed."
                    if from_role else "Granted to them by name.")

    grant = bounded[0]

    if grant.dual_approval:
        return {
            "capability": capability, "allowed": False,
            "needs_approval": True, "limit": None,
            "why": (f"{user.full_name} may do this with a second person's "
                    f"approval, never alone"
                    + (f": {grant.reason}" if grant.reason else "") + "."),
        }

    if grant.limit_value and amount > grant.limit_value:
        return {
            "capability": capability, "allowed": False,
            "needs_approval": bool(grant.escalates),
            "limit": round(grant.limit_value, 2),
            "why": (f"{amount:,.2f} is over {user.full_name}'s limit of "
                    f"{grant.limit_value:,.2f} for this."
                    + (" Somebody senior can approve it."
                       if grant.escalates else
                       " It cannot be approved up; it needs somebody who "
                       "holds the authority themselves.")),
        }

    if grant.daily_limit:
        # Four small voids in an afternoon is a pattern a per-transaction
        # ceiling cannot see, and it is the pattern that matters.
        used = _used_today(db, user, capability, at)
        if used is None:
            # SAID, NOT ASSUMED. The allowance cannot be measured, so it
            # cannot be enforced - and the person reading this is entitled to
            # know which control is actually holding rather than being told a
            # figure that was never looked up. Allowed, because a limit that
            # cannot be measured must not stop the work: the ceiling per
            # transaction has already been applied above.
            return _yes(capability,
                        f"Within {user.full_name}'s limit of "
                        f"{grant.limit_value:,.2f} for this one. Their daily "
                        f"allowance of {grant.daily_limit:,.2f} cannot be "
                        f"checked, because the trail does not record what "
                        f"each action was worth."
                        if grant.limit_value else
                        f"Granted to them by name. Their daily allowance of "
                        f"{grant.daily_limit:,.2f} cannot be checked, because "
                        f"the trail does not record what each action was "
                        f"worth.")
        if used + amount > grant.daily_limit:
            return {
                "capability": capability, "allowed": False,
                "needs_approval": bool(grant.escalates),
                "limit": round(grant.daily_limit, 2),
                "why": (f"{user.full_name} has used {used:,.2f} of a "
                        f"{grant.daily_limit:,.2f} daily allowance for this. "
                        f"{amount:,.2f} more would go over it."),
            }

    return _yes(capability,
                f"Within {user.full_name}'s limit of "
                f"{grant.limit_value:,.2f}." if grant.limit_value
                else "Granted to them by name.")


def _used_today(db: Session, user: User, capability: str,
                at: datetime) -> float | None:
    """What this person has already spent of a daily allowance, or None.

    Read from the audit trail, which is the only record that spans every
    screen the capability is exercised from.

    **None still means it could not be measured**, and that distinction is
    the point of this function. Returning nought would say "nothing spent",
    which is a figure, and a figure is what the caller compares against the
    allowance - so for as long as the trail carried no amount, every daily
    limit any pharmacy set was checked against zero and passed, for ever,
    silently. Nought and "cannot say" are different answers, and conflating
    them is how a control fails invisibly.

    `AuditLog.amount` and `.capability` now exist, so on an upgraded database
    this answers. The `hasattr` guard below stays because the model and the
    migration are two files and one can land without the other.

    MEASURED AGAINST THE ACTING PERSON, NOT THE SIGNED-IN ONE. On a shared
    till `user_id` is whoever opened the session that morning and `actor_id`
    is whoever was standing at the keyboard - which is who `check` was handed
    and therefore whose allowance this is. Reading `user_id` would pool one
    machine's whole day under one account: a cashier would exhaust the
    morning's sign-in's allowance, and her own would never move. Rows with no
    actor predate that column, and for those the signed-in user genuinely was
    the actor.

    Refusals do not count against an allowance, so only rows the server
    accepted are summed. A grant exceeded is a request for somebody senior,
    not a spend.
    """
    from ..models import AuditLog

    if not hasattr(AuditLog, "amount") or not hasattr(AuditLog, "capability"):
        return None
    try:
        start = at.replace(hour=0, minute=0, second=0, microsecond=0)
        theirs = or_(AuditLog.actor_id == user.id,
                     and_(AuditLog.actor_id.is_(None),
                          AuditLog.user_id == user.id))
        return float(
            db.query(func.coalesce(func.sum(AuditLog.amount), 0.0))
            .filter(theirs,
                    AuditLog.capability == capability,
                    AuditLog.status_code < 400,
                    AuditLog.created_at >= start).scalar() or 0.0)
    except Exception as exc:  # noqa: BLE001
        log.warning(
            "Could not measure what %s has spent today against %s (%s), so "
            "their daily allowance is not binding. The per-transaction "
            "ceiling still is.", user.username, capability, exc)
        return None


def spend(db: Session, request, user: User, capability: str, *,
          amount: float, branch_id: int | None = None,
          entitled: bool = False) -> dict:
    """Check a BOUNDED act, and record what the decision was made on.

    `check(..., amount=)` has always been able to weigh a figure against a
    ceiling. Nothing ever passed one. Every call site in the product asked
    `check(db, user, capability)` with no amount, so `limit_value` - "may
    void a sale under twenty dollars" - was weighed against nought and
    passed, and the only caller that did pass a figure was the "try it out"
    preview on the permissions screen itself. A pharmacy could set a ceiling,
    see it on the screen, and the ceiling existed in the simulator and
    nowhere else.

    This is the one door for the acts that have a figure, and it does the two
    things that have to happen together:

      * weighs the figure against both bounds and refuses with the service's
        own sentence, carrying `X-Needs-Approval` where going over can be
        escalated rather than being a flat no;
      * and stamps the figure on `request.state`, where `AuditMiddleware`
        picks it up. That is not bookkeeping: a DAILY allowance can only be
        measured from the trail, so an act that does not record what it was
        worth is an act that silently raises everybody's remaining allowance
        for the rest of the day. Checking without recording would leave the
        per-act ceiling binding and the daily one still not.

    Stamped BEFORE the work rather than after, because the stamp has to
    survive the route raising: a write-off that half-succeeded and then threw
    has still been spent. The middleware records the status code beside it
    and `_used_today` sums only what the server accepted, so a refusal costs
    nobody their allowance.

    `request` may be None for a caller that has none - a background job, a
    guard - and then this is `check` with a sentence. It says so rather than
    pretending the figure was recorded.

    `entitled=True` SAYS THE RIGHT TO DO THIS HAS ALREADY BEEN ESTABLISHED,
    and only the bound is in question. Voiding a sale is the case, and
    getting it wrong would undo a fix: `void_sale`'s own docstring records
    that it used to demand BOTH a step-up and the `sale.void` capability of
    whoever was at the till, which refused the only flow that needs it - a
    cashier finds a mistake, a manager walks over and authorises it, 403
    because the cashier holds no capability. Worse, the two gates disagree on
    who is senior: the step-up names admin and pharmacist as approvers, the
    capability defaults to admin and manager, so a pharmacist could approve a
    void that nobody was then allowed to perform.

    So where the authority is the grant, this must not re-ask whether the
    person may act. It asks only whether a pharmacy has bounded them, which
    is answerable from `decision["limit"]`: that is set precisely when a
    ceiling or an allowance was the reason, and None for every other refusal.
    A pharmacy that has set no figure is unaffected; one that has set
    "approve voids up to twenty dollars" now has it hold.
    """
    decision = check(db, user, capability, amount=amount, branch_id=branch_id)
    if request is not None:
        request.state.spend_capability = capability
        request.state.spend_amount = float(amount)
    if not decision["allowed"]:
        # A PROMISE ONLY WHERE IT CAN BE KEPT.
        #
        # `escalates` is the pharmacy saying "over the ceiling, somebody
        # senior may approve it", and `check` writes that into the sentence.
        # It can only happen through a step-up grant, and two of the four
        # bounded acts have no step-up action registered at all - a return
        # and a write-off. There, "somebody senior can approve it" is
        # advice that leads to a person walking over, entering their code,
        # and the screen refusing again, which is how a control gets a
        # reputation for being broken.
        #
        # So where there is no route, the refusal says the true thing
        # instead: it needs somebody who holds the authority themselves.
        # Nothing about the grant changes - a pharmacy that wants a return
        # escalated gets that when the act gains a step-up action, and this
        # stops lying until it does.
        if decision.get("needs_approval"):
            from . import stepup as _stepup
            if capability not in _stepup.ACTIONS:
                decision = dict(decision)
                decision["needs_approval"] = False
                decision["why"] = decision["why"].replace(
                    " Somebody senior can approve it.",
                    " It needs somebody who holds the authority themselves.")
        if entitled and decision.get("limit") is None:
            # Not entitled by capability, but entitlement was never this
            # call's question. Nothing was bounded, so nothing binds.
            return _yes(capability, f"Authorised for {user.full_name} by "
                                    f"whoever approved it, with no figure set "
                                    f"against them for this.")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=decision["why"],
            headers=({"X-Needs-Approval": "1"}
                     if decision.get("needs_approval") else None),
        )
    return decision


def _yes(capability: str, why: str) -> dict:
    return {"capability": capability, "allowed": True,
            "needs_approval": False, "limit": None, "why": why}


def _no(capability: str, why: str) -> dict:
    return {"capability": capability, "allowed": False,
            "needs_approval": False, "limit": None, "why": why}


def everything(db: Session, user: User, *,
               branch_id: int | None = None) -> dict[str, bool]:
    """Every capability, yes or no, from two queries.

    What `/api/auth/me` needs, and what it was getting the expensive way: it
    asked seventeen separate questions and each one re-read the same two
    tables, so a page load waited on thirty-four sequential round trips to a
    database in another country. Four and a half seconds, none of it work.

    Deliberately built on `check` rather than beside it. A faster second
    implementation of "may they" is how a permission system comes to say one
    thing on a screen and another at the endpoint, and the screen is the one
    people believe.
    """
    grants = grants_for(db, user.id)
    role_rows = role_matrix_rows(db)
    return {
        key: check(db, user, key, branch_id=branch_id,
                   grants=grants, role_rows=role_rows)["allowed"]
        for key, _name, _roles in CAPABILITIES
    }


def can(db: Session, user: User, capability: str,
        branch_id: int | None = None, amount: float = 0.0) -> bool:
    """The plain yes/no, for a caller that only needs one."""
    return check(db, user, capability,
                 branch_id=branch_id, amount=amount)["allowed"]


def explain(db: Session, user: User, capability: str,
            branch_id: int | None = None) -> dict:
    """Why the answer is what it is.

    A permission check that can only say no is one nobody can administer. The
    question asked at a counter is never "am I allowed" — the person already
    knows they are not — it is "who do I ask, and why not".
    """
    allowed = can(db, user, capability, branch_id)
    entry = BY_KEY.get(capability)
    grants = [g for g in grants_for(db, user.id) if g.capability == capability]
    denied = [g for g in grants if not g.allow]
    granted = [g for g in grants if g.allow]

    if denied:
        why = (f"{user.full_name} has been specifically prevented from this"
               + (f": {denied[0].reason}" if denied[0].reason else "")
               + ". A denial is not overridden by a role or by a later grant.")
    elif role_allows(db, user.role, capability):
        why = f"Every {user.role} may do this."
    elif granted:
        g = granted[0]
        why = ("Granted to them by name"
               + (f" by {g.granted_by.full_name}" if g.granted_by else "")
               + (f": {g.reason}" if g.reason else "")
               + (f", until {g.expires_on:%d %b %Y}" if g.expires_on else "."))
    else:
        who = ", ".join(entry[2]) if entry else "an administrator"
        why = (f"{_a(user.role)} may not do this. It belongs to: {who}. "
               f"Somebody with staff.manage can grant it to them by name.")

    return {
        "capability": capability,
        "name": entry[1] if entry else capability,
        "allowed": allowed,
        "why": why,
        "role_grants_it": role_allows(db, user.role, capability),
        "granted_by_name": bool(granted),
        "denied_by_name": bool(denied),
    }


def for_user(db: Session, user: User) -> list[dict]:
    """Everything this person may and may not do, and why. For the HQ screen."""
    return [explain(db, user, key) for key, _name, _roles in CAPABILITIES]
