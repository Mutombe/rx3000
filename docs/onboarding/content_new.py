"""Documents the source pack did not contain.

Each is written to the same shape as the ones it sits beside: what the
document is for, what the pharmacy must decide, what Bit Studio will do, and
a place for somebody to sign. Where a figure or a screen is named, it is the
product's own name for it.
"""

NEW_DOCUMENTS = [
# ----------------------------------------------------------------- 17 ------
("17", "Accounting setup and financial controls", "Setup schedule", [
 ("p", "RX5000 keeps a double-entry general ledger fed by the trading the "
       "pharmacy actually does: every sale, dispensing, purchase, payment and "
       "stock movement posts to it. This schedule records the decisions that "
       "have to be made before the first period is opened, because several of "
       "them cannot be changed once there are postings behind them."),
 ("warn", "Complete and sign this before opening balances are loaded. A chart "
          "of accounts or a period structure changed after posting has begun "
          "requires a re-import, not an edit."),
 ("h2", "1. What the pharmacy must decide"),
 ("table", [
   ["Decision", "Options", "Agreed"],
   ["Financial year end", "Month and day", ""],
   ["Base currency", "The currency the books are kept in", ""],
   ["Second currency", "Where the pharmacy trades in two, and the rate source", ""],
   ["Period structure", "Calendar month, or 4-4-5", ""],
   ["Opening balance date", "The date the books start in RX5000", ""],
   ["Chart of accounts", "RX5000 standard, or the pharmacy's own mapped across", ""],
   ["Tax treatment", "VAT registered / not registered; rates and tax bands", ""],
   ["Stock valuation", "The basis agreed for cost of sales", ""],
 ]),
 ("h2", "2. Opening balances to be provided"),
 ("bullets", [
   "Trial balance at the opening date, from the outgoing system or the accountant.",
   "Debtor balances by account, with ages, so the age analysis opens correctly.",
   "Creditor balances by supplier, with invoice numbers and dates.",
   "Bank and cash balances, with the last reconciled statement date.",
   "Stock valuation at the opening date, which must agree with the stock import.",
   "Unpresented cheques and deposits in transit, if the bank is to be reconciled from day one.",
 ]),
 ("note", "A trial balance that does not balance cannot be loaded. Where the "
          "outgoing system cannot produce one, the pharmacy's accountant must "
          "supply it. Bit Studio will not invent a suspense figure to make the "
          "two sides meet without the pharmacy's written instruction."),
 ("h2", "3. Controls to be configured"),
 ("table", [
   ["Control", "What it does", "Who decides"],
   ["Period lock", "Stops posting into a closed month", "Finance"],
   ["Journal approval", "Whether a manual journal needs a second person", "Finance"],
   ["Price override limit", "The discount a till may give without approval", "Owner"],
   ["Write-off authority", "Who may write off a debt or a stock loss", "Owner"],
   ["Cash-up variance", "The difference that must be explained before a drawer closes", "Finance"],
   ["Petty cash float", "The float each branch holds and who replenishes it", "Finance"],
 ]),
 ("h2", "4. Reconciliations the pharmacy will run"),
 ("p", "Bank Reconciliation, Card Reconciliation and the Cash Office drawer "
       "count are separate screens because they answer separate questions. "
       "Agree who runs each, and how often."),
 ("table", [
   ["Reconciliation", "Frequency", "Responsible"],
   ["Drawer count / cash-up", "Every shift", ""],
   ["Card settlement against the merchant statement", "", ""],
   ["Bank statement", "", ""],
   ["Debtor age analysis against the ledger", "", ""],
   ["Stock count against the ledger", "", ""],
 ]),
 ("sign", ["Pharmacy — accountable person", "Bit Studio — implementation lead"]),
]),

# ----------------------------------------------------------------- 18 ------
("18", "People, payroll and HR setup", "Setup schedule", [
 ("p", "RX5000 holds staff records, the roles that decide what each person "
       "may do, leave, professional licences and payroll. This schedule "
       "records what the pharmacy wants configured, and it is also the "
       "document that establishes the access-control decisions a regulator or "
       "an auditor will ask about."),
 ("h2", "1. Roles and least privilege"),
 ("p", "Every member of staff has one role. A role is a set of capabilities, "
       "not a job title, and the dispensing capabilities are the ones that "
       "matter: only a role holding them may hand over a prescription "
       "medicine or sign the controlled register."),
 ("table", [
   ["Role", "Typically holds", "Count at go-live"],
   ["Administrator", "Everything, including user management and settings", ""],
   ["Manager", "A branch's trade, staff and reporting", ""],
   ["Pharmacist", "Dispensing, controlled dispensing, reversal, claims", ""],
   ["Dispensary assistant", "Capture and preparation, not final hand-over", ""],
   ["Cashier", "Till and front shop", ""],
   ["Accountant", "Ledger, reconciliation and reporting across branches", ""],
 ]),
 ("warn", "A member of staff who is not qualified to dispense must not be "
          "given a dispensing role to get round a workflow problem. If a "
          "screen is blocking somebody who should be able to work, report it "
          "as a support case rather than changing the role."),
 ("h2", "2. Staff records to be loaded"),
 ("bullets", [
   "Full name, the name that will appear on a dispensing label and in the register.",
   "Role, home branch, and any branches they cover.",
   "Professional registration number and expiry, for every pharmacist and technician.",
   "Start date, and employment terms where payroll is in scope.",
   "Individual username. Shared logins are not supported and must not be requested.",
 ]),
 ("h2", "3. Payroll, where it is in scope"),
 ("table", [
   ["Item", "To confirm", "Agreed"],
   ["Pay frequency", "Monthly / fortnightly / weekly", ""],
   ["Pay date", "", ""],
   ["Tax tables", "Which year's bands are to be loaded", ""],
   ["Statutory deductions", "NSSA, NEC, pension, medical aid", ""],
   ["Allowances and benefits", "Housing, transport, commission", ""],
   ["Leave entitlement", "Days per year, carry-over rule", ""],
   ["Payslip delivery", "Printed, emailed, or both", ""],
 ]),
 ("note", "Tax tables change. The pharmacy remains responsible for confirming "
          "that the bands in use are current for the tax year, and for the "
          "correctness of every statutory return. RX5000 calculates from the "
          "tables it is given."),
 ("h2", "4. Licences and compliance"),
 ("p", "The Licences and Compliance screen holds the pharmacy's own licences "
       "and each practitioner's registration, with their expiry dates, and "
       "raises them before they lapse. List what is to be loaded."),
 ("table", [
   ["Document", "Holder", "Expires", "Loaded"],
   ["Pharmacy premises licence", "", "", ""],
   ["Dispensing licence", "", "", ""],
   ["Pharmacist registration", "", "", ""],
   ["", "", "", ""],
 ]),
 ("sign", ["Pharmacy — responsible person", "Bit Studio — implementation lead"]),
]),

# ----------------------------------------------------------------- 19 ------
("19", "Funder claims, reconciliation and remittance processing",
 "Operating procedure", [
 ("p", "This document describes how a claim travels from the dispensary to "
       "the funder and back, what the pharmacy must do at each step, and the "
       "reconciliation that turns a funder's payment into a settled claim. It "
       "is the procedure the dispensary and the claims clerk work to, and it "
       "should be read alongside the NH263 integration readiness document."),
 ("h2", "1. What happens when a script is dispensed on a scheme"),
 ("numbers", [
   "The membership is checked with the funder before the medicine is priced. "
   "The funder's own answer decides the fund, and the fund decides the "
   "currency and the benefit.",
   "The claim is built from what was actually dispensed and submitted to the "
   "switch.",
   "The funder answers: accepted, short-paid, deferred, or rejected with a "
   "reason code.",
   "The patient is asked for whatever the funder did not cover, and only "
   "that.",
   "The claim then waits for money.",
 ]),
 ("warn", "A claim that has been submitted and answered is a record, not a "
          "draft. Where a correction is needed, correct the line or raise a "
          "new script; do not revise a script whose medicine has already gone "
          "out."),
 ("h2", "2. The daily and weekly routine"),
 ("table", [
   ["Screen", "Question it answers", "How often"],
   ["Claim Check", "Will this claim be accepted before I send it?", "Per script"],
   ["Claims Held", "What is stuck, and why?", "Daily"],
   ["Codes to Decide", "Which funder reason codes need a human answer?", "Daily"],
   ["Paid Short", "Which claims came back for less than we billed?", "Weekly"],
   ["What Funders Owe", "How much is outstanding, by scheme and by age?", "Weekly"],
   ["Claim Recovery", "What proportion of what we claimed has been paid?", "Monthly"],
 ]),
 ("h2", "3. Remittance processing — the step that closes the loop"),
 ("p", "A funder pays against a remittance advice. Until that advice is "
       "imported, every claim on it remains outstanding in RX5000, every "
       "recovery figure reads nought, and the reconciliation queues stay "
       "empty. Importing remittances is not optional housekeeping; it is what "
       "makes the claims module tell the truth."),
 ("numbers", [
   "Obtain the remittance advice from the funder in whichever format they "
   "issue: a structured file, a spreadsheet, or a pull from the switch.",
   "Open Remittances and import the advice. The currency is required on "
   "every import, so a payment is stamped with its own money and never read "
   "as the other one.",
   "RX5000 matches advice lines to claims. Unmatched lines appear in Payments "
   "to Match.",
   "Work the exceptions: a short payment, a claim paid under a different "
   "number, a payment for a claim this pharmacy never raised.",
   "Post the settlement. The debtor and the ledger move together.",
 ]),
 ("note", "Agree at go-live who imports remittances and how often. A pharmacy "
          "that dispenses on schemes and never imports an advice will see 0% "
          "recovery on every report, which is a reporting artefact and not a "
          "collections failure — but the two are indistinguishable until the "
          "advices are loaded."),
 ("h2", "4. Currency"),
 ("p", "Where the pharmacy trades in more than one currency, a claim is held "
       "in the money of the fund it was routed to, and the patient's share in "
       "the money of the till. Figures in different currencies are never "
       "added together on a screen or in a report. The exchange rate on file "
       "is the pharmacy's own; where a funder quotes a different rate, that "
       "is a commercial matter between the pharmacy and the funder and the "
       "figure to enter is the one in the claim's own currency."),
 ("h2", "5. Who does what"),
 ("table", [
   ["Task", "Responsible", "Backup"],
   ["Membership check at the counter", "", ""],
   ["Working Claims Held and Codes to Decide", "", ""],
   ["Importing remittance advices", "", ""],
   ["Chasing short payments and queries", "", ""],
   ["Monthly recovery report to the owner", "", ""],
 ]),
 ("sign", ["Pharmacy — claims responsible", "Bit Studio — implementation lead"]),
]),

# ----------------------------------------------------------------- 20 ------
("20", "Printer, label and peripheral setup", "Installation guide", [
 ("p", "RX5000 prints to several different devices and sends each the "
       "language it speaks. This guide covers how a till is set up, how it is "
       "proved, and what to check when nothing comes out. It is written so "
       "that a pharmacy's own IT support can follow it without calling Bit "
       "Studio."),
 ("h2", "1. What prints where"),
 ("table", [
   ["Document", "Device", "Language"],
   ["Dispensing label", "Label roll (die-cut stickers)", "ZPL, or a drawn picture"],
   ["Delivery label", "Label roll", "As above"],
   ["Till receipt", "80mm thermal receipt printer", "Raw ESC/POS"],
   ["Price / shelf sticker", "Label roll", "As above"],
   ["Claim forms, statements, reports", "A4 laser or inkjet", "Its own Windows driver"],
 ]),
 ("warn", "Never point receipts at a ZPL label printer. It accepts the job, "
          "prints nothing and reports success — and an unfinished escape "
          "sequence can leave it waiting, with every job behind it queued, "
          "including the dispensing labels."),
 ("h2", "2. Drivers: what is and is not needed"),
 ("p", "For receipt and label printers RX5000 bypasses the printer's own "
       "driver and sends bytes straight to the Windows spooler. No "
       "manufacturer driver is required. What Windows does need is a NAMED "
       "PRINT QUEUE on the right port, because that is what the software "
       "selects."),
 ("numbers", [
   "Connect the printer by USB and switch it on at its own power supply. "
   "A thermal receipt printer draws its own power; USB alone will not run it.",
   "Open Settings, Bluetooth and devices, Printers and scanners. If a queue "
   "appears by itself, that is enough.",
   "If no queue appears, add one manually: Add device, then Add manually, "
   "then a local printer with manual settings, on the USB port the device is "
   "attached to.",
   "Choose the manufacturer Generic and the printer Generic / Text Only. "
   "That driver ships with Windows and is the correct one for raw ESC/POS.",
   "Give the queue a name the counter will recognise, such as Till Receipt "
   "80mm.",
 ]),
 ("note", "Do not use Windows' own Print a test page on a receipt or label "
          "printer. It renders a formatted A4 page, which a thermal printer "
          "answers with several feet of unreadable characters. Use the test "
          "in RX5000 instead."),
 ("h2", "3. Settings in RX5000, on each till"),
 ("p", "Printer routes are held per till, not per pharmacy, because the "
       "machine in the dispensary and the machine at the front have different "
       "devices attached. Open This till, then Printers."),
 ("table", [
   ["Setting", "What it means", "Typical"],
   ["Route per document", "Which queue each kind of document goes to", "—"],
   ["Paper width", "Characters across the roll", "80mm = 48, 58mm = 32"],
   ["Sticker size", "The physical label, measured in millimetres", "Measure it"],
   ["Label language", "ZPL, a drawn picture, or raw ESC/POS", "Whatever it speaks"],
   ["Cash drawer pin", "Which pulse opens the drawer", "Usually pin 2"],
 ]),
 ("warn", "Measure a sticker off the roll with a ruler and enter its real "
          "width and height. The label is drawn from that measurement: if it "
          "is wrong, the label will split across two stickers or waste half "
          "of one, and nothing on screen will say so."),
 ("h2", "4. Proving it"),
 ("p", "Press Print a test label. It produces a clearly marked test sticker "
       "that is not a medicine and names no patient. That one press proves "
       "the queue, the driver, the language and the paper size together, "
       "without dispensing anything."),
 ("h2", "5. The cash drawer"),
 ("p", "The drawer is not a computer device and has no driver. It is a coil "
       "on a telephone cable plugged into the socket marked DK on the back of "
       "the receipt printer, and it opens when the PRINTER is sent a pulse. "
       "If the receipt printer works, the drawer will work; if the drawer is "
       "plugged into anything else, it will never open."),
 ("h2", "6. When nothing comes out"),
 ("table", [
   ["Symptom", "Most likely cause"],
   ["No queue in Windows at all", "Printer not powered, or USB not enumerating"],
   ["Queue exists, nothing prints", "Wrong port, or wrong language for the device"],
   ["Gibberish, feet of it", "A page document sent to a raw printer"],
   ["Label split across two stickers", "Sticker size does not match the roll"],
   ["First character of each line cut off", "Sticker size too wide for the label"],
   ["Everything queued and stuck", "ESC/POS sent to a ZPL printer"],
 ]),
 ("sign", ["Pharmacy — IT contact", "Bit Studio — installer"]),
]),

# ----------------------------------------------------------------- 21 ------
("21", "Data tools, imports, exports and reporting", "Reference", [
 ("p", "This document lists the ways data moves into and out of RX5000 after "
       "go-live, who may do each, and what the pharmacy should expect. "
       "Migration from a previous system is a separate, one-off exercise and "
       "is covered by the Data Migration and Handover Authorisation."),
 ("h2", "1. Routine imports the pharmacy runs itself"),
 ("table", [
   ["What", "Where", "Format"],
   ["Stock take counts", "Stock Take", "Spreadsheet or scanner file"],
   ["Supplier catalogue and prices", "Suppliers", "Supplier's own export"],
   ["Remittance advices", "Remittances", "Structured file, spreadsheet, or switch pull"],
   ["Opening stock at a new branch", "Branch Transfers or Receive Stock", "In the product"],
   ["Funder formulary and drug codes", "Control Panel", "Loaded by Bit Studio"],
 ]),
 ("h2", "2. Exports the pharmacy can produce"),
 ("p", "Every list screen in RX5000 exports what is on it, under the filters "
       "that are set, as a spreadsheet. The export carries the same figures as "
       "the screen, and the same branch scope: a branch user exports their "
       "branch, head office exports the group."),
 ("bullets", [
   "Trading, margin and movement reports, by branch and by period.",
   "Debtor and creditor age analysis.",
   "Claims outstanding, short-paid and recovered, by scheme.",
   "Controlled register extracts for an inspection.",
   "Stock valuation and expiry reports.",
   "The general ledger and trial balance for the pharmacy's accountant.",
 ]),
 ("h2", "3. Documents the system produces as PDFs"),
 ("p", "Claim copies and claim forms, statements and invoices, transfer notes, "
       "goods received vouchers, delivery notes, cash-up sheets and payslips. "
       "All carry the pharmacy's own letterhead where a logo has been uploaded "
       "on the company profile."),
 ("h2", "4. Backups and your own copy of your data"),
 ("p", "Backups are covered by the Backup, Export and Business Continuity "
       "Schedule. The point to settle at go-live is this: the pharmacy should "
       "know how to produce its own full export, and should do so at least "
       "once before relying on the system, so that the ability has been "
       "demonstrated rather than assumed."),
 ("table", [
   ["Decision", "Agreed"],
   ["Who holds administrator rights to run a full export", ""],
   ["How often the pharmacy takes its own copy", ""],
   ["Where that copy is stored, and who can reach it", ""],
   ["Date the first export was produced and verified", ""],
 ]),
 ("warn", "An export of patient and prescription data is personal data. Store "
          "it as carefully as the system stores it, and never send it through "
          "an ordinary group chat or an unencrypted email."),
 ("sign", ["Pharmacy — data owner", "Bit Studio — implementation lead"]),
]),
]
