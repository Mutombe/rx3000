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
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useJitAdd } from "../hooks/useJitAdd";
import { readFormDraft, useFormDraft } from "../hooks/useFormDraft";
import { useSession } from "../session";
import NewMedicine, { type MedicineDraft } from "../components/NewMedicine";
import {
  Barcode,
  Check,
  Invoice,
  Package,
  Plus,
  Trash,
  Warning,
} from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import BusyButton from "../components/BusyButton";
import { useDownloads } from "../downloads";
import Field, { FormRow } from "../components/Field";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import Select, { Option } from "../components/Select";
import Th from "../components/Th";
import DateField from "../components/DateField";
import { Figure, GhostRows, ListSkeleton } from "../components/Skeleton";
import Pagination from "../components/Pagination";
import { useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import { useCan } from "../session";

/** What opening a delivery answers with: the supplier (made or matched),
 *  the receipt it opened, and where that receipt stands against the invoice.
 *  Three facts from one request, which is why the just-in-time add reads the
 *  reply rather than only the option it makes from it. */
interface Opened {
  supplier: Supplier;
  receipt: { id: number };
  standing: Standing;
}

interface Supplier {
  id: number;
  name: string;
}

/** A delivery somebody started and nobody signed for. */
interface StillOpen {
  id: number;
  grv_number: string;
  supplier: string;
  invoice_number: string;
  goods_total: number;
  lines: number;
  received_at: string;
  received_by: string;
  /** "open" while it is a draft somebody can carry on with, "received"
   *  once it has been signed off and the stock is somebody's to answer for. */
  status: string;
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
  const confirm = useConfirm();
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
  /** Which result the keyboard is on. Reset whenever the term
   *  changes, because the list underneath it has changed. */
  const [cursor, setCursor] = useState(0);
  const [found, setFound] = useState<Found[] | null>(null);
  const [picked, setPicked] = useState<Found | null>(null);
  /** The medicine being created because the search found none.
   *  Holds the typed draft, so a refusal hands the typing back rather
   *  than making somebody enter eight fields a second time - see
   *  `NewMedicine`'s `onRefused`. */
  const [making, setMaking] = useState<MedicineDraft | null>(null);
  const [packs, setPacks] = useState("");
  const [packCost, setPackCost] = useState("");
  const [markup, setMarkup] = useState("");
  const [packPrice, setPackPrice] = useState("");
  const [batch, setBatch] = useState("");
  const [expiry, setExpiry] = useState("");
  const [schedule, setSchedule] = useState("");
  /** Whether the lot being keyed arrived broken.
   *
   *  Per LOT, not per delivery: one crushed carton in a pallet of nine is the
   *  ordinary shape of this, and a flag on the whole receipt would either
   *  quarantine the eight that are fine or lose the one that is not. */
  const session = useSession();
  const [damaged, setDamaged] = useState(false);

  /** The line being booked in, kept across a walk away.
   *
   *  KEYED ON THE RECEIPT AND THE PRODUCT, which is the whole safety of it.
   *  A batch number and an expiry are facts about ONE carton. Restored onto
   *  a different medicine they are not merely stale, they are a lie about
   *  which box is on the shelf - and a batch is what a recall is run on. So
   *  the draft is named for the line it belongs to and a different line
   *  simply has no draft.
   *
   *  THE PACK COUNT IS KEPT HERE, where opening stock on a new product is
   *  not, and the difference is real rather than convenient: both are
   *  counts, but this one is a count of a carton that is still standing
   *  there, against this receipt, in this session. It is the same number
   *  they were part way through typing. An opening-stock figure restored an
   *  hour later is a count of a shelf that has been trading since.
   */
  const lineDraft = useFormDraft({
    name: `receive_line_${receiptId ?? 0}_${picked?.id ?? 0}`,
    userId: session.me?.id ?? null,
    form: { packs, packCost, markup, packPrice, batch, expiry, damaged },
    empty: { packs: "", packCost: "", markup: "", packPrice: "",
             batch: "", expiry: "", damaged: false },
    active: !!receiptId && !!picked,
  });
  const [adding, setAdding] = useState(false);
  const [stillOpen, setStillOpen] = useState<StillOpen[] | null>(null);
  /** WHICH PAGE OF THE DELIVERIES, and how many to a page.
   *
   *  The list was sliced to the first forty and the other pages did not
   *  exist: a pharmacy receiving ten vans a day loses last week inside a
   *  fortnight, and nothing on the screen said there was more. Paged the
   *  way every other list here is paged. */
  const [openPage, setOpenPage] = useState(1);
  const [openPerPage, setOpenPerPage] = useState(25);
  const { fetchFile } = useDownloads();
  //: The product whose catalogue record is being corrected, if any.
  const [editing, setEditing] = useState<Found | null>(null);
  //: The booked LINE being corrected, if any. Null while adding.
  const [correcting, setCorrecting] = useState<number | null>(null);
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

  /* WHAT IS ALREADY OPEN, asked on arrival.
   *
   *  A delivery stays open until somebody signs for it, and nothing on this
   *  screen used to say that one was. Starting a second against the same van
   *  is a receipt with half the cartons on it and another with the rest, and
   *  the invoice then agrees with neither. It is also the screen's own first
   *  question - "did yesterday's get finished?" - which it answered by showing
   *  an empty form.
   *
   *  Quiet, because the page works without it: a shop that cannot read this
   *  list can still book a delivery in, and an error here must not stand in
   *  front of somebody with a van at the door. */
  useEffect(() => {
    if (receiptId) return;
    let live = true;
    // DRAFTS AND SIGNED-OFF DELIVERIES TOGETHER, not just the open ones.
    //
    // This asked for `status=open` and so the list was only ever drafts -
    // which is why nothing on it could be labelled, and why a delivery that
    // had been signed off an hour ago could not have its note downloaded
    // without going and finding it somewhere else. The list says which each
    // one is; the label is the point.
    api.quiet<{ receipts?: StillOpen[] }>("/api/goods-receipts")
      /* NOT `.slice(0, 40)`. The pager below is what decides how much of
         this is on screen, and cutting the list here made the last page of
         a busy fortnight simply not exist. */
      .then((got) => { if (live) setStillOpen(got?.receipts ?? []); })
      .catch(() => { if (live) setStillOpen([]); });
    return () => { live = false; };
  }, [receiptId]);

  /** The page of deliveries on screen, and what the pager says about it. */
  const openPages = Math.max(
    1, Math.ceil((stillOpen?.length ?? 0) / openPerPage));
  const openHere = (stillOpen ?? []).slice((openPage - 1) * openPerPage,
                                           openPage * openPerPage);
  const openMeta = {
    total: stillOpen?.length ?? 0, page: openPage, pages: openPages,
    per_page: openPerPage,
    showing_from: (stillOpen?.length ?? 0) === 0
      ? 0 : (openPage - 1) * openPerPage + 1,
    showing_to: Math.min(stillOpen?.length ?? 0, openPage * openPerPage),
  };

  /** Read the list again. The effect above owns the first read; this is for
   *  after something on the list changes under it. */
  const loadOpen = useCallback(() => {
    api.quiet<{ receipts?: StillOpen[] }>("/api/goods-receipts")
      .then((got) => setStillOpen(got?.receipts ?? []))
      .catch(() => undefined);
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

  /** A WHOLESALER NOBODY HAS BOUGHT FROM BEFORE, MADE PROPERLY, HERE.
   *
   *  This screen could already create one, and created a NAME and nothing
   *  else - `supplier_for` took a string. `useJitAdd` is the pattern the rest
   *  of the product uses for exactly this, and its own first line is "they
   *  type the name of the wholesaler on the delivery note in their hand": it
   *  was written with this case in mind and this screen never used it.
   *
   *  A telephone number is not paperwork here. It is who gets rung when the
   *  delivery is short, and the delivery note in somebody's hand at the
   *  counter is the one moment it is to hand. Asked for once, now, or chased
   *  for a fortnight later.
   *
   *  STILL THROUGH THE RECEIVING ENDPOINT, not `/api/suppliers`, for the
   *  reason the old code gave and which has not changed: the name is matched
   *  case- and spacing-insensitively against what is on file, so the same
   *  wholesaler keyed twice in a week is one supplier and not two - and the
   *  same call opens the delivery, so there is no window in which a supplier
   *  exists with no receipt against it. That is why `after` is read for the
   *  receipt: the reply carries three things and the picker only wants one.
   */
  const newSupplier = useJitAdd<Opened>({
    noun: "supplier",
    path: "/api/goods-receipts",
    option: (got) => ({ value: String(got.supplier.id),
                        label: got.supplier.name }),
    fields: [
      { key: "supplier_name", label: "Name", required: true },
      { key: "phone", label: "Telephone", kind: "tel",
        hint: "Who is rung when a delivery is short" },
      { key: "contact_person", label: "Their rep",
        placeholder: "Who stands at the counter" },
      { key: "account_number", label: "Our account with them",
        placeholder: "As it appears on their invoice" },
      { key: "payment_terms", label: "Terms",
        placeholder: "30 days, cash on delivery…" },
    ],
    // The delivery's own facts ride along, so the receipt opens against the
    // supplier in the same request rather than in a second one that can fail
    // on its own.
    body: (v) => ({
      ...v,
      invoice_number: invoiceNumber.trim(),
      invoice_total: invoiceTotal.trim() === "" ? null : Number(invoiceTotal),
      delivery_note: deliveryNote.trim(),
    }),
    after: (got) => {
      setSuppliers((rows) => {
        const kept = (rows ?? []).filter((r) => r.id !== got.supplier.id);
        return [...kept, got.supplier].sort((a, b) => a.name.localeCompare(b.name));
      });
      setReceiptId(got.receipt.id);
      setStanding(got.standing);
      scanBox.current?.focus();
    },
  });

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

  /** Carry on with a delivery somebody left open.
   *
   *  WHAT THIS REPLACES. Resuming was possible and invisible: choosing the
   *  same supplier in the form below picked the open receipt back up, "for
   *  eight hours, and only the person who opened it". Nothing on the screen
   *  said so, so the way a half-finished delivery was actually resumed was
   *  by keying it again from the top - which is a second receipt against one
   *  invoice, which agrees with neither.
   */
  async function resume(row: StillOpen) {
    try {
      const got = await api.get<Standing>(
        `/api/goods-receipts/${row.id}/standing`);
      setReceiptId(row.id);
      setStanding(got);
      scanBox.current?.focus();
    } catch (err) {
      toast.error(errorText(err));
    }
  }

  /** The note or the voucher, as a file.
   *
   *  DOWNLOADED, NOT PRINTED, and through `fetchFile` for the reason the
   *  transfer feed gives: the desktop shell has no downloads folder of its
   *  own, so a bare anchor lands on the till and does nothing at all.
   */
  /** Throw away a delivery nobody is going to finish.
   *
   *  CONFIRMED WHERE THERE IS SOMETHING TO LOSE. An empty draft is a row
   *  and a number and costs nothing to recreate; one with lines on it has
   *  stock on a shelf behind it, and taking that back off is the part
   *  somebody should agree to rather than discover.
   */
  async function dropDraft(row: StillOpen) {
    if (row.lines && !(await confirm({
      title: `Throw away ${row.grv_number}?`,
      body: `${row.lines} line(s) have been booked in against it. They come `
            + `back off the shelf, the way a mis-keyed line does. This `
            + `cannot be undone.`,
      confirmLabel: "Throw it away",
      destructive: true,
    }))) return;
    try {
      const out = await api.delete<{ lines_reversed: number }>(
        `/api/goods-receipts/${row.id}`);
      toast.ok(out.lines_reversed
        ? `${row.grv_number} thrown away. ${out.lines_reversed} line(s) came `
          + `back off the shelf.`
        : `${row.grv_number} thrown away.`);
      loadOpen();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function paper(row: StillOpen, which: "receival-note" | "grv") {
    await fetchFile(
      `/api/goods-receipts/${row.id}/${which}.pdf`,
      which === "grv" ? "the goods received voucher" : "the receival note",
      `${row.grv_number || "delivery"}-${which}.pdf`);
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
    // AND WHAT WAS BEING TYPED FOR THIS LINE LAST TIME, OVER THE TOP.
    //
    // After the catalogue's defaults, not instead of them: a draft holds
    // only what somebody actually typed, so a field they never reached
    // keeps the sensible starting figure rather than being blanked. Read
    // through `readFormDraft` rather than the hook's `restore`, because the
    // hook is bound to the line that is open and this is the moment a
    // different one becomes open.
    const kept = readFormDraft<{
      packs: string; packCost: string; markup: string; packPrice: string;
      batch: string; expiry: string; damaged: boolean;
    }>(`receive_line_${receiptId ?? 0}_${row.id}`, session.me?.id ?? null);
    if (kept) {
      if (kept.packs !== undefined) setPacks(kept.packs);
      if (kept.packCost !== undefined) setPackCost(kept.packCost);
      if (kept.markup !== undefined) setMarkup(kept.markup);
      if (kept.packPrice !== undefined) setPackPrice(kept.packPrice);
      if (kept.batch !== undefined) setBatch(kept.batch);
      if (kept.expiry !== undefined) setExpiry(kept.expiry);
      if (kept.damaged !== undefined) setDamaged(kept.damaged);
      toast.ok("Picked up where you left off on this line.");
    }
    // BACK TO GOOD FOR THE NEXT CARTON. A condition left standing from the
    // last lot would quarantine the rest of the pallet silently, which is
    // the one way this control could do real harm.
    setDamaged(false);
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
        // THE SAME DEAD END AS THE SEARCH, AND THE COMMONER ONE.
        //
        // A scan is what actually happens at a van: somebody points the
        // gun at a carton. This answered "add the product first" in a
        // toast that vanishes, with the barcode still in the box and
        // nowhere to go. It opens the same dialog the search does, and
        // carries the scanned code in - a barcode read off the carton is
        // the one field nobody should have to type twice.
        setMaking({
          name: /^\d{8,14}$/.test(typed) ? "" : typed,
          barcode: /^\d{8,14}$/.test(typed) ? typed : "",
          strength: "", dosage_form: "", schedule: "",
          pack_size: "", units_per_pack: 1,
          unit_price: 0, cost_price: 0,
          quantity: "", batch: "", expiry: "",
        } as MedicineDraft);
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

  /** Put a booked line back into the form, to correct it.
   *
   *  WHAT THIS REPLACES, AND WHY IT IS NOT A SECOND FORM. A line that was
   *  booked in could only be deleted. So a cost a cent out meant taking the
   *  stock off the shelf and retyping the packs, the cost, the markup, the
   *  batch, the expiry and the condition - six fields to fix one - and what
   *  people actually do with that is leave it wrong.
   *
   *  The form above already asks for all six in the order a carton is read.
   *  This fills it from the line and remembers which line is being
   *  corrected; `addLine` then saves to the line instead of making another.
   */
  function editLine(line: Booked) {
    if (line.line_id === null) return;
    setPicked({ id: line.product_id, name: line.name,
                units_per_pack: line.per_pack });
    setPacks(String(line.packs ?? ""));
    setPackCost(line.pack_cost === null ? "" : String(line.pack_cost));
    setPackPrice(line.pack_price === null ? "" : String(line.pack_price));
    setMarkup(line.markup === null || line.markup === undefined
              ? "" : String(line.markup));
    setBatch(line.batch ?? "");
    setExpiry(line.expiry ?? "");
    setCorrecting(line.line_id);
    scanBox.current?.focus();
  }

  async function addLine() {
    if (!receiptId || !picked) return;
    const n = Number(packs);
    if (!Number.isFinite(n) || n <= 0) {
      toast.warn("Say how many packs arrived."); return;
    }
    setAdding(true);
    try {
      // CORRECTING ONE, OR ADDING ONE. The same six fields either way, so
      // the same form and the same submit - only the verb and the row it
      // lands on differ. The server reverses the old line and re-books it,
      // so the stock ledger reads as one correction rather than as a
      // deletion somebody did not explain.
      if (correcting !== null) {
        const fixed = await api.put<{ line_id: number; says: string[];
                                      standing: Standing }>(
          `/api/goods-receipts/${receiptId}/lines/${correcting}`,
          { packs: n,
            pack_cost: packCost.trim() === "" ? 0 : Number(packCost),
            pack_price: packPrice.trim() === "" ? null : Number(packPrice),
            markup_pct: markup.trim() === "" ? null : Number(markup),
            batch_number: batch.trim(), expiry_date: expiry || null,
            schedule, condition: damaged ? "damaged" : "good" });
        setLines((rows) => rows.map((row) => row.line_id === correcting
          ? { ...row, line_id: fixed.line_id ?? row.line_id, packs: n,
              pack_cost: Number(packCost) || 0,
              pack_price: packPrice.trim() === "" ? row.pack_price
                                                 : Number(packPrice),
              markup: markup.trim() === "" ? null : Number(markup),
              batch: batch.trim(), expiry, says: fixed.says ?? [] }
          : row));
        setStanding(fixed.standing);
        setCorrecting(null);
        setPicked(null);
        setPacks(""); setPackCost(""); setMarkup(""); setPackPrice("");
        setBatch(""); setExpiry(""); setSchedule(""); setDamaged(false);
        toast.ok("Line corrected.");
        return;
      }
      const got = await api.post<{ line_id: number;
                                   product: { name: string; per_pack: number;
                                              pack_price: number };
                                   says: string[]; standing: Standing }>(
        `/api/goods-receipts/${receiptId}/lines`,
        { product_id: picked.id, packs: n,
          pack_cost: packCost.trim() === "" ? 0 : Number(packCost),
          pack_price: packPrice.trim() === "" ? null : Number(packPrice),
          batch_number: batch.trim(), expiry_date: expiry || null,
          schedule, condition: damaged ? "damaged" : "good" });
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
      // SPENT THE MOMENT IT IS BOOKED IN. The line is on the receipt now;
      // a draft that outlived it would put this carton's batch number into
      // the next one's form.
      lineDraft.clear();
      setPicked(null);
      setPacks(""); setPackCost(""); setMarkup(""); setPackPrice("");
      setBatch(""); setExpiry(""); setSchedule(""); setDamaged(false);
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
        <PageHead title="Receive Stock"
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
      {/* THE HEAD, AND THE PILL THAT USED TO SIT IN IT.
          A count chip read "booked" beside an empty grey box from the moment
          the page opened, because `Figure` is a skeleton until its value
          arrives and nothing is booked until somebody starts a delivery. A
          skeleton belongs where a value is on its way (scoped-loading-is-the-
          rule); this one was waiting for an act, not for a server, so on an
          untouched screen it read as a component that had failed. It appears
          now when there is a delivery to count. */}
      <PageHead
        {...(receiptId && standing ? { eyebrow: standing.grv_number } : {})}
        title={<><Package size={22} weight="duotone" /> Receive Stock</>}
        hint={"A delivery that arrived without a purchase order behind it. "
          + "Open one, scan the cartons onto it, and sign for it against the "
          + "supplier's own invoice total."}
        count={receiptId
          ? <><Figure ready={!!standing} w="9ch">
              {standing ? money(booked) : null}
            </Figure> booked</>
          : undefined}
      />


      <Panel title="The delivery"
        hint={"Key the invoice total before the first carton. Everything after "
          + "it is checked against that figure while the person who brought "
          + "it is still here."}>
        <FormRow>
          <Field label="Supplier" span={3} required>
            <Select
              value={supplierId}
              onChange={setSupplierId}
              options={newSupplier.with(supplierOptions)}
              searchable
              disabled={!!receiptId}
              placeholder={suppliers === null ? "Reading the list…" : "Who delivered"}
              onCreate={newSupplier.onCreate}
              createLabel={newSupplier.label}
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
          {/* FOUR EVEN QUARTERS. They were 4 / 3 / 3 / 2, which draws four
              boxes of four different widths with no reason on the screen for
              any of them, and the hint under the third made that column taller
              than its neighbours as well. Four questions of the same kind, in
              one row, at one width - which is what the transfer note does and
              what makes it read as designed rather than assembled. */}
          <Field label="Delivery note" span={3}>
            <input value={deliveryNote} disabled={!!receiptId}
              onChange={(e) => setDeliveryNote(e.target.value)}
              placeholder="The driver's" />
          </Field>
        </FormRow>
      </Panel>

      {/* WHAT SOMEBODY ELSE LEFT OPEN, UNDER THE FORM THAT STARTS A NEW ONE.
          This sat ABOVE the form, on the argument that a delivery nobody
          signed for should be read before a second one is opened against
          the same van. Asked to turn it round, and the request is right:
          the errand somebody comes to this page for is the van on the
          floor now, and a list of what is already done in front of it
          makes every visit scroll past history to reach the work.
          The warning is not lost with the position - a draft says so on
          its own row, and Carry on is the control that actually prevents
          the second receipt against one invoice. */}
      {/* DRAWN WHILE IT IS READING, not conditional on having arrived.
          `stillOpen` starts null and the panel was hidden until the answer
          came back, so the page was a form and then, a moment later, a form
          with a table above it - the jump this product's skeletons exist to
          stop. The heading and the column heads are drawn at once because
          they are the same on every visit; only the rows wait, which is
          what `scoped-loading-is-the-rule` means. */}
      {!receiptId && (stillOpen === null || stillOpen.length > 0) && (
        <Panel title="Recent deliveries"
          hint={"A delivery stays a DRAFT until it is signed off, and a "
            + "draft can be carried on with later - press Carry on rather "
            + "than starting a second against the same invoice, because two "
            + "receipts against one invoice agree with neither. The receival "
            + "note is priced at cost and at retail; the voucher is what "
            + "went on the shelf, by batch, for accounts."}>
          <table className="dt">
            <thead><tr>
              <Th className="col-code">Delivery</Th>
              <Th>Supplier</Th>
              <Th className="col-code">Invoice</Th>
              <Th className="num col-count">Lines</Th>
              <Th className="num col-money">Booked</Th>
              <Th>Opened by</Th>
              <Th className="col-said">Standing</Th>
              {/* THE ACTIONS LAST AND PINNED RIGHT, which is where every
                  other table in the product keeps them. `actions` is the
                  class that column is already styled by - `col-actions`
                  looks right and has no rule anywhere, which is a dead
                  class and an unstyled column. */}
              <Th className="actions" />
            </tr></thead>
            {stillOpen === null ? (
              <GhostRows cols={8} rows={4}
                         widths={["70%", "60%", "60%", "40%", "50%", "55%",
                                  "45%", "90%"]} />
            ) : (
            <tbody>
              {openHere.map((r) => {
                const draft = r.status !== "received";
                return (
                <tr key={r.id}>
                  {/* IN THE COLOURS THE REST OF THE PRODUCT USES. A
                      delivery is a document and a supplier is money going
                      out, and this table named both in the same grey - so
                      the one screen a buyer reads down all morning taught
                      none of the four colours every other screen teaches.
                      See `entityTone.ts`. */}
                  <td className="mono ent-script">{r.grv_number}</td>
                  <td className="ent-money">
                    {r.supplier || <span className="muted">no supplier on it</span>}
                  </td>
                  <td className="mono">
                    {r.invoice_number || "no invoice number yet"}
                  </td>
                  <td className="num">{r.lines}</td>
                  <td className="num">{money(r.goods_total)}</td>
                  <td>{r.received_by || "not recorded"}</td>
                  <td>
                    {/* SAID IN A WORD, not inferred from an empty column.
                        A delivery is either still being keyed or it has been
                        signed for, and which it is decides whether anybody
                        may still touch it. */}
                    <span className={draft ? "chip warn" : "chip ok"}>
                      {draft ? "Draft" : "Completed"}
                    </span>
                  </td>
                  {/* NO WRAPPER ROUND THESE BUTTONS, and the reason is
                      written forty lines into styles.css by whoever hit it
                      before: `:has(td.actions button + button)` looks for a
                      button FOLLOWING a button, and a wrapper hides that, so
                      the column is never sized for the pair and takes the
                      11rem a column that says nothing is given. Three
                      buttons in 11rem wrapped "Carry on" onto its own line
                      and made every draft row taller than the rows around
                      it. Direct children is how every other action column in
                      the product is written, and `--actions-w: 19rem`
                      applies by itself. */}
                  <td className="actions">
                    {draft && (
                      <BusyButton className="btn small"
                        onClick={() => resume(r)}>
                        Carry on
                      </BusyButton>
                    )}
                    <BusyButton className="btn ghost small"
                      disabled={!r.lines}
                      title={r.lines ? "" : "Nothing has been booked in yet"}
                      onClick={() => paper(r, "receival-note")}>
                      Receival note
                    </BusyButton>
                    {/* THROWN AWAY ONLY WHILE IT IS A DRAFT. A delivery
                        that has been signed off is the record of goods that
                        arrived and money that is owed; it is corrected line
                        by line, never deleted. Until now there was no way to
                        be rid of an abandoned one either, so this list grew
                        a tail of half-keyed deliveries - one of them a
                        supplier typed as "123445" - and nobody could tell an
                        unfinished delivery from a forgotten one. */}
                    {draft && (
                      <BusyButton className="btn ghost small is-danger"
                        title={r.lines
                          ? `Throw this draft away. The ${r.lines} line(s) `
                            + `already booked come back off the shelf.`
                          : "Throw this empty draft away."}
                        onClick={() => dropDraft(r)}>
                        Delete
                      </BusyButton>
                    )}
                    <BusyButton className="btn ghost small"
                      disabled={!r.lines}
                      title={r.lines ? "" : "Nothing has been booked in yet"}
                      onClick={() => paper(r, "grv")}>
                      GRV
                    </BusyButton>
                  </td>
                </tr>
              ); })}
            </tbody>
            )}
          </table>
          {/* Under the table, on its own line. Only where there is more
              than one page: a pager over eleven deliveries is furniture. */}
          {stillOpen !== null && stillOpen.length > openPerPage && (
            <Pagination meta={openMeta} onPage={setOpenPage}
                        onPerPage={(size) => { setOpenPerPage(size);
                                               setOpenPage(1); }}
                        noun="delivery" />
          )}
        </Panel>
      )}

      {/* THE ACT AT THE FOOT, WITH WHAT IS STILL MISSING BESIDE IT.
          It sat inside the card, under the fields, where a primary button
          reads as belonging to the row above it rather than to the screen.
          The transfer note puts the same pair - the sentence saying what is
          still needed, and the one button - in a foot of its own, and that is
          the shape being matched. */}
      {!receiptId && (
        <div className="card sheet-foot">
          <p className="muted">
            {!supplierId
              ? "Say who delivered, and the delivery opens."
              : invoiceTotal.trim() === ""
                ? "Their invoice total is best keyed before the first carton, "
                  + "while the driver is still here - but it can be keyed "
                  + "later."
                : "Ready. Every carton scanned after this is checked against "
                  + money(Number(invoiceTotal)) + "."}
          </p>
          <button className="btn primary" onClick={open} disabled={opening}>
            <Invoice /> {opening ? "Opening…" : "Start this delivery"}
          </button>
        </div>
      )}

      {receiptId && (
        <Panel title="What came off the van"
          hint={"Scan the carton. Costs and prices are PER PACK, which is how "
            + "the invoice states them; the pack size is shown on each line."}>
          <FormRow>
            <Field label="Scan or search" span={6}>
              <div className="rcv-scan">
                <Barcode />
                {/* DOWN GOES INTO THE RESULTS, which is what a hand
                    reaching for the next carton expects: type, look, down,
                    Enter. The keys are answered here and marked used, so
                    the product-wide field flow stands aside - it would
                    otherwise read Down as "the field below this one" and
                    leave the list behind. */}
                <input ref={scanBox} value={term} autoFocus
                  onChange={(e) => { setTerm(e.target.value); setCursor(0); }}
                  onKeyDown={(e) => {
                    const hits = found ?? [];
                    if (e.key === "ArrowDown" && hits.length) {
                      e.preventDefault();
                      setCursor((c) => Math.min(c + 1, hits.length - 1));
                      return;
                    }
                    if (e.key === "ArrowUp" && hits.length) {
                      e.preventDefault();
                      setCursor((c) => Math.max(c - 1, 0));
                      return;
                    }
                    if (e.key === "Enter") {
                      e.preventDefault();
                      // A list on screen means the cursor has already
                      // chosen; only an empty list falls through to the
                      // scan, which is what a barcode gun sends.
                      if (hits.length) pick(hits[Math.min(cursor, hits.length - 1)]);
                      else submitScan();
                      return;
                    }
                    if (e.key === "Escape" && hits.length) {
                      e.preventDefault(); setTerm(""); setCursor(0);
                    }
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
              </tr></thead>
              <tbody>
                {found.map((row, i) => (
                  /* THE WHOLE ROW IS THE BUTTON. A 90px target at the far
                     right of a line somebody is already reading is the
                     slowest part of booking a carton in, and the column it
                     occupied is better spent saying what the pack holds -
                     which is the figure the next field asks for. */
                  <tr key={row.id}
                      className={`rcv-hit${i === cursor ? " on" : ""}`}
                      tabIndex={0} role="button"
                      aria-label={`Choose ${row.name}`}
                      onMouseEnter={() => setCursor(i)}
                      onClick={() => pick(row)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault(); pick(row);
                        }
                      }}>
                    <td>{row.name}</td>
                    <td className="mono">{row.stock_code || row.barcode
                      || "no code on file"}</td>
                    <td className="num">
                      <b>{row.units_per_pack || 1}</b>
                      <span className="muted rcv-hit-unit">to a pack</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {/* A SEARCH THAT FINDS NOTHING IS THE START OF A PIECE OF WORK.
              This said "Add the product first - a delivery cannot invent
              one", which is true and was also the end of the road: the van
              is at the door, the carton is in somebody's hand, and the
              answer was to abandon the receipt, go to the stock screen,
              make the line, come back and start again. What actually
              happens then is that the carton goes on a shelf and somebody
              books it in later, or nobody does.

              The same `useJitAdd` pattern this page already uses for a
              supplier, and the same dialog the dispensary counter uses for
              a medicine it has never heard of - which asks for exactly what
              a delivery needs: the name, the strength, the pack and what it
              costs. Its own stock fields are left empty, because the packs
              that arrived are booked in by this screen a moment later and
              counting them twice is how a shelf gains a delivery. */}
          {found && found.length === 0 && term.trim().length >= 2 && (
            <p className="muted rcv-nothing">
              Nothing in the catalogue answers to “{term.trim()}”.
              <button className="btn small" onClick={() => setMaking({
                name: term.trim(), strength: "", dosage_form: "",
                schedule: "", pack_size: "", units_per_pack: 1,
                unit_price: 0, cost_price: 0,
                quantity: "", batch: "", expiry: "",
              })}>
                <Plus /> Add it to the catalogue
              </button>
            </p>
          )}

          {picked && (() => {
            const needsSchedule = !(picked.schedule_code || "").trim();
            const lotSpan = needsSchedule ? 3 : 4;
            return (
            <>
              {/* THE CARTON IN HAND, AND THE WAY BACK OUT OF IT.
                  "Not this one" was a word-button at the foot of the
                  panel, a whole form away from the name it undoes and
                  sitting beside the one button that commits - two
                  opposite acts, the same size, side by side. The way out
                  belongs beside the thing it discards, and it is a bin,
                  which needs no reading. */}
              {/* A FULL ROW EITHER WAY. The schedule is asked only when the
                  catalogue has none, so the lot row is three fields or four,
                  and three quarters of a row with a quarter of a hole at the
                  end is the ragged edge this whole pass is about. */}
              <div className="rcv-picked">
                <div className="rcv-picked-what">
                  <h4>{picked.name}</h4>
                  <p className="rcv-picked-facts">
                    <b>{picked.units_per_pack || 1}</b> to a pack
                    <span className="rcv-dot" aria-hidden>·</span>
                    {picked.schedule_code || "no schedule recorded"}
                    {picked.stock_code && (
                      <>
                        <span className="rcv-dot" aria-hidden>·</span>
                        <span className="mono">{picked.stock_code}</span>
                      </>
                    )}
                  </p>
                </div>
                {/* CORRECT THE RECORD, NOT JUST REJECT THE CARTON.
                    There was one button here and it meant "wrong product".
                    The commonest reason a delivery stalls is not the wrong
                    product, it is the RIGHT product with a pack size, a
                    schedule or a price that is wrong on the catalogue - and
                    the only way to fix that was to leave the delivery, go to
                    the product page, find it, fix it, come back and start
                    again. Both buttons are here now, in the order they are
                    reached for. */}
                <button type="button" className="btn ghost small"
                        title="Correct this medicine's catalogue record"
                        onClick={() => setEditing(picked)}>
                  Edit
                </button>
                <button type="button" className="btn ghost icon-only rcv-drop"
                        title="Not this one - put the carton back"
                        aria-label="Not this one"
                        onClick={() => { setPicked(null); setCursor(0);
                                         scanBox.current?.focus(); }}>
                  <Trash size={15} />
                </button>
              </div>
              {/* TWO ROWS OF MEANING, NOT ONE ROW OF SIX.
                  Eight fields at span 2 drew six boxes across the top and two
                  across a second row with half of it empty, and three of the
                  six carried a hint, so the first row came out with three tall
                  columns and three short ones. They are two different
                  questions: what this carton cost and what it sells for, then
                  what is true of this particular lot. One row each, in even
                  quarters, which is the rhythm the transfer note reads in. */}
              <FormRow>
                <Field label="Packs" span={3} required>
                  <input value={packs} inputMode="numeric" autoFocus
                    onChange={(e) => setPacks(e.target.value)}
                    placeholder="0" />
                </Field>
                <Field label="Cost a pack" span={3} required
                  hint="As invoiced.">
                  <input value={packCost} inputMode="decimal"
                    onChange={(e) => typedCost(e.target.value)}
                    placeholder="0.00" />
                </Field>
                <Field label="Markup %" span={3}
                  hint="Fills the price.">
                  <input value={markup} inputMode="decimal"
                    onChange={(e) => typedMarkup(e.target.value)}
                    placeholder="0" />
                </Field>
                <Field label="Sells for a pack" span={3}
                  hint="Fills the markup.">
                  <input value={packPrice} inputMode="decimal"
                    onChange={(e) => typedPrice(e.target.value)}
                    placeholder="0.00" />
                </Field>
              </FormRow>
              <FormRow>
                <Field label="Batch" span={lotSpan}>
                  <input value={batch}
                    onChange={(e) => setBatch(e.target.value)}
                    placeholder="On the carton" />
                </Field>
                <Field label="Expires" span={lotSpan}>
                  <DateField value={expiry}
                    onChange={(e) => setExpiry(e.target.value)} />
                </Field>
                {/* BESIDE THE BATCH AND THE EXPIRY, because it is the same
                    kind of fact: something true of THIS lot rather than of
                    the delivery or of the catalogue. */}
                <Field label="Condition" span={lotSpan}>
                  <Select
                    value={damaged ? "damaged" : "good"}
                    onChange={(v) => setDamaged(v === "damaged")}
                    options={[
                      { value: "good", label: "Good" },
                      { value: "damaged", label: "Damaged" },
                    ]}
                    ariaLabel="The condition this lot arrived in" />
                </Field>
                {needsSchedule && (
                  <Field label="Schedule" span={3}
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
              {damaged && (
                /* SAID BEFORE THE BUTTON IS PRESSED, not discovered after.
                   "Received" and "received and held" are different outcomes
                   and the second one is the surprising one: the packs go on
                   the books and do NOT go on the shelf. Somebody who meant
                   to book good stock and left this on Damaged should find
                   out here, not when the line will not dispense. */
                <p className="warn">
                  <Warning /> Booked in and held, so these packs cannot be
                  dispensed. They go on the books at cost so the credit can
                  be claimed off the supplier - which is lost if damage is
                  written off at the door instead.
                </p>
              )}
              {Number(packPrice) > 0 && Number(packCost) > 0
                && Number(packPrice) < Number(packCost) && (
                <p className="warn">
                  <Warning /> Priced below cost: every pack sold loses{" "}
                  {money(Number(packCost) - Number(packPrice))}.
                </p>
              )}
              {/* ON A ROW WITH A GAP IN IT. The two were loose siblings, so
                  they sat shoulder to shoulder with nothing between them and
                  took whatever baseline the text around them had. Reported
                  as wanting them "spaced between them and horizontally
                  aligned", and `.btn-row` is what every other pair of
                  actions in the product already uses for exactly that. */}
              {/* ONE ACT AT THE FOOT, because only one of them belongs
                  here. Discarding the carton is beside the carton's name
                  above, where it cannot be pressed by somebody reaching
                  for Book this in. */}
              <div className="btn-row rcv-actions">
                <button className="btn primary" onClick={addLine} disabled={adding}>
                  <Check /> {correcting !== null
                    ? (adding ? "Saving…" : "Save the correction")
                    : (adding ? "Booking in…" : "Book this in")}
                </button>
                {/* A WAY BACK OUT. Somebody who presses Edit on the wrong
                    line has filled the form with it, and without this the
                    only escape is to save a correction they did not mean. */}
                {correcting !== null && (
                  <button className="btn ghost" disabled={adding}
                    onClick={() => {
                      setCorrecting(null); setPicked(null);
                      setPacks(""); setPackCost(""); setMarkup("");
                      setPackPrice(""); setBatch(""); setExpiry("");
                      setSchedule(""); setDamaged(false);
                    }}>
                    Leave it as it was
                  </button>
                )}
              </div>
            </>
            );
          })()}
        </Panel>
      )}

      {receiptId && (
        <Panel title="Booked in so far">
          {lines.length === 0 ? (
            /* CARRIED ON, NOT EMPTY. Choosing a supplier who already has a
               delivery open re-opens that one - which is the right thing and
               left this table saying "nothing booked in" over a totals strip
               reading 1,240.50. The receipt's own count is what is true; the
               table is only what THIS sitting has added. */
            <p className="muted">
              {(standing?.lines ?? 0) > 0
                ? `${standing?.lines} line(s) are already on `
                  + `${standing?.grv_number} from earlier. They are counted in `
                  + "the totals below; anything scanned now is added here."
                : `Nothing booked in against ${standing?.grv_number} yet.`}
            </p>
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
                        <div className="btn-row">
                          {/* CORRECT IT, OR TAKE IT OFF. Both, because they
                              are different intentions and only one of them
                              was possible. */}
                          <button className="btn ghost small"
                            title="Correct this line"
                            onClick={() => editLine(l)}>
                            Edit
                          </button>
                          <button className="btn ghost icon-only rcv-drop"
                            title="Keyed in error - take this line off again"
                            aria-label={`Take ${l.name} off again`}
                            onClick={() => dropLine(l, i)}>
                            <Trash size={15} />
                          </button>
                        </div>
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

          {/* NOT OFFERED UNTIL THERE IS SOMETHING TO SIGN FOR.
              A fresh delivery showed "Sign for this delivery" over a strip
              reading "Difference -1,240.50" before a single carton had been
              scanned - the loudest control on the screen, pointed at an empty
              receipt, next to a figure that looks like a fault. Signing there
              books nothing in and closes the delivery against the whole
              invoice.

              The same row otherwise, so the two panels' actions line up with
              each other rather than each sitting however its own siblings left
              it. */}
          {(lines.length > 0 || (standing?.lines ?? 0) > 0) && (
          <div className="btn-row rcv-actions">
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
          </div>
          )}
        </Panel>
      )}

      {!receiptId && suppliers === null && (
        <Panel title="Suppliers"><ListSkeleton rows={3} /></Panel>
      )}

      {/* The just-in-time supplier's own dialog. It draws nothing until
          somebody types a wholesaler the list does not hold. */}
      {newSupplier.modal}

      {/* AND THE SAME FOR A MEDICINE THE CATALOGUE HAS NEVER HEARD OF.
          Straight onto the line being booked in: the errand was never "add
          a product", it was "receive this carton", and making the record is
          a step inside it. `pick` is the same call the search results make,
          so a medicine created here lands exactly where one chosen from the
          list does - with its pack size and its costs already filled in
          from what was just typed. */}
      {making && (
        <NewMedicine
          draft={making}
          onClose={() => setMaking(null)}
          onAdded={(product) => {
            setMaking(null);
            pick(product as unknown as Found);
          }}
          onRefused={(draft) => setMaking(draft)}
        />
      )}

      {/* THE SAME DIALOG, CORRECTING INSTEAD OF CREATING. It closes on the
          press and the saved record replaces the picked one when it lands,
          so the pack size and the prices under the form are the corrected
          ones without anybody re-picking the carton. */}
      {editing && (
        <NewMedicine
          editing={{ id: editing.id, name: editing.name }}
          draft={{
            name: editing.name,
            strength: "",
            dosage_form: "",
            // THE SEARCH ROW'S OWN FIELD NAMES. `Found` holds `cost_price` and
            // `unit_price` - both PER PACK, as the product record does -
            // and the schedule only as its letter code. This dialog asks
            // for the rank, so it opens blank and the person sets it,
            // which is the honest rendering of "we hold a letter, not a
            // number".
            schedule: "",
            pack_size: "",
            units_per_pack: editing.units_per_pack || 1,
            unit_price: editing.unit_price ?? 0,
            cost_price: editing.cost_price ?? 0,
            barcode: editing.barcode ?? "",
            quantity: "",
            batch: "",
            expiry: "",
          }}
          onClose={() => setEditing(null)}
          onAdded={(product) => {
            setEditing(null);
            pick(product as unknown as Found);
          }}
          onRefused={() => setEditing(null)}
        />
      )}
    </div>
  );
}
