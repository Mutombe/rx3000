/** Building a quotation: add the products, set the quantities, price it, send it.
 *
 *  THE WHOLE REQUIREMENT WAS "MINIMUM WORK". She comes here to add products
 *  and their quantities, type over the prices where she wants to, change the
 *  wording where she wants to, look at it, and hand it over. Everything else
 *  this screen could reasonably ask for is already filled in when it opens:
 *  the number, today's date, a validity date a month out, the bank details
 *  and the standard terms.
 *
 *  SO NOTHING IS REQUIRED BEFORE THE FIRST LINE. No customer, no company
 *  record, no reference. A form that insists on who it is for before it will
 *  take a product is a form that sends somebody back to Word, and half of
 *  these go to a clinic nobody has set up as a customer yet.
 *
 *  A LINE SAVES WHEN IT LOSES FOCUS, not on a Save button. The quantity and
 *  the price are the two fields that get changed most, often several times
 *  while somebody works out what to offer, and a screen that needs a press
 *  after each one is a screen where the last change is the one that gets
 *  lost.
 *
 *  THE PREVIEW IS THE REAL DOCUMENT. Not a rendering of it in HTML that
 *  approximates the paper — the actual PDF the customer will receive, in a
 *  frame. The thing it replaced was a picture of a document, and the most
 *  valuable property here is that what is on the screen IS what goes out.
 *
 *  HEADINGS ARE A LINE TYPE. Theirs has "IV SOLUTIONS" sitting above a group
 *  and it is how a forty-line quotation stays readable. A heading carries no
 *  quantity and no price and spans the table on the paper.
 */
import { useDownloads } from "../downloads";
import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  ArrowLeft,
  ArrowUp,
  ArrowDown,
  Download,
  Eye,
  FilePdf,
  PaperPlaneTilt,
  Plus,
  Receipt,
  TextAa,
  Trash,
} from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import Field, { FormRow } from "../components/Field";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import Select, { Option } from "../components/Select";

/** The five a quotation can be in, which is the server's own list -
 *  `quotations_router.STATUSES`. Written out rather than fetched: the
 *  endpoint already returns them on the list screen, and a dropdown that
 *  waits on a round trip to know its own options is a dropdown that is
 *  empty when somebody opens it. The server refuses anything not on its
 *  list, so this cannot drift into inventing a state. */
const STANDINGS: Option[] = [
  { value: "draft", label: "Draft" },
  { value: "sent", label: "Sent" },
  { value: "accepted", label: "Accepted" },
  { value: "declined", label: "Declined" },
  { value: "expired", label: "Expired" },
];
import DateField from "../components/DateField";
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";
import Th from "../components/Th";
import Choice from "../components/Choice";
import { Block } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useConfirm } from "../components/Confirm";
import { useCan } from "../session";

interface Line {
  id: number;
  is_heading: boolean;
  description: string;
  pack: string;
  /** Whether this line's Qty counts PACKS or single units. The `pack` field
   *  above is the wording the customer reads - "AMP", "200ML" - and is free
   *  text; this is the fact the price was copied against. */
  sold_as: "pack" | "unit";
  quantity: number | null;
  unit_price: number | null;
  line_total: number | null;
  was_priced_at: number | null;
  product_id: number | null;
}

interface Section {
  title: string;
  lines: Line[];
  subtotal: number;
  count: number;
}

interface Quote {
  number: string;
  status: string;
  quoted_on: string;
  valid_until: string;
  holds_until_said: string;
  currency: string;
  also_currency: string;
  also_rate: number | null;
  customer: {
    name: string; address: string; contact: string;
    reference: string; company_id: number | null;
  };
  from: { name: string; address: string; phone: string; branch: string };
  //: OPTIONAL, because the API deploys separately from the desktop shell and
  //: a till running yesterday's build must not break on a field it has never
  //: seen.
  subject?: string;
  sections?: Section[];
  lines: Line[];
  count: number;
  total: number;
  tax_percent?: number | null;
  tax?: number | null;
  due?: number;
  /** What the customer has already handed over, and how. A deposit is a
   *  fact about the document - no drawer in this system moved - so it is
   *  printed and subtracted, never recorded as a payment. */
  paid?: number;
  paid_note?: string;
  /** What is left. Equal to `due` where nothing has been paid. */
  balance?: number;
  /** A deposit larger than the bill, said as itself rather than as a
   *  negative balance that invites a refund at a confused counter. */
  overpaid?: number;
  also_total: number | null;
  also_balance?: number | null;
  banking: string;
  terms: string;
  notes: string;
  prepared_by: string;
}

interface Found {
  id: number;
  name: string;
  stock_code?: string;
  unit_price?: number;
  units_per_pack?: number;
}

interface Company { id: number; name: string }

export default function QuotationDetail() {
  const { id } = useParams<{ id: string }>();
  const quoteId = Number(id);
  const [q, setQ] = useState<Quote | null>(null);
  const [companies, setCompanies] = useState<Company[]>([]);
  const [search, setSearch] = useState("");
  const [found, setFound] = useState<Found[]>([]);
  const [qty, setQty] = useState("1");
  // PACKS OR SINGLE UNITS, and it STAYS where it was put. A quotation for a
  // clinic is usually all one way - sixty of this, ninety of that - so asking
  // again on every line would be asking the same question six times.
  const [basis, setBasis] = useState<"pack" | "unit">("pack");
  const [freeText, setFreeText] = useState("");
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
  const { fetchFile } = useDownloads();
  const confirm = useConfirm();
  const navigate = useNavigate();
  const mayQuote = useCan("stock.price");
  const searchBox = useRef<HTMLInputElement>(null);

  const load = useCallback(() => {
    api.get<Quote>(`/api/quotations/${quoteId}`)
      .then(setQ)
      .catch((e) => toast.error(errorText(e)));
  }, [quoteId, toast]);

  useEffect(load, [load]);

  useEffect(() => {
    api.get<Company[]>("/api/crm/companies")
      .then((r) => setCompanies(Array.isArray(r) ? r : []))
      .catch(() => setCompanies([]));
  }, []);

  /* Searching the catalogue. Debounced, because this runs as she types and
     the counter's connection is the slow part, not the query. */
  useEffect(() => {
    const wanted = search.trim();
    if (wanted.length < 2) { setFound([]); return; }
    const timer = window.setTimeout(() => {
      api.get<Found[]>(`/api/products?q=${encodeURIComponent(wanted)}&limit=8`)
        .then((r) => setFound(Array.isArray(r) ? r : []))
        .catch(() => setFound([]));
    }, 220);
    return () => window.clearTimeout(timer);
  }, [search]);

  /** Every write goes through here so the screen always holds the server's
   *  arithmetic rather than its own. The totals on a quotation are the thing
   *  a customer argues about; two places working them out is one place to be
   *  wrong in. */
  /** Bill an accepted quotation.
   *
   *  NOT THROUGH `push`, WHICH IS THE TRAP HERE. `push` takes whatever comes
   *  back and puts it in state as the quotation - every other call on this
   *  page answers with one - and this answers with a SALE. Pushed through
   *  there, the screen would quietly replace the quotation it is showing
   *  with an invoice shaped nothing like it, and every field on the page
   *  would read undefined.
   *
   *  So it reloads instead, which is also what the screen needs: the
   *  quotation's own status has changed to invoiced and the buttons above
   *  depend on it.
   */
  async function bill() {
    setBusy(true);
    try {
      const said = await api.post<{ sale_number: string; message: string }>(
        `/api/quotations/${quoteId}/invoice`);
      toast.ok(said.message || `${q?.number} is now ${said.sale_number}.`);
      load();
    } catch (e) {
      //: The refusal here is a sentence worth reading - it names the line
      //: that has to be picked from the catalogue before this can work - so
      //: it is shown as it was written rather than replaced with a generic.
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function push<T>(call: () => Promise<T>, said?: string) {
    setBusy(true);
    try {
      const back = await call() as unknown as Quote & { quotation?: Quote };
      setQ(back.quotation ? back.quotation : back);
      if (preview) setPreview("");   // the paper is now out of date
      if (said) toast.ok(said);
    } catch (e) {
      toast.error(errorText(e));
      load();
    } finally {
      setBusy(false);
    }
  }

  const head = (body: Record<string, unknown>) =>
    push(() => api.patch<Quote>(`/api/quotations/${quoteId}`, body));

  async function addProduct(p: Found) {
    const want = Number(qty) || 1;
    await push(() => api.post(`/api/quotations/${quoteId}/lines`,
      { product_id: p.id, quantity: want, sold_as: basis }));
    setSearch(""); setFound([]); setQty("1");
    searchBox.current?.focus();
  }

  async function addFreeText(asHeading: boolean) {
    const text = freeText.trim();
    if (!text) return;
    await push(() => api.post(`/api/quotations/${quoteId}/lines`,
      { description: text, quantity: asHeading ? 0 : Number(qty) || 1,
        is_heading: asHeading }));
    setFreeText("");
  }

  const editLine = (lineId: number, body: Record<string, unknown>) =>
    push(() => api.patch<Quote>(`/api/quotations/${quoteId}/lines/${lineId}`, body));

  async function dropLine(line: Line) {
    const yes = await confirm({
      title: "Take this line off?",
      body: `${line.description || "That line"} will be removed from ${q?.number}.`,
      confirmLabel: "Take it off",
    });
    if (!yes) return;
    await push(() => api.delete<Quote>(
      `/api/quotations/${quoteId}/lines/${line.id}`));
  }

  /** Move a line up or down. The order is sent whole rather than as a swap,
   *  so two people reordering at once cannot interleave into something
   *  neither of them meant. */
  async function move(at: number, by: number) {
    if (!q) return;
    const order = q.lines.map((l) => l.id);
    const to = at + by;
    if (to < 0 || to >= order.length) return;
    [order[at], order[to]] = [order[to], order[at]];
    await push(() => api.post<Quote>(
      `/api/quotations/${quoteId}/lines/order`, { line_ids: order }));
  }

  async function showPreview() {
    setPreviewing(true);
    try {
      const got = await api.blob(`/api/quotations/${quoteId}/pdf`);
      setPreview(URL.createObjectURL(got.body));
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setPreviewing(false);
    }
  }

  /** Download. The server names the file — "Quotation QT-00014
   *  Parirenyatwa.pdf" — because this lands in a Downloads folder beside
   *  thirty others and `quotation.pdf` is indistinguishable from all of them. */
  async function download(kind: "pdf" | "docx") {
    /* THROUGH THE SHELL, NOT AN ANCHOR. This built its own `<a download>`
       and clicked it, which in the desktop app does nothing at all - no
       downloads folder, no download manager, no error. The button was dead
       on every till and alive in a browser, which is why it read as "the
       PDF buttons don't work like the other export buttons": the other ones
       go through `fetchFile`, and this did not.

       `fetchFile` also puts the job on the download list with its progress
       and says where the file landed, which is the feedback a desktop app
       owes somebody who just pressed a button. */
    await fetchFile(`/api/quotations/${quoteId}/${kind}`,
                    `${q?.number || "Quotation"} as ${kind.toUpperCase()}`,
                    `${q?.number || "Quotation"}.${kind}`);
  }

  const companyOptions: Option[] = useMemo(
    () => companies.map((c) => ({ value: String(c.id), label: c.name })),
    [companies]);

  /** The lines grouped the way the paper groups them: a heading opens a
   *  section and the run under it belongs to it, with everything before the
   *  first heading in an untitled opening block.
   *
   *  Each row keeps `at`, ITS INDEX IN THE FLAT LIST, because moving a line
   *  up or down is expressed against that order and a second ordering to keep
   *  in step with the first is how the two come to disagree. This is a view
   *  of `q.lines`, never a copy of it.
   */
  const blocks = useMemo(() => {
    type Block = { heading: Line | null; at: number;
                   rows: { line: Line; at: number }[] };
    const out: Block[] = [];
    let open: Block | null = null;
    (q?.lines ?? []).forEach((line, index) => {
      if (line.is_heading) {
        open = { heading: line, at: index, rows: [] };
        out.push(open);
        return;
      }
      if (!open) { open = { heading: null, at: -1, rows: [] }; out.push(open); }
      open.rows.push({ line, at: index });
    });
    return out;
  }, [q?.lines]);

  const locked = !mayQuote;

  /* ---- THE SHEET'S OWN SHAPE WHILE IT ARRIVES ------------------------
     Not a generic block of ghost rows, which is what stood here and which
     told somebody waiting that a list was coming rather than a document.

     Scoped, as the house rule has it: the letterhead's kicker, the five
     labels of the meta row and the column heads are FURNITURE and draw
     immediately, because they are the same on every quotation ever made.
     Only the spots where this quotation's own values land are skeletons, at
     the size those values will take, so nothing moves when they arrive. */
  if (!q) {
    return (
      <div className="page qd-page">
        <PageHead title="Quotation" sub="Prices offered to a company" />
        <div className="qd-sheet-wrap">
          <article className="qd-sheet" aria-busy="true"
                   aria-label="Quotation, still loading">
            <header className="qd-top">
              <div className="qd-from">
                <div className="qd-from-said">
                  <Block w={190} h={15} />
                  <Block w={150} h={10} />
                  <Block w={112} h={10} />
                </div>
              </div>
              <div className="qd-kick">
                <span className="qd-kicker">Quotation</span>
                <Block w={126} h={28} />
              </div>
            </header>
            <div className="qd-rule" />
            <div className="qd-meta">
              {["Issued", "Holds until", "Your reference", "Prepared by",
                "Standing"].map((label) => (
                <div className="qd-fact" key={label}>
                  <span className="qd-lbl">{label}</span>
                  <Block w={82} h={13} />
                </div>
              ))}
            </div>
            <div className="qd-re">
              <span className="qd-lbl">Re</span>
              <Block w="52%" h={14} />
            </div>
            <div className="qd-to">
              <span className="qd-lbl">To</span>
              <Block w={240} h={14} />
              <Block w={190} h={11} />
              <Block w={150} h={11} />
            </div>
            <div className="qd-table">
              <div className="qd-head">
                <span className="qd-c-desc">Description</span>
                <span className="qd-c-qty qd-num">Qty</span>
                <span className="qd-c-unit">Unit</span>
                <span className="qd-c-price qd-num">Unit price</span>
                <span className="qd-c-total qd-num">Line total</span>
              </div>
              {[0, 1, 2, 3, 4, 5].map((n) => (
                <div className="qd-line" key={n}>
                  <span className="qd-c-desc"><Block w="82%" h={12} /></span>
                  <span className="qd-c-qty"><Block w={22} h={12} /></span>
                  <span className="qd-c-unit"><Block w={30} h={12} /></span>
                  <span className="qd-c-price"><Block w={50} h={12} /></span>
                  <span className="qd-c-total"><Block w={62} h={12} /></span>
                </div>
              ))}
            </div>
          </article>
        </div>
      </div>
    );
  }

  const last = q.lines.length - 1;

  /** One line of goods, on the document's own grid. */
  const row = (line: Line, at: number) => (
    <div className="qd-line" key={line.id}>
      <span className="qd-c-desc">
        <input className="qd-in" defaultValue={line.description}
               disabled={locked} aria-label="Description"
               onBlur={(e) => e.target.value !== line.description
                 && editLine(line.id, { description: e.target.value })} />
        {line.was_priced_at != null && (
          /* SAID, because a price typed over the shelf one is a decision
             somebody made and will be asked about. It is scaffolding rather
             than document content, and is marked as such. */
          <span className="qd-aside">
            shelf price {q.currency} {money(line.was_priced_at)}
          </span>
        )}
      </span>
      {/* WHAT THE NUMBER COUNTS, BESIDE THE NUMBER. A quantity of 60 is
          sixty boxes or sixty tablets and the figure alone cannot say which;
          this is the word that settles it, and pressing it moves the line to
          the other basis AND re-prices it from the catalogue - a pack price
          left standing on a line that now counts tablets is a clinic quoted
          a box a tablet.
          Only where the line names a product: a line typed in by hand has no
          catalogue price to follow the basis, so the Unit column beside it is
          the whole answer and a control that did nothing would be a lie. */}
      <span className="qd-c-qty">
        <input className="qd-in qd-num" type="number" min="0" step="any"
               defaultValue={line.quantity ?? 0} disabled={locked}
               aria-label="Quantity"
               onBlur={(e) => Number(e.target.value) !== line.quantity
                 && editLine(line.id, { quantity: e.target.value })} />
        {line.product_id != null && (
          <button type="button" className="qd-basis" disabled={locked || busy}
                  title={line.sold_as === "unit"
                    ? "Counted in single units. Press to quote packs instead."
                    : "Counted in packs. Press to quote single units instead."}
                  onClick={() => editLine(line.id, {
                    sold_as: line.sold_as === "unit" ? "pack" : "unit" })}>
            {line.sold_as === "unit" ? "units" : "packs"}
          </button>
        )}
      </span>
      <span className="qd-c-unit">
        <input className="qd-in" defaultValue={line.pack} disabled={locked}
               placeholder="AMP" aria-label="Unit"
               onBlur={(e) => e.target.value !== line.pack
                 && editLine(line.id, { pack: e.target.value })} />
      </span>
      <span className="qd-c-price">
        <input className="qd-in qd-num" type="number" min="0" step="0.01"
               defaultValue={line.unit_price ?? 0} disabled={locked}
               aria-label="Unit price"
               onBlur={(e) => Number(e.target.value) !== line.unit_price
                 && editLine(line.id, { unit_price: e.target.value })} />
      </span>
      {/* THE ONE FIGURE NOBODY TYPES. Every total on this page is the
          server's arithmetic; two places working out what a customer owes is
          one place to be wrong in. */}
      <span className="qd-c-total qd-num">{money(line.line_total || 0)}</span>
      {mayQuote && (
        <span className="qd-tools">
          <button className="icon-btn" title="Move up" aria-label="Move up"
                  disabled={at === 0 || busy} onClick={() => move(at, -1)}>
            <ArrowUp size={13} />
          </button>
          <button className="icon-btn" title="Move down" aria-label="Move down"
                  disabled={at === last || busy} onClick={() => move(at, 1)}>
            <ArrowDown size={13} />
          </button>
          <button className="icon-btn is-danger" title="Take it off"
                  aria-label="Take this line off"
                  disabled={busy} onClick={() => dropLine(line)}>
            <Trash size={13} />
          </button>
        </span>
      )}
    </div>
  );

  return (
    <div className="page qd-page">
      <PageHead
        title={`Quotation ${q.number}`}
        sub={q.customer.name || "nobody named yet"}
        hint={`These prices hold until ${q.holds_until_said}.`}
        count={q.count}
      />

      <div className="qt-actions">
        <Link to="/quotations" className="btn ghost">
          <ArrowLeft size={15} /> All quotations
        </Link>
        <BusyButton className="btn" onClick={showPreview}>
          <Eye size={15} /> Preview the PDF
        </BusyButton>
        <button className="btn" onClick={() => download("pdf")}>
          <FilePdf size={15} /> PDF
        </button>
        <button className="btn" onClick={() => download("docx")}>
          <Download size={15} /> Word
        </button>
        {mayQuote && q.status === "draft" && (
          <BusyButton
            className="btn primary"
            onClick={() => push(
              () => api.post<Quote>(`/api/quotations/${quoteId}/sent`),
              `${q.number} is marked as sent.`)}
          >
            <PaperPlaneTilt size={15} /> Mark as sent
          </BusyButton>
        )}
        {/* THE QUOTE IS ACCEPTED, SO BILL IT.
            It raises a SALE that nobody has paid, which joins the
            awaiting-payment list and is settled at a till like anything
            else - so every machinery that counts money already applies to
            it, and there is no second kind of document with its own
            numbering to disagree with the first.
            Offered once it has been sent, because billing a draft is
            billing something the customer has not seen; and never again
            afterwards, because a second invoice for one quotation is a
            customer billed twice. */}
        {mayQuote && q.status === "sent" && (
          <BusyButton
            className="btn primary"
            busyLabel="Raising the invoice…"
            onClick={bill}
          >
            <Receipt size={15} /> Make it an invoice
          </BusyButton>
        )}
        {q.status === "invoiced" && (
          <span className="badge ok qd-billed">
            <Receipt size={13} /> Invoiced
          </span>
        )}
      </div>

      {/* ================================================== THE SHEET ======
          THE SCREEN IS THE DOCUMENT NOW.

          This was four panels of form - who it is for, the lines, the
          wording - with a PDF preview underneath. Everything on it was
          editable and nothing on it looked like what the customer receives,
          so building a quotation meant filling in boxes and then pressing
          Preview to find out what had been built. The subtotals, the tax
          line, the banking block and the whole shape of the thing appeared
          for the first time on somebody else's desk.

          So the page is the paper: the same letterhead, the same meta row,
          the same five columns in the same proportions, the same tinted
          section bands, the same solid navy total bar, the same banking
          block - set in Manrope, which is the document's own typeface and
          was already in this bundle for the portals.

          WHAT IS EDITABLE IS EDITABLE WHERE IT SITS. No labels above boxes:
          the customer's name is typed where the customer's name is printed.
          A field carries no border until it is hovered or focused, so at
          rest this is a document rather than a form wearing a document's
          clothes.

          WHAT IS NOT ON THE PAPER IS MARKED AS NOT ON THE PAPER. The row
          tools, the shelf price under a line, the company picker and the
          currency settings are scaffolding; they carry `qd-aside` or
          `qd-scaffold` and are the only things here a reader of the PDF
          would not recognise.

          THE PDF PREVIEW STAYS. This is a faithful likeness and not the
          renderer, and the honest property of the old screen - that what you
          are looking at IS what goes out - belongs to the actual file. It is
          one press away rather than always underneath. */}
      <div className={`qd-sheet-wrap${preview ? " is-previewing" : ""}`}>
      <article className="qd-sheet" aria-label={`Quotation ${q.number}`}>

        {/* ---- the letterhead ---- */}
        <header className="qd-top">
          <div className="qd-from">
            <div className="qd-from-said">
              <b>{q.from.name}</b>
              <span>{q.from.address}</span>
              {q.from.phone && <span>{q.from.phone}</span>}
              {q.from.branch && <span>{q.from.branch}</span>}
            </div>
          </div>
          <div className="qd-kick">
            <span className="qd-kicker">Quotation</span>
            <span className="qd-number">{q.number}</span>
          </div>
        </header>
        <div className="qd-rule" />

        {/* ---- the meta row, as the document sets it ---- */}
        {/* ALL FIVE FACTS ARE THE SAME SHAPE: a div, a caption, a thing.
            Three of them are typed into and two are read, and the three were
            `<label>`s - which collected `label { margin-bottom }` and
            `label > input { margin-top }` from the form rules and stood 8px
            lower than the two beside them.

            Fixed by making them structurally identical rather than by
            out-specifying those rules. The first attempt at that lost
            silently, because the `:is()` in the rule to beat takes the
            specificity of its strongest argument and is (0,3,2) - and a
            selector that is merely long is not a selector that wins. Each
            control names itself with `aria-label`, which is what the label
            was carrying anyway. */}
        <div className="qd-meta">
          <div className="qd-fact">
            <span className="qd-lbl">Issued</span>
            <DateField value={q.quoted_on} disabled={locked}
                       ariaLabel="Issued"
                       onChange={(e) => head({ quoted_on: e.target.value })} />
          </div>
          <div className="qd-fact">
            <span className="qd-lbl">Holds until</span>
            <DateField value={q.valid_until} disabled={locked}
                       ariaLabel="Holds until"
                       onChange={(e) => head({ valid_until: e.target.value })} />
          </div>
          <div className="qd-fact">
            <span className="qd-lbl">Your reference</span>
            <input className="qd-in" defaultValue={q.customer.reference}
                   disabled={locked} placeholder="theirs, not ours"
                   aria-label="Your reference"
                   onBlur={(e) => e.target.value !== q.customer.reference
                     && head({ their_reference: e.target.value })} />
          </div>
          <div className="qd-fact">
            <span className="qd-lbl">Prepared by</span>
            <span className="qd-val">{q.prepared_by || "not recorded"}</span>
          </div>
          <div className="qd-fact">
            <span className="qd-lbl">Standing</span>
            {/* A CHOICE, NOT A LABEL. It drew the status as a badge, so a
                quotation that had been accepted on the telephone - or
                declined, or left to expire - stayed "draft" for ever and
                the list it is found in said so.

                `Mark as sent` already existed and moves exactly one step,
                draft to sent. The other three have no button and no
                screen, which made four of the five states unreachable
                from the product. The server has taken any of them on this
                endpoint since it was written: `if "status" in payload and
                payload["status"] in STATUSES`.

                Disabled with the rest of the sheet when it is locked, and
                behind the same price permission as every other edit here
                - `_may_price` gates the whole PATCH. */}
            <div className="qd-standing">
              <Select
                value={q.status}
                onChange={(v) => v && head({ status: v })}
                options={STANDINGS}
                disabled={locked}
              />
            </div>
          </div>
        </div>

        {/* ---- what it is for, and who for ---- */}
        <div className="qd-re">
          <span className="qd-lbl">Re</span>
          <input className="qd-in qd-subject" defaultValue={q.subject || ""}
                 disabled={locked} aria-label="What this quotation is for"
                 placeholder="what this quotation is for"
                 onBlur={(e) => e.target.value !== (q.subject || "")
                   && head({ subject: e.target.value })} />
        </div>

        <div className="qd-to">
          <span className="qd-lbl">To</span>
          {mayQuote && companyOptions.length > 0 && (
            /* SCAFFOLDING, and said so: picking a company fills the three
               lines below it. The document carries no such control. */
            <div className="qd-scaffold qd-pick">
              <Select
                value={q.customer.company_id ? String(q.customer.company_id) : ""}
                onChange={(v) => head({ company_id: v ? Number(v) : null })}
                options={companyOptions}
                placeholder="Fill from a company on file"
                searchable
                clearable
                disabled={locked}
              />
            </div>
          )}
          <input className="qd-in qd-who" defaultValue={q.customer.name}
                 disabled={locked} aria-label="Customer"
                 placeholder="who this is for"
                 onBlur={(e) => e.target.value !== q.customer.name
                   && head({ customer_name: e.target.value })} />
          <textarea className="qd-in qd-addr" rows={2}
                    defaultValue={q.customer.address} disabled={locked}
                    aria-label="Their address" placeholder="their address"
                    onBlur={(e) => e.target.value !== q.customer.address
                      && head({ customer_address: e.target.value })} />
          <input className="qd-in qd-contact" defaultValue={q.customer.contact}
                 disabled={locked} aria-label="Their contact"
                 placeholder="who to speak to"
                 onBlur={(e) => e.target.value !== q.customer.contact
                   && head({ customer_contact: e.target.value })} />
        </div>

        {/* ---- the goods, in sections, on the document's own grid ---- */}
        {q.lines.length === 0 && (
          <p className="qd-nothing">
            Nothing on this quotation yet. Add the first line below and it
            will appear here, set as the customer will read it.
          </p>
        )}

        {blocks.map((block, n) => {
          const subtotal = block.rows.reduce(
            (sum, r) => sum + (r.line.line_total || 0), 0);
          const heading = block.heading;
          return (
            <section className="qd-block" key={heading?.id ?? `open-${n}`}>
              {heading && (
                <div className="qd-band">
                  <input className="qd-in qd-band-name"
                         defaultValue={heading.description}
                         disabled={locked} aria-label="Section heading"
                         onBlur={(e) => e.target.value !== heading.description
                           && editLine(heading.id,
                                       { description: e.target.value })} />
                  <span className="qd-band-sum">
                    {block.rows.length} item{block.rows.length === 1 ? "" : "s"}
                    {" · "}{q.currency} {money(subtotal)}
                  </span>
                  {mayQuote && (
                    <span className="qd-tools">
                      <button className="icon-btn" title="Move up"
                              aria-label="Move this heading up"
                              disabled={block.at <= 0 || busy}
                              onClick={() => move(block.at, -1)}>
                        <ArrowUp size={13} />
                      </button>
                      <button className="icon-btn" title="Move down"
                              aria-label="Move this heading down"
                              disabled={block.at === last || busy}
                              onClick={() => move(block.at, 1)}>
                        <ArrowDown size={13} />
                      </button>
                      <button className="icon-btn is-danger"
                              title="Take the heading off"
                              aria-label="Take this heading off"
                              disabled={busy}
                              onClick={() => dropLine(heading)}>
                        <Trash size={13} />
                      </button>
                    </span>
                  )}
                </div>
              )}
              {block.rows.length > 0 && (
                <div className="qd-table">
                  {/* THE COLUMN HEADS DRAW AT ONCE, in every section, as they
                      do on the paper where a section running onto a second
                      page repeats them. */}
                  <div className="qd-head">
                    <span className="qd-c-desc">Description</span>
                    <span className="qd-c-qty qd-num">Qty</span>
                    <span className="qd-c-unit">Unit</span>
                    <span className="qd-c-price qd-num">Unit price</span>
                    <span className="qd-c-total qd-num">Line total</span>
                    {mayQuote && <span className="qd-tools" />}
                  </div>
                  {block.rows.map((r) => row(r.line, r.at))}
                  {/* The section's own subtotal, where the paper puts one. An
                      untitled opening run gets none: its subtotal would
                      simply be the total again, said twice. */}
                  {heading && (
                    <div className="qd-line qd-sub">
                      <span className="qd-c-desc">
                        Subtotal {"·"} {heading.description}
                      </span>
                      <span className="qd-c-qty qd-num">{block.rows.length}</span>
                      <span className="qd-c-unit" />
                      <span className="qd-c-price" />
                      <span className="qd-c-total qd-num">
                        {money(subtotal)}
                      </span>
                      {mayQuote && <span className="qd-tools" />}
                    </div>
                  )}
                </div>
              )}
            </section>
          );
        })}

        {/* ---- adding to it, UNDER WHAT HAS ALREADY BEEN ADDED ----

            It sat below the sheet entirely, on the page, because it is
            a control and the sheet is a document. True, and it put the
            search for a product a scroll away from the place the
            product lands - and on an empty quotation the sheet said
            "add the first line below" while the thing below was the
            banking details.

            Asked for plainly: "we just want people to search their
            products in the section areas that the products go and the
            [Add to this quotation] will keep going in the bottom of
            all products as we add". So it follows the lines and is
            pushed down by each one, which is where somebody adding a
            fourth line is already looking. ---- */}
        {mayQuote && (
          <div className="qd-compose">
            <div className="qd-compose-head">Add to this quotation</div>
            <div className="qt-add">
              <Field label="Quantity">
                <input type="number" min="0" step="any" value={qty}
                       onChange={(e) => setQty(e.target.value)} />
              </Field>
              {/* ASKED FOR: "they need flexibility to just put units or just
                  packs". Both, per line, because a clinic order carries two
                  boxes of gloves and sixty loose tablets on the same page.
                  The price follows the answer - a pack line takes the pack
                  price and a unit line a thirtieth of it - which is why this
                  is a control and not a word typed into the Unit column. */}
              <Field label="Counted in" span={3}
                     hint="Packs, or single units.">
                <Choice value={basis} ariaLabel="Counted in"
                        onChange={(v) => setBasis(v as "pack" | "unit")}
                        options={[{ value: "pack", label: "Packs" },
                                  { value: "unit", label: "Units" }]} />
              </Field>
              <Field label="Find a product" span={2}>
                <input ref={searchBox} value={search}
                       placeholder="Name or catalogue number"
                       onChange={(e) => setSearch(e.target.value)} />
              </Field>
              <Field label="Or write it in" span={2}
                     hint="For something the shop does not stock, or a heading.">
                <input value={freeText}
                       placeholder="Reteplase 18mg, or IV Solutions as a heading"
                       onChange={(e) => setFreeText(e.target.value)}
                       onKeyDown={(e) => {
                         if (e.key === "Enter") {
                           e.preventDefault(); addFreeText(false);
                         }
                       }} />
              </Field>
              <div className="qt-add-buttons">
                <button className="btn" disabled={!freeText.trim() || busy}
                        onClick={() => addFreeText(false)}>
                  <Plus size={15} /> Add line
                </button>
                <button className="btn ghost" disabled={!freeText.trim() || busy}
                        onClick={() => addFreeText(true)}>
                  <TextAa size={15} /> As a heading
                </button>
              </div>
            </div>
            {found.length > 0 && (
              <div className="qt-found">
                {found.map((p) => (
                  <button key={p.id} className="qt-found-row"
                          onClick={() => addProduct(p)} disabled={busy}>
                    <span className="qt-found-name">{p.name}</span>
                    <span className="muted small">
                      {p.stock_code || "no catalogue number"}
                    </span>
                    {/* THE CATALOGUE'S OWN FACT, NOT A SECOND SUM. The
                        price on file is a PACK price, so what it buys is
                        said beside it rather than divided here: the line's
                        own figure is the server's arithmetic and this page
                        does not keep a second opinion about money. */}
                    <span className="num">
                      {p.unit_price != null
                        ? `${q.currency} ${money(p.unit_price)}`
                        : "no price on file"}
                      {(p.units_per_pack || 1) > 1 && (
                        <span className="muted small">
                          {" "}for {p.units_per_pack}
                        </span>
                      )}
                    </span>
                  </button>
                ))}
              </div>
            )}
          </div>
        )}

        {/* ---- what is owed, in the document's order and its emphasis ---- */}
        {q.lines.length > 0 && (
          <div className="qd-totals">
            {q.tax != null && (
              <div className="qd-tot-row">
                <span>Subtotal</span>
                <b>{q.currency} {money(q.total)}</b>
              </div>
            )}
            {q.tax != null && (
              <div className="qd-tot-row">
                <span>Tax at {q.tax_percent}%</span>
                <b>{q.currency} {money(q.tax)}</b>
              </div>
            )}
            {/* WHAT THEY HAVE ALREADY HANDED OVER. Drawn only where there
                IS one: a quotation with no deposit must not carry a line
                reading "less paid 0.00", which reads as a mistake in the
                document rather than as the absence of one. The same rule as
                the PDF, because this strip IS the PDF on screen. */}
            {!!q.paid && (
              <div className="qd-tot-row qd-tot-paid">
                <span>
                  Less paid{q.paid_note ? ` · ${q.paid_note}` : ""}
                </span>
                <b>-{q.currency} {money(q.paid)}</b>
              </div>
            )}
            <div className="qd-tot-bar">
              {/* The band changes its WORD, not just its figure. "Total
                  70.00" under lines adding to 110.00 reads as a document
                  that cannot add up. */}
              <span>{q.paid ? "Balance due" : "Total"}</span>
              <b>
                {q.currency}{" "}
                {money(q.paid ? (q.balance ?? 0) : (q.due ?? q.total))}
              </b>
            </div>
            {/* A DEPOSIT BIGGER THAN THE BILL, said rather than hidden. The
                balance is floored at nought, so without this the screen
                would simply show nothing owing and nobody would know the
                customer is owed money back. */}
            {!!q.overpaid && (
              <div className="qd-tot-row qd-tot-over">
                <span>Paid more than the quotation by</span>
                <b>{q.currency} {money(q.overpaid)}</b>
              </div>
            )}
            {q.also_currency
              && (q.paid ? q.also_balance != null : q.also_total != null) && (
              <div className="qd-tot-row qd-tot-also">
                <span>{q.also_currency}, at {q.also_rate}</span>
                <b>
                  {q.also_currency}{" "}
                  {money(q.paid ? (q.also_balance ?? 0) : (q.also_total ?? 0))}
                </b>
              </div>
            )}
          </div>
        )}

        {/* ---- the foot: banking, terms, anything else ---- */}
        <div className="qd-foot">
          <div className="qd-bank">
            <span className="qd-lbl">Banking</span>
            <textarea className="qd-in" rows={5} defaultValue={q.banking}
                      disabled={locked} aria-label="Banking details"
                      onBlur={(e) => e.target.value !== q.banking
                        && head({ banking: e.target.value })} />
          </div>
          <div className="qd-terms">
            <span className="qd-lbl">Terms</span>
            <textarea className="qd-in" rows={5} defaultValue={q.terms}
                      disabled={locked} aria-label="Terms"
                      onBlur={(e) => e.target.value !== q.terms
                        && head({ terms: e.target.value })} />
            <span className="qd-lbl">Anything else</span>
            <textarea className="qd-in" rows={2} defaultValue={q.notes}
                      disabled={locked} aria-label="Notes"
                      placeholder="anything else this customer should read"
                      onBlur={(e) => e.target.value !== q.notes
                        && head({ notes: e.target.value })} />
          </div>
        </div>

        {/* ---- how the money is spelled, which is not on the paper ---- */}
        {mayQuote && (
          <div className="qd-scaffold qd-money">
            <label>
              <span className="qd-lbl">Currency</span>
              <input className="qd-in" defaultValue={q.currency}
                     disabled={locked}
                     onBlur={(e) => e.target.value !== q.currency
                       && head({ currency_code: e.target.value })} />
            </label>
            <label>
              <span className="qd-lbl">Also show in</span>
              <input className="qd-in" defaultValue={q.also_currency}
                     disabled={locked} placeholder="ZWG"
                     onBlur={(e) => e.target.value !== q.also_currency
                       && head({ also_currency: e.target.value })} />
            </label>
            <label>
              <span className="qd-lbl">
                {q.also_currency || "Second"} to the {q.currency}
              </span>
              <input className="qd-in" type="number" step="0.0001"
                     defaultValue={q.also_rate ?? ""}
                     disabled={locked || !q.also_currency}
                     onBlur={(e) => Number(e.target.value || 0) !== (q.also_rate || 0)
                       && head({ also_rate: e.target.value })} />
            </label>
            {/* ALREADY PAID, beside the other money settings rather than
                in the document body: it is a figure ABOUT the quotation,
                like the tax rate and the second currency, and the line it
                produces on the paper is drawn from it. */}
            <label>
              <span className="qd-lbl">Already paid</span>
              <input className="qd-in" type="number" min="0" step="0.01"
                     defaultValue={q.paid ? String(q.paid) : ""}
                     disabled={locked} placeholder="nothing yet"
                     aria-label="What the customer has already paid"
                     onBlur={(e) => {
                       const typed = e.target.value.trim();
                       if (Number(typed || 0) !== (q.paid ?? 0)) {
                         head({ amount_paid: typed });
                       }
                     }} />
            </label>
            <label>
              <span className="qd-lbl">How it was paid</span>
              {/* Their words, printed beside the figure. "Deposit, EcoCash,
                  12 Dec" is what makes the line answerable three weeks
                  later; an amount on its own is not. */}
              <input className="qd-in" defaultValue={q.paid_note ?? ""}
                     disabled={locked || !q.paid}
                     placeholder={q.paid
                       // A DASH IN A PLACEHOLDER IS STILL A DASH. The field
                       // is disabled until the quote is marked paid, and
                       // the dash read as "there is no note" rather than
                       // "this cannot be filled in yet", which is the only
                       // thing worth saying while it is closed.
                       ? "deposit, EcoCash"
                       : "not paid yet"}
                     aria-label="How the deposit was paid"
                     onBlur={(e) => e.target.value !== (q.paid_note ?? "")
                       && head({ paid_note: e.target.value })} />
            </label>
            <label>
              <span className="qd-lbl">Tax %</span>
              {/* EMPTY WHERE NONE APPLIES, not nought. Most medicines here
                  are zero-rated, and a 0% line claims tax was considered
                  rather than that none is due. */}
              <input className="qd-in" type="number" min="0" max="100"
                     step="0.01" defaultValue={q.tax_percent ?? ""}
                     disabled={locked} placeholder="none"
                     onBlur={(e) => {
                       const typed = e.target.value.trim();
                       const now = typed === "" ? null : Number(typed);
                       if (now !== (q.tax_percent ?? null)) {
                         head({ tax_percent: typed });
                       }
                     }} />
            </label>
          </div>
        )}
      </article>

      {/* ---- BESIDE THE SHEET, NOT UNDERNEATH IT ----
          It used to be the last block on the page, so pressing Preview put
          the real document a scroll and a half below the editor it is a
          preview OF. The two are the same quotation twice and belong level
          with each other: the sheet you change on the left, the file the
          customer receives on the right, tops aligned, so a change and its
          effect are in one glance.

          Below 1200px the wrap stacks them, because two 860px columns do not
          fit and a 400px-wide A4 page is not a preview of anything. */}
      {preview && (
        <Panel
          className="qd-preview-panel"
          title="What the customer will get"
          hint="The actual file, not a rendering of it. The sheet beside it is
                a faithful likeness; this is the thing itself."
        >
          <iframe className="qt-preview" src={preview} title="Quotation preview" />
        </Panel>
      )}
      </div>


    </div>
  );
}
