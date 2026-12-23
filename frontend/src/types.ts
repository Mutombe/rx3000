export interface User {
  id: number;
  username: string;
  full_name: string;
  role: string;
  /** The seed their drawn avatar is generated from. Empty or absent means
   *  they have not chosen one, and the face is drawn from their name. */
  avatar_seed?: string;
  /** A time-limited demo account. Absent on every account in a real pharmacy. */
  is_demo?: boolean;
  /** When the demo stops working, as naive UTC from the server. */
  demo_expires_at?: string | null;
}

export interface MedicalAid {
  id: number;
  name: string;
  scheme_code: string;
  phone: string;
  /** The society this row belongs to, so a picker offers a medical aid and
   *  not a currency. Six of these rows are Cimas; the counter was choosing
   *  between them with nothing to choose on. Blank means ungrouped, and an
   *  ungrouped row shows under its own name. See `societyOptions`. */
  society?: string;
  /** Which of NH263's funds this scheme actually reaches, in THEIR words.
   *
   *  `name` above is the pharmacy's own name for the scheme and frequently
   *  is not the fund's: "Cellmed Zwl Manual" is Cellmed Zesa Group. Empty
   *  where the scheme has no fund linked, which is an ordinary state.
   *  See `schemeLabel.ts`. */
  fund_code?: string;
  fund_name?: string;
  fund_currency?: string;
}

export interface Doctor {
  id: number;
  name: string;
  practice_number: string;
  /** What a Zimbabwean funder adjudicates the claim on. */
  ahfoz_number?: string;
  hpa_number?: string;
  speciality?: string;
  phone: string;
  email: string;
  /** The national register entry they were taken from, where they came off
   *  it. Absent for anybody typed at a counter. */
  prescriber_id?: number | null;
}

/** One line of the national prescriber register.
 *
 *  Not a prescriber this pharmacy holds - somebody licensed to write a script
 *  in this country, who can be taken onto the pharmacy's own list. The
 *  published register has no practice number, so a row from it is findable and
 *  not yet claimable.
 */
export interface RegisteredPrescriber {
  id: number;
  name: string;
  title: string;
  speciality: string;
  email: string;
  /** Already on this pharmacy's list, under the register or under a name
   *  somebody typed before the register existed. */
  on_file: boolean;
}

export interface Supplier {
  id: number;
  name: string;
  contact_person: string;
  phone: string;
  email: string;
}

export interface Patient {
  id: number;
  /** `PT2609…`, issued by the server when the patient is first written and
   *  never chosen by a client. Optional only for an older server. */
  profile_number?: string | null;
  /** Registered despite matching this patient, as a different person. */
  possible_duplicate_of_id?: number | null;
  first_name: string;
  last_name: string;
  id_number: string;
  date_of_birth: string | null;
  phone: string;
  email: string;
  address: string;
  allergies: string;
  chronic_conditions: string;
  medical_aid_id: number | null;
  medical_aid_number: string;
  dependent_code: string;
  /** Who to deal with when it is not the patient — used for reminders, delivery
   *  signatures and follow-up calls. Empty for a patient who manages their own. */
  caregiver_name: string;
  caregiver_phone: string;
  caregiver_relationship: string;
  contact_caregiver_first: boolean;
  loyalty_points: number;
  /** A number on file and four digits to go with it: everything the app's
   *  sign in asks for. The code itself is a hash and is never sent. */
  app_ready?: boolean;
  medical_aid?: MedicalAid | null;
}

export interface Product {
  /** The department it is filed under — as against `category`, which is free
   *  text for the therapeutic class. This is the one the shop is laid out by. */
  category_id?: number | null;
  id: number;
  name: string;
  nappi_code: string;
  barcode: string;
  /** The pharmacy's own code for the line, as it appears on a wholesaler's
   *  order. The API has always sent it; the type did not declare it, so a
   *  screen reading it did not compile. */
  stock_code?: string;
  category: string;
  schedule: number;
  dosage_form: string;
  strength: string;
  pack_size: string;
  /** How many dispensable units are in one pack. 1 means the pack is the unit. */
  units_per_pack?: number;
  unit_price: number;
  cost_price: number;
  vat_rate: number;
  quantity_on_hand: number;
  /** What THIS branch can actually hand over, in date. `quantity_on_hand` is
   *  the whole pharmacy across every branch, and showing that beside a medicine
   *  the counter cannot draw is how "5 in stock" met "not enough stock at this
   *  branch". Absent on the screens that have not asked. */
  here?: number | null;
  /** Units here with no expiry recorded — real stock the counter cannot draw
   *  until somebody reads the date off the pack. */
  here_undated?: number | null;
  /** Whether a till may sell this, and where to take it if not. The server
   *  used to DROP scheduled lines from the till's search, so a counter
   *  typing the full name of a medicine with 9 on the shelf was told
   *  "Nothing on file matches". They come back marked now; the sale is
   *  still refused server-side, so the control has not moved. */
  counter_sale?: boolean | null;
  counter_note?: string | null;
  /** TAKEN OFF THIS BRANCH'S SEARCHES, and why, in words.
   *
   *  Only the products list ever sees a hidden row at all - it is where the
   *  hiding is undone - so everywhere else this is undefined rather than
   *  false. A screen that never asked must not draw a confident "on the
   *  floor" on a line nobody checked. */
  hidden?: boolean | null;
  hidden_reason?: string | null;
  reorder_level: number;
  /** The ceiling to the reorder level's floor. Zero means nobody has set one. */
  max_level?: number;
  reorder_quantity: number;
  supplier_id: number | null;
  /** Shelf position and maker. Optional — a pharmacy that does not use bin
   *  locations should not be made to invent them. */
  bin_location: string;
  /** Two more places the same line is kept. Empty on almost everything: a
   *  product usually lives in one bin, and these are for the line that is
   *  also in the back store or the fridge. */
  bin_location_2?: string;
  bin_location_3?: string;
  manufacturer: string;
  /** What the medicine actually is. The only thing that makes two products
   *  interchangeable, so it is what variants are grouped on. */
  active_ingredient: string;
  /** The molecule as a prescriber writes it, and what is on the box. `name`
   *  above is composed from these by the server - see `Product.compose_name`
   *  - and is still what everything else reads. Optional, because every
   *  product created before these columns has neither. */
  generic_name?: string;
  brand_name?: string;
  /** Published ceiling and molecule reference price, both loaded from a price
   *  file rather than typed. Zero means none is published. */
  sep_price: number;
  mmap_price: number;
  active?: boolean;
}

export interface PrescriptionItem {
  id: number;
  product_id: number;
  dosage_instructions: string;
  quantity: number;
  repeats_allowed: number;
  repeats_used: number;
  repeat_interval_days: number;
  next_repeat_date: string | null;
  auto_refill: boolean;
  product?: Product;
  prescription?: { id: number; rx_number: string; patient?: Patient };
}

export interface Prescription {
  id: number;
  rx_number: string;
  /** A draft has no Rx number — the register is a numbered sequence and an
   *  unfinished script must not consume one, so it carries a working
   *  reference instead, and its status says which it is. Both were on the
   *  model and in the response, and typed nowhere. */
  draft_ref?: string;
  status?: string;
  patient_id: number;
  doctor_id: number;
  date_prescribed: string;
  notes: string;
  items: PrescriptionItem[];
  patient?: Patient;
  doctor?: Doctor;
}

export interface Claim {
  id: number;
  claim_number: string;
  /** Who paid, in the words on the member's card. A receipt that says a scheme
   *  paid and does not say which scheme cannot be argued from. */
  scheme_name?: string;
  amount_claimed: number;
  amount_approved: number;
  patient_liable: number;
  status: string;
  response_message: string;
}

export interface SaleItem {
  id: number;
  product_id: number;
  description: string;
  quantity: number;
  unit_price: number;
  vat_rate: number;
  line_total: number;
  /** How much of this line has already come back over the counter. */
  quantity_returned?: number;
  /** The script line this came off, where there was one.
   *
   *  THE ONE FACT THAT SAYS WHETHER A LINE IS DISPENSARY OR FRONT SHOP. The
   *  server has always sent it and nothing on this side declared it, so every
   *  screen that wanted to tell a medicine from a toothbrush had to guess from
   *  the sale as a whole - which is why a bill carrying both printed as one
   *  "Script charge" line for the lot. Written when a dispensing becomes a
   *  sale line; see `dispensary_performance`, which splits turnover on exactly
   *  this column.
   *
   *  NULL IS TWO DIFFERENT THINGS and the difference matters. On a line rung
   *  up at the till it means front shop. On every line of a sale imported from
   *  Care Xpress's old system it means nothing was recorded - 7,381 such lines
   *  exist - so "no linked line" is never read as "all front shop". See
   *  `billingMix`.
   */
  prescription_item_id?: number | null;
}

export interface Sale {
  id: number;
  sale_number: string;
  /** The script this came off, or empty for a counter sale. Derived on the
   *  server from the sale's own lines: one sale can settle more than one
   *  script, so there is no column for it. */
  rx_number?: string;
  /** Who rang it up — on a dispensary sale, the dispenser. */
  cashier_id?: number | null;
  cashier_name?: string;
  /** Who actually took the money, and when. Empty until somebody has. */
  settled_by_id?: number | null;
  settled_by_name?: string;
  settled_at?: string | null;
  patient_id: number | null;
  created_at: string;
  subtotal: number;
  vat_amount: number;
  total: number;
  payment_method: string;
  /** Which dollar. USD and ZWG are both written with the same sign, so a slip
   *  that shows only the symbol names two different amounts of money. */
  currency_code?: string;
  /** How the patient said they would pay, taken at the dispensary. A note
   *  from the dispenser, never a statement that anything has been paid: the
   *  till writes `payment_method` when the money is actually taken. */
  agreed_payment?: string;
  amount_tendered: number;
  change_due: number;
  /** What the counter was asked for, less what the arithmetic produced.
   *
   *  A scheme settles a shortfall to the cent and no drawer here holds one,
   *  so the dispensing pharmacist rounds the figure that goes to the till.
   *  Positive where more was asked for, negative where less, zero on almost
   *  every sale. It moves nothing else: the invoice and the claim are both
   *  exactly what they were. See `Sale.rounding` on the server. */
  rounding?: number;
  /** What became of a rounding that was asked for, in words. Set on the way
   *  out of a dispensing and empty everywhere else. */
  rounding_said?: string;
  loyalty_points_earned: number;
  loyalty_points_redeemed: number;
  status: string;
  card_auth_code: string;
  card_reference: string;
  card_last4: string;
  card_scheme: string;
  terminal_id: string;
  card_batch: string;
  /** When this sale was moved onto the customer's account. It stays `pending`
   *  either way — transferred means it has moved from money expected at the
   *  door to money owed on an account, not that it has been paid. */
  transferred_at?: string | null;
  items: SaleItem[];
  /** EVERY PAYMENT TAKEN AGAINST THIS SALE, not a single flattened word.
   *
   *  The server has always sent these; nothing on this side declared them, so
   *  every screen fell back to `payment_method` — which is the string "split"
   *  whenever more than one thing was handed over, and "split" is not a way of
   *  paying. See `howItWasPaid`. */
  tenders?: Tender[];
  claim?: Claim | null;
  patient?: Patient | null;
}

/** One payment against a sale: a note handed over, a card tapped, a transfer. */
export interface Tender {
  id: number;
  method: string;
  currency_code: string;
  amount: number;
  rate_used: number;
  amount_in_base: number;
  /** Change given back, held as a payment with the sign reversed. */
  is_change: boolean;
  reference: string;
  /** WHICH wallet or bank, not just which kind. A CODE: `cash_usd`,
   *  `ecocash`. Group and filter by this; never print it. */
  instrument?: string;
  /** What a person calls that instrument — "Cash (USD)", "EcoCash" — resolved
   *  by the server from the pharmacy's own list.
   *
   *  Optional because an older server does not send it, and because most
   *  historical tenders name no instrument at all. `howItWasPaid` treats an
   *  absent name as "no instrument worth naming" rather than falling back to
   *  the code, which is how `cash_usd` reached a column headed How. */
  instrument_name?: string;
}

export interface StockBatch {
  id: number;
  product_id: number;
  batch_number: string;
  expiry_date: string | null;
  quantity_received: number;
  quantity_remaining: number;
  unit_cost: number;
  reference: string;
  received_at: string;
  product?: Product;
}

export interface StockMovement {
  id: number;
  product_id: number;
  movement_type: string;
  quantity_delta: number;
  balance_after: number | null;
  reference: string;
  notes: string;
  created_at: string | null;
  product?: Product;
  /** Why, from the server's list, already in words. */
  reason_code?: string;
  reason?: string;
  /** Who did it, by name rather than by staff id. */
  user_id?: number | null;
  user_name?: string;
  branch_id?: number | null;
  branch_name?: string;
  /** The script that was on screen at the time, where there was one. */
  prescription_id?: number | null;
}

export interface POItem {
  id: number;
  product_id: number;
  quantity_ordered: number;
  quantity_received: number;
  /** What the wholesaler says they will actually send, from their own
   *  portal. Null means they have not said, which is not the same as nought:
   *  an unanswered line is not a refused one. */
  quantity_confirmed?: number | null;
  unit_cost: number;
  product?: Product;
}

export interface PurchaseOrder {
  id: number;
  order_number: string;
  supplier_id: number;
  status: string;
  created_at: string;
  received_at: string | null;
  notes: string;
  items: POItem[];
  supplier?: Supplier;
  /** When the order actually went, and to which address. Null on an order
   *  that has only ever been a draft. `sent_to` is kept rather than read off
   *  the supplier record, because that record changes and "which address did
   *  it go to" is the question six weeks later. */
  sent_at?: string | null;
  sent_by_id?: number | null;
  sent_to?: string;
  /** Who raised it, and who signed it off. The control is that they differ.
   *  `approved_value` is what it was worth at approval: an order that has
   *  grown since is not the order that was approved. */
  created_by_id?: number | null;
  approved_by_id?: number | null;
  approved_at?: string | null;
  /** What the wholesaler said back on their own link: that they have it,
   *  when it is coming, and anything they needed to add. */
  acknowledged_at?: string | null;
  promised_date?: string | null;
  supplier_note?: string;
  approved_value?: number;
}

export interface RegisterEntry {
  id: number;
  schedule: number;
  entry_type: string;
  quantity_delta: number;
  balance_after: number;
  reference: string;
  created_at: string;
  product?: Product;
  patient?: Patient | null;
  doctor?: Doctor | null;
}

export interface Message {
  id: number;
  patient_id: number;
  channel: string;
  message_type: string;
  subject: string;
  body: string;
  status: string;
  detail: string;
  scheduled_for: string;
  sent_at: string | null;
  patient?: Patient;
}

export interface Shift {
  id: number;
  user_id: number;
  opened_at: string;
  closed_at: string | null;
  //: Null where nobody counted it, which is not the same as 0.
  opening_float: number | null;
  counted_cash: number | null;
  /** When the drawer was counted, which `closed_at` does not say. Only a
   *  counted run has a sheet to print. */
  counted_at?: string | null;
  // Null until the drawer is counted, and null for ever where the float never
  // was. A number here is a verdict; nothing here is the absence of one.
  expected_cash: number | null;
  variance: number | null;
  card_total: number;
  medical_aid_total: number;
  sales_count: number;
  notes: string;
  status: string;
  /** Till / Run / Draw. Runs are numbered per till, so a run number only means
   *  something alongside its till. Pre-existing shifts have no till and run 0. */
  till_no: string;
  run_number: number;
  draw_no: string;
  user?: User;
  /** Who actually COUNTED the drawer, which is not who opened it.
   *
   *  A till operator may close any drawer at the shop they work in - the rule
   *  that said otherwise left five open drawers on one till. The count
   *  carrying the counter's own name is what makes that safe, so this is the
   *  field that has to be shown wherever a drawer is read. */
  counted_by?: User | null;
}

export interface AuditEntry {
  id: number;
  user_id?: number | null;
  username: string;
  action: string;
  path: string;
  summary: string;
  status_code: number;
  ip_address: string;
  created_at: string;
  /** Who was REALLY doing it, when head office signed in as somebody else.
   *  Recorded since impersonation was built and shown nowhere, which made
   *  the trail actively misleading rather than merely incomplete. */
  acted_as_id?: number | null;
  acted_as?: string;
}

export interface PriceImportLine {
  row: number;
  key: string;
  product_name: string;
  matched: boolean;
  old_cost: number | null;
  new_cost: number | null;
  old_price: number | null;
  new_price: number | null;
  /** Published ceiling and molecule reference price. Separate from the selling
   *  price because they are a different decision — the most the pharmacy may
   *  charge, not what it does charge. */
  old_sep: number | null;
  new_sep: number | null;
  old_mmap: number | null;
  new_mmap: number | null;
  message: string;
}

export interface PriceImportResult {
  applied: boolean;
  total_rows: number;
  matched: number;
  unmatched: number;
  updated: number;
  lines: PriceImportLine[];
}

export interface Backup {
  filename: string;
  size_bytes: number;
  created_at: string;
  /** Opened and proven restorable, not merely written. */
  verified: boolean;
  checked_at: string | null;
  problem: string;
}

/** One place on a dispensing sticker that says one thing.
 *
 *  Here and not in print.ts because it is a fact of the LABEL, not of the
 *  renderer: the roll, the sheet and the editor all name the same fifteen
 *  places, and a sixteenth added in one of them has to be added in the type
 *  first. See `LABEL_SPOTS` in print.ts for what each one is called.
 */
export type LabelSpot =
  | "name" | "sched" | "qty" | "dose" | "warn"
  | "batch" | "mfr" | "patient" | "when" | "by" | "doc" | "ref"
  | "shop" | "where" | "tel";

export interface Label {
  patient_name: string;
  patient_id_number: string;
  rx_number: string;
  product_name: string;
  strength: string;
  dosage_form: string;
  quantity: number;
  dosage_instructions: string;
  warnings: string;
  schedule: number;
  /** What the law here calls that schedule, and what goes on the sticker:
   *  "S4" in South Africa, "PP" in Zimbabwe. */
  schedule_code?: string;
  batch_number: string;
  /** Who made it — a recall and a reaction both start here. */
  manufacturer?: string;
  expiry_date: string | null;
  repeats_remaining: number;
  next_repeat_date: string | null;
  doctor_name: string;
  dispensed_by: string;
  dispensed_at: string;
  pharmacy_name: string;
  pharmacy_reg_no: string;
  /** Printed at the foot of the sticker and in the audit block, so a patient
   *  holding the box has the shop, the script and which item of how many. */
  pharmacy_address: string;
  pharmacy_phone: string;
  item_number: number;
  item_count: number;
  doctor_practice_no: string;
  unit_price: number;
  line_total: number;
  /** The shop that handed it over. On a chain this is not the company on the
   *  licence, and it is the number a patient rings about their box. */
  branch_code: string;
  branch_name: string;
  branch_address: string;
  branch_phone: string;
  branch_reg_no: string;
  dispensing_id: number | null;
  /** Whether the server will let this be printed, and why not. Optional: an
   *  older server sends neither, and the browser then applies the same rule
   *  itself — see `labelRefusal` in print.ts. */
  printable?: boolean;
  blocked_reason?: string;
  /** What to print where the batch would go, when there is no batch to name
   *  and there never was one - an imported dispensing, or stock adjusted by
   *  hand. "Batch not recorded", said on the sticker rather than left off. */
  batch_note?: string;
  expiry_note?: string;
  /** WHAT SOMEBODY TYPED OVER THIS STICKER, spot by spot.
   *
   *  A pharmacist rewording "1 tds" into "ONE TABLET THREE TIMES A DAY AFTER
   *  FOOD", or correcting a shop telephone that changed last month, types onto
   *  the paper and what they typed is kept here - not back onto the fields it
   *  was drawn from. Two reasons, and both matter:
   *
   *  1. SEVERAL SPOTS ARE NOT ONE FIELD. "Batch. VX-4471  Exp. 31/03/2028" is
   *     two columns and a pair of words this product chose. Taking a typed line
   *     back apart into columns is where a what-you-see-is-what-you-get editor
   *     starts guessing, and a guess about a batch number is a guess about
   *     which boxes a recall takes off the shelf.
   *  2. THE RECORD IS NOT WHAT THE STICKER SAYS. Nothing here is ever written
   *     to the dispensing. The sticker can be made to read differently from the
   *     record - that is the point of being able to correct one - and the
   *     record stays the thing that is true.
   *
   *  Never sent to the server and never stored: it lives for as long as the
   *  dialog is open, and the reprint is recorded as having had its text
   *  edited. */
  said?: Partial<Record<LabelSpot, string>>;
}

export interface SchedulePolicy {
  schedule: number;
  /** What a human sees, and what goes on a label: "S5" in South Africa, "PP10"
   *  in Zimbabwe. Display this, never `schedule` — the number is an internal
   *  ordinal, not a legal classification. */
  code: string;
  label: string;
  route: string;
  requires_prescription: boolean;
  requires_pharmacist: boolean;
  register_entry: boolean;
  max_repeats: number;
  max_repeat_months: number;
  requires_id_verification: boolean;
  requires_script_sighted: boolean;
  requires_prescriber_verification: boolean;
  requires_witness: boolean;
  counselling_required: boolean;
  notes: string;
}

export interface OTCSale {
  id: number;
  product_id: number;
  quantity: number;
  schedule: number;
  patient_id: number | null;
  customer_name: string;
  indication: string;
  counselling_given: boolean;
  referred_to_doctor: boolean;
  notes: string;
  sale_id: number | null;
  created_at: string;
  product?: Product;
  patient?: Patient | null;
  pharmacist?: User | null;
}

/** One line of the dangerous-drugs register, as an inspector reads it.
 *
 *  A register is read across: what controlled medicine went out, to whom, on
 *  whose authority, checked by whom. The endpoint used to return the compliance
 *  ticks alone — no medicine, no patient, no prescriber — which is enough for a
 *  dispensing record and not enough for a register. Nothing rendered these rows,
 *  so nothing missed the columns.
 */
export interface ControlledDispensing {
  id: number;
  dispensed_at: string;
  quantity: number;
  schedule: number;
  is_repeat: boolean;
  medicine: string;
  dosage_form: string;
  rx_number: string;
  patient: string;
  /** What was seen at the counter, falling back to what is on file. The whole
   *  point of the S5 and S6 identity check. */
  patient_id_number: string;
  prescriber: string;
  prescriber_number: string;
  dispensed_by: string;
  /** Initials of the pharmacist who checked it. Replaced the witness. */
  pharmacist_initial: string;
  id_verified: boolean;
  script_sighted: boolean;
  prescriber_verified: boolean;
  compliance_notes: string;
}

// ===== CRM =====
export interface Company {
  id: number;
  name: string;
  account_type: string;
  phone: string;
  email: string;
  address: string;
  vat_number: string;
  credit_terms_days: number;
  owner_id: number | null;
  status: string;
  notes: string;
  created_at: string;
  owner?: User | null;
}

export interface CompanyLite {
  id: number;
  name: string;
  account_type: string;
}

export interface ContactLite {
  id: number;
  first_name: string;
  last_name: string;
  email: string;
  phone: string;
}

export interface Contact {
  id: number;
  first_name: string;
  last_name: string;
  job_title: string;
  email: string;
  phone: string;
  company_id: number | null;
  patient_id: number | null;
  lifecycle_stage: string;
  source: string;
  owner_id: number | null;
  marketing_opt_in: boolean;
  notes: string;
  created_at: string;
  company?: CompanyLite | null;
  owner?: User | null;
}

export interface Deal {
  id: number;
  title: string;
  company_id: number | null;
  contact_id: number | null;
  value: number;
  stage: string;
  probability: number;
  expected_close_date: string | null;
  owner_id: number | null;
  source: string;
  notes: string;
  lost_reason: string;
  created_at: string;
  closed_at: string | null;
  company?: CompanyLite | null;
  contact?: ContactLite | null;
  owner?: User | null;
  items: DealItem[];
}

export interface Activity {
  id: number;
  activity_type: string;
  subject: string;
  body: string;
  due_at: string | null;
  completed_at: string | null;
  created_at: string;
  company_id: number | null;
  contact_id: number | null;
  deal_id: number | null;
  ticket_id: number | null;
  patient_id: number | null;
  owner?: User | null;
  company?: CompanyLite | null;
  contact?: ContactLite | null;
}

export interface Segment {
  key: string;
  label: string;
  description: string;
  size: number;
}

export interface Campaign {
  id: number;
  name: string;
  channel: string;
  segment: string;
  subject: string;
  body: string;
  status: string;
  audience_size: number;
  sent_count: number;
  failed_count: number;
  created_at: string;
  sent_at: string | null;
  created_by?: User | null;
}

export interface TicketMessage {
  id: number;
  from_customer: boolean;
  internal_note: boolean;
  body: string;
  created_at: string;
  author?: User | null;
}

export interface Ticket {
  id: number;
  ticket_number: string;
  subject: string;
  description: string;
  category: string;
  priority: string;
  status: string;
  channel: string;
  patient_id: number | null;
  created_at: string;
  due_at: string | null;
  first_response_at: string | null;
  resolved_at: string | null;
  satisfaction: number | null;
  patient?: Patient | null;
  contact?: ContactLite | null;
  company?: CompanyLite | null;
  assigned_to?: User | null;
  messages: TicketMessage[];
}

export interface Lead {
  id: number;
  first_name: string;
  last_name: string;
  company_name: string;
  job_title: string;
  email: string;
  phone: string;
  source: string;
  status: string;
  rating: string;
  score: number;
  estimated_value: number;
  interest: string;
  owner_id: number | null;
  campaign_id: number | null;
  marketing_opt_in: boolean;
  disqualified_reason: string;
  converted_at: string | null;
  converted_company_id: number | null;
  converted_contact_id: number | null;
  converted_deal_id: number | null;
  created_at: string;
  owner?: User | null;
}

export interface CompanyOverview {
  company: {
    id: number; name: string; account_type: string; status: string;
    phone: string; email: string; address: string;
    credit_terms_days: number; notes: string; owner: string | null;
  };
  contacts: { id: number; name: string; job_title: string; email: string; phone: string; lifecycle_stage: string }[];
  deals: { id: number; title: string; value: number; stage: string; probability: number; expected_close_date: string | null }[];
  tickets: { id: number; ticket_number: string; subject: string; status: string; priority: string; created_at: string }[];
  totals: { open_pipeline: number; won_value: number; open_tickets: number; contacts: number };
}

export interface CoverageAlternative {
  product_id: number;
  name: string;
  strength: string;
  status: string;
  unit_price: number;
  saving: number;
}

export interface CoverageLine {
  product_id: number;
  product: string;
  status: string;
  claimable: boolean;
  reason: string;
  reference_price: number;
  max_quantity: number;
  quantity_exceeded: boolean;
  requires_authorisation: boolean;
  formulary: string;
  alternatives: CoverageAlternative[];
}

export interface CoverageReport {
  scheme: string | null;
  formulary: string | null;
  lines: CoverageLine[];
  all_claimable: boolean;
  blocked_count: number;
  authorisation_required: boolean;
}

export interface DiagnosisCode {
  id: number;
  code: string;
  description: string;
  chapter: string;
  valid_primary: boolean;
}

export interface CurrencyOption {
  code: string;
  symbol: string;
  decimals: number;
  rate: number;
  is_base: boolean;
}

export interface CurrencyState {
  base: string;
  currencies: CurrencyOption[];
  multi_currency: boolean;
}

export interface ShiftTakingsBucket {
  currency: string;
  cash: number;
  card: number;
  mobile_money: number;
  medical_aid: number;
  other: number;
  total: number;
  in_base: number;
  is_base: boolean;
  //: Null where nobody counted it, which is not the same as 0.
  opening_float: number | null;
  expected_cash: number | null;
}

export interface ShiftTakings {
  shift_id: number;
  base_currency: string;
  sales_count: number;
  currencies: ShiftTakingsBucket[];
  /** What the money actually came in on, the wallet, the bank, rather than
   *  the method alone. A teller's own sheet has a column per instrument. */
  instruments?: {
    method: string;
    /** A CODE — `cash_usd`, `ecocash`. Group by it; never print it. */
    instrument: string;
    /** What the pharmacy calls that instrument, resolved by the server from
     *  its own list. The screen printed `instrument` instead of this for as
     *  long as both have existed, so a teller reconciling a drawer read
     *  `cash_usd`. See `services/cashup.instrument_totals`. */
    label: string;
    currency: string;
    amount: number; in_base: number; count: number;
  }[];
}

export interface ReconMatch {
  sale_id: number; sale_number: string; sale_total: number;
  statement_amount: number; difference: number; matched_on: string;
  auth_code: string; reference: string; statement_line: number; created_at: string;
}

export interface ReconStatementLine {
  line: number; auth_code: string; reference: string; amount: number;
  txn_date: string | null; last4: string; terminal: string; batch: string;
}

export interface ReconUnbanked {
  sale_id: number; sale_number: string; sale_total: number;
  auth_code: string; reference: string; terminal_id: string; created_at: string;
}

export interface CardReconciliationReport {
  statement_lines: number; card_sales: number;
  statement_total: number; system_total: number; variance: number;
  matched: ReconMatch[]; mismatched: ReconMatch[];
  missing_in_system: ReconStatementLine[]; missing_in_statement: ReconUnbanked[];
  weak_matches: number; warnings: string[];
}

/** What a buyer decides on, as against what the catalogue happens to store.
 *
 *  A product record holds a quantity, a cost and a price. None of those answers
 *  the question somebody opens this page with, which is always one of "have I
 *  got any", "what did it really cost me" and "when do I run out". */
export interface ShelfFigures {
  /** The shelf counts in units; a buyer orders packs. Both, because reading one
   *  as the other orders thirty times too many. */
  units: number;
  packs: number;
  per_pack: number;
  /** What THIS branch holds, as against the group. */
  here: number;
  here_undated: number;
  on_order: number;
  /** Weighted over the stock actually on the shelf, not the catalogue's idea of
   *  cost: two deliveries at different prices and the catalogue is wrong about
   *  both. */
  avg_cost: number;
  unit_cost: number;
  each: number;
  markup_percent: number | null;
  margin_percent: number | null;
  at_cost: number;
  at_retail: number;
  a_day: number;
  out_90: number;
  /** What an adjustment may be worth before a second person is asked. Zero
   *  means nobody is, which is how it ships. */
  adjust_threshold?: number;
  sold_90_revenue: number;
  /** A year of trade in this one line. `profit` is null where the sales that
   *  made it carry no recorded cost, which is every imported line. */
  year: {
    units: number;
    revenue: number;
    cost: number;
    profit: number | null;
    margin: number | null;
    costed_units: number;
  };
  /** How many different people had it over the same year, from the same
   *  table the money is counted from. Walk-ins cannot be counted as people,
   *  so what went to them is counted in units instead and said separately:
   *  "we do not know who" is a fact, not a nought. */
  reached: {
    patients: number;
    units_to_named: number;
    units_to_walk_ins: number;
  };
  /** Null where nothing moves, or where the count has gone negative. */
  days_cover: number | null;
  reorder_level: number;
  /** The ceiling. Zero means nobody has set one. */
  max_level: number;
  reorder_quantity: number;
  /** How many units would take it to the ceiling. Null where none is set. */
  to_max: number | null;
  /** The record and the batches behind it disagree. An empty shelf and an
   *  uncounted one are different problems and only one is fixed by ordering. */
  disagrees: boolean;
}

/** One move of a price, and who made it. */
export interface PriceChange {
  id: number;
  at: string;
  /** "selling" or "cost". Both per pack, like the columns they track. */
  field: string;
  was: number;
  now: number;
  difference: number;
  percent: number;
  source: string;
  reason: string;
  by: string;
  /** The source said in words a pharmacist would use. */
  how: string;
}

/** A time this line was ordered, and what was paid for it. */
export interface PurchaseLine {
  order_id: number;
  order_number: string;
  at: string;
  received_at: string | null;
  supplier_id: number | null;
  supplier: string;
  ordered: number;
  received: number;
  unit_cost: number;
  status: string;
  standing: string;
}

/** One supplier's record on one line. No star rating: a number out of five is
 *  a judgement wearing the clothes of a measurement, and nobody can act on
 *  "3.4 stars". These four facts are what a buyer actually decides on. */
export interface SupplierOption {
  supplier_id: number;
  supplier: string;
  orders: number;
  ordered: number;
  received: number;
  last_cost: number | null;
  best_cost: number | null;
  last_ordered: string | null;
  fill_rate: number | null;
  avg_days: number | null;
  slowest_days: number | null;
  delivers: boolean;
  few_orders: boolean;
  record: string;
}

export interface Sourcing {
  suppliers: SupplierOption[];
  advice: { supplier_id: number | null; says: string };
}

export interface ProductDetail {
  product: Product;
  batches: StockBatch[];
  movements: StockMovement[];
  units_dispensed: number;
  units_sold: number;
  stock_value: number;
  shelf?: ShelfFigures;
  price_history?: PriceChange[];
  buying?: PurchaseLine[];
  sourcing?: Sourcing;
  bin_history?: BinMove[];
}

/** Which shelf a line has lived on. `says` is written by the server so the
 *  screen does not have to decide what an empty `was` means every time. */
export interface BinMove {
  id: number;
  was: string;
  now: string;
  says: string;
  source: string;
  reason: string;
  by: string;
  at: string;
}

export interface LeadScoreFactor {
  label: string;
  points: number;
  max: number;
  group: string;
}

export interface LeadScoreExplanation {
  score: number;
  raw_score: number;
  rating: string;
  capped: boolean;
  factors: LeadScoreFactor[];
}

export interface DuplicateWarning {
  field: string;
  value: string;
  existing_type: string;
  existing_id: number;
  existing_label: string;
}

export interface DealItem {
  id: number;
  product_id: number | null;
  description: string;
  quantity: number;
  unit_price: number;
  discount_percent: number;
  line_total: number;
  product?: Product;
}

export interface Quote {
  id: number;
  quote_number: string;
  deal_id: number;
  version: number;
  status: string;
  valid_until: string | null;
  subtotal: number;
  vat_amount: number;
  total: number;
  terms: string;
  created_at: string;
  sent_at: string | null;
  decided_at: string | null;
  created_by?: User | null;
}

export interface EmailTemplate {
  id: number;
  name: string;
  category: string;
  channel: string;
  subject: string;
  body: string;
  created_at: string;
}

export interface AutomationRule {
  id: number;
  name: string;
  rule_type: string;
  trigger_field: string;
  trigger_value: string;
  action: string;
  action_value: string;
  active: boolean;
  sort_order: number;
  times_fired: number;
  created_at: string;
}

export interface TimelineEntry {
  id: number;
  type: string;
  subject: string;
  body: string;
  owner: string | null;
  due_at: string | null;
  completed_at: string | null;
  created_at: string;
}

export interface AccountOverview {
  company: {
    id: number; name: string; account_type: string; status: string;
    phone: string; email: string; address: string;
    credit_terms_days: number; notes: string; owner: string | null;
  };
  contacts: { id: number; name: string; job_title: string; email: string; phone: string; lifecycle_stage: string }[];
  deals: { id: number; title: string; value: number; stage: string; probability: number; expected_close_date: string | null }[];
  tickets: { id: number; ticket_number: string; subject: string; status: string; priority: string; created_at: string }[];
  totals: { open_pipeline: number; won_value: number; open_tickets: number; contacts: number };
}

export interface ForecastMonth {
  month: string;
  open_value: number;
  weighted_value: number;
  won_value: number;
  deals: number;
}

export interface FunnelReport {
  stages: { stage: string; count: number; conversion: number }[];
  disqualified: number;
  lead_to_customer_rate: number;
}

export interface OwnerReport {
  user_id: number;
  name: string;
  role: string;
  open_deals: number;
  pipeline_value: number;
  weighted_value: number;
  won_value: number;
  won_count: number;
  win_rate: number;
  open_leads: number;
  open_tickets: number;
  overdue_tasks: number;
}

export interface CampaignROI {
  campaign_id: number;
  name: string;
  channel: string;
  segment: string;
  sent: number;
  leads: number;
  converted_leads: number;
  opportunities: number;
  pipeline_value: number;
  won_value: number;
  response_rate: number;
}

export interface CrmDashboard {
  pipeline_value: number;
  weighted_value: number;
  open_deals: number;
  won_value: number;
  won_count: number;
  win_rate: number;
  by_stage: { stage: string; count: number; value: number }[];
  companies: number;
  contacts: number;
  leads: number;
  open_tickets: number;
  sla_breached: number;
  my_open_tasks: number;
  marketable_patients: number;
  open_leads: number;
  hot_leads: number;
  converted_leads: number;
}

export interface HelpdeskStats {
  open: number;
  awaiting_first_response: number;
  sla_breached: number;
  due_within_2h: number;
  resolved_total: number;
  avg_first_response_mins: number | null;
  avg_resolution_hours: number | null;
  csat: number | null;
  by_priority: Record<string, number>;
  by_category: Record<string, number>;
  sla_hours: Record<string, number>;
}

export interface Dashboard {
  sales_today_count: number;
  sales_today_total: number;
  scripts_today: number;
  low_stock_count: number;
  repeats_due_count: number;
  pending_sales: number;
  messages_pending: number;
  expiring_soon_count: number;
  week_sales: { day: string; total: number }[];
  currency: string;
  pharmacy_name: string;
}
