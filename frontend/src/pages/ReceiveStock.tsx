/** Booking in a delivery that arrived with no purchase order behind it.
 *
 *  WHY THIS SCREEN EXISTS. Stock could only be received against a purchase
 *  order — `stock_router.receive_order` walks `order.items` — so a rep who
 *  turns up with six lines and an invoice, which is ordinary trade here, had
 *  to be preceded by an order keyed for goods already on the counter. The
 *  server side of this was always there: `GoodsReceipt.order_id` is nullable
 *  and says in its own comment that "stock does arrive with no order behind
 *  it", and `grv.open_for` has always taken `order=None`. Only the door was
 *  missing.
 *
 *  WHAT THE PERSON DOING THIS IS ACTUALLY DOING. Standing at a counter with
 *  a carton in one hand and an invoice in the other, with somebody waiting
 *  for a signature. So:
 *
 *  THE INVOICE TOTAL IS KEYED FIRST, before the first carton, and the
 *  running total is beside it from then on. The whole value of typing it is
 *  that the arithmetic is checked WHILE THE REP IS STILL THERE — afterwards
 *  a mis-keyed cost is a credit to chase rather than a line to query.
 *
 *  A SUPPLIER NOBODY HAS BOUGHT FROM BEFORE IS ADDED HERE. Sending somebody
 *  to the Suppliers screen mid-delivery is how a delivery ends up booked
 *  against whichever supplier was nearest in the list, which is worse than
 *  a thin record because it is a wrong one.
 *
 *  THE SCANNER IS THE DEFAULT WAY IN, with search beside it rather than
 *  instead of it. The barcode is on the carton; the catalogue number is on a
 *  screen nobody is looking at.
 *
 *  A LINE TAKES EITHER A MARKUP OR A PRICE and fills in the other as you
 *  type. Received cost is the only moment a selling price can be set from
 *  real money rather than guessed at, and the counter thinks in both — "put
 *  forty on it" and "it has to come out at 42" are the same sentence.
 *
 *  EVERYTHING IS PER PACK. `cost_price` and `unit_price` are pack figures on
 *  the server (`per_unit()` divides by `per_pack`), a delivery is counted in
 *  packs and an invoice is priced in packs, so nothing on this screen is a
 *  unit figure and no label here says "each". The units-per-pack is shown
 *  beside the line so the two are never confused.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import {
  Barcode,
  Check,
  Invoice,
  Plus,
  Trash,
  Warning,
} from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import Field, { FormRow } from "../components/Field";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import Select, { Option } from "../components/Select";
import Th from "../components/Th";
import DateField from "../components/DateField";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useCan } from "../session";

interface Supplier {
  id: number;
  name: string;
}

interface Found {
  id: number;
  name: string;
  stock_code?: string;
  barcode?: string;
  units_per_pack?: number;
  cost_price?: number;
  unit_price?: number;
  schedule_code?: string;
}

interface Booked {
  line_id: number | null;
  product_id: number;
  name: string;
  per_pack: number;
  packs: number;
  pack_cost: number;
  pack_price: number | null;
  markup: number | null;
  batch: string;
  expiry: string;
  says: string[];
}

interface Standing {
  grv_number: string;
  status: string;
  lines: number;
  packs: number;
  booked_total: number;
  invoice_total: number | null;
  difference: number | null;
  agrees: boolean | null;
  says: string;
}

/** The categories this pharmacy files against, FROM THE SERVER.
 *
 *  WHAT WAS HERE, AND WHY A HARD-CODED LIST WAS THE WRONG SHAPE.
 *
 *  This file carried its own list, under a comment claiming it was "the
 *  schedules a Zimbabwean pharmacy actually files against". It offered GSL,
 *  P, PP, S1, S2, S3 and S4 — South African schedule numbers, none of which
 *  exist in Zimbabwean law — and it labelled PP "pharmacist prescribed",
 *  which is a different thing from prescription preparation, the category PP
 *  actually names. A dispenser booking in a delivery was choosing from
 *  another country's classification and the screen was telling them it was
 *  theirs.
 *
 *  The jurisdiction pack has held the real categories all along; nothing
 *  asked it. It is one fetch, and it means the day a category changes, or
 *  this product opens in a second country, no screen has to be found and
 *  edited. `least-ui-most-abstraction`: if the system can work it out, it
 *  works it out.
 *
 *  Only offered where the catalogue is silent — the server refuses to
 *  overwrite a schedule it already holds, because a keying slip must not be
 *  able to unschedule a controlled medicine.
 */
type ScheduleOption = {
  code: string;
  label: string;
  schedule: number;
  requires_prescription: boolean;
};

const AS_FILED: Option = { value: "", label: "As the catalogue has it" };

export default function ReceiveStock() {
  const toast = useToast();
  const mayReceive = useCan("stock.count_in");

  const [schedules, setSchedules] = useState<ScheduleOption[] | null>(null);
  const [suppliers, setSuppliers] = useState<Supplier[] | null>(null);
  const [supplierId, setSupplierId] = useState("");
  const [invoiceNumber, setInvoiceNumber] = useState("");
  const [invoiceTotal, setInvoiceTotal] = useState("");
  const [deliveryNote, setDeliveryNote] = useState("");

  const [receiptId, setReceiptId] = useState<number | null>(null);
  const [standing, setStanding] = useState<Standing | null>(null);
  const [lines, setLines] = useState<Booked[]>([]);
  const [opening, setOpening] = useState(false);

  //: The line being keyed. One at a time, because the carton in the hand is
  //: one carton, and a grid of empty rows is a form rather than a counter.
  const [term, setTerm] = useState("");
  const [found, setFound] = useState<Found[] | null>(null);
  const [picked, setPicked] = useState<Found | null>(null);
  const [packs, setPacks] = useState("");
  const [packCost, setPackCost] = useState("");
  const [markup, setMarkup] = useState("");
  const [packPrice, setPackPrice] = useState("");
  const [batch, setBatch] = useState("");
  const [expiry, setExpiry] = useState("");
  const [schedule, setSchedule] = useState("");
  const [adding, setAdding] = useState(false);
  const scanBox = useRef<HTMLInputElement>(null);

  /* The categories, once, from the jurisdiction pack.
   *
   *  A quiet GET: the screen works without it - the schedule is optional and
   *  the catalogue usually already knows - so a failure here must not put an
   *  error in front of somebody booking in a delivery. The field simply does
   *  not offer a choice, which is the honest rendering of "we could not ask".
   */
  useEffect(() => {
    let live = true;
    api.quiet<{ schedule_options?: ScheduleOption[] }>("/api/jurisdiction")
      .then((got) => { if (live) setSchedules(got?.schedule_options ?? []); })
      .catch(() => { if (live) setSchedules([]); });
    return () => { live = false; };
  }, []);

  useEffect(() => {
    api.get<Supplier[]>("/api/suppliers")
      .then((rows) => setSuppliers(rows ?? []))
      .catch(() => setSuppliers([]));
  }, []);

  //: Search as it is typed, and a scanned barcode arrives as a whole string
  //: followed by Enter — which `submitScan` takes, so a scan never waits for
  //: a search to come back.
  useEffect(() => {
    const q = term.trim();
    if (q.length < 2) { setFound(null); return; }
    let live = true;
    const timer = setTimeout(() => {
      api.get<Found[]>(`/api/products?q=${encodeURIComponent(q)}&limit=8`)
        .then((rows) => { if (live) setFound(rows ?? []); })
        .catch(() => { if (live) setFound([]); });
    }, 180);
    return () => { live = false; clearTimeout(timer); };
  }, [term]);

  const supplierOptions: Option[] = useMemo(
    () => (suppliers ?? []).map((s) => ({ value: String(s.id), label: s.name })),
    [suppliers]);

  async function makeSupplier(name: string) {
    //: Created through the receiving endpoint rather than the Suppliers one,
    //: so the name is matched case- and spacing-insensitively against what
    //: is already on file and the same wholesaler keyed twice in a week is
    //: one supplier, not two.
    setSupplierId("");
    setInvoiceNumber((n) => n);
    try {
      const got = await api.post<{ supplier: Supplier; receipt: { id: number };
                                   standing: Standing }>(
        "/api/goods-receipts",
        { supplier_name: name, invoice_number: invoiceNumber.trim(),
          invoice_total: invoiceTotal.trim() === "" ? null : Number(invoiceTotal),
          delivery_note: deliveryNote.trim() });
      setSuppliers((rows) => {
        const kept = (rows ?? []).filter((r) => r.id !== got.supplier.id);
        return [...kept, got.supplier].sort((a, b) => a.name.localeCompare(b.name));
      });
      setSupplierId(String(got.supplier.id));
      setReceiptId(got.receipt.id);
      setStanding(got.standing);
      toast.ok(`${got.supplier.name} added, and this delivery is open against it.`);
      scanBox.current?.focus();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  /** Send a corrected invoice total to the delivery that is already open.
   *
   *  A total keyed before the first carton is the figure every line is
   *  checked against, and it is also the figure most likely to be mis-typed.
   *  Worse, a supplier added on the spot opens the delivery in the same call
   *  that creates them - before the total has been typed at all - so without
   *  this the running total had nothing to compare itself to for the whole
   *  delivery, which is the entire point of the screen.
   */
  async function pushTotal() {
    if (!receiptId || !supplierId) return;
    const typed = invoiceTotal.trim();
    if (typed === "") return;
    if (Number(typed) === (standing?.invoice_total ?? null)) return;
    try {
      const got = await api.post<{ standing: Standing }>(
        "/api/goods-receipts",
        { supplier_id: Number(supplierId), invoice_total: Number(typed),
          invoice_number: invoiceNumber.trim() });
      setStanding(got.standing);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function open() {
    if (!supplierId) { toast.warn("Say which supplier this delivery is from."); return; }
    setOpening(true);
    try {
      const got = await api.post<{ receipt: { id: number }; standing: Standing }>(
        "/api/goods-receipts",
        { supplier_id: Number(supplierId), invoice_number: invoiceNumber.trim(),
          invoice_total: invoiceTotal.trim() === "" ? null : Number(invoiceTotal),
          delivery_note: deliveryNote.trim() });
      setReceiptId(got.receipt.id);
      setStanding(got.standing);
      scanBox.current?.focus();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setOpening(false);
    }
  }

  /** Picking a product fills the line from the catalogue, as a starting point.
   *
   *  The cost and the price it already holds are what this product cost and
   *  sold for LAST time, which is the right first guess and is overwritten by
   *  whatever the invoice in somebody's hand says.
   */
  function pick(row: Found) {
    setPicked(row);
    setTerm("");
    setFound(null);
    const cost = Number(row.cost_price || 0);
    const price = Number(row.unit_price || 0);
    setPackCost(cost > 0 ? cost.toFixed(2) : "");
    setPackPrice(price > 0 ? price.toFixed(2) : "");
    setMarkup(cost > 0 && price > 0
      ? (((price / cost) - 1) * 100).toFixed(1) : "");
    setPacks("");
    setBatch("");
    setExpiry("");
    setSchedule("");
  }

  /** A scan: resolve the whole string, rather than wait on the search. */
  async function submitScan() {
    const typed = term.trim();
    if (!typed) return;
    if (found && found.length === 1) { pick(found[0]); return; }
    try {
      const rows = await api.get<Found[]>(
        `/api/products?q=${encodeURIComponent(typed)}&limit=2`);
      if (rows && rows.length === 1) { pick(rows[0]); return; }
      if (!rows || rows.length === 0) {
        toast.warn(`Nothing in the catalogue answers to ${typed}. Add the `
          + `product first — a delivery cannot invent one, because nothing `
          + `here would know what it is.`);
        return;
      }
      setFound(rows);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  //: THE TWO WAYS OF SAYING THE SAME THING, each filling the other in. The
  //: price wins where both are given, on the server too, because a price is
  //: what will be charged and a markup is a way of arriving at one.
  function typedMarkup(value: string) {
    setMarkup(value);
    const cost = Number(packCost);
    const pct = Number(value);
    if (cost > 0 && value.trim() !== "" && Number.isFinite(pct)) {
      setPackPrice((cost * (1 + pct / 100)).toFixed(2));
    }
  }

  function typedPrice(value: string) {
    setPackPrice(value);
    const cost = Number(packCost);
    const price = Number(value);
    if (cost > 0 && value.trim() !== "" && Number.isFinite(price)) {
      setMarkup((((price / cost) - 1) * 100).toFixed(1));
    }
  }

  function typedCost(value: string) {
    setPackCost(value);
    const cost = Number(value);
    const pct = Number(markup);
    if (cost > 0 && markup.trim() !== "" && Number.isFinite(pct)) {
      setPackPrice((cost * (1 + pct / 100)).toFixed(2));
    }
  }

  /* "As the catalogue has it" is always first and always available, because
   * leaving the schedule alone is the right answer for almost every line and
   * must not depend on a fetch having come back. */
  const scheduleChoices: Option[] = useMemo(() => [
    AS_FILED,
    ...(schedules ?? []).map((o) => ({
      value: o.code,
      label: `${o.code} — ${o.label.toLowerCase()}`,
    })),
  ], [schedules]);

  async function addLine() {
    if (!receiptId || !picked) return;
    const n = Number(packs);
    if (!Number.isFinite(n) || n <= 0) {
      toast.warn("Say how many packs arrived."); return;
    }
    setAdding(true);
    try {
      const got = await api.post<{ line_id: number;
                                   product: { name: string; per_pack: number;
                                              pack_price: number };
                                   says: string[]; standing: Standing }>(
        `/api/goods-receipts/${receiptId}/lines`,
        { product_id: picked.id, packs: n,
          pack_cost: packCost.trim() === "" ? 0 : Number(packCost),
          pack_price: packPrice.trim() === "" ? null : Number(packPrice),
          batch_number: batch.trim(), expiry_date: expiry || null,
          schedule });
      setLines((rows) => [...rows, {
        line_id: got.line_id ?? null,
        product_id: picked.id,
        name: got.product.name,
        per_pack: got.product.per_pack,
        packs: n,
        pack_cost: Number(packCost) || 0,
        pack_price: got.product.pack_price ?? null,
        markup: markup.trim() === "" ? null : Number(markup),
        batch: batch.trim(),
        expiry,
        says: got.says ?? [],
      }]);
      setStanding(got.standing);
      (got.says ?? []).forEach((s) => toast.warn(s));
      setPicked(null);
      setPacks(""); setPackCost(""); setMarkup(""); setPackPrice("");
      setBatch(""); setExpiry(""); setSchedule("");
      scanBox.current?.focus();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setAdding(false);
    }
  }

  /** Take a carton that was keyed in error back off the shelf.
   *
   *  Reversed on the server rather than quietly deleted: the goods WERE
   *  booked in, so something has to take them out again and leave the same
   *  trail, or the stock figure and the movement log disagree and the next
   *  count has no explanation for the difference.
   */
  async function dropLine(line: Booked, at: number) {
    if (!receiptId || line.line_id === null) return;
    try {
      const got = await api.delete<{ standing: Standing }>(
        `/api/goods-receipts/${receiptId}/lines/${line.line_id}`);
      setLines((rows) => rows.filter((_r, i) => i !== at));
      setStanding(got.standing);
      toast.ok(`${line.name} taken back off — `
        + `${line.packs * line.per_pack} off the shelf again.`);
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  async function signOff(force: boolean) {
    if (!receiptId) return;
    try {
      const got = await api.post<{ standing: Standing; message: string }>(
        `/api/goods-receipts/${receiptId}/sign-off`,
        { force,
          invoice_number: invoiceNumber.trim() || undefined,
          invoice_total: invoiceTotal.trim() === "" ? undefined : Number(invoiceTotal) });
      setStanding(got.standing);
      toast.ok(got.message);
      setReceiptId(null);
      setLines([]);
    } catch (err) {
      const text = errorText(err);
      //: THE REFUSAL IS THE USEFUL PART, so it is shown as what it is and the
      //: way past it appears beside the total rather than in a dialog that
      //: has to be dismissed before the numbers can be looked at again.
      toast.warn(text);
    }
  }

  const booked = standing?.booked_total ?? 0;
  const stated = invoiceTotal.trim() === "" ? null : Number(invoiceTotal);
  const gap = stated === null ? null : Math.round((booked - stated) * 100) / 100;

  if (!mayReceive) {
    return (
      <div className="page">
        <PageHead title="Receive stock"
          sub="Booking a delivery onto the shelf." />
        <Panel title="Not yours to do">
          <p>Booking stock in is held by whoever counts it. Ask a manager to
            give you stock receiving if this is your job now.</p>
        </Panel>
      </div>
    );
  }

  return (
    <div className="page">
      <PageHead
        title="Receive stock"
        sub="A delivery that arrived without a purchase order behind it."
        count={<><Figure ready={!!standing} w="9ch">
          {standing ? money(booked) : null}
        </Figure> booked</>}
      />

      <Panel title="The delivery"
        hint={"Key the invoice total before the first carton. Everything after "
          + "it is checked against that figure while the person who brought "
          + "it is still here."}>
        <FormRow>
          <Field label="Supplier" span={4} required>
            <Select
              value={supplierId}
              onChange={setSupplierId}
              options={supplierOptions}
              searchable
              disabled={!!receiptId}
              placeholder={suppliers === null ? "Reading the list…" : "Who delivered"}
              onCreate={makeSupplier}
              createLabel={(typed) => `Add ${typed} as a supplier`}
              ariaLabel="Supplier"
            />
          </Field>
          <Field label="Their invoice number" span={3}>
            <input value={invoiceNumber} disabled={!!receiptId}
              onChange={(e) => setInvoiceNumber(e.target.value)}
              placeholder="As written on it" />
          </Field>
          <Field label="What the invoice totals" span={3}
            hint="Correctable while the delivery is open.">
            <input value={invoiceTotal} inputMode="decimal"
              onChange={(e) => setInvoiceTotal(e.target.value)}
              onBlur={pushTotal}
              placeholder="0.00" />
          </Field>
          <Field label="Delivery note" span={2}>
            <input value={deliveryNote} disabled={!!receiptId}
              onChange={(e) => setDeliveryNote(e.target.value)}
              placeholder="The driver's" />
          </Field>
        </FormRow>
        {!receiptId ? (
          <button className="btn primary" onClick={open} disabled={opening}>
            <Invoice /> {opening ? "Opening…" : "Start this delivery"}
          </button>
        ) : (
          <p className="muted">
            {standing?.grv_number} is open. Scan the cartons.
          </p>
        )}
      </Panel>

      {receiptId && (
        <Panel title="What came off the van"
          hint={"Scan the carton. Costs and prices are PER PACK, which is how "
            + "the invoice states them; the pack size is shown on each line."}>
          <FormRow>
            <Field label="Scan or search" span={6}>
              <div className="rcv-scan">
                <Barcode />
                <input ref={scanBox} value={term} autoFocus
                  onChange={(e) => setTerm(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") { e.preventDefault(); submitScan(); }
                  }}
                  placeholder="Barcode, stock code or name" />
              </div>
            </Field>
          </FormRow>

          {found && found.length > 0 && !picked && (
            <table className="dt">
              <thead><tr>
                <Th className="col-med">Medicine</Th>
                <Th className="col-code">Code</Th>
                <Th className="num col-count">Per pack</Th>
                <Th className="col-count" />
              </tr></thead>
              <tbody>
                {found.map((row) => (
                  <tr key={row.id}>
                    <td>{row.name}</td>
                    <td>{row.stock_code || row.barcode
                      || "no code on file"}</td>
                    <td className="num">{row.units_per_pack || 1}</td>
                    <td className="num">
                      <button className="btn small" onClick={() => pick(row)}>
                        <Plus /> This one
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {found && found.length === 0 && term.trim().length >= 2 && (
            <p className="muted">
              Nothing in the catalogue answers to “{term.trim()}”. Add the
              product first — a delivery cannot invent one, because nothing
              here would know what it is.
            </p>
          )}

          {picked && (
            <>
              <h4>{picked.name}
                <span className="muted">
                  {" "}· {picked.units_per_pack || 1} to a pack
                  {picked.schedule_code
                    ? ` · ${picked.schedule_code}`
                    : " · no schedule recorded"}
                </span>
              </h4>
              <FormRow>
                <Field label="Packs" span={2} required>
                  <input value={packs} inputMode="numeric" autoFocus
                    onChange={(e) => setPacks(e.target.value)}
                    placeholder="0" />
                </Field>
                <Field label="Cost a pack" span={2} required
                  hint="As invoiced.">
                  <input value={packCost} inputMode="decimal"
                    onChange={(e) => typedCost(e.target.value)}
                    placeholder="0.00" />
                </Field>
                <Field label="Markup %" span={2}
                  hint="Fills the price.">
                  <input value={markup} inputMode="decimal"
                    onChange={(e) => typedMarkup(e.target.value)}
                    placeholder="0" />
                </Field>
                <Field label="Sells for a pack" span={2}
                  hint="Fills the markup.">
                  <input value={packPrice} inputMode="decimal"
                    onChange={(e) => typedPrice(e.target.value)}
                    placeholder="0.00" />
                </Field>
                <Field label="Batch" span={2}>
                  <input value={batch}
                    onChange={(e) => setBatch(e.target.value)}
                    placeholder="On the carton" />
                </Field>
                <Field label="Expires" span={2}>
                  <DateField value={expiry}
                    onChange={(e) => setExpiry(e.target.value)} />
                </Field>
                {!(picked.schedule_code || "").trim() && (
                  <Field label="Schedule" span={4}
                    hint="The catalogue has none for this one.">
                    <Select value={schedule} onChange={setSchedule}
                      options={scheduleChoices} ariaLabel="Schedule" />
                  </Field>
                )}
              </FormRow>
              {Number(packs) > 0 && Number(packCost) > 0 && (
                <p className="muted">
                  {Number(packs)} pack(s) at {money(Number(packCost))} is{" "}
                  {money(Number(packs) * Number(packCost))}, and puts{" "}
                  {Number(packs) * (picked.units_per_pack || 1)} on the shelf.
                </p>
              )}
              {Number(packPrice) > 0 && Number(packCost) > 0
                && Number(packPrice) < Number(packCost) && (
                <p className="warn">
                  <Warning /> Priced below cost: every pack sold loses{" "}
                  {money(Number(packCost) - Number(packPrice))}.
                </p>
              )}
              <button className="btn primary" onClick={addLine} disabled={adding}>
                <Check /> {adding ? "Booking in…" : "Book this in"}
              </button>
              <button className="btn" onClick={() => setPicked(null)}>
                Not this one
              </button>
            </>
          )}
        </Panel>
      )}

      {receiptId && (
        <Panel title="Booked in so far">
          {lines.length === 0 ? (
            <p className="muted">Nothing booked in against{" "}
              {standing?.grv_number} yet.</p>
          ) : (
            <table className="dt">
              <thead><tr>
                <Th className="col-med">Medicine</Th>
                <Th className="num col-count">Packs</Th>
                <Th className="num col-count">Per pack</Th>
                <Th className="num col-money">Cost a pack</Th>
                <Th className="num col-money">Sells for</Th>
                <Th className="col-code">Batch</Th>
                <Th className="num col-money">Line</Th>
                <Th className="col-count" />
              </tr></thead>
              <tbody>
                {lines.map((l, i) => (
                  <tr key={`${l.product_id}-${i}`}>
                    <td>{l.name}</td>
                    <td className="num">{l.packs}</td>
                    <td className="num">{l.per_pack}</td>
                    <td className="num">{money(l.pack_cost)}</td>
                    <td className="num">{l.pack_price === null
                      ? "left as it was" : money(l.pack_price)}</td>
                    <td>{l.batch || "none on the carton"}</td>
                    <td className="num">{money(l.packs * l.pack_cost)}</td>
                    <td className="num">
                      {l.line_id === null ? null : (
                        <button className="btn small" title="Keyed in error"
                          onClick={() => dropLine(l, i)}>
                          <Trash /> Off again
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {/* THE RECONCILIATION, WHICH IS THE POINT OF THE SCREEN. */}
          <div className="rcv-totals">
            <div><span>Booked in</span>
              <Figure ready={!!standing} w="9ch">{money(booked)}</Figure></div>
            <div><span>Their invoice</span>
              <strong>{stated === null
                ? "not keyed yet" : money(stated)}</strong></div>
            <div><span>Difference</span>
              <strong>{gap === null ? "nothing to compare"
                : gap === 0 ? "none — they agree"
                : money(gap)}</strong></div>
          </div>
          {standing?.says && <p className={standing.agrees === false
            ? "warn" : "muted"}>{standing.says}</p>}

          <button className="btn primary" onClick={() => signOff(false)}>
            <Check /> Sign for this delivery
          </button>
          {standing?.agrees === false && (
            //: OVERRULABLE, AND THE OVERRULE IS RECORDED against the receipt
            //: with the name of whoever did it. A wall here would send the
            //: counter to book the difference in as a fictional line.
            <button className="btn" onClick={() => signOff(true)}>
              Sign anyway — the invoice is the one that is wrong
            </button>
          )}
        </Panel>
      )}

      {!receiptId && suppliers === null && (
        <Panel title="Suppliers"><GhostRows rows={3} cols={2} /></Panel>
      )}
    </div>
  );
}
