/** The colour language: what a colour means, everywhere in the product.
 *
 *  A pharmacy assistant should learn four colours once and then read every
 *  screen faster for ever. That only works if a colour means the same thing on
 *  the dispensing screen, in a table, on a badge and in the sidebar — so the
 *  mapping lives here, once, and nothing picks its own.
 *
 *  THE FOUR
 *
 *    person    navy      who it is for, or who did it
 *    prescriber bottle green  who wrote it
 *    script    violet    the document: a prescription, a repeat, a dispensing
 *    medicine  raspberry what is being handed over, and the stock behind it
 *    money     bronze    what is owed, taken, claimed or banked
 *
 *  Controlled substances keep the deeper wine they already had. That is
 *  deliberate rather than a leftover: a controlled substance IS a medicine, so
 *  it belongs on the medicine axis, at the end you have to look twice at.
 *
 *  WHY NOT MORE THAN FOUR
 *
 *  Twenty-five record types are linkable. Nobody memorises twenty-five
 *  colours, so they are grouped into the four things a person actually thinks
 *  in at a counter.
 *
 *  And the hue space is smaller than it looks. Green, amber and red already
 *  mean *states* here — fine, warning, stop — and a state colour must always
 *  win, so no entity may borrow one. That rules out the two most intuitive
 *  choices available: gold for money and teal for medicine. Both were tried
 *  and both measured too close to warn-amber and ok-green respectively, so
 *  they were dropped. Meaning has to give way to legibility, because a colour
 *  that reads as a warning when it is not is worse than one nobody has an
 *  instinct about.
 *
 *  MEASURED, NOT CHOSEN BY EYE
 *
 *  Every pair was measured in OKLab and again through deuteranopia and
 *  protanopia simulations, in both themes, against each other and against the
 *  four state colours. The first four hues picked by eye failed badly: person
 *  and money came out 1.4 apart under protanopia, which is to say identical.
 *  The set below has no pair under 17 in either theme.
 *
 *  qa/colour-language.py holds those measurements and fails if an edit breaks
 *  one, because this is the kind of thing that is only wrong on somebody
 *  else's monitor.
 */
import { ENTITY_ROUTES, type EntityKind, type Id } from "./entityRoutes";

export type Family =
  | "person" | "prescriber" | "script" | "medicine" | "money";

/** Every linkable record, and which of the four it belongs to.
 *
 *  Exhaustive on purpose: `Record<EntityKind, Family>` means a new record type
 *  cannot be added without deciding what colour it is, and TypeScript says so
 *  at the point the route is added rather than leaving it grey for ever.
 */
export const FAMILY: Record<EntityKind, Family> = {
  // Who
  patient: "person",
  // The prescriber had the patient's navy until the dispensary lane made that
  // untenable: the two sit side by side, they are the two things somebody
  // picks in sequence, and they were the same colour. See the bottle green.
  prescriber: "prescriber",
  staff: "person",
  contact: "person",
  lead: "person",
  driver: "person",

  // The document
  prescription: "script",
  repeat: "script",
  dispensing: "script",
  case: "script",
  message: "script",
  campaign: "script",

  // What is handed over, and the stock behind it
  product: "medicine",
  batch: "medicine",
  supplier: "medicine",
  order: "medicine",
  // A branch is a shelf before it is anything else: the question anybody
  // follows a branch link to ask is what it holds and whether it may trade.
  // It has no family of its own because a fifth hue would have to pass the
  // same measurements against the four that are already there, and the set
  // has no room left above 17.
  branch: "medicine",

  // A licence is a document, which is what the script family actually means:
  // the piece of paper that permits the act, rather than the act.
  compliance_document: "script",

  // What is owed, taken, claimed or banked
  sale: "money",
  layby: "money",
  invoice: "money",
  journal: "money",
  account: "money",
  // The ledger a hospital's bills go to, which is money in the way
  // the CRM account above it is not.
  credit_account: "money",
  shift: "money",
  claim: "money",
  // A funder is money: it is who the money comes from.
  // A pay office is where the money is claimed from, so it is money too.
  pay_office: "money",
  scheme: "money",
  claim_batch: "money",
  deal: "money",
  waybill: "money",
};

/** The class that carries the colour. One name, so a stylesheet rule and a
 *  check can both find it. */
export function toneClass(kind: EntityKind | undefined): string {
  return kind ? `tone-${FAMILY[kind]}` : "";
}

/** What each family is called, for a legend or a tooltip. */
export const FAMILY_MEANS: Record<Family, string> = {
  person: "someone: a patient, a member of staff, a driver",
  prescriber: "whoever wrote the prescription",
  script: "a record of what was prescribed or dispensed",
  medicine: "a medicine, or the stock behind it",
  money: "money owed, taken, claimed or banked",
};


/** The same four colours, for the places that NAME a record type rather than
 *  link to one.
 *
 *  A colour language that only reached the links would be a language spoken in
 *  half the sentences. These are the other half: the word above a record page
 *  saying what kind of thing it is, and the sidebar, which is the one surface
 *  somebody looks at every few minutes all day and therefore where the
 *  association is actually learnt.
 *
 *  Kept as tables rather than derived from the text, because "Owed to a
 *  patient" is money and "On the shelf" is medicine, and no rule reads those
 *  correctly. qa/colour-language.py asserts that every eyebrow written in a
 *  page and every route in the sidebar appears here, so a new screen cannot
 *  quietly arrive uncoloured.
 */
export const LABEL_FAMILY: Record<string, Family> = {
  // Who
  Patient: "person", Prescriber: "person", Staff: "person",
  Contact: "person", Lead: "person", Driver: "person",

  // The document
  Prescription: "script", Repeat: "script", Dispensing: "script",
  Case: "script", Message: "script", Campaign: "script",
  Script: "script",

  // What is handed over, and the stock behind it
  Product: "medicine", Batch: "medicine", Supplier: "medicine",
  "Purchase order": "medicine", "On the shelf": "medicine",
  Branch: "medicine",
  // Nine record pages were writing an eyebrow that appeared in neither table,
  // so the word above them rendered grey while every neighbour carried a
  // hue — which reads as an oversight rather than as a decision, because it
  // was one. Each takes the family its own record already takes: a stock take
  // and a shelf location are the stock behind the medicine, an RFQ and a
  // supplier return are how that stock is got and sent back.
  "Stock take": "medicine", "Stock movement": "medicine",
  "Shelf location": "medicine", "Shelf locations": "medicine",
  "Request for quotation": "medicine", "Return to supplier": "medicine",
  // A delivery is a waybill, and `waybill` is already money above: what it
  // carries is collected for at the door.
  Delivery: "money", Journal: "money",
  // An audit entry is the record of an act, which is what the script family
  // means — the document, rather than the person who acted.
  "Audit entry": "script",

  // Money
  Sale: "money", "Lay-by": "money", "Supplier invoice": "money",
  Account: "money", "Till session": "money", Claim: "money",
  "Claim batch": "money", "Remittance advice": "money",
  Opportunity: "money", Waybill: "money", "Owed to a patient": "money",
  // FIVE MORE THE LANGUAGE HAD NOT REACHED. Four are money by the same
  // reasoning the map already uses: a funder is who the money comes from, a
  // pay office is where it is claimed from, and claiming is the act of asking
  // for it. The fifth is the dosage shorthand book, which is not a medicine
  // and not money — it is what gets written ON the script, so it takes the
  // document's violet like the sig it expands into.
  Claiming: "money", "Medical aid": "money", "Pay office": "money",
  "What this funder owes": "money",
  "Dispensing shorthand": "script",
};

/** The sidebar. Every destination, and the thing it is mostly about.
 *
 *  "Mostly" is doing real work here: the dispensary is about scripts AND
 *  patients AND medicines. It is coloured for the document, because that is
 *  what a dispenser goes there to produce. Where a screen genuinely has no
 *  single subject — the command centre, the control panel — it takes no
 *  colour rather than a misleading one.
 */
export const ROUTE_FAMILY: Record<string, Family> = {
  "/dispense": "script", "/patients": "person", "/to-follows": "medicine",
  "/will-call": "medicine", "/dispensing-history": "script",
  "/scripts": "script", "/repeats": "script", "/compounding": "medicine",
  "/register": "medicine", "/deliveries": "money", "/drivers": "person",
  "/reminders": "person",

  "/pos": "money", "/shifts": "money",
  "/laybys": "money", "/money-owed": "money",
  // A price rule decides what money changes hands, so it is money — not
  // medicine, even though it is aimed at products.
  "/price-rules": "money",
  "/claim-receivables": "money",
  "/claim-receivables/:id": "money",

  "/stock": "medicine", "/stock-categories": "medicine",
  "/stock-performance": "medicine", "/orders": "medicine",
  "/stock-take": "medicine", "/samples": "medicine", "/recall": "medicine",
  "/branches": "medicine", "/compliance": "medicine",

  "/claiming": "money", "/remittances": "money", "/reconciliation": "money",
  "/payables": "money", "/ledger": "money", "/periods": "money",

  "/scorecard": "money", "/reports": "money", "/seasons": "medicine",
  "/helpdesk": "person", "/accounts": "person", "/leads": "person",
  "/pipeline": "money", "/marketing": "person", "/crm-reports": "money",
  "/head-office": "person", "/pharmacies": "person",

  // Three destinations the sidebar was learning nothing from. Suppliers and
  // quotes are how stock is got, which is the medicine axis; operations is
  // the delivery round, which is the waybill, which is money.
  "/suppliers": "medicine", "/rfqs": "medicine",
  "/dispensary/operations": "money",

  // ELEVEN SCREENS THE LANGUAGE HAD NOT REACHED. They are routed, they have a
  // page head, and every one of them had a subject: it had simply never been
  // written down, so they opened grey after a coloured sidebar mark.
  //
  // The stock axis. A bin is where a medicine sits, a movement is a medicine
  // going somewhere, a return is one going back, a stock take is counting
  // them, and the scanner exists to read one off a shelf.
  "/bins": "medicine", "/movements": "medicine", "/returns": "medicine",
  "/stock-takes": "medicine", "/scanner": "medicine",

  // The money axis. An authorisation is a funder's promise with a balance on
  // it — the model's own note calls it "a promise with an expiry date and a
  // balance" — and a held claim and the claiming calendar are both about when
  // a funder pays.
  "/authorisations": "money", "/claims-held": "money",
  "/claim-recovery": "money", "/claim-check": "money", "/claim-matching": "money", "/claim-queries": "money", "/claim-assessment": "money",
  "/claiming-calendar": "money",
  // Deciding a medicine's drug code and routing a claim are both the money
  // axis: each exists because a claim is refused without them. The paper a
  // claim is argued from is the same. The shorthand book is the document.
  "/codes-to-decide": "money", "/claims-routing": "money",
  "/claim-prescriptions": "money", "/my-codes": "script",

  // The person axis. `person` means "who it is for, or who did it", and an
  // audit entry is the second of those exactly: the question it answers is
  // always "who voided this sale". A profile is the first.
  "/audit": "person", "/profile": "person",

  // Two the language still had not reached, both opening grey after a
  // coloured mark in the sidebar. Dispensary performance is a scorecard -
  // turnover a day, value a script, margin, share - and a scorecard is money,
  // the same as `/scorecard`. A notification is addressed to somebody and the
  // question it answers is always "who needs to know", the same as a reminder.
  "/dispensary-performance": "money", "/notifications": "person",
  // The hub over all of them is the same kind of thing as the screens
  // it opens into, so it carries the same mark rather than a fifth one.
  "/performance": "money",
};

/** The class for a named record type, or nothing where it has no single
 *  subject. Nothing is the honest answer for a dashboard. */
export function labelTone(label: string | undefined): string {
  const f = label ? LABEL_FAMILY[label] : undefined;
  return f ? `tone-${f}` : "";
}

export function routeTone(to: string | undefined): string {
  const f = to ? ROUTE_FAMILY[to] : undefined;
  return f ? `tone-${f}` : "";
}

/**
 * The family for ANY path in the product, not only the ones in the sidebar.
 *
 * WHY THE SIDEBAR'S MAP IS NOT ENOUGH
 *
 * `ROUTE_FAMILY` holds the nineteen destinations the sidebar offers. The
 * product has fifty-six list pages and eighty record pages, and a screen you
 * reached by clicking a row has exactly as much right to its colour as one you
 * reached from the sidebar — more, arguably, because by then you have stopped
 * looking at the sidebar.
 *
 * So: the exact route if it is one the sidebar knows; otherwise the longest
 * route it does know that this path sits under, which is how `/patients/12`
 * and `/patients/12/history` come out person without either being listed; and
 * otherwise the record type whose own route this is, taken from ENTITY_ROUTES
 * so the two maps cannot disagree.
 *
 * Nothing, for a screen with no single subject. A dashboard is about the shop
 * rather than about one kind of thing, and colouring it would be inventing a
 * meaning rather than carrying one.
 */
export function familyForPath(path: string | undefined): Family | undefined {
  if (!path) return undefined;
  const clean = path.split("?")[0].replace(/\/+$/, "") || "/";

  const exact = ROUTE_FAMILY[clean];
  if (exact) return exact;

  // The longest sidebar route this path sits under. Longest, so `/compliance`
  // does not answer for `/compliance/documents` when both are listed.
  let best: { at: string; family: Family } | undefined;
  for (const [at, family] of Object.entries(ROUTE_FAMILY)) {
    if (clean === at || clean.startsWith(at + "/")) {
      if (!best || at.length > best.at.length) best = { at, family };
    }
  }
  if (best) return best.family;

  // A record's own route. `ENTITY_ROUTES.patient(1)` is "/patients/1", so the
  // part before the id is the prefix to match on, and the kind it came from
  // already has a family.
  let fromRecord: { at: string; family: Family } | undefined;
  for (const [kind, to] of Object.entries(ENTITY_ROUTES)) {
    const sample = (to as (id: Id) => string)(1);
    const prefix = sample.slice(0, sample.lastIndexOf("/"));
    if (!prefix) continue;
    if (clean === prefix || clean.startsWith(prefix + "/")) {
      if (!fromRecord || prefix.length > fromRecord.at.length) {
        fromRecord = { at: prefix, family: FAMILY[kind as EntityKind] };
      }
    }
  }
  return fromRecord?.family;
}

/** The class for any path, for a page that wants to wear its own subject. */
export function pathTone(path: string | undefined): string {
  const f = familyForPath(path);
  return f ? `tone-${f}` : "";
}
