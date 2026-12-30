import { FormEvent, useCallback, useEffect, useMemo, useState } from "react";
import { looksLikeCode } from "../codeShape";
import { useScheduleCodes } from "../schedules";
import ModalClose from "../components/ModalClose";
import { useToast } from "../components/Toast";
import { useSession } from "../session";
import { useFormDraft } from "../hooks/useFormDraft";
import { useAsk, useConfirm } from "../components/Confirm";
import { api, fmtDate, fmtDateTime, money, errorText  } from "../api";
import StockUpload from "../components/StockUpload";
import StockReconcile from "../components/StockReconcile";
import StockWatch from "../components/StockWatch";
import Bins from "../components/Bins";
import Quarantine from "../components/Quarantine";
import SupplierReturns from "../components/SupplierReturns";
import GoodsReceipts from "../components/GoodsReceipts";
import ScanLog from "../components/ScanLog";
import DataTable, { Column } from "../components/DataTable";
import { applyFilters, emptyFilters, EntityLink, FilterBar, FilterState, FilterToggle } from "../components/Filters";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import ExportButton from "../components/ExportButton";
import { Product, StockBatch, StockMovement, Supplier } from "../types";
import { Paged } from "../components/Pagination";
import AlreadyInTheCatalogue from "../components/AlreadyInTheCatalogue";
import AttachBarcode from "../components/AttachBarcode";
import { ScanBar, ScanResult, useWedgeScanner } from "../components/Scanner";
import { useScanFeed } from "../components/ScannerHub";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import { useJitAdd } from "../hooks/useJitAdd";
import { Link } from "react-router-dom";
import { Clock, Plus, Prohibit, Warning } from "@phosphor-icons/react";
import IconButton from "../components/IconButton";
import BusyButton from "../components/BusyButton";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import { needsADate, packsMatter, perPackOf, saidLong, saidShort } from "../packs";
import DateField from "../components/DateField";

type Tab = "products" | "watch" | "bins" | "quarantine" | "deliveries" | "returns" | "batches" | "movements" | "scans" | "reconcile" | "upload";

const CATEGORIES = ["medicine", "front_shop", "airtime", "consumable"];

/** What kind of line this is, and therefore what there is to fill in.
 *
 *  ONE MODAL, AND ITS FIRST QUESTION DECIDES THE REST OF IT.
 *
 *  There has only ever been one product form and it is shaped like a medicine:
 *  strength, dosage form, schedule, AHFoZ code, manufacturer. A pharmacy adding
 *  bottled water filled in a pharmaceutical record for water, left nine fields
 *  blank, and had to know which nine were safe to leave.
 *
 *  The fix is not a second modal. A second modal needs somebody to choose
 *  between them before they know which they are filling in, and it splits
 *  wrong anyway: the obvious line is "medicine or not" and the obvious
 *  counter-example is flu medicine bought off the shelf, which is both. It is
 *  a medicine, it is sold over the counter, and it has a strength and a NAPPI
 *  code. "OTC" is about whether a prescription is needed - which is what the
 *  SCHEDULE already says - not about what kind of thing it is.
 *
 *  So the category stays the axis, because it is the real one, and it moves to
 *  the top where it is answered first. Everything a medicine needs and water
 *  does not is drawn only for the kinds that have it.
 */
const KIND_FIELDS: Record<string, {
  label: string; hint: string;
  clinical: boolean; stocked: boolean; shelved: boolean;
}> = {
  medicine: {
    label: "Medicine", hint: "Anything with a strength and a dose, whether or "
      + "not a prescription is needed for it.",
    clinical: true, stocked: true, shelved: true,
  },
  front_shop: {
    label: "Front shop", hint: "Sold off the shelf and not dispensed. Water, "
      + "toothpaste, a hot water bottle.",
    clinical: false, stocked: true, shelved: true,
  },
  consumable: {
    label: "Consumable", hint: "Used up by the pharmacy rather than sold - "
      + "gloves, bags, labels.",
    clinical: false, stocked: true, shelved: true,
  },
  airtime: {
    label: "Airtime", hint: "A voucher. No pack, no shelf and nothing to "
      + "count.",
    clinical: false, stocked: false, shelved: false,
  },
};

const kindOf = (category: string) => KIND_FIELDS[category] ?? KIND_FIELDS.medicine;

/** What the product will be filed as, by the server's own rule.
 *
 *  MIRRORS `Product.compose_name`, which is the authority - the server
 *  composes the stored name whatever the browser sends. This exists only so
 *  the form can show the answer before it is saved; if the two ever
 *  disagree, the server is right and this is the bug.
 *
 *  Returns "" where there is nothing to compose from, which is a product
 *  created before these fields existed. The caller then says that the name
 *  already on the row is being kept, rather than drawing a blank.
 */
function composedName(form: { generic_name: string; brand_name: string }): string {
  const brand = (form.brand_name || "").trim();
  const generic = (form.generic_name || "").trim();
  if (brand && generic && brand.toUpperCase() !== generic.toUpperCase()) {
    return `${brand} (${generic})`;
  }
  return brand || generic;
}

/** How many units are in a pack, asked as a number.
 *
 *  Beside the free-text pack size rather than instead of it, because they
 *  answer different questions: "500ml" is what is written on the box and is
 *  what somebody looks for on a shelf; 1 is how many dispensable units that
 *  bottle is. A tub of a thousand capsules is "1000s" and 1000. A 500ml
 *  bottle of syrup is "500ml" and 1.
 *
 *  Not derived from the text, deliberately. "200 doses", "500ml" and "12s"
 *  do not parse to the same thing, and a field that silently guesses a
 *  dispensing quantity is the fault this whole change exists to end.
 */
function PerPackField({ form, set, span = 6 }: {
  form: { units_per_pack: number };
  set: (k: string) => (e: { target: { value: string } }) => void;
  //: HOW MUCH OF THE ROW IT TAKES, because that depends on what is beside
  //: it: three other fields on a medicine, one on a front-shop line.
  span?: number;
}) {
  return (
    <div className={`field span-${span}`}>
      <label htmlFor="units-per-pack">Units per pack</label>
      <input id="units-per-pack" type="number" min={1} step={1}
             value={form.units_per_pack}
             onChange={set("units_per_pack")} />
      <span className="hint">
        {Number(form.units_per_pack) > 1
          ? `Dispensing 1 takes one of ${form.units_per_pack} off the pack.`
          /* ONE LINE. At a quarter of the row the old sentence - "a bottle,
             a tube, a box sold whole" - wrapped to two, and a grid row is
             as tall as its tallest cell, so three quarters of the row sat
             blank underneath. It said the same thing three ways. */
          : "1 means the pack is the unit."}
      </span>
    </div>
  );
}

/** What one unit costs and sells for, under the pack figures that decide it.
 *
 *  Asked for directly: "if she prices the pack the units should
 *  automatically price themselves". They always did - `per_unit()` is the
 *  pack price over the pack size and every till and dispensary already
 *  reads it - but nothing on this form ever showed the answer, so a
 *  pharmacist typing 14.00 had no way to see whether the system agreed that
 *  a tablet was 47 cents or thought it was 14 dollars. That was the whole
 *  of the reported fault, visible in one line.
 */
/** WHAT IT COSTS, WHAT IT SELLS FOR, AND THE WINDOW BETWEEN THEM.
 *
 *  THE FIELD THAT WAS MISSING. The form asked for a cost and a price and
 *  left the arithmetic between them to whoever was filling it in, on a
 *  screen whose whole job is deciding what to charge. Asked for directly:
 *  "in the product editing modal in the inventory there should be a margin
 *  field". The goods-receipt screen has had one for months - `typedMarkup`
 *  in ReceiveStock.tsx - and this is the same control, deliberately: a
 *  markup typed in one place and a markup typed in the other must mean the
 *  same number, or two screens price the same pack differently.
 *
 *  THE ARITHMETIC IS THE SERVER'S, not a second opinion about it.
 *  `receiving.price_from` is `price = cost x (1 + pct/100)` and
 *  `pct = (price/cost - 1) x 100` — markup ON COST. Margin, which is the
 *  same money measured against the price instead, is SAID underneath
 *  rather than offered as a second box: two editable percentages that move
 *  each other is how somebody ends up charging a 40% markup believing it is
 *  a 40% margin, which on a $10 pack is $3.33 a pack of difference.
 *
 *  WHICH WAY IT FILLS. Only one direction is automatic, and it is the one
 *  nobody can do in their head:
 *
 *    markup typed  ->  the price is worked out from the cost
 *    cost typed    ->  the markup is re-read. THE PRICE DOES NOT MOVE.
 *    price typed   ->  the markup is re-read. THE COST DOES NOT MOVE.
 *
 *  The second and third are the important ones. A cost correction that
 *  quietly repriced the line would reprice a medicine on the shelf because
 *  somebody fixed a typo in an invoice, and nothing on the screen would say
 *  so. `price_from` says the same thing in a sentence: the price wins,
 *  because a price is what the pharmacy will actually charge and a markup is
 *  a way of arriving at one.
 */
function PriceFields({ form, setForm, money }: {
  form: any;
  setForm: (f: any) => void;
  money: (n: number) => string;
}) {
  const cost = Number(form.cost_price) || 0;
  const price = Number(form.unit_price) || 0;
  //: WHAT IS IN THE BOX WHILE IT IS BEING TYPED. A markup is worked out
  //: from the other two every time they change, so it has no state of its
  //: own - except while somebody is part way through typing one, when "12."
  //: and "" have to survive the keystroke that computes nothing.
  const [typing, setTyping] = useState<string | null>(null);
  const worked = cost > 0 && price > 0
    ? (((price / cost) - 1) * 100).toFixed(1) : "";
  const markup = typing ?? worked;
  const margin = cost > 0 && price > 0
    ? ((price - cost) / price) * 100 : null;

  function typedMarkup(v: string) {
    setTyping(v);
    const pct = Number(v);
    if (cost > 0 && v.trim() !== "" && Number.isFinite(pct)) {
      setForm({ ...form, unit_price: Number((cost * (1 + pct / 100)).toFixed(2)) });
    }
  }
  //: Typing in either money box hands the markup back to the arithmetic.
  function typedMoney(k: "cost_price" | "unit_price") {
    return (e: any) => {
      setTyping(null);
      setForm({ ...form, [k]: Number(e.target.value) });
    };
  }

  return (
    <>
      <div className="form-row">
        <div className="field span-4">
          <label htmlFor="p-cost">Cost price per pack</label>
          <input id="p-cost" type="number" step="0.01" min={0}
                 value={form.cost_price} onChange={typedMoney("cost_price")} />
          <span className="hint">As invoiced.</span>
        </div>
        <div className="field span-4">
          <label htmlFor="p-markup">Markup %</label>
          <input id="p-markup" type="number" step="0.1" value={markup}
                 onChange={(e) => typedMarkup(e.target.value)}
                 placeholder={cost > 0 ? "0" : "cost first"} />
          {/* SAID, NOT ASKED. See the note on this component: the margin is
              the same money measured against the price, and a second box
              for it is how the two get confused. */}
          <span className="hint">
            {margin === null
              ? "Fills the selling price from the cost."
              : <>Fills the selling price — a <b>{margin.toFixed(1)}%</b> margin.</>}
          </span>
        </div>
        <div className="field span-4">
          <label htmlFor="p-price">Sells for per pack</label>
          <input id="p-price" type="number" step="0.01" min={0}
                 value={form.unit_price} onChange={typedMoney("unit_price")} />
          {/* PER PACK, SAID ON THE LABEL. The column behind this is called
              `unit_price` and holds the PACK price - the model calls that
              name "a lie of long standing" and keeps it because it is on
              every importer and half the reports. The form has no such
              excuse: somebody typing 14.00 for a box of thirty needs the
              label to agree with what they mean. */}
          <span className="hint">Including VAT.</span>
        </div>
      </div>
      <EachLine perPack={Number(form.units_per_pack) || 1}
                price={price} cost={cost} money={money} />
    </>
  );
}

function EachLine({ perPack, price, cost, money }: {
  perPack: number; price: number; cost: number;
  money: (n: number) => string;
}) {
  if (!(perPack > 1)) return null;
  const each = (n: number) => money(Math.round((n / perPack) * 10000) / 10000);
  return (
    <p className="hint stock-each">
      Each unit: <b>{each(price)}</b> to sell
      {cost > 0 && <> · {each(cost)} cost</>}
      {" "}— {perPack} to a pack.
    </p>
  );
}

/** What each kind of movement is called on a screen, and how loud it is.
 *
 *  The Type filter has carried these words since it was written while the
 *  column beside it printed the stored code, so one screen spelled the same
 *  thing two ways. Kept next to each other here so the next kind added gets
 *  both or neither.
 */
const MOVE_SAID: Record<string, string> = {
  receive: "Received", sale: "Sold", dispense: "Dispensed",
  adjustment: "Adjusted", return: "Returned", write_off: "Written off",
  transfer: "Transferred", count: "Counted",
};
const MOVE_TONE: Record<string, string> = {
  receive: "ok", return: "ok", sale: "warn", dispense: "warn",
  write_off: "danger", adjustment: "muted", transfer: "muted", count: "muted",
};

function expiryBadge(expiry: string | null) {
  if (!expiry) return <span className="badge muted">No expiry</span>;
  const days = Math.floor((new Date(expiry).getTime() - Date.now()) / 86400000);
  if (days < 0) return <span className="badge danger">EXPIRED</span>;
  if (days <= 90) return <span className="badge warn">{days}d left</span>;
  return <span className="badge ok">{fmtDate(expiry)}</span>;
}

const EMPTY = {
  // `name` is still here and is still sent: the server composes it from the
  // two below, and a product that predates them keeps whatever it had. The
  // FORM no longer asks for it - see the fields and `composedName`.
  name: "", generic_name: "", brand_name: "",
  nappi_code: "", barcode: "", category: "medicine", schedule: 0,
  dosage_form: "", strength: "", pack_size: "",
  /** HOW MANY DISPENSABLE UNITS ARE IN ONE PACK, and the reason this form
   *  grew a field.
   *
   *  `pack_size` beside it is free text off the supplier's file - "30s",
   *  "500ml", "200 doses" - and the model's own comment calls it "useless
   *  for arithmetic". This is the number. Until now the form collected only
   *  the words, so `units_per_pack` kept its default of 1 whatever anybody
   *  typed, and with 1 the pack IS the unit everywhere:
   *
   *    "she added [Fexofenadine 180mg, Pack size 30, Cost $9 per pack,
   *     Retail $14 per pack] and when she tried dispensing it, when she put
   *     quantity it was dispensing packs instead of units, and was using the
   *     price of packs on units"
   *
   *  Exactly that. `per_unit()` is the pack price over this, so 1 charges a
   *  whole pack for one tablet, and receiving a pack adds one unit instead
   *  of thirty.
   *
   *  1 is still the right default and the safe one: a bottle of syrup, a
   *  tube of cream and every front-shop line really are one unit per pack.
   */
  units_per_pack: 1,
  unit_price: 0, cost_price: 0,
  vat_rate: 0.15, quantity_on_hand: 0, reorder_level: 10, max_level: 0,
  reorder_quantity: 20,
  supplier_id: "" as string | number,
  // The pharmacy's own department. It decides which stocktake sheet the line
  // is on, which margin it is judged against, and whether the dispensary
  // offers it while a patient waits — and no screen could set it.
  category_id: "" as string | number,
  // Where it sits on the shelf and who makes it. Both columns existed, both were
  // read by reports and by the stock-take sheet, and neither had a field on this
  // form, so they were NULL on all 545 products.
  bin_location: "", bin_location_2: "", bin_location_3: "", manufacturer: "",
};

/** The stock reports each tab's question actually leads to, first.
 *
 *  WHAT USED TO BE HERE AND WHY HALF OF IT IS GONE.
 *
 *  This was a hand-kept list of report keys AND their titles - a second place
 *  to edit every time a report was added or renamed, checked by nothing, and
 *  able to disagree with the catalogue silently. `ReportsPicker` reads the
 *  catalogue, so the titles come from the reports themselves and a stock
 *  report registered tomorrow is offered here with nothing to remember.
 *
 *  The ordering stays, because it is the part that was knowledge rather than
 *  duplication: the report that answers "what is about to expire" is not the
 *  one that answers "where did this go", and a tab knows which of the
 *  twenty-seven its own question leads to. Anything not named is still
 *  offered, below these.
 */
const FIRST_FOR: Record<string, string[]> = {
  products: ["stock_valuation", "reorder_suggestions", "dead_stock", "negative_stock", "uncosted_products", "markup"],
  batches: ["expiring_stock", "expired_stock", "stock_valuation"],
  movements: ["stock_movements", "stock_write_offs", "write_off_reasons", "fast_movers", "slow_movers"],
  bins: ["bin_locations", "stock_take_variance"],
  deliveries: ["stock_on_order", "goods_received_not_invoiced", "purchases_by_supplier"],
  returns: ["stock_write_offs", "supplier_price_variance"],
};


export default function Stock() {
  const sched = useScheduleCodes();
  const [products, setProducts] = useState<Product[]>([]);
  const [loading, setLoading] = useState(true);
  const [suppliers, setSuppliers] = useState<Supplier[]>([]);
  const [departments, setDepartments] = useState<{ id: number; name: string; dispensable: boolean }[]>([]);
  const [movements, setMovements] = useState<StockMovement[]>([]);
  // How many findings are standing, for the tab. Asked once when the page
  // opens rather than kept live: the sweep runs each morning, so a number
  // changing while somebody reads the catalogue would be a surprise rather
  // than news.
  const [watching, setWatching] = useState(0);
  const [mvMeta, setMvMeta] = useState<Paged<StockMovement> | null>(null);
  const [mvPage, setMvPage] = useState(1);
  const [mvSize, setMvSize] = useState(25);
  const [batches, setBatches] = useState<StockBatch[]>([]);
  const [bMeta, setBMeta] = useState<Paged<StockBatch> | null>(null);
  const [bPage, setBPage] = useState(1);
  const [bSize, setBSize] = useState(25);

  const [lowOnly, setLowOnly] = useState(false);
  const [expiringOnly, setExpiringOnly] = useState(false);
  const TABS: TabDef<Tab>[] = [
    // `loading ? null` rather than `products.length`: the array starts empty,
    // so the chip said there were no products while the request was still in
    // flight and then said there were three hundred.
    { key: "products", label: "Products",
      count: loading ? null : products.length },
    // First after the catalogue, because it is the only tab that says
    // something nobody asked for. The rest answer a question somebody came
    // with; this one tells them what they did not know to ask.
    { key: "watch", label: "Needs Attention", count: watching || undefined,
      hint: "Expired and short dated stock, empty shelves and reorder levels, "
            + "swept each morning" },
    // Next to the catalogue rather than beside the reports, because it is
    // how somebody walks the shop: bin by bin, not product by product.
    { key: "bins", label: "Bins",
      hint: "Which shelf each line lives on, and the stock that is on no shelf" },
    // Next to the bins, because both answer "where is it": one says which
    // shelf, the other says why it may not come off one.
    { key: "quarantine", label: "Held stock",
      hint: "Stock the pharmacy owns that may not be dispensed, sold or transferred" },
    // Straight after Held stock, because that is where a return starts: the
    // goods are already being held and this is what happens to them next.
    { key: "deliveries", label: "Deliveries",
      hint: "Each van as its own document: the driver's note, the invoice "
            + "number, the lots and who signed for them" },
    { key: "returns", label: "Supplier returns",
      hint: "Goods going back to the wholesaler, and the credit owed for them" },
    { key: "batches", label: "Batches & expiry",
      count: loading ? null : batches.length },
    { key: "movements", label: "Movement history",
      count: loading ? null : movements.length },
    // Beside the movement history, because it is the other history of the
    // same shelf: what was read off a pack, as against what then moved.
    { key: "scans", label: "Scans",
      hint: "Every code read at this pharmacy, and the packs nothing in the "
            + "catalogue answers to yet" },
    // Beside the movements, because that is what explains a difference: the
    // two counts disagree and the history is where the reason is.
    { key: "reconcile", label: "Reconciliation",
      hint: "Whether each product's own count agrees with the batches behind it" },
    { key: "upload", label: "Upload",
      hint: "Load a catalogue or a delivery note from a spreadsheet" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "products");
  const [showForm, setShowForm] = useState(false);
  const [editing, setEditing] = useState<Product | null>(null);
  const [form, setForm] = useState<any>({ ...EMPTY });
  const [adjusting, setAdjusting] = useState<Product | null>(null);

  /** A scanned pack opens the adjustment it is almost certainly about to need,
   *  with the batch and expiry already read off it where the code carried them.
   *  Scanning to *find* a product and then hunting for its Adjust button would
   *  be scanning in name only. */
  /** A pack scanned on a phone, resolved the way the box on this page
   *  resolves one so the adjust dialog opens identically. */
  async function fromPhone(code: string) {
    if (adjusting) return;          // the dialog owns the flow once it is up
    try {
      onScanned(await api.post<ScanResult>(
        "/api/scan", { code, context: "stock" }));
    } catch (e) {
      toast.error(errorText(e, "That pack could not be read."));
    }
  }

  /** A code nothing in the catalogue answers to.
   *
   *  THIS SCREEN USED TO DROP IT ON THE FLOOR.
   *
   *  `onScanned` returned on `!found` and said nothing, which was survivable
   *  from the scan box — the bar drew its own little panel underneath — and
   *  silent from a paired phone, which comes in through `fromPhone` and never
   *  touches the bar. A dispenser scanning an unrecognised pack from the
   *  shelf with a phone got no sound, no message and no screen: the product
   *  looked broken and the code looked unreadable, when in fact the catalogue
   *  simply did not have it.
   *
   *  A third of this catalogue has no barcode at all, so this is the ordinary
   *  case, not the error case, and there are exactly two honest answers to
   *  it: the medicine is in there and the code is not, or neither is. Both
   *  are offered together, because the operator holding the pack is the only
   *  one who can tell them apart. */
  const [unknown, setUnknown] = useState<ScanResult | null>(null);
  /** Set while the product form is being filled in for a pack that was
   *  scanned, holding whatever the code itself carried. Null when somebody
   *  pressed New product, because then there is no pack and nothing to carry.
   *  It is what makes the adjustment open afterwards: the operator scanned a
   *  pack on the stock screen, so the stock figure is what they are here
   *  about, and the catalogue line was only in the way. */
  const [fromScan, setFromScan] =
    useState<{ code: string; batch: string; expiry: string } | null>(null);

  function onScanned(r: ScanResult) {
    if (!r.found || !r.product) {
      // `kind` tells these apart: a script scanned here is not an unknown
      // pack, and offering to make a product out of a prescription number is
      // how a catalogue fills up with rubbish.
      if (!r.found && r.kind !== "prescription" && r.code) setUnknown(r);
      return;
    }
    setAdjusting(r.product as unknown as Product);
    setAdjQty(String(r.quantity_multiplier || 1));
    setAdjBatch(r.batch_number || "");
    setAdjExpiry(r.expiry_date || "");
    setAdjNotes("");
  }
  const [adjQty, setAdjQty] = useState("0");
  /** WHOLE BOXES, BESIDE THE UNITS. Asked for from the counter: "I just need
   *  the quantity field to be split into units and packs."
   *
   *  The shelf is kept in dispensable units and always will be - a tub of a
   *  thousand capsules is 1000 - so this box is a way of COUNTING and not a
   *  second kind of stock. What is sent is still units; this is multiplied
   *  by the pack size and added to the box beside it.
   *
   *  Signed, like the box it sits next to: this dialog's adjustment type
   *  says "use negative to write off", and two boxes where only one of them
   *  could carry the minus would be a trap. Minus two packs of thirty is
   *  minus sixty, which is what somebody writing off two broken boxes
   *  means. */
  const [adjPacks, setAdjPacks] = useState("");
  const [adjType, setAdjType] = useState("receive");
  const [adjNotes, setAdjNotes] = useState("");
  const [adjBatch, setAdjBatch] = useState("");
  const [adjExpiry, setAdjExpiry] = useState("");
  const toast = useToast();

  /** Retire a line: out of every picker, history kept.
   *
   *  Deactivated rather than deleted, because a sale line, a batch, a movement
   *  and a controlled-register entry all point at it, and an auditor asking
   *  what was dispensed last March is entitled to a name rather than a
   *  dangling id. The server says so too; this only has to ask.
   */
  async function retire(p: Product) {
    const onHand = p.quantity_on_hand || 0;
    const ok = await confirm({
      title: `Retire ${p.name}?`,
      body: "It comes out of every picker and every reorder list. Everything "
          + "already dispensed against it stays readable, because it has to be."
          + (onHand
              ? ` There are still ${onHand} unit(s) on hand — write them off or `
                + "transfer them, or the next count will find them."
              : ""),
      confirmLabel: "Retire it",
    });
    if (!ok) return;
    try {
      const said = await api.delete<{ message: string; warning?: string }>(
        `/api/products/${p.id}`);
      toast.ok(said.message);
      // The server says what is still on the shelf. Passed on rather than
      // swallowed: it is the one thing that turns into a variance later.
      if (said.warning) toast.error(said.warning);
      load();
    } catch (e) {
      toast.error(errorText(e, "That line could not be retired."));
    }
  }
  /* The reason list, from the endpoint that publishes it, so the chips a
     person filters by and the codes the server stores cannot drift apart. */
  const [reasons, setReasons] = useState<{ code: string; label: string }[]>([]);
  useEffect(() => {
    api.get<{ reasons: { code: string; label: string }[] }>("/api/stock/reasons")
      .then((r) => setReasons(r.reasons))
      .catch(() => {
        // Deliberately silent: without it the Why filter simply offers
        // nothing, and every other filter on the bar still works.
      });
  }, []);
  useScanFeed("Inventory", (code) => void fromPhone(code), !adjusting);
  const confirm = useConfirm();
  const ask = useAsk();
  const session = useSession();
  const mayRetire = session.can("stock.deactivate");
  /** TAKING A LINE OFF THIS BRANCH'S SEARCHES.
   *
   *  Held by the manager and the pharmacist. The pharmacist deliberately:
   *  the person who learns at nine in the morning that a batch is recalled
   *  is the pharmacist, and a hide that waits for a manager to come in is a
   *  hide that did not happen. */
  const mayHide = session.can("product.hide");
  /** The reasons, from the server, so there is one list rather than two.
   *  Fetched once with the page and not when the modal opens: a round trip
   *  between pressing the button and seeing the choices is a round trip
   *  somebody waits through. */
  const [hideReasons, setHideReasons] = useState<
    { code: string; said: string }[]>([]);
  useEffect(() => {
    if (!mayHide) return;
    api.get<{ code: string; said: string }[]>("/api/products/hide-reasons")
      .then(setHideReasons).catch(() => setHideReasons([]));
  }, [mayHide]);

  /** Hide it, having asked why.
   *
   *  The reason is the record, so it is required and comes from the list -
   *  "a role typed 'pharmasist' is an account with no permissions at all".
   *  The body says what the hide does AND what it does not: the stock
   *  figure is untouched and a script already written still dispenses.
   *  Without that sentence a manager cannot tell this apart from a write-off,
   *  and the two are very different claims about the same shelf. */
  async function hideFromSearches(p: Product) {
    const { ok, value } = await ask({
      title: `Hide ${p.name} from searches?`,
      body: "Nobody at this branch will find it in the dispensary, at the "
          + "till or on a counter search until somebody puts it back, which "
          + "is done from this screen. The stock figure does not change, and "
          + "a script already written for it still dispenses.",
      choices: hideReasons.map((r) => ({ value: r.code, says: r.said })),
      required: true,
      confirmLabel: "Hide it here",
    });
    if (!ok || !value) return;
    try {
      const said = await api.post<{ said: string }>(
        `/api/products/${p.id}/hide`, { reason: value });
      toast.ok(said.said);
      load();
    } catch (e) { toast.error(errorText(e)); }
  }

  /** And put it back. No reason asked for: making a medicine findable again
   *  is the shop's normal state, and the trail already carries who did it. */
  async function showInSearches(p: Product) {
    try {
      const said = await api.delete<{ said: string }>(
        `/api/products/${p.id}/hide`);
      toast.ok(said.said);
      load();
    } catch (e) { toast.error(errorText(e)); }
  }
  const [filters, setFilters] = useState<FilterState>(emptyFilters);

  /** The one field: it searches while you type and scans on Enter.
   *
   *  WHY THERE IS ONLY ONE NOW.
   *
   *  There were two, stacked - a scan bar above the table and a search box
   *  in it - and they take the same gesture into the same kind of box. An
   *  operator standing at the shelf with a pack in one hand had to decide
   *  which of two boxes the pack went in, and the one with the cursor in it
   *  was as likely as not to be the wrong one. A wedge scanner makes that
   *  worse: it types into whatever has focus, so the pack landed in the
   *  search box and filtered the table to nothing instead of opening the
   *  adjustment.
   *
   *  Nothing is chosen or switched. Every keystroke narrows the list, which
   *  is what typing a name is for; Enter on something code-shaped resolves
   *  it as a pack and opens the adjustment, which is what a scanner sends
   *  without being asked. `looksLikeCode` is the whole of the decision and
   *  the dispensary bench asks the same question of the same function.
   *
   *  Enter on a name is swallowed deliberately. Resolving "amoxicillin"
   *  against the catalogue's barcodes misses, and a miss here offers to
   *  create a product - so a pharmacist pressing Enter after typing a name
   *  would be asked whether to add a seventeen-thousandth line.
   */
  const productSearch = (
    <ScanBar
      /* Driving the table's own filter, so Clear and the selects beside it
         still mean what they say. */
      value={filters.q}
      onValueChange={(q) => setFilters((f) => ({ ...f, q }))}
      /* Handed over rather than answered in the bar: this screen can also
         create the line, and the two answers belong in one decision. */
      onMiss={setUnknown}
      context="stock"
      onResolved={onScanned}
      placeholder="Search or scan: name, AHFoZ code, barcode…"
      onKeys={(e) => {
        // Prose on Enter is not a scan. Swallowed here rather than in the
        // bar, because the bar cannot know that a miss on this screen opens
        // a "shall I create it" panel.
        if (e.key === "Enter" && !looksLikeCode(filters.q)) {
          e.preventDefault();
          return true;
        }
        return false;
      }}
      /* Off while a dialog owns the screen. A pack scanned over the product
         form used to be read by this bar, resolved against the catalogue and
         answered BEHIND the form - so the operator saw nothing happen, and
         the code they were holding the machine for never reached the field
         two inches in front of them. */
      enabled={!adjusting && !showForm}
    />
  );

  const [moveFilters, setMoveFilters] = useState<FilterState>(emptyFilters);

  // The catalogue search hits the API (it can match NAPPI codes the client
  // never loaded); category and schedule narrow what came back.
  const q = filters.q;
  /** Lines written to the server and not yet answered for.
   *
   *  OPTIMISTIC MEANS THE WORK IS VISIBLE, NOT THAT IT IS INVISIBLE.
   *
   *  The form already closed on the press, which is the right half of this:
   *  nobody is held up. The wrong half was that the line then did not exist
   *  anywhere on the screen until the server replied, so somebody who added a
   *  product looked at a list without it on and reasonably added it again -
   *  which is how a catalogue gets eight copies of one lotion.
   *
   *  So it sits at the top of the list from the moment the button is pressed,
   *  marked as going, and is replaced by the real row when the server answers.
   *  Negative ids because the server issues positive ones and these must never
   *  be mistaken for a record: they are not links, they cannot be edited and
   *  they are gone within a second either way.
   */
  const [saving, setSaving] = useState<Product[]>([]);
  /** Products whose quantity is being moved right now.
   *
   *  The list already draws a row that is mid-write (`row-saving`); this is
   *  what tells it which rows those are, so the number on screen can be the
   *  new one while the server is still being asked. */
  const [adjustingIds, setAdjustingIds] = useState<number[]>([]);

  const shownProducts = useMemo(() => applyFilters(products, { ...filters, q: "" }, {
    dims: {
      category: (p) => p.category,
      schedule: (p) => String(p.schedule),
    },
  }), [products, filters]);

  /* THE FILTERS GO TO THE SERVER, WHICH IS THE ONLY PLACE THEY MEAN ANYTHING.
     They used to run over `movements`, which is the page that has already
     been fetched: typing a medicine's name searched twenty five rows of five
     thousand and answered "no matches" with total confidence. A filter that
     narrows to what is already on screen does not fail loudly, it gives a
     wrong answer that looks right. */
  const moveQuery = useMemo(() => {
    const p = new URLSearchParams();
    if (moveFilters.q.trim()) p.set("q", moveFilters.q.trim());
    if (moveFilters.from) p.set("date_from", moveFilters.from);
    if (moveFilters.to) p.set("date_to", moveFilters.to);
    const kind = moveFilters.dims.movement_type;
    if (kind) p.set("movement_type", kind);
    const why = moveFilters.dims.reason_code;
    if (why) p.set("reason_code", why);
    const s = p.toString();
    return s ? `&${s}` : "";
  }, [moveFilters]);

  /* Back to page one whenever what is being asked for changes: staying on
     page nine of a filter that now matches four rows shows an empty table. */
  useEffect(() => { setMvPage(1); }, [moveQuery]);

  const productCols: Column<Product>[] = [
    { key: "name", header: "Product", sortable: true, value: (p) => p.name,
      // RASPBERRY, THE SAME AS EVERY OTHER MEDICINE IN THE PRODUCT.
      // This rendered a bare `<b>`, while the batches table forty lines
      // below - on the SAME screen - wears `tone-medicine`. So the one page
      // whose whole subject is medicines was the page where a medicine had
      // no colour, and a product and its batches looked like two different
      // kinds of thing.
      // `a-named-record-wears-its-colour` passed throughout, because it
      // checks names rendered through `EntityLink`/`RecordLink` and a plain
      // bold name is invisible to it. The colour belongs to the record, not
      // to the link.
      render: (p) => (
        <>
          <span className="tone-medicine"><b>{p.name}</b> {p.strength}</span>
          <div className="muted small">
            {[p.dosage_form, p.pack_size, p.category.replace(/_/g, " "), p.barcode]
              .filter(Boolean).join(" · ")}
          </div>
          {/* HIDDEN, SAID IN WORDS. The icon in the actions column changes
              too, but an icon eight columns away is not how somebody
              scanning a list learns that this line is not being offered.
              The reason comes with it: a recall and a price query are
              different situations and the manager is usually dealing with
              one of them specifically. */}
          {p.hidden && (
            <span className="cell-note">
              Hidden from searches at this branch
              {p.hidden_reason ? ` — ${p.hidden_reason.toLowerCase()}` : ""}
            </span>
          )}
        </>
      ) },
    /* Explicit widths from here on. Left to share the table by weight these six
       columns wanted 1054px in a 956px box, so the rightmost one was always
       behind the pinned actions — first "On hand", then "Stock value". A money
       column does not need 136px to show $20.00, and the product name can give
       back what it does not use. Sized so the whole table fits without scrolling
       at 1280px, which is the width of the tills this runs on. */
    /* THE SCHEDULE IS NOT EDITED HERE, AND A CHOICE RARELY SHOULD BE.
       It was, briefly. This column is 84px because a schedule code is three
       characters, and a chooser needs room for its longest option and its
       search box: the control rendered as a button reading "P.." with a
       dropdown the width of the cell, which is a chooser you cannot read the
       choices in. A line of text shrinks to its column and a chooser does
       not. Set it on the product's own page, where the header has the width,
       or on the form. */
    { key: "schedule", header: "Sched.", sortable: true, width: 84,
      render: (p) => (p.schedule > 0
        ? <span className={`badge ${p.schedule >= 5 ? "sched" : "muted"}`}>{sched(p.schedule)}</span>
        : <span className="muted">None</span>) },
    /* Barcode folded into the product cell rather than given a column of its
       own. It is a lookup key, not something anyone reads down a list — the
       search box above already matches on it, and as a column it took 130px
       from a table that did not have 130px to spare, pushing "On hand" off the
       screen entirely on a 1280px till. */
    { key: "unit_price", edit: true, width: 104, header: "Price", align: "right", sortable: true, render: (p) => money(p.unit_price) },
    { key: "cost_price", edit: true, width: 104, header: "Cost", align: "right", sortable: true, render: (p) => money(p.cost_price) },
    /* ONE NUMBER, AND IT MEANS WHAT YOU CAN REACH.
       This showed the group total, and a `here` was added beside it so both
       were on the row. That is the abstraction leaking: two numbers with two
       meanings and one label, leaving the reader to work out which one answers
       their question. It answers it for them instead.
       When this shelf is empty and another branch is not, the row says so and
       says what to do about it, because "0" on its own sends somebody to the
       reorder list for stock the pharmacy already owns. */
    /* UNITS, AND THE BOXES THEY MAKE UP.
       The shelf is counted in dispensable units and that is the figure a
       script comes off, so it stays the figure. But a pharmacist at a shelf is
       looking at boxes, and "227" against a pack of thirty is seven boxes and
       seventeen loose. Those are the two numbers somebody counts, orders and
       answers for, and only the first was ever on screen.
       Said only where a pack is more than one unit: a column of shampoo and
       plasters would otherwise carry a second line repeating itself. */
    { key: "quantity_on_hand", width: 150, header: "On hand", align: "right", sortable: true,
      value: (p) => p.here ?? p.quantity_on_hand,
      render: (p) => {
        const here = p.here ?? p.quantity_on_hand;
        const elsewhere = (p.quantity_on_hand ?? 0) - here;
        const each = perPackOf(p);
        return (
          <>
            <span className={`badge ${p.category === "airtime" ? "muted"
              : here <= p.reorder_level ? "danger" : "ok"}`}
                  title={saidLong(here, each)}>
              {here}
            </span>
            {packsMatter(each) && (
              <span className="cell-note" title={saidLong(here, each)}>
                {saidShort(here, each)}
              </span>
            )}
            {here <= 0 && elsewhere > 0 && (
              <span className="cell-note">{elsewhere} at another branch</span>
            )}
            {/* HERE, AND NOT YET DISPENSABLE. Same shape as the line above
                and the same purpose: a bare "0" sends somebody to reorder
                stock that is already on the shelf. CareXpress's opening
                count carries no expiry by design, so the date comes off the
                first pack somebody picks up. */}
            {needsADate(p.here_undated) && (
              <span className="cell-note">{needsADate(p.here_undated)}</span>
            )}
          </>
        );
      } },
    /* Valued on the same units the column beside it counts. Left on the group
       total it read "0 on hand" and "$412" on one row, which is true of two
       different shelves and reads as a bug on either. */
    { key: "stock_value", width: 128, header: "Stock value", align: "right",
      value: (p) => (p.here ?? p.quantity_on_hand) * p.cost_price,
      render: (p) => money((p.here ?? p.quantity_on_hand) * p.cost_price),
      total: (p) => (p.here ?? p.quantity_on_hand) * p.cost_price,
      totalRender: (n) => money(n) },
    { key: "actions", header: "", align: "right",
      /* `inline-flex`, NOT A BARE SPAN. An inline box is as tall as its own
         line - 16px here - and these are 32px buttons, so with the
         `overflow: hidden` a cell in this table carries they were clipped to
         half their height, top and bottom. They looked like buttons and half
         of each was not there to press. Found by
         `qa/nothing-is-clipped-out-of-reach.mjs` rather than by eye, which is
         the point of having it. */
      render: (p) => (
        <span style={{ whiteSpace: "nowrap", display: "inline-flex",
                       alignItems: "center", verticalAlign: "middle" }}
              onClick={(e) => e.stopPropagation()}>
          <IconButton action="edit" onClick={() => openEdit(p)} />
          <IconButton action="adjust" onClick={() => setAdjusting(p)} />
          {/* RETIRING A LINE, WHICH HAD NO CONTROL AT ALL.
              The endpoint has required `stock.deactivate` since the catalogue
              gates were added and no screen ever called it, so a discontinued
              medicine stayed in every picker and every reorder list for ever.
              Offered only to somebody who may actually do it, because a
              disabled button that never explains itself is worse than no
              button. */}
          {/* OFF THE FLOOR WITHOUT TOUCHING THE STOCK. Beside Retire and
              distinct from it: retiring takes a line out of the catalogue
              for the whole pharmacy, this takes it off ONE branch's
              searches and is undone from this same column. */}
          {mayHide && (p.hidden
            ? <IconButton action="unhide"
                          title={`Show ${p.name} in searches again`}
                          onClick={() => void showInSearches(p)} />
            : <IconButton action="hide"
                          title={`Hide ${p.name} from this branch's searches`}
                          onClick={() => void hideFromSearches(p)} />)}
          {mayRetire && p.active !== false && (
            <IconButton action="delete" title="Retire this line"
                        onClick={() => void retire(p)} />
          )}
        </span>
      ) },
  ];

  const batchCols: Column<StockBatch>[] = [
    { key: "product", header: "Product", sortable: true, value: (b) => b.product?.name ?? "",
      // Raspberry, as a medicine is on every other screen. This is the
      // stock table: the one place a product name is certainly a product.
      render: (b) => (
        <span className="tone-medicine">
          <b>{b.product?.name}</b> {b.product?.strength}
        </span>) },
    { key: "batch_number", header: "Batch", sortable: true,
      render: (b) => <span className="mono">{b.batch_number}</span> },
    { key: "expiry_date", header: "Expiry", sortable: true, render: (b) => expiryBadge(b.expiry_date) },
    { key: "quantity_received", header: "Received", align: "right", sortable: true },
    { key: "quantity_remaining", header: "Remaining", align: "right", sortable: true,
      render: (b) => <b>{b.quantity_remaining}</b>, total: (b) => b.quantity_remaining },
    { key: "unit_cost", header: "Unit cost", align: "right", sortable: true, render: (b) => money(b.unit_cost) },
    { key: "reference", header: "Reference", truncate: 22,
      render: (b) => <span className="mono">{b.reference || "none"}</span> },
    { key: "actions", header: "", align: "right",
      render: (b) => {
        const expired = b.expiry_date && new Date(b.expiry_date).getTime() < Date.now();
        return expired && b.quantity_remaining > 0
          ? <span onClick={(e) => e.stopPropagation()}>
              <BusyButton className="small danger" onClick={() => writeOff(b)}>Write off</BusyButton>
            </span>
          : null;
      } },
  ];

  const movementCols: Column<StockMovement>[] = [
    { key: "created_at", header: "When", sortable: true, width: 160,
      value: (m) => m.created_at ?? "",
      render: (m) => (m.created_at ? fmtDateTime(m.created_at)
                                   : <span className="muted">Not recorded</span>) },
    /* The medicine, followable. It was the plain name of the one thing on the
       row somebody might want to look at, on a screen whose whole subject is
       what happened to that medicine. */
    { key: "product", header: "Product", sortable: true, width: 130,
      value: (m) => m.product?.name ?? "",
      render: (m) => (m.product?.name
        ? <EntityLink kind="product" id={m.product_id}>{m.product.name}</EntityLink>
        : <span className="muted">Not named</span>) },
    { key: "movement_type", header: "Type", sortable: true, width: 96,
      /* Said in words. The filter beside it offered "Write-off" and the column
         printed "write_off", which is one thing spelled two ways on one
         screen, and the raw form is the database's spelling rather than
         anybody's. */
      render: (m) => (
        <span className={`badge ${MOVE_TONE[m.movement_type] ?? "muted"}`}>
          {MOVE_SAID[m.movement_type] ?? m.movement_type.replace(/_/g, " ")}
        </span>
      ) },
    /* IN OR OUT, WHICH IS THE WHOLE POINT OF A MOVEMENT.
       The header was "Δ Qty": a Greek letter on a pharmacy screen, and the
       only cue to direction was a minus sign three characters wide in a
       right-aligned column. Direction is what the reader is scanning for. */
    { key: "quantity_delta", header: "In or out", align: "right", sortable: true, width: 84,
      render: (m) => (
        <span className={m.quantity_delta < 0 ? "mv-out" : "mv-in"}>
          {m.quantity_delta > 0 ? `+${m.quantity_delta}` : m.quantity_delta}
          <span className="mv-way">{m.quantity_delta < 0 ? "out" : "in"}</span>
        </span>
      ) },
    { key: "balance_after", header: "Balance", align: "right", sortable: true, width: 84 },
    /* WHY AND WHO, WHICH WERE RECORDED FROM THE START AND SHOWN NOWHERE.
       Every adjustment has asked for a reason from a list since the dialog
       was written, and stamped the staff member who did it. Neither reached
       this table, so the two questions a stock movement is ever asked could
       not be answered from the screen that exists to answer them. */
    /* Blank, not a dash. A sale has no reason code and never will: the reason
       it happened is that it was sold, and the column exists for adjustments.
       A dash on every one of twenty-five rows reads as missing data. */
    /* A SENTENCE IS NOT A BADGE.
       The reasons are written as sentences, "Expired, taken off the shelf" and
       "Recalled by the supplier", and they were being drawn as badges in a
       90px column. A badge wraps rather than truncates, so each one became
       three stacked lines and took the row to 55px, on a table whose other
       cells are one line of text. Twenty five rows of that is a screen of
       mostly nothing.
       Plain words now, in the room to hold them, cut with an ellipsis when
       they still do not fit and carrying the whole of it on hover. */
    { key: "reason", header: "Why", sortable: true, width: 210, value: (m) => m.reason ?? "",
      render: (m) => (m.reason
        ? <span title={m.reason}>{m.reason}</span>
        : null) },
    /* Followable. "Who moved this stock" is one of the two questions a
       movement is ever asked, and the answer was a name nobody could open. */
    { key: "user_name", header: "Who", sortable: true, width: 126,
      value: (m) => m.user_name ?? "",
      render: (m) => (m.user_name
        ? <EntityLink kind="staff" id={m.user_id ?? 0}><Person name={m.user_name} /></EntityLink>
        : <span className="muted">Not recorded</span>) },
    /* THE RECORD THAT CAUSED THE MOVEMENT.
       A movement never happens by itself: something dispensed it, sold it or
       booked it in, and the reference is the name of that something. It was
       printed as monospace text, truncated at 34 characters, and led nowhere,
       so the causing record was named on screen and unreachable from it. */
    /* THE NOTE GOES UNDER THE REFERENCE, NOT BESIDE IT.
       `main td > .muted` sets a note inline, which is right where the note
       qualifies the value on its line. Here they are two different facts: the
       reference names the record that caused the movement, and the note says
       what happened. Run together they read as one string and the browser cut
       it mid word, so a row showed "A55515 Released from quarantine (was Re"
       and neither fact was legible. */
    { key: "reference", header: "Reference", width: 210,
      render: (m) => (
        <>
          {m.prescription_id
            ? <EntityLink to={`/prescriptions/${m.prescription_id}`}>
                {m.reference || `Script ${m.prescription_id}`}
              </EntityLink>
            : <span className="mono">{m.reference}</span>}
          {m.notes && (
            <span className="cell-note" title={m.notes}>{m.notes}</span>
          )}
        </>
      ) },
  ];

  function load() {
    // `include_hidden` IS THIS SCREEN'S ALONE. A line hidden at this branch
    // is returned here, marked, because this is the only place the hiding
    // can be undone - everywhere else it is simply not in the catalogue.
    // Leaving it out here would mean a manager hid something and then could
    // not find it to put it back.
    api.get<Product[]>(`/api/products?q=${encodeURIComponent(q)}${lowOnly ? "&low_stock=true" : ""}&include_hidden=true`).then(setProducts).catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }

  useEffect(load, [q, lowOnly]);
  const loadSuppliers = useCallback(() => {
    api.get<Supplier[]>("/api/suppliers")
      .then(setSuppliers).catch(() => setSuppliers([]));
  }, []);
  useEffect(loadSuppliers, [loadSuppliers]);
  // Only the count. The list itself is the Needs attention tab's own business.
  useEffect(() => {
    api.get<{ items: unknown[] }>("/api/stock/alerts")
      .then((r) => setWatching(r.items.length))
      .catch(() => setWatching(0));
  }, []);
  const loadDepartments = useCallback(() => {
    api.get<{ items: { id: number; name: string; dispensable: boolean }[] }>("/api/stock-categories")
      .then((d) => setDepartments(d.items ?? []))
      .catch(() => setDepartments([]));
  }, []);
  useEffect(loadDepartments, [loadDepartments]);
  useEffect(() => {
    if (tab === "movements")
      api
        .get<Paged<StockMovement>>(
          `/api/stock/movements/paged?page=${mvPage}&per_page=${mvSize}` + moveQuery)
        .then((r) => {
          setMovements(r.items);
          setMvMeta(r);
          if (r.page !== mvPage) setMvPage(r.page);
        })
        .catch((e) => toast.error(errorText(e)));
    if (tab === "batches") loadBatches();
  }, [tab, expiringOnly, mvPage, mvSize, bPage, bSize, moveQuery]);
  useEffect(() => setBPage(1), [expiringOnly]);

  function loadBatches() {
    const params = new URLSearchParams({ page: String(bPage), per_page: String(bSize) });
    if (expiringOnly) params.set("expiring_within_days", "90");
    api
      .get<Paged<StockBatch>>(`/api/stock/batches/paged?${params}`)
      .then((r) => {
        setBatches(r.items);
        setBMeta(r);
        if (r.page !== bPage) setBPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)));
  }

  async function writeOff(b: StockBatch) {
    const ok = await confirm({
      title: "Write off this batch?",
      body: (
        <>
          <b>{b.quantity_remaining} unit(s)</b> of {b.product?.name} in batch{" "}
          {b.batch_number} will be removed from stock. This cannot be undone, and
          the movement is recorded against your name.
        </>
      ),
      confirmLabel: "Write off",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.post(`/api/stock/batches/${b.id}/write-off`);
      loadBatches();
      load();
    } catch (err: any) { toast.error(errorText(err)); }
  }

  /* THE PACK IS IN THEIR HAND AND THE FIELD IS ON THE SCREEN.
   *
   *  Somebody adding a line is almost always holding the thing. Making them
   *  put it down, read fourteen digits off it and type them in - next to a
   *  machine built to do exactly that - is the kind of small daily friction
   *  nobody reports as a bug because it never looked like one.
   *
   *  Only while the form is open, and it writes to the barcode field rather
   *  than resolving the code: inside this dialog a scan is an answer to the
   *  question "what is this pack's barcode", which is the one question the
   *  dialog is asking that a scanner can answer. */
  useWedgeScanner({
    enabled: showForm,
    onScan: (code) => {
      setForm((f: any) => ({ ...f, barcode: code }));
      toast.ok(`Barcode ${code} read from the pack.`);
    },
  });

  /* THE TWO THIS SCREEN ALREADY OFFERED, now through the same hook as every
     other list in the product. They were written here first and by hand, so
     this screen asked for a name alone and settled only when the server
     answered; everywhere else now shuts the dialog on the press and carries
     on. One of those is better and it should not depend on which screen you
     happen to be standing on. See hooks/useJitAdd. */
  const newDepartment = useJitAdd<{ id: number; name: string }>({
    noun: "department",
    path: "/api/stock-categories",
    option: (d) => ({ value: String(d.id), label: d.name }),
    after: loadDepartments,
    fields: [{ key: "name", label: "Name", required: true,
               hint: "What the shelf is called on the shop floor" }],
  });

  const newSupplier = useJitAdd<Supplier>({
    noun: "wholesaler",
    path: "/api/suppliers",
    option: (x) => ({ value: String(x.id), label: x.name }),
    after: loadSuppliers,
    fields: [
      { key: "name", label: "Name", required: true },
      { key: "phone", label: "Telephone", kind: "tel",
        hint: "Who is rung when an order is short" },
    ],
  });

  /** What was being typed last time, kept for the walk away.
   *
   *  THE THREE FIELDS THAT NEVER COME BACK, and none of them is an
   *  oversight:
   *
   *    quantity_on_hand  an OPENING STOCK figure is a statement about what
   *                      is physically on a shelf right now. Restoring one
   *                      typed an hour ago would put a count in somebody's
   *                      mouth that nobody has made today - the same
   *                      reasoning `scriptDraft` uses to refuse compliance
   *                      ticks, and the consequence here is a phantom
   *                      delivery.
   *    unit_price        a price is what the shop charges. It is cheap to
   *    cost_price        retype and expensive to get wrong from a draft
   *                      nobody re-read, and the margin is worked out from
   *                      both.
   */
  const draft = useFormDraft({
    name: "stock_product",
    userId: session.me?.id ?? null,
    form,
    empty: EMPTY,
    skip: ["quantity_on_hand", "unit_price", "cost_price"],
    // Only while the form is open and only for a NEW product. An edit is
    // already full of a product's own values, and keeping those would mean
    // one line's details waiting in the next line's form.
    active: showForm && !editing,
  });

  function openNew() {
    setEditing(null);
    const kept = draft.restore();
    setForm({ ...EMPTY, ...(kept ?? {}) });
    setFromScan(null);
    setShowForm(true);
  }

  /** The second answer to an unknown pack: it is not in the catalogue.
   *
   *  The form opens with the barcode already on it, because the operator is
   *  holding a machine that just read it and typing thirteen digits off a
   *  pack by hand is where the wrong digit comes from. Everything else is
   *  theirs to fill in: nothing about a barcode says what the medicine is. */
  function newFromScan(r: ScanResult) {
    newFromCode(r.code, r.batch_number || "", r.expiry_date || "");
  }
  /** The same door, opened from a code that was read some other day.
   *
   *  The Scans tab lists codes nothing answered to, and one of them is as
   *  good a reason to add a product as the pack in somebody's hand. The only
   *  difference is that the batch and expiry came off the pack at the time
   *  rather than this minute, and they are offered the same way: the first
   *  receipt is prefilled and whoever is standing there can correct it. */
  function newFromCode(code: string, batch: string, expiry: string) {
    setEditing(null);
    setForm({ ...EMPTY, barcode: code });
    setFromScan({ code, batch, expiry });
    setUnknown(null);
    setShowForm(true);
  }
  function openEdit(p: Product) {
    setEditing(p);
    setFromScan(null);
    // `units_per_pack` defaulted, because a product created before the form
    // collected it comes back null and a null in a number input makes it
    // uncontrolled - React then stops reporting what is in it, and the save
    // would send whatever was last typed into some other row's field.
    setForm({ ...p, supplier_id: p.supplier_id ?? "",
              category_id: p.category_id ?? "",
              units_per_pack: Number(p.units_per_pack) || 1,
              // Defaulted for the same reason: a product from before these
              // columns returns null, and a null in a text input makes it
              // uncontrolled.
              generic_name: p.generic_name ?? "",
              brand_name: p.brand_name ?? "" });
    setShowForm(true);
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    const body = { ...form,
                   supplier_id: form.supplier_id === "" ? null : Number(form.supplier_id),
                   category_id: form.category_id === "" ? null : Number(form.category_id),
                   // AT LEAST ONE, ALWAYS. An emptied number input reads as
                   // "" and `set` turns that into 0 - and 0 would be stored,
                   // then floored back to 1 by `Product.per_pack` on every
                   // read. The record would disagree with the arithmetic
                   // done on it, which is the whole class of fault here.
                   units_per_pack: Math.max(1, Number(form.units_per_pack) || 1) };
    delete body.id; delete body.active; delete body.medical_aid;

    // A FIELD THAT IS NOT ASKED FOR IS NOT SAVED.
    //
    // The form keeps what was typed when the kind is switched, so that
    // changing one's mind twice does not lose the strength that was already
    // entered. What must not happen is that the invisible value is then
    // written: a bottle of water filed as schedule 4 because somebody started
    // the form as a medicine would put water on the controlled drugs register,
    // and nothing on the screen would ever have said so.
    const kind = kindOf(form.category);
    if (!kind.clinical) {
      body.strength = ""; body.dosage_form = ""; body.nappi_code = "";
      body.schedule = 0;
      // The brand and the generic were not asked for, so they are not
      // written - and `compose_name` then falls through to the plain name
      // that WAS asked for. Leaving a molecule typed under a previous
      // answer in place would file a bottle of water under it.
      body.generic_name = ""; body.brand_name = "";
    }
    if (!kind.shelved) {
      body.bin_location = ""; body.bin_location_2 = ""; body.bin_location_3 = "";
      body.manufacturer = "";
    }
    if (!kind.stocked) {
      body.quantity_on_hand = 0; body.reorder_level = 0;
      body.max_level = 0; body.reorder_quantity = 0;
    }
    // Closed before the write, not after it. The list is what confirms it,
    // and from here on the list says so while the write is still going.
    const draft = { ...form };
    const scanned = fromScan;
    const was = editing;
    setShowForm(false);
    setFromScan(null);

    // The row, from the moment the button is pressed. A new line only: an
    // EDIT already has a row on the list, and a second copy of it at the top
    // would read as a duplicate rather than as work in progress.
    const ticket = was ? 0 : -Date.now();
    if (!was) {
      setSaving((rows) => [{ ...(body as any), id: ticket } as Product, ...rows]);
    }
    const done = () => setSaving((rows) => rows.filter((r) => r.id !== ticket));

    try {
      if (was) {
        delete body.quantity_on_hand;
        await api.put(`/api/products/${was.id}`, body);
        toast.ok(`${body.name} saved.`);
      } else {
        const made = await api.post<Product>("/api/products", body);
        // AND THE DRAFT IS SPENT. It exists so typing survives a walk away;
        // once the product is in the catalogue there is nothing left to
        // come back to, and a draft that outlives its own save puts the
        // last product's details into the next one's form.
        draft.clear();
        // STRAIGHT ON TO THE QUANTITY, WHERE THIS STARTED WITH A PACK.
        //
        // Somebody scanned a box on the stock screen. Teaching the catalogue
        // what it is was the obstacle, not the errand, so the adjustment the
        // scan would have opened had the line existed opens now, with the
        // batch and the expiry already read off the code. Leaving them on the
        // list instead means finding the row they just made and pressing
        // Adjust, and typing a batch number they are holding in their hand.
        if (scanned && made?.id) {
          setAdjusting(made);
          setAdjType("receive");
          setAdjQty("");
          setAdjBatch(scanned.batch);
          setAdjExpiry(scanned.expiry);
          setAdjNotes(`First stock of ${made.name}, scanned in.`);
          toast.ok(`${made.name} is in the catalogue and answers to `
                   + `${scanned.code}.`);
        } else {
          // SAID EVERY TIME, not only for the one that came off a scan. A
          // create that reports nothing leaves somebody watching a list to
          // work out whether it happened, which is the question the toast
          // exists to answer.
          toast.ok(`${made.name} is in the catalogue.`);
        }
      }
      done();
      load();
    } catch (err: any) {
      done();
      toast.error(errorText(err, was
        ? "That change was not saved. What was typed is still here."
        : "That line was not added. What was typed is still here."));
      // The form closed on the press, so a failure that lost the typing would
      // be the worse trade. It comes back with the words in it.
      setForm(draft);
      setEditing(was);
      setFromScan(scanned);
      setShowForm(true);
    }
  }

  /** Move a quantity, with the dialog out of the way first.
   *
   *  THE PRESS USED TO HOLD THE DIALOG OPEN FOR THE WHOLE ROUND TRIP.
   *
   *  `/api/stock/adjust` does real work - it finds or opens a batch, writes a
   *  movement and, at schedule 5 and above, a register entry - so on the
   *  counter's connection the dialog sat there for a second or two after the
   *  button had been pressed, which reads as the press not having landed. The
   *  person then presses it again.
   *
   *  So it closes at once and the write continues behind it, the same trade
   *  the product form above makes: the LIST is what confirms, the row carries
   *  the new number straight away and is drawn mid-write until the server
   *  agrees. A refusal puts the dialog back with every field as it was, and
   *  the number back to what it was, because a silently lost stocktake
   *  correction is the one thing worse than a slow one.
   */
  async function applyAdjust(e: FormEvent) {
    e.preventDefault();
    if (!adjusting) return;
    //: UNITS, WHICH IS THE ONLY THING THE SHELF UNDERSTANDS. The packs box
    //: is multiplied out here and nowhere else, so nothing downstream has
    //: to learn a second way of counting.
    const each = Math.max(1, Math.floor(Number(adjusting.units_per_pack) || 1));
    const delta = (Number(adjPacks || 0) || 0) * each + (Number(adjQty || 0) || 0);
    const receiving = adjType === "receive" || adjType === "return" || delta > 0;
    const moved = adjType === "receive" || adjType === "return"
      ? Math.abs(delta) : delta;
    const body = {
      product_id: adjusting.id,
      quantity_delta: moved,
      movement_type: adjType,
      notes: adjNotes,
      batch_number: receiving ? adjBatch : "",
      expiry_date: receiving && adjExpiry ? adjExpiry : null,
    };

    // What is being put back if the server says no.
    const was = adjusting;
    const draft = { type: adjType, qty: adjQty, packs: adjPacks,
                    notes: adjNotes, batch: adjBatch, expiry: adjExpiry };

    setAdjusting(null); setAdjQty("0"); setAdjPacks("");
    setAdjNotes(""); setAdjBatch(""); setAdjExpiry("");

    const show = (by: number) => setProducts((rows) => rows.map((r) => (r.id !== was.id
      ? r
      : { ...r,
          quantity_on_hand: (r.quantity_on_hand ?? 0) + by,
          ...(r.here == null ? {} : { here: r.here + by }) })));
    show(moved);
    setAdjustingIds((ids) => [...ids, was.id]);
    const done = () => setAdjustingIds((ids) => ids.filter((x) => x !== was.id));

    try {
      await api.post("/api/stock/adjust", body);
      done();
      toast.ok(`${was.name}: ${moved > 0 ? "+" : ""}${moved} recorded.`);
      load();
    } catch (err: any) {
      done();
      show(-moved);
      toast.error(errorText(err,
        `${was.name} was not adjusted. What was typed is still here.`));
      setAdjusting(was);
      setAdjType(draft.type); setAdjQty(draft.qty); setAdjPacks(draft.packs);
      setAdjNotes(draft.notes);
      setAdjBatch(draft.batch); setAdjExpiry(draft.expiry);
    }
  }

  const set = (k: string) => (e: any) => setForm({ ...form, [k]: e.target.type === "number" ? Number(e.target.value) : e.target.value });

  return (
    <>
      <PageHead
        title="Inventory"
        hint="Products, quantities, movements and reorder levels"
        /* Which dataset leaves follows the tab, so the button is never a guess.
           The format is asked for rather than assumed: the counter machine has
           Excel open, and something else has to swallow a CSV. */
        take={<ExportButton dataset={tab === "batches" ? "batches" : "products"} />}
        /* THE REPORTS, FROM WHERE THE QUESTION IS ASKED.

           There are twenty six stock reports and every one of them was
           reachable only through a nav item labelled "Analytics", gated on a
           money capability, with no link from this page at all. So they existed
           and could not be found, which for a user is the same as not existing.

           Offered per tab, because the report that answers "what is about to
           expire" is not the one that answers "where did this go", and a list
           of twenty six is its own kind of hiding.

           THIS WAS A NATIVE SELECT, AND WHY IT IS NOT ANY MORE

           The app's own combobox rendered here as a 208 by 224 empty panel, and
           the note that replaced it blamed "something in this header's cascade"
           and said no other screen put one in a page head. Both were wrong.
           Five other screens do, and every one of them works.

           208 pixels is 13rem, which was the width on `.stock-reports-pick` — a
           class written for a native select, with a fixed width and a fixed
           height, put on a control that sizes itself. The panel was clipped to
           the box the class gave it, so the options were rendered and could not
           be seen. The same shape as the `.lbl` bug: a class written for one
           control worn by another. */
        reports={
          <ReportsPicker module="Stock"
                         first={FIRST_FOR[tab] ?? FIRST_FOR.products} />
        }
        primary={
          <button className="btn primary" onClick={openNew}>
            <Plus size={14} weight="bold" /> New product
          </button>
        }
      />

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "batches" && (
        <DataTable
          columns={batchCols}
          rows={batches}
          rowKey={(b) => b.id}
          rowHref={(b) => (b.product ? `/products/${b.product.id}` : "")}
          totals
          initialSort={{ key: "expiry_date", dir: "asc" }}
          empty={`No batches on hand${expiringOnly ? " expiring within 90 days" : ""}`}
          server={
            bMeta
              ? { ...bMeta, onPage: setBPage, onPerPage: (n: number) => { setBSize(n); setBPage(1); } }
              : undefined
          }
          toolbar={
            /* WHAT TO LOOK AT, AND WHAT TO DO ABOUT IT.
               A lone tick box saying "expiring within 90 days only" is a
               filter and not a screen: somebody looking at short-dated
               stock wants to narrow it, then act on it, and every way of
               acting was one row at a time or on another screen entirely.

               The two states are named rather than left as on and off,
               because "not ticked" does not say "everything on hand" to
               anybody reading it quickly. */
            <div className="batch-tools">
              <div className="seg" role="group" aria-label="Which batches">
                <button type="button"
                        className={expiringOnly ? "" : "on"}
                        onClick={() => setExpiringOnly(false)}>
                  Everything on hand
                </button>
                <button type="button"
                        className={expiringOnly ? "on" : ""}
                        onClick={() => setExpiringOnly(true)}>
                  Short dated, 90 days
                </button>
              </div>
              <div className="batch-acts">
                {/* Both of these existed and neither could be reached from
                    the screen they belong to. */}
                <Link className="btn secondary small"
                      to="/reports?report=expiring_stock">
                  <Clock size={13} /> What is about to expire
                </Link>
                <Link className="btn secondary small"
                      to="/reports?report=expired_stock">
                  <Warning size={13} /> What has already expired
                </Link>
                <Link className="btn secondary small" to="/stock?tab=quarantine">
                  <Prohibit size={13} /> Held stock
                </Link>
              </div>
            </div>
          }
        />
      )}

      {/* THE SCAN BAR USED TO STAND HERE, above the table and above the
          search box - two fields, stacked, and an operator holding a pack
          had to pick the right one of them first. It is now the search box
          itself: see `productSearch` below. */}

      {tab === "products" && (
        <DataTable
          loading={loading}
          columns={productCols}
          rows={saving.length ? [...saving, ...shownProducts] : shownProducts}
          rowKey={(p) => p.id}
          /* Not a link until the server has given it an id. */
          rowHref={(p) => (p.id > 0 ? `/products/${p.id}` : "")}
          /* The state the stylesheet already draws: the row faded, its actions
             disabled and a bar travelling across it. `useOptimisticList`
             emits exactly these names and the rules have been waiting for a
             table that could say them. */
          rowClass={(p) => (p.id < 0
            ? "row-creating"
            : (adjustingIds.includes(p.id) ? "row-saving" : ""))}
          /* CORRECTED WHERE THEY ARE COMPARED.
             A price, a cost and a schedule are the three things somebody
             notices are wrong while looking down the list rather than while
             looking at one product, because being wrong is something a number
             only is next to its neighbours. Double-click the cell. The server
             decides who may: a price is a manager's, and an assistant sees the
             value and no pencil.
             On hand is not here and will not be. Stock moves by adjustment,
             with a reason and a trail, which is what the button at the end of
             the row is for. */
          editable={{ entity: "product" }}
          totals
          empty="No products match these filters"
          toolbar={
            <>
              <FilterBar
                value={filters}
                onChange={setFilters}
                searchControl={productSearch}
                dimensions={[
                  // Titled, not the raw column value. `front_shop` became
                  // "front shop" in the filter while the form beside it offered
                  // "Front shop" — the same choice spelled two ways on one page.
                  { key: "category", label: "Category",
                    options: CATEGORIES.map((c) => [
                      c,
                      c.replace(/_/g, " ").replace(/^./, (ch) => ch.toUpperCase()),
                    ] as [string, string]) },
                  { key: "schedule", label: "Schedule",
                    options: [0, 1, 2, 3, 4, 5, 6].map((n) => [String(n), sched(n)] as [string, string]) },
                ]}
                // So Clear clears this too. It used to leave it on, and a
                // screen still filtered to the low-stock lines after
                // somebody had pressed the button that says it clears the
                // filters is a screen that has lied to them.
                extras={{ active: lowOnly, clear: () => setLowOnly(false) }}
              >
                <FilterToggle checked={lowOnly} onChange={setLowOnly}
                              hint="Only lines at or below their reorder level">
                  Low stock only
                </FilterToggle>
              </FilterBar>
            </>
          }
        />
      )}

      {tab === "watch" && <StockWatch />}
      {tab === "bins" && <Bins />}
      {tab === "quarantine" && <Quarantine />}
      {tab === "deliveries" && <GoodsReceipts />}
    {tab === "returns" && <SupplierReturns />}
      {/* The new-product door is handed in rather than built there, so an
          unrecognised code read last Tuesday opens exactly the form a pack in
          somebody's hand does, first stock receipt and all. Withheld from
          anybody who may not add a line, same as the scan panel. */}
      {tab === "scans" && (
        <ScanLog onNew={session.can("stock.create")
          ? (code, batch, expiry) => {
              setTab("products");
              newFromCode(code, batch, expiry);
            }
          : undefined} />
      )}
      {tab === "reconcile" && <StockReconcile />}

      {tab === "upload" && <StockUpload onDone={load} />}

      {tab === "movements" && (
        <DataTable
          columns={movementCols}
          rows={movements}
          rowKey={(m) => m.id}
          // The movement, not the product. Clicking a row used to go to the
          // medicine, which is the thing the reader was already looking at, so
          // the click cost them their place and told them nothing new.
          rowHref={(m) => `/movements/${m.id}`}
          initialSort={{ key: "created_at", dir: "desc" }}
          empty="No stock movements recorded"
          server={
            mvMeta
              ? {
                  ...mvMeta,
                  onPage: setMvPage,
                  onPerPage: (n) => { setMvSize(n); setMvPage(1); },
                }
              : undefined
          }
          toolbar={
            <FilterBar
              value={moveFilters}
              onChange={setMoveFilters}
              placeholder="Search product or reference…"
              showDates
              dimensions={[{
                key: "movement_type", label: "Type",
                options: [["receive", "Receive"], ["sale", "Sale"], ["dispense", "Dispense"],
                          ["adjustment", "Adjustment"], ["return", "Return"], ["write_off", "Write-off"]],
              }, {
                /* Read from the server rather than listed here. The screen
                   that WRITES these reasons kept its own copy of the list;
                   a second copy on the screen that reads them is how the
                   two drift until a filter silently matches nothing. */
                key: "reason_code", label: "Why",
                options: reasons.map((r) => [r.code, r.label] as [string, string]),
              }]}
            />
          }
        />
      )}

      {showForm && (
        <div className="modal-backdrop" onClick={() => setShowForm(false)}>
          <div className="modal prod-modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setShowForm(false)} />
            <h2>{editing ? "Edit Product" : "New Product"}</h2>
            <form onSubmit={save}>
              {/* ASKED FIRST, BECAUSE IT DECIDES WHAT ELSE IS ASKED.
                  It was a dropdown in the third row, under Strength and
                  Dosage form - two fields that only exist because of the
                  answer to it. See KIND_FIELDS. */}
              <div className="field prod-kind">
                <label>What kind of line is this?</label>
                <div className="seg prod-kind-seg" role="radiogroup"
                     aria-label="What kind of line this is">
                  {Object.entries(KIND_FIELDS).map(([key, k]) => (
                    <button key={key} type="button" role="radio"
                            aria-checked={form.category === key}
                            title={k.hint}
                            className={form.category === key ? "on" : ""}
                            onClick={() => setForm({ ...form, category: key })}>
                      {k.label}
                    </button>
                  ))}
                </div>
                <span className="hint">{kindOf(form.category).hint}</span>
              </div>
              {/* TWO FACTS, NOT ONE FREE-TEXT LINE.
                  Asked for as "remove the 'name' entirely and put the
                  generic and the brand name". One field had to carry both,
                  and usually the strength and the pack as well -
                  "AMARIL 1MG TABS 30S(GLIMEPIRIDE)" - so a dispenser looking
                  for glimepiride had to know somebody had typed it in
                  brackets, and nothing could tell a brand from a molecule.

                  The stored `name` has not gone: 379 places read it, the
                  label prints it and a claim carries it. It is COMPOSED from
                  these two by the server - see `Product.compose_name` - so
                  the one rule lives in one place and the screen below only
                  shows what it will produce. */}
              <h3 className="form-head">What it is</h3>
              {/* A BRAND AND A MOLECULE, OR ONE PLAIN NAME.
                  Splitting the name in two is a MEDICINE's answer: a
                  dispenser substituting needs to know what the molecule is,
                  and the box says something else. A bottle of water, a box
                  of gloves and an airtime voucher have no molecule, and
                  asking a front-shop line for its "generic name" invites
                  somebody to type the product into the wrong box - which is
                  what happened, and is why this was reported as "it should
                  just take product name". The server composes `name` the
                  same way for every kind; what differs is what is asked. */}
              {kindOf(form.category).clinical ? (
                <div className="form-row">
                  <div className="field span-6">
                    <label htmlFor="p-generic">Generic name</label>
                    <input id="p-generic" data-caps value={form.generic_name}
                           onChange={set("generic_name")}
                           placeholder="The molecule, as a doctor writes it" />
                  </div>
                  <div className="field span-6">
                    <label htmlFor="p-brand">Brand name</label>
                    <input id="p-brand" data-caps value={form.brand_name}
                           onChange={set("brand_name")}
                           placeholder="As printed on the box, if any" />
                  </div>
                </div>
              ) : (
                <div className="form-row">
                  <div className="field span-12">
                    <label htmlFor="p-name">Product name</label>
                    <input id="p-name" data-caps value={form.name}
                           onChange={set("name")}
                           placeholder="As it should read on a shelf label and a receipt" />
                  </div>
                </div>
              )}
              <div className="field">
                {/* WHAT IT WILL BE CALLED, shown rather than typed.
                    Nobody has to work out the house rule for combining them,
                    and - the half that matters - an OLD product that has
                    neither keeps the name it already had, which this says
                    out loud instead of leaving the form looking empty. */}
                <span className="hint">
                  {!kindOf(form.category).clinical
                    ? (form.name.trim()
                        ? <>Filed as <b>{form.name.trim()}</b></>
                        : "Give it a product name.")
                    : composedName(form)
                      ? <>Filed as <b>{composedName(form)}</b></>
                      : "Give it a generic name, a brand name, or both."}
                  {kindOf(form.category).clinical
                    && !form.generic_name.trim() && !form.brand_name.trim()
                    && form.name
                    && <> — the name it already has, which nothing here changes.</>}
                </span>
                {/* What the catalogue already holds under this name, as it is
                    typed. It informs and never blocks - see the component.
                    `openEdit` is handed straight over: it already loads a
                    product into this very form, so "open this one" lands on
                    the line being duplicated rather than somewhere else. */}
                <AlreadyInTheCatalogue
                  name={kindOf(form.category).clinical
                        ? (composedName(form) || form.name)
                        : form.name}
                  editingId={editing?.id ?? null}
                  onOpen={openEdit}
                />
              </div>
              {/* EVERY ROW DIVIDES THE TWELVE COLUMNS EXACTLY, and that is
                  the whole of "symmetrical". A `.field` with no span takes
                  six, so a row of three put two on one line and left the
                  third beside a half-width hole - which is what Supplier
                  looked like, and Manufacturer, and "And in". The spans are
                  written out per row here, and they change with the fields
                  that are actually on screen, because a span that assumed a
                  field nobody is shown is the same hole again. */}
              {kindOf(form.category).clinical && (
              <div className="form-row">
                <div className="field span-3"><label>Strength</label><input value={form.strength} onChange={set("strength")} /></div>
                <div className="field span-3"><label>Dosage form</label><input data-caps value={form.dosage_form} onChange={set("dosage_form")} /></div>
                <div className="field span-3"><label>Pack size</label>
                  <input value={form.pack_size} onChange={set("pack_size")}
                         placeholder="30s, 500ml" />
                </div>
                <PerPackField form={form} set={set} span={3} />
              </div>
              )}
              {!kindOf(form.category).clinical && kindOf(form.category).stocked && (
                <div className="form-row">
                  <div className="field span-6"><label>Pack size</label>
                    <input value={form.pack_size} onChange={set("pack_size")}
                           placeholder="e.g. 500ml, 12s" />
                  </div>
                  <PerPackField form={form} set={set} span={6} />
                </div>
              )}
              <h3 className="form-head">How it is filed</h3>
              <div className="form-row">
                {kindOf(form.category).clinical && (
                <div className="field span-4">
                  <label>Schedule</label>
                  {/* WHAT "OTC" ACTUALLY MEANS, and why it is not a category.
                      A schedule of 0 or 1 is a medicine anybody may buy off
                      the shelf; 5 and above needs a register entry. The
                      counter question "is this over the counter" is answered
                      here, on the medicine, rather than by filing the
                      medicine somewhere that is not a medicine. */}
                  <Select
                    value={String(form.schedule)}
                    onChange={(v) => setForm({ ...form, schedule: Number(v) })}
                    options={[0, 1, 2, 3, 4, 5, 6].map((n) => ({
                      value: String(n),
                      label: sched(n),
                      // The register requirement belongs beside the schedule, not
                      // in the head of whoever is filling the form in.
                      hint: n >= 5 ? "controlled, register entry required" : undefined,
                    }))}
                  />
                </div>
                )}
                <div className={`field span-${kindOf(form.category).clinical ? 4 : 6}`}>
                  <label>Department</label>
                  <Select
                    value={String(form.category_id ?? "")}
                    onChange={(v) => set("category_id")({ target: { value: v } } as any)}
                    placeholder="None"
                    clearable
                    searchable
                    onCreate={newDepartment.onCreate}
                    createLabel={newDepartment.label}
                    options={newDepartment.with(departments.map((d) => ({
                      value: String(d.id),
                      label: d.name,
                      // Said here, where the filing decision is made: this is
                      // what puts a line in front of a dispenser, or keeps it
                      // in the shop.
                      hint: d.dispensable ? "dispensed here" : "shop only",
                    })))}
                  />
                </div>
                <div className={`field span-${kindOf(form.category).clinical ? 4 : 6}`}>
                  <label>Supplier</label>
                  <Select
                    value={String(form.supplier_id ?? "")}
                    onChange={(v) => set("supplier_id")({ target: { value: v } } as any)}
                    placeholder="None"
                    clearable
                    searchable
                    onCreate={newSupplier.onCreate}
                    createLabel={newSupplier.label}
                    options={newSupplier.with(suppliers.map((sup) => ({
                      value: String(sup.id), label: sup.name })))}
                  />
                </div>
              </div>
              <div className="form-row">
                {/* The code a funder adjudicates on. A tube of toothpaste is
                    not claimed from anybody. */}
                {kindOf(form.category).clinical && (
                  <div className="field span-4"><label>AHFoZ code</label><input value={form.nappi_code} onChange={set("nappi_code")} /></div>
                )}
                <div className={`field span-${kindOf(form.category).clinical ? 4 : 6}`}><label>Barcode</label><input value={form.barcode} onChange={set("barcode")} /></div>
                {/* MOVED UP OUT OF THE BIN ROW, where it was the fourth
                    field of four and came out alone on a second line next
                    to nothing. Who makes it belongs with the codes that
                    identify it, not with the shelf it stands on. */}
                <div className={`field span-${kindOf(form.category).clinical ? 4 : 6}`}>
                  <label>Manufacturer</label>
                  <input data-caps value={form.manufacturer} onChange={set("manufacturer")} />
                </div>
              </div>
              {kindOf(form.category).shelved && (
              <>
              <h3 className="form-head">Where it is kept</h3>
              <div className="form-row">
                <div className="field span-4">
                  <label>Bin location</label>
                  <input value={form.bin_location} onChange={set("bin_location")} placeholder="e.g. A3-04" />
                </div>
                {/* The other two places it is kept, if it is. Left blank on
                    almost every line: a product normally lives in one bin,
                    and these are for the one that is also in the back store
                    or the fridge. Stock is valued at the first.

                    THE HARD 140 PIXELS HAVE GONE. They made two boxes
                    narrower than every other box on the form while still
                    occupying a full half of the row, so the right-hand edge
                    of the dialog had two ragged steps in it. Optional is
                    said in the placeholder; it is not a reason to draw the
                    field differently. */}
                <div className="field span-4">
                  <label>Also in</label>
                  <input value={form.bin_location_2} onChange={set("bin_location_2")}
                         placeholder="optional" />
                </div>
                <div className="field span-4">
                  <label>And in</label>
                  <input value={form.bin_location_3} onChange={set("bin_location_3")}
                         placeholder="optional" />
                </div>
              </div>
              </>
              )}
              {/* COST FIRST, THEN THE MARKUP, THEN THE PRICE - the order
                  somebody actually arrives at a price in, and the order the
                  goods-receipt screen already asks in. It read price then
                  cost, which is the answer before the question. */}
              <h3 className="form-head">What it costs and sells for</h3>
              <PriceFields form={form} setForm={setForm} money={money} />
              {kindOf(form.category).stocked && (
              <>
              <h3 className="form-head">Stock levels</h3>
              <div className="form-row">
                {!editing && <div className="field span-3"><label>Opening stock</label><input type="number" value={form.quantity_on_hand} onChange={set("quantity_on_hand")} /></div>}
                {/* The floor and the ceiling. A floor alone answers "order
                    now" and never catches the opposite mistake: a line nobody
                    is selling, reordered to the same level every month until
                    there is a year of it on the shelf. */}
                {/* FOUR WHEN THERE IS AN OPENING STOCK TO ASK FOR, THREE
                    WHEN THERE IS NOT. Editing an existing line hides the
                    opening stock - the shelf is counted, not typed - so a
                    fixed quarter would have left a quarter of the row
                    empty on every edit, which is the commoner case. */}
                <div className={`field span-${editing ? 4 : 3}`}><label>Min level</label>
                  <input type="number" min={0} value={form.reorder_level}
                         onChange={set("reorder_level")} />
                  <span className="hint">At or below this it is on the reorder list.</span>
                </div>
                <div className={`field span-${editing ? 4 : 3}`}><label>Max level</label>
                  <input type="number" min={0} value={form.max_level ?? 0}
                         onChange={set("max_level")} />
                  <span className="hint">Leave at zero for no ceiling.</span>
                </div>
                <div className={`field span-${editing ? 4 : 3}`}><label>Reorder qty</label>
                  <input type="number" value={form.reorder_quantity} onChange={set("reorder_quantity")} />
                  <span className="hint">How many to put on an order.</span>
                </div>
              </div>
              </>
              )}
              <div className="modal-actions">
                <button type="submit">Save product</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {adjusting && (
        <div className="modal-backdrop" onClick={() => setAdjusting(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()} style={{ maxWidth: 440 }}>
            <ModalClose onClose={() => setAdjusting(null)} />
            <h2>Adjust stock for {adjusting.name}</h2>
            {/* The shelf this adjustment will actually move. An adjustment is
                drawn from one branch, so the group total was the wrong figure
                to put in front of somebody about to correct a count. */}
            <p className="muted">
              Currently {adjusting.here ?? adjusting.quantity_on_hand} on hand
              {adjusting.schedule >= 5
                && ` · ${sched(adjusting.schedule)} register entry will be recorded`}
            </p>
            <form onSubmit={applyAdjust}>
              <div className="field">
                <label>Type</label>
                <Select
                  value={adjType}
                  onChange={setAdjType}
                  options={[
                    { value: "receive", label: "Receive stock (+)" },
                    { value: "adjustment", label: "Adjustment (+/−)" },
                    { value: "return", label: "Customer return (+)" },
                  ]}
                />
              </div>
              {/* PACKS AND UNITS, in the order a shelf is read: the boxes
                  first, then what is loose beside them.

                  The second box appears only where a pack is more than one
                  unit. On a bottle of syrup the two are the same thing and a
                  second field would be a control that does nothing - and 84%
                  of this catalogue has no pack size recorded, so offering it
                  everywhere would be a box that is meaningless far more
                  often than it is useful.

                  The shelf is still kept in UNITS. This is a way of counting,
                  not a second kind of stock: the packs are multiplied out in
                  `applyAdjust` and what the server receives is what it
                  always received. */}
              <div className="field">
                <label>
                  Quantity{" "}
                  {adjType === "adjustment" ? "(use negative to write off)" : ""}
                </label>
                <div className="adj-two">
                  {Number(adjusting.units_per_pack || 1) > 1 && (
                    <label className="adj-part">
                      <input type="number" step={1} value={adjPacks}
                             aria-label={`Whole packs of ${adjusting.units_per_pack}`}
                             onChange={(e) => setAdjPacks(e.target.value)} />
                      <span className="adj-part-what">
                        pack{Number(adjPacks) === 1 ? "" : "s"} of{" "}
                        {adjusting.units_per_pack}
                      </span>
                    </label>
                  )}
                  <label className="adj-part">
                    <input type="number" step={1} value={adjQty}
                           aria-label="Units"
                           onChange={(e) => setAdjQty(e.target.value)} />
                    <span className="adj-part-what">units</span>
                  </label>
                </div>
                {/* THE FIGURE NOBODY TYPED, worked out while it can still be
                    corrected. Two boxes of thirty and seven loose is
                    sixty-seven, and sixty-seven is what moves. */}
                {Number(adjusting.units_per_pack || 1) > 1
                  && (adjPacks.trim() !== "" || adjQty.trim() !== "") && (
                  <p className="adj-in-other">
                    {(() => {
                      const each = Math.max(
                        1, Math.floor(Number(adjusting.units_per_pack) || 1));
                      const packs = Number(adjPacks || 0) || 0;
                      const units = Number(adjQty || 0) || 0;
                      const all = packs * each + units;
                      return `${packs ? `${packs} pack${packs === 1 ? "" : "s"} of ${each}` : ""}`
                        + `${packs && units ? " and " : ""}`
                        + `${units ? `${units} unit${Math.abs(units) === 1 ? "" : "s"}` : ""}`
                        + ` is ${all} unit${Math.abs(all) === 1 ? "" : "s"}`;
                    })()}
                  </p>
                )}
              </div>
              {(adjType === "receive" || adjType === "return") && adjusting.category !== "airtime" && (
                <div className="form-row">
                  <div className="field"><label>Batch number</label><input value={adjBatch} onChange={(e) => setAdjBatch(e.target.value)} placeholder="auto if blank" /></div>
                  <div className="field"><label>Expiry date</label><DateField value={adjExpiry} onChange={(e) => setAdjExpiry(e.target.value)} /></div>
                </div>
              )}
              <div className="field"><label>Notes</label><input value={adjNotes} onChange={(e) => setAdjNotes(e.target.value)} placeholder="e.g. Breakage, stocktake variance" /></div>
              <div className="modal-actions">
                <button type="submit">Apply</button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* AN UNRECOGNISED PACK, WITH BOTH ANSWERS IN ONE PLACE.

          Shown for a code from any of the four ways one arrives here: the
          scan box, a wedge, the camera, or a phone paired to this counter.
          They used to differ, and the phone was the one that said nothing at
          all. */}
      {unknown && (
        <AttachBarcode
          code={unknown.code}
          scope="catalogue"
          carried={{ batch: unknown.batch_number,
                     expiry: unknown.expiry_date }}
          onClose={() => setUnknown(null)}
          onAttached={(p) => {
            // Exactly where the successful scan would have gone, including
            // the batch and expiry the code carried. Teaching the catalogue
            // was the detour.
            setUnknown(null);
            setAdjusting(p);
            setAdjType("receive");
            setAdjQty(String(unknown.quantity_multiplier || 1));
            setAdjBatch(unknown.batch_number || "");
            setAdjExpiry(unknown.expiry_date || "");
            setAdjNotes("");
            load();
          }}
          /* Only for somebody who may add a line. Without the capability the
             door is not drawn at all, rather than drawn and refused by the
             server after they have filled the form in. */
          onNew={session.can("stock.create")
            ? () => newFromScan(unknown)
            : undefined}
        />
      )}
      {newDepartment.modal}
      {newSupplier.modal}
    </>
  );
}
