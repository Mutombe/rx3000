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
  TextAa,
  Trash,
} from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import Field, { FormRow } from "../components/Field";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import Select, { Option } from "../components/Select";
import DateField from "../components/DateField";
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";
import Th from "../components/Th";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useConfirm } from "../components/Confirm";
import { useCan } from "../session";

interface Line {
  id: number;
  is_heading: boolean;
  description: string;
  pack: string;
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
  also_total: number | null;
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
  const [freeText, setFreeText] = useState("");
  const [previewing, setPreviewing] = useState(false);
  const [preview, setPreview] = useState("");
  const [busy, setBusy] = useState(false);
  const toast = useToast();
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
      { product_id: p.id, quantity: want }));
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
    try {
      const got = await api.blob(`/api/quotations/${quoteId}/${kind}`);
      const url = URL.createObjectURL(got.body);
      const a = document.createElement("a");
      a.href = url;
      // THE SERVER'S NAME, not one built here. It already puts the customer
      // in it, and two places naming the same file is two places to drift.
      a.download = got.filename
        || `${q?.number || "Quotation"}.${kind}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 4000);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  const companyOptions: Option[] = useMemo(
    () => companies.map((c) => ({ value: String(c.id), label: c.name })),
    [companies]);

  if (!q) {
    return (
      <div className="page">
        <PageHead title="Quotation" sub="Prices offered to a company" />
        <Panel title="Quotation"><GhostRows cols={4} rows={6} /></Panel>
      </div>
    );
  }

  const locked = !mayQuote;

  return (
    <div className="page">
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
          <Eye size={15} /> Preview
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
      </div>

      {/* ---------------------------------------------------- who it is for */}
      <Panel title="Who it is for" slim>
        <FormRow>
          <Field label="Company on file" span={2}
                 hint="Optional. Picking one fills anything still blank below.">
            <Select
              value={q.customer.company_id ? String(q.customer.company_id) : ""}
              onChange={(v) => head({ company_id: v ? Number(v) : null })}
              options={companyOptions}
              placeholder="Not one of our companies"
              disabled={locked}
            />
          </Field>
          <Field label="Customer" span={2} htmlFor="qt-who">
            <input
              id="qt-who"
              defaultValue={q.customer.name}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.customer.name
                && head({ customer_name: e.target.value })}
            />
          </Field>
          <Field label="What it is for" span={2} htmlFor="qt-subject"
                 hint="A few words. A procurement office files by subject, and a quotation with none is one of forty called Quotation.">
            <input
              id="qt-subject"
              defaultValue={q.subject || ""}
              disabled={locked}
              onBlur={(e) => e.target.value !== (q.subject || "")
                && head({ subject: e.target.value })}
            />
          </Field>
          <Field label="Their reference"
                 hint="A clinic quotes its own tender number back, never ours.">
            <input
              defaultValue={q.customer.reference}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.customer.reference
                && head({ their_reference: e.target.value })}
            />
          </Field>
          <Field label="Contact">
            <input
              defaultValue={q.customer.contact}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.customer.contact
                && head({ customer_contact: e.target.value })}
            />
          </Field>
          <Field label="Address" span={2}>
            <textarea
              rows={2}
              defaultValue={q.customer.address}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.customer.address
                && head({ customer_address: e.target.value })}
            />
          </Field>
        </FormRow>
        <FormRow>
          <Field label="Quoted on">
            <DateField value={q.quoted_on} disabled={locked}
                       onChange={(e) => head({ quoted_on: e.target.value })} />
          </Field>
          <Field
            label="Holds until"
            hint="After this date the prices are no longer promised."
          >
            <DateField value={q.valid_until} disabled={locked}
                       onChange={(e) => head({ valid_until: e.target.value })} />
          </Field>
          <Field label="Currency">
            <input
              defaultValue={q.currency}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.currency
                && head({ currency_code: e.target.value })}
            />
          </Field>
          <Field
            label="Also show in"
            hint="Leave blank for one currency only."
          >
            <input
              defaultValue={q.also_currency}
              disabled={locked}
              placeholder="ZWG"
              onBlur={(e) => e.target.value !== q.also_currency
                && head({ also_currency: e.target.value })}
            />
          </Field>
          <Field
            label="Tax"
            hint="Percent. Leave it empty where none applies — most medicines here are zero-rated, and a 0% line claims tax was considered rather than that none is due."
          >
            <input
              type="number"
              min="0"
              max="100"
              step="0.01"
              defaultValue={q.tax_percent ?? ""}
              disabled={locked}
              placeholder="none"
              onBlur={(e) => {
                const typed = e.target.value.trim();
                const now = typed === "" ? null : Number(typed);
                if (now !== (q.tax_percent ?? null)) head({ tax_percent: typed });
              }}
            />
          </Field>
          <Field
            label={`${q.also_currency || "Second currency"} to the ${q.currency}`}
            hint="Kept on the quotation, so a reprint shows the same money."
          >
            <input
              type="number"
              step="0.0001"
              defaultValue={q.also_rate ?? ""}
              disabled={locked || !q.also_currency}
              onBlur={(e) => Number(e.target.value || 0) !== (q.also_rate || 0)
                && head({ also_rate: e.target.value })}
            />
          </Field>
        </FormRow>
      </Panel>

      {/* -------------------------------------------------------- the lines */}
      <Panel
        title="What is being quoted"
        count={q.count}
        hint="Search the catalogue, or write a line in by hand."
      >
        {mayQuote && (
          <div className="qt-add">
            <Field label="Quantity">
              <input
                type="number"
                min="0"
                step="any"
                value={qty}
                onChange={(e) => setQty(e.target.value)}
              />
            </Field>
            <Field label="Find a product" span={2}>
              <input
                ref={searchBox}
                value={search}
                placeholder="Name or catalogue number"
                onChange={(e) => setSearch(e.target.value)}
              />
            </Field>
            <Field
              label="Or write it in"
              span={2}
              hint="For something the shop does not stock, or a heading."
            >
              <input
                value={freeText}
                placeholder="Reteplase 18mg, or IV Solutions as a heading"
                onChange={(e) => setFreeText(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") { e.preventDefault(); addFreeText(false); }
                }}
              />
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
        )}

        {found.length > 0 && (
          <div className="qt-found">
            {found.map((p) => (
              <button key={p.id} className="qt-found-row"
                      onClick={() => addProduct(p)} disabled={busy}>
                <span className="qt-found-name">{p.name}</span>
                <span className="muted small">
                  {p.stock_code || "no catalogue number"}
                </span>
                <span className="num">
                  {p.unit_price != null
                    ? `${q.currency} ${money(p.unit_price)}`
                    : "no price on file"}
                </span>
              </button>
            ))}
          </div>
        )}

        <table className="dt">
          <thead>
            <tr>
              <Th className="col-med">Item</Th>
              <Th className="col-code">Pack</Th>
              <Th className="num col-count">Qty</Th>
              <Th className="num col-money">Unit price</Th>
              <Th className="num col-money">Total</Th>
              <Th className="col-row" />
            </tr>
          </thead>
          <tbody>
            {q.lines.length === 0 && (
              <tr>
                <td colSpan={6} className="muted">
                  Nothing on this quotation yet. Search for a product above, or
                  write a line in by hand.
                </td>
              </tr>
            )}
            {/* GROUPED THE WAY THE DOCUMENT IS. A heading opens a section on
                the paper and closes the one before it with its own subtotal;
                the screen showed a flat list, so the thing being built and
                the thing being sent were different shapes and the subtotals
                appeared for the first time on a customer's desk.

                Walked over the flat list rather than over `sections`, because
                moving a line up or down needs its position in that list - and
                a second ordering to keep in step with the first is how the two
                come to disagree. */}
            {q.lines.map((line, at) => {
              const nextHeadingOrEnd =
                at === q.lines.length - 1 || q.lines[at + 1].is_heading;
              let openedAt = -1;
              for (let i = at; i >= 0; i -= 1) {
                if (q.lines[i].is_heading) { openedAt = i; break; }
              }
              const inSection = openedAt >= 0;
              // Everything from just after the heading down to this line.
              const sectionLines = inSection
                ? q.lines.slice(openedAt + 1, at + 1).filter((l) => !l.is_heading)
                : [];
              const subtotal = sectionLines.reduce(
                (sum, l) => sum + (l.line_total || 0), 0);
              return (
                <Fragment key={line.id}>
              <tr className={line.is_heading ? "qt-heading" : ""}>
                <td className="col-med">
                  <input
                    className="qt-cell"
                    defaultValue={line.description}
                    disabled={locked}
                    onBlur={(e) => e.target.value !== line.description
                      && editLine(line.id, { description: e.target.value })}
                  />
                  {line.was_priced_at != null && (
                    /* SAID, because a price typed over the shelf one is a
                       decision somebody made and will be asked about. */
                    <div className="muted small">
                      the shelf price is {q.currency} {money(line.was_priced_at)}
                    </div>
                  )}
                </td>
                <td className="col-code">
                  {!line.is_heading && (
                    <input
                      className="qt-cell"
                      defaultValue={line.pack}
                      disabled={locked}
                      placeholder="AMP, 1L"
                      onBlur={(e) => e.target.value !== line.pack
                        && editLine(line.id, { pack: e.target.value })}
                    />
                  )}
                </td>
                <td className="num col-count">
                  {!line.is_heading && (
                    <input
                      className="qt-cell num"
                      type="number" min="0" step="any"
                      defaultValue={line.quantity ?? 0}
                      disabled={locked}
                      onBlur={(e) => Number(e.target.value) !== line.quantity
                        && editLine(line.id, { quantity: e.target.value })}
                    />
                  )}
                </td>
                <td className="num col-money">
                  {!line.is_heading && (
                    <input
                      className="qt-cell num"
                      type="number" min="0" step="0.01"
                      defaultValue={line.unit_price ?? 0}
                      disabled={locked}
                      onBlur={(e) => Number(e.target.value) !== line.unit_price
                        && editLine(line.id, { unit_price: e.target.value })}
                    />
                  )}
                </td>
                <td className="num col-money">
                  {!line.is_heading && `${q.currency} ${money(line.line_total || 0)}`}
                </td>
                <td className="col-row">
                  {mayQuote && (
                    <div className="qt-row-tools">
                      <button className="icon-btn" title="Move up"
                              disabled={at === 0 || busy}
                              onClick={() => move(at, -1)}>
                        <ArrowUp size={14} />
                      </button>
                      <button className="icon-btn" title="Move down"
                              disabled={at === q.lines.length - 1 || busy}
                              onClick={() => move(at, 1)}>
                        <ArrowDown size={14} />
                      </button>
                      <button className="icon-btn danger" title="Take it off"
                              disabled={busy} onClick={() => dropLine(line)}>
                        <Trash size={14} />
                      </button>
                    </div>
                  )}
                </td>
              </tr>
              {/* The section's own subtotal, where the paper puts one: under
                  the last line of a titled section. An untitled run of lines
                  before the first heading gets none, because its subtotal
                  would simply be the total again. */}
              {inSection && nextHeadingOrEnd && !line.is_heading
                && sectionLines.length > 0 && (
                <tr className="qt-subtotal">
                  <td className="col-med">
                    Subtotal · {q.lines[openedAt].description}
                  </td>
                  <td className="col-code" />
                  <td className="num col-count">{sectionLines.length}</td>
                  <td className="num col-money" />
                  <td className="num col-money">
                    {q.currency} {money(subtotal)}
                  </td>
                  <td className="col-row" />
                </tr>
              )}
                </Fragment>
              );
            })}
          </tbody>
        </table>

        {/* THE SAME THREE FIGURES THE DOCUMENT CARRIES, in its order.
            This said "Total" and showed the figure BEFORE tax, so the moment
            a quotation carried any the screen and the paper stated different
            amounts owed - and the paper is the one the customer reads.

            "Lines" came out: the count is already in the page heading and on
            this panel's own title, and a number said three times reads as
            three different numbers worth checking against each other. */}
        <div className="rcv-totals">
          {q.tax != null && (
            <div>
              <span>Before tax</span>
              <Figure ready>{q.currency} {money(q.total)}</Figure>
            </div>
          )}
          {q.tax != null && (
            <div>
              <span>Tax at {q.tax_percent}%</span>
              <Figure ready>{q.currency} {money(q.tax)}</Figure>
            </div>
          )}
          <div className="is-total">
            <span>Total</span>
            <Figure ready>{q.currency} {money(q.due ?? q.total)}</Figure>
          </div>
          {q.also_total != null && q.also_currency && (
            <div>
              <span>{q.also_currency}, at {q.also_rate}</span>
              <Figure ready>{q.also_currency} {money(q.also_total)}</Figure>
            </div>
          )}
        </div>
      </Panel>

      {/* ------------------------------------------------------ the wording */}
      <Panel
        title="What it says at the foot"
        slim
        aside={
          <InfoHint label="Where this wording comes from">
            A new quotation arrives carrying the pharmacy's standard terms and
            bank details, so there is nothing to type. Changing them here
            changes them on <strong>this quotation only</strong> — what was
            already promised to somebody else stays as it was sent.
          </InfoHint>
        }
      >
        <FormRow>
          <Field label="Terms" span={2}>
            <textarea
              rows={4}
              defaultValue={q.terms}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.terms
                && head({ terms: e.target.value })}
            />
          </Field>
          <Field label="Banking" span={2}>
            <textarea
              rows={4}
              defaultValue={q.banking}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.banking
                && head({ banking: e.target.value })}
            />
          </Field>
          <Field label="Notes" span={4}
                 hint="Anything else this customer should read.">
            <textarea
              rows={2}
              defaultValue={q.notes}
              disabled={locked}
              onBlur={(e) => e.target.value !== q.notes
                && head({ notes: e.target.value })}
            />
          </Field>
        </FormRow>
      </Panel>

      {preview && (
        <Panel
          title="What the customer will get"
          hint="The actual document, not an impression of it."
        >
          <iframe className="qt-preview" src={preview} title="Quotation preview" />
        </Panel>
      )}
    </div>
  );
}
