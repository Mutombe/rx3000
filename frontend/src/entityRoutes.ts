/** Where each kind of record lives, in one place.
 *
 *  Eighty-odd tables name people, medicines, scripts and invoices. Left to
 *  themselves each one writes its own `/patients/${id}` and a renamed route
 *  becomes eighty edits and a handful of dead links nobody notices until a
 *  customer does. One map instead.
 */
export const ENTITY_ROUTES = {
  account: (id: Id) => `/accounts/${id}`,
  // THE MONEY ACCOUNT, NOT THE CRM ONE ABOVE IT. Two different things
  // called an account in one pharmacy: `/accounts/:id` is a company the
  // sales side is working on, and this is the ledger a hospital's bills go
  // to. Linking a credit account to the one above sends somebody to a
  // stranger's record with the same name, which is worse than no link.
  credit_account: (id: Id) => `/credit-accounts/${id}`,
  batch: (id: Id) => `/batches/${id}`,
  branch: (id: Id) => `/branches/${id}`,
  // The certificate itself, not the branch that holds it.
  compliance_document: (id: Id) => `/compliance/documents/${id}`,
  campaign: (id: Id) => `/campaigns/${id}`,
  case: (id: Id) => `/cases/${id}`,
  claim: (id: Id) => `/claims/${id}`,
  // The claim batch, not the stock batch above it. Two different
  // things called a batch in one pharmacy, and conflating them sends
  // somebody chasing a wholesaler's lot number for a short payment.
  claim_batch: (id: Id) => `/claim-batches/${id}`,
  waybill: (id: Id) => `/waybills/${id}`,
  contact: (id: Id) => `/contacts/${id}`,
  deal: (id: Id) => `/deals/${id}`,
  dispensing: (id: Id) => `/dispensings/${id}`,
  driver: (id: Id) => `/drivers/${id}`,
  invoice: (id: Id) => `/payables/invoices/${id}`,
  // `/ledger/entries/:id`, which is what App.tsx actually routes. It said
  // `/ledger/journal/:id`, so every link to a journal fell through the router
  // to the dashboard: no error, no missing page, just the wrong screen and a
  // reader who assumes they misclicked. Guarded by
  // qa/an-entity-link-has-somewhere-to-go.py.
  journal: (id: Id) => `/ledger/entries/${id}`,
  lead: (id: Id) => `/leads/${id}`,
  message: (id: Id) => `/messages/${id}`,
  order: (id: Id) => `/orders/${id}`,
  patient: (id: Id) => `/patients/${id}`,
  prescriber: (id: Id) => `/prescribers/${id}`,
  prescription: (id: Id) => `/prescriptions/${id}`,
  product: (id: Id) => `/products/${id}`,
  // The repeat is a prescription LINE, not the script. Two
  // different things a pharmacy calls a repeat, and sending
  // somebody to the script loses which line they asked about.
  repeat: (id: Id) => `/repeats/${id}`,
  sale: (id: Id) => `/sales/${id}`,
  shift: (id: Id) => `/shifts/${id}`,
  staff: (id: Id) => `/staff/${id}`,
  // The funder, not the claim against them. A scheme sets what a line is
  // worth, when the claim must go and when the money comes back, and until
  // now it was the one thing on a claims screen that was not a link.
  // Where a claim is SENT, as against who owes the money. Several schemes
  // share one, and a batch is addressed to the office rather than the scheme.
  pay_office: (id: Id) => `/pay-offices/${id}`,
  scheme: (id: Id) => `/schemes/${id}`,
  supplier: (id: Id) => `/suppliers/${id}`,

  /* ------------------------------------------------- named so they get a colour
   *
   * These eight were already linked to, from nineteen places, with a `to`
   * written out by hand — and `EntityLink` now works a link's colour out from
   * its address, so a record type that is not in this map is a record type
   * that renders grey wherever it is named. Which is what they all did.
   *
   * Every one is a real route (Staff.tsx) and every one had to be given a
   * family here, because `FAMILY` in entityTone.ts is exhaustive over this
   * map: adding a kind without deciding its colour does not compile. That is
   * the point of the exhaustiveness, and it is why these are declared rather
   * than special-cased in the link.
   */
  /** A goods received note: a delivery from a wholesaler, arriving. */
  grv: (id: Id) => `/deliveries/${id}`,
  /** Stock going back to the wholesaler. */
  supplier_return: (id: Id) => `/returns/${id}`,
  /** A request for quotation: buying, before there is an order. */
  rfq: (id: Id) => `/rfqs/${id}`,
  /** A count of the shelves. */
  stock_take: (id: Id) => `/stock-takes/${id}`,
  /** A shelf. `:bin` is the location code, not a number. */
  bin: (id: Id) => `/bins/${id}`,
  /** What a funder actually paid, against what was claimed. */
  remittance: (id: Id) => `/remittances/${id}`,
  /** What one scheme still owes, which is money and not a scheme. */
  claim_receivable: (id: Id) => `/claim-receivables/${id}`,
  /** A ledger account. Keyed on its CODE, which is what the route takes. */
  ledger_account: (id: Id) => `/ledger/accounts/${id}`,
  /** A bag on the will-call shelf, keyed on the dispensing inside it. */
  will_call: (id: Id) => `/will-call/${id}`,
} as const;

export type Id = string | number;
export type EntityKind = keyof typeof ENTITY_ROUTES;

export function entityHref(kind: EntityKind, id: Id): string {
  return ENTITY_ROUTES[kind](id);
}
