"""The documents the source pack did not have, and the ones it under-described.

WHY THIS FILE IS SEPARATE FROM THE BUILDER

The builder carries the customer's own wording across from the .docx without
rewriting it: that text has been through their review and changing it quietly
is how a pack ends up saying something nobody approved. What was MISSING is
written here, where it can be read and edited on its own.

Everything below was checked against the running product rather than written
from memory - the module names are the navigation's own labels, and the
screens named are screens that exist.
"""

#: Modules the source pack's feature guide did not mention at all. Each is a
#: real section of the navigation.
MODULES = [
    ("Dispensary",
     "Scripts waiting, Dispense a script, Dispensing History, Repeats due, "
     "Will Call, To Follows, Compounding, Controlled Register, Patient "
     "Adherence, Recall.",
     "The dispensing lane end to end: capture, check, label, hand over, and "
     "the record afterwards. The controlled register is the S5/S6 record an "
     "inspector asks one branch for."),
    ("Front shop and till",
     "Till, Cash Office, Quotations, Price Rules, Basket and Seasons.",
     "Point of sale, drawer counts, shift cash-up and the priced quotation a "
     "patient takes away."),
    ("Inventory and procurement",
     "Stock, Receive Stock, Stock Take, Branch Transfers, Suppliers, "
     "Procurement, Departments, Samples, Stock Performance, Differences.",
     "What is on each shelf, by batch and expiry, with goods received "
     "vouchers, inter-branch transfers and counted stock takes."),
    ("Funder claims and reconciliation",
     "Claiming, Claim Check, Claims Held, Claims Routing, Funder Claims, "
     "Paid Short, Claim Recovery, Remittances, Payments to Match, Link "
     "Prescriptions, What Funders Owe, Codes to Decide, Deferred Claims, "
     "Scheme Calendar.",
     "Submission to the switch, the funder's answer, the remittance advice "
     "when it arrives, and the reconciliation that says which claims were "
     "paid, short-paid or never answered."),
    ("Accounting",
     "General Ledger, Ledger, Journals, Debtor Accounts, Creditors, "
     "Expenses, Trading Periods, Targets and Month End, Reconciliation, "
     "Bank Reconciliation, Card Reconciliation.",
     "A double-entry ledger fed by the trading the pharmacy actually does, "
     "with debtors, creditors, period close and bank and card "
     "reconciliation."),
    ("People and HR",
     "Staff, Staff File, Leave, Payroll, Tax Tables, Holidays, Licences and "
     "Compliance, HR Diary.",
     "Staff records, roles and permissions, leave, payroll runs against "
     "maintained tax tables, and the professional licences a regulator asks "
     "about."),
    ("Head office and reporting",
     "Command Centre, Branch Performance, Branch Scorecard, Reports, Revenue "
     "Intelligence, Branches, Pharmacies, Periods.",
     "The group view across branches: trade, margin, cash, and where each "
     "shop stands against its targets."),
    ("Customers and outreach",
     "Patients, Accounts and Contacts, Key Accounts, Leads, Opportunities, "
     "Campaigns, Cases, Deliveries, Drivers.",
     "Patient records, account customers billed rather than charged at the "
     "counter, and the delivery round."),
    ("Administration",
     "Control Panel, Settings, Licences, Authorisations, My Codes, "
     "RX-Assistant.",
     "Tenancy configuration, permissions, printer routes, funder "
     "credentials and the assistant."),
]

#: What the AI notice did not say, and what a pharmacy's own compliance
#: officer will ask about.
AI_FEATURES = [
    ("RX-Assistant", "Answers questions about the pharmacy's own data and "
     "helps staff find screens and records."),
    ("Prescription reading", "Where enabled, reads a photographed script and "
     "PROPOSES a patient, prescriber and medicine lines for the dispenser to "
     "check. A proposal is never an answer and is never dispensed "
     "unreviewed."),
    ("Revenue and stock insight", "Summarises trading, movement and margin "
     "for review."),
]
