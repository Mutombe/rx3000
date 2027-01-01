/** A supplier: what has been ordered, what has been billed, what has been paid.
 *
 *  The creditor ageing named six suppliers and none of them led anywhere, so
 *  the obvious next question, what is behind this two thousand dollars, had
 *  no answer short of running three reports.
 */
import { useCallback, useEffect, useState } from "react";
import { DownloadSimple, FilePdf, LinkSimple, Paperclip, Plus, Receipt }
  from "@phosphor-icons/react";
import { api, errorText, fmtDate, money, sentence } from "../api";
import { useDownloads } from "../downloads";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Block, Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useToast } from "../components/Toast";
import { Link, useParams } from "react-router-dom";
import Th from "../components/Th";
import SupplierContacts from "../components/SupplierContacts";
import SupplierInvoiceNew from "../components/SupplierInvoiceNew";
import SupplierPaper, { SupplierPaperFile }
  from "../components/SupplierPaper";
import PaySupplier from "../components/PaySupplier";
import DateField from "../components/DateField";
import { useSearchParams } from "react-router-dom";
import SupplierReconcile from "../components/SupplierReconcile";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import { useCan } from "../session";

interface Order {
  id: number; order_number: string; status: string;
  created_at: string; received_at: string | null; value: number;
  /** What the wholesaler said on their own link. */
  acknowledged_at: string | null;
  promised_date: string | null;
  supplier_note: string;
  lines_short: number;
}
interface Invoice {
  id: number; invoice_number: string; invoice_date: string; due_date: string | null;
  total: number; outstanding: number; status: string; order_id: number | null;
  /** Whether the supplier's own invoice is on file behind the figures. */
  has_paper: boolean;
  /** What that document is, where there is one: the name, the size and the
   *  type, so the page itself can be drawn rather than only named. Never the
   *  bytes - sixty bills must not send sixty PDFs to draw a list. */
  paper: SupplierPaperFile | null;
}
interface Payment {
  id: number; paid_on: string; amount: number; method: string; reference: string;
  /** The receipt, or the bank's proof the money went. */
  has_receipt: boolean;
  paper: SupplierPaperFile | null;
}
interface Supplies {
  product_id: number; product: string; units_received: number; last_cost: number;
}
/** One thing the buying record says about this wholesaler, in a sentence
 *  somebody can disagree with. See services/supplier_record for why these
 *  are separate findings and not a score out of five. */
interface Finding { tone: string; says: string }

interface Quoting {
  asked: number; answered: number; declined: number; never_answered: number;
  avg_reply_days: number | null; lines_quoted: number; keenest_on: number;
}

interface Behaviour {
  orders: number; orders_received: number;
  units_ordered: number; units_received: number;
  fill_rate: number | null; short_orders: number; lines_supplied: number;
  units_outstanding: number;
  spend: number; recent_spend: number;
  avg_days: number | null; slowest_days: number | null; quickest_days: number | null;
  last_ordered: string | null; last_delivered: string | null;
  delivers: boolean; few_orders: boolean;
  quoting: Quoting; findings: Finding[];
}

interface Data {
  id: number; name: string; contact_person: string; phone: string; email: string;
  owed: number; orders: Order[]; invoices: Invoice[];
  payments: Payment[]; supplies: Supplies[]; record: Behaviour;
}

export default function SupplierDetail() {
  const { id } = useParams();
  const toast = useToast();
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState("");
  const { fetchFile } = useDownloads();

  /** The statement, as a document rather than a screenshot of a table.
   *
   *  This is the thing a pharmacy puts beside the wholesaler's own statement
   *  once a month, so it has to carry the same furniture: the account it is
   *  for, a brought-forward, a running balance that ties, and the ageing.
   */
  /** Mint their standing link and put a message around it on the clipboard.
   *  A pharmacy that has to compose the message itself sends a bare URL with
   *  no explanation, and nobody opens those. */
  const portalLink = async () => {
    try {
      const made = await api.post<{ share_text: string; expires_in_days: number }>(
        `/api/portal-admin/links/supplier/${id}`);
      await navigator.clipboard.writeText(made.share_text);
      toast.ok(`${d?.name ?? "Their"} order link is on the clipboard, with a `
        + `message around it. It lasts ${made.expires_in_days} days and shows `
        + "them their own orders only.");
    } catch (e) {
      toast.error(errorText(e, "That link could not be made."));
    }
  };

  /** THE FILE, NOT THE PRINT DIALOGUE.
   *
   *  This used to fetch the statement as data, render it to HTML in the
   *  browser and open a print window. Asked to stop: "when i click the
   *  statement button i need it to download the pdf no print it".
   *
   *  The request is right for what the document is for. A creditor statement
   *  is attached to an email querying the wholesaler's own statement, weeks
   *  after the period it covers - nobody walks one to a counter. Printing it
   *  so it can be saved as a PDF is two steps and a guess at which of the
   *  machine's printers is the PDF one, and on a till running the desktop
   *  shell there is no such printer at all, so the only people it ever
   *  worked for were the ones in a browser.
   *
   *  WHAT THIS REMOVES: the window that opened first and could be read
   *  before printing. The document is now built on the server, by
   *  `creditor_statement_pdf`, off the same `statement()` call the screen
   *  reads - so the letterhead is the pharmacy's registered one and the
   *  figures cannot differ from the ones above.
   *
   *  `fetchFile` rather than an anchor: it carries the bearer token, it puts
   *  the file in the machine's real Downloads folder when the desktop shell
   *  is running, and it says where it went. */
  const statementFile = async () => {
    const query = new URLSearchParams({
      ...(stFrom ? { since: stFrom } : {}),
      ...(stTo ? { upto: stTo } : {}),
    }).toString();
    try {
      await fetchFile(
        `/api/payables/suppliers/${id}/statement.pdf${query ? `?${query}` : ""}`,
        `the statement for ${d?.name ?? "this supplier"}`);
    } catch (e) {
      toast.error(errorText(e, "That statement could not be produced."));
    }
  };

  /** Keep what the server says it kept, rather than refetching the account.
   *
   *  The answer carries the value it stored, and nothing else on this page is
   *  derived from a contact name or a telephone number -- the orders, the
   *  invoices and the behaviour findings below do not move because somebody
   *  corrected a spelling. Fetching the whole account again to learn what we
   *  were just told is a round trip for nothing. */
  const kept = (field: keyof Data) => (value: unknown) =>
    setD((x) => (x ? ({ ...x, [field]: value } as Data) : x));

  /** Named, because filing a document has to bring the row back without
   *  throwing the page away: `has_paper` is the only thing that moved. */
  const load = useCallback(() => {
    api.get<Data>(`/api/suppliers/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That supplier could not be opened.")));
  }, [id]);

  useEffect(() => { setD(null); load(); }, [id, load]);

  // Who may file paper and correct the details. The server refuses either
  // way; this decides whether the control is drawn at all.
  const mayInvoice = useCan("supplier.invoice");
  const mayPay = useCan("supplier.pay");
  /** Keying an invoice straight onto the record, rather than only through a
   *  delivery. See `SupplierInvoiceNew` for why half a wholesaler's billing
   *  never arrives with one. */
  const [billing, setBilling] = useState(false);
  /** PAYING THEM, FROM THE RECORD THAT SHOWS WHAT IS OWED.
   *
   *  The Payments tab listed money that had gone out and offered no way to
   *  record any, so the one screen that knows what this creditor is owed
   *  sent somebody to the payables list to find them again. Asked for as
   *  "where are the action buttons". `PaySupplier` is the till's own
   *  dialog; nothing new is being invented here, it simply had no door on
   *  this page. */
  const [paying, setPaying] = useState(false);
  /** The window the statement covers. It has ALWAYS been narrowable - the
   *  endpoint takes `since` and `upto` - and the screen sent neither, so
   *  the only statement anybody could get was the whole account from the
   *  beginning. Asked for as "download filtered statements like we do with
   *  debtors". */
  const [stFrom, setStFrom] = useState("");
  const [stTo, setStTo] = useState("");
  /** Opened straight onto the statement from the list's own row, so the
   *  two-click route is one click and a window. */
  const [params] = useSearchParams();
  const [stOpen, setStOpen] = useState(params.get("statement") === "1");
  const mayManage = useCan("supplier.manage");

  /** THE PAPER BEHIND ONE ROW, IN A DIALOG.
   *
   *  What was here was the word "Open" drawn as an `<a href>` at an absolute
   *  API address, which carries no Authorization header: 401 every time,
   *  against a document that was on file. See `SupplierPaper` for the
   *  measurement. Null when nothing is open. */
  const [paper, setPaper] = useState<{
    what: string; reference: string; path: string; uploadTo: string;
    paper: SupplierPaperFile | null; mayFile: boolean;
  } | null>(null);

  const received = d?.orders.filter((o) => o.status === "received").length ?? 0;

  /** THE HORIZONTAL NAV, WHERE THE INVOICES USED TO START.
   *
   *  Five lists and a reconciler ran down this page one under another, so
   *  reading what a wholesaler had billed meant scrolling past their
   *  behaviour, and reconciling meant scrolling past everything. Asked for
   *  in those words: "we need to put a horizontal nav where the invoices
   *  start and that horizontal nav will be where a user selects what they
   *  want to see".
   *
   *  HOW THEY BEHAVE STAYS ABOVE IT, because it is not one of the things
   *  being chosen between - it is the answer to the question a buyer opened
   *  the supplier with, and it is three sentences rather than a list.
   *
   *  `usePageTabs` keeps the choice in `?tab=`, so a reconciliation can be
   *  sent to a colleague as a link and survives a reload. A count of `null`
   *  while the account is in flight pulses in place of a number rather than
   *  claiming there are none. */
  const TABS: TabDef<string>[] = [
    { key: "invoices", label: "Invoices", count: d?.invoices.length ?? null,
      hint: "What this wholesaler has billed, and what is still outstanding" },
    { key: "orders", label: "Orders", count: d?.orders.length ?? null,
      hint: "What has been asked for, what they promised and what arrived" },
    { key: "payments", label: "Payments", count: d?.payments.length ?? null,
      hint: "Money that has gone out to them" },
    { key: "reconcile", label: "Reconcile",
      hint: "Which payment covered which invoices" },
    { key: "supplies", label: "What they supply",
      count: d?.supplies.length ?? null,
      hint: "Taken from what has actually been delivered" },
    { key: "contacts", label: "Contacts",
      hint: "Who the orders go to, and who to ring about an invoice" },
  ];
  const [tab, setTab] = usePageTabs(TABS, "invoices");

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Creditors", to: "/payables" },
              { label: d?.name ?? "This supplier" }]}
      eyebrow="Supplier"
      title={d?.name ?? ""}
      /* The contact, the number and the address were a grey line with dots
         between them under the name. Three kinds of fact run together read as
         a sentence rather than as fields, and they are the three most likely
         to be wrong, because a wholesaler changes its rep and nobody tells the
         pharmacy. Corrected here, where they are read.
         A manager's or an administrator's, which the server decides and this
         page does not restate: an assistant sees the value and no pencil. */
      loading={!d && !error}
      error={error}
      meta={[
        { label: "Contact",
          value: !d ? "" : d.contact_person
            || <span className="muted">Nobody named</span>,
          change: d && { entity: "supplier", id: d.id, field: "contact_person",
                         value: d.contact_person,
                         onSaved: kept("contact_person") } || undefined },
        { label: "Telephone",
          value: !d ? "" : d.phone
            ? <a href={`tel:${d.phone}`}>{d.phone}</a>
            : <span className="muted">Not on file</span>,
          change: d && { entity: "supplier", id: d.id, field: "phone",
                         value: d.phone,
                         onSaved: kept("phone") } || undefined },
        { label: "Email",
          value: !d ? "" : d.email
            || <span className="muted">Not on file</span>,
          change: d && { entity: "supplier", id: d.id, field: "email",
                         value: d.email,
                         onSaved: kept("email") } || undefined },
      ]}
      actions={d && (
        <>
          {/* THE LINK THAT STOPS THE TELEPHONE CALL.
              "When is it coming" is the commonest call a pharmacy makes.
              This lets the wholesaler answer it once, in writing, on their
              own link, and the answer lands beside the order instead of on
              somebody's scrap of paper. */}
          <BusyButton className="btn secondary" onClick={portalLink}
                      icon={LinkSimple} iconSize={15} busyLabel="Making it…">
            Their order link
          </BusyButton>
          {/* A BARE PRINTER ICON WAS THE WHOLE CONTROL, and it produced
              the account from the beginning of time. Two things wrong with
              that: an icon with no word beside it is not findable -
              "you dont put Statement download, really?" - and a statement
              nobody can narrow is not the document a creditor is sent. The
              endpoint has taken `since` and `upto` since it was written;
              only the screen never asked.
              THE PRINTER MARK IS GONE WITH THE PRINTING. This opens the
              period, and the period has the download on it; a printer over
              a control that produces a file names the wrong machine. */}
          <button className="btn secondary" onClick={() => setStOpen((o) => !o)}
                  aria-expanded={stOpen}>
            <Receipt size={15} /> Statement
          </button>
        </>
      )}
      facts={[
        /* The five things a buyer argues terms from are the same for every
           wholesaler, so they are named on the screen before the account comes
           back. Only the money, the rate and the days wait, and the verdict on
           whether they deliver waits with them. */
        { label: "Owed now",
          value: <Figure ready={!!d} w="9ch">{d && money(d.owed)}</Figure>,
          hint: <Figure ready={!!d} w="16ch">
            {d && (d.owed > 0 ? "Unpaid invoices" : "Nothing outstanding")}
          </Figure> },
        { label: "Orders",
          value: <Figure ready={!!d} w="4ch">{d?.orders.length}</Figure>,
          hint: <><Figure ready={!!d} w="3ch">{d && received}</Figure> received</> },
        // THE TWO FIGURES A BUYER RENEWING TERMS ACTUALLY ARGUES FROM.
        //
        // What arrived of what was asked for, and how long it took. Both
        // existed in the orders all along and neither had a screen, so the
        // conversation with a wholesaler was held on what somebody
        // remembered.
        { label: "Arrives",
          value: <Figure ready={!!d} w="9ch">
            {d && (d.record.fill_rate === null ? "Not known"
              : `${Math.round(d.record.fill_rate * 100)}%`)}
          </Figure>,
          hint: <Figure ready={!!d} w="20ch">
            {d && (d.record.fill_rate === null
              ? (d.record.units_outstanding
                  ? `${d.record.units_outstanding} unit(s) still to come`
                  : "Nothing delivered yet")
              : d.record.short_orders
                ? `${d.record.short_orders} order(s) came up short`
                : "of what was ordered")}
          </Figure>,
          tone: !d || d.record.fill_rate === null ? undefined
            : d.record.delivers ? "ok" : "bad" },
        { label: "Takes",
          value: <Figure ready={!!d} w="9ch">
            {d && (d.record.avg_days === null ? "Not known"
              : `${d.record.avg_days} days`)}
          </Figure>,
          hint: <Figure ready={!!d} w="18ch">
            {d && (d.record.slowest_days !== null && d.record.quickest_days !== null
              && d.record.slowest_days > d.record.quickest_days
                ? `between ${d.record.quickest_days} and ${d.record.slowest_days}`
                : "from sending the order")}
          </Figure> },
        { label: "Spent with them",
          value: <Figure ready={!!d} w="9ch">{d && money(d.record.spend)}</Figure>,
          hint: <Figure ready={!!d} w="20ch">
            {d && (d.record.recent_spend
              ? `${money(d.record.recent_spend)} in the last 90 days`
              : "Nothing in the last 90 days")}
          </Figure> },
      ]}
    >
      {stOpen && (
        <div className="card sd-statement">
          {/* THE RAIL NOW READS LEFT TO RIGHT AS A SENTENCE.
              It was an unlabelled pair of empty date boxes, a button reading
              "Statement" on a bar already headed Statement, and a reset
              wedged between them - all huddled in the left 600px of a
              1336px rail with 730px of nothing after it. Asked for in those
              words: "this filter with dated and statemets buttons should be
              designed well with good horizontal spacing".
              What is being chosen goes on the left, said in a word so the
              two empty boxes are not a riddle; the reset sits against what
              it resets; and the one thing the rail is for is pushed to the
              far end by a spacer, which is the house way of using the width
              rather than leaving it blank. */}
          <div className="filter-bar">
            <span className="filter-for">Period</span>
            <span className="filter-range">
              <DateField value={stFrom}
                         onChange={(e) => setStFrom(e.target.value)}
                         ariaLabel="Statement from" />
              <span className="muted reg-to">to</span>
              <DateField value={stTo}
                         onChange={(e) => setStTo(e.target.value)}
                         ariaLabel="Statement to" />
            </span>
            {/* Only where there is something to clear. A reset beside two
                empty boxes is a control that cannot do anything, and the
                sentence below already says the whole account is what you
                get. */}
            {(stFrom || stTo) && (
              <button className="btn ghost small"
                      onClick={() => { setStFrom(""); setStTo(""); }}>
                The whole account
              </button>
            )}
            <span className="spacer" />
            <BusyButton className="btn primary" icon={DownloadSimple}
                        iconSize={15} onClick={statementFile}
                        busyLabel={"Building it\u2026"}>
              Download the statement
            </BusyButton>
          </div>
          <p className="muted small">
            {stFrom || stTo
              ? "A PDF of the movements in that window, with the balance "
                + "brought forward at the start of it."
              : "A PDF of every movement on the account. Narrow it to send a "
                + "creditor the period they are querying."}
          </p>
        </div>
      )}
      {/* Five panel headings and twenty two column heads, every one of them
          written down here and the same for every wholesaler in the country.
          Behind the gate a buyer opening a supplier to settle an argument
          about delivery got a name and nothing under it until the whole
          account arrived. The headings and the heads are drawn at once now,
          and each empty line still waits for its own count, because "nothing
          has been billed" is a finding about a supplier and not about a page
          that has yet to hear back. */}

      {/* Leads the page: a buyer opening a supplier is usually about to
          order from them or about to stop, and both are decided on this
          rather than on the invoice list. */}
      <Panel title="How they behave" count={d?.record.findings.length}
             empty={d ? "Nothing has been ordered from them yet, so there is nothing to judge."
                      : undefined}>
        {!d ? (
          <ul className="sup-findings">
            {[0, 1, 2].map((i) => (
              <li key={i} className="sup-finding">
                <Block w="34ch" h="1em" className="sk-val" />
              </li>
            ))}
          </ul>
        ) : (
          <ul className="sup-findings">
            {d.record.findings.map((f, i) => (
              <li key={i} className={`sup-finding is-${f.tone}`}>{f.says}</li>
            ))}
          </ul>
        )}
        {/* Whether this strip belongs on the page at all depends on whether
            they have ever been asked to quote, so it waits for the answer. */}
        {d && d.record.quoting.asked > 0 && (
              <div className="sup-quoting">
                <div>
                  <b>{d.record.quoting.answered} of {d.record.quoting.asked}</b>
                  <span className="muted small">Requests answered</span>
                </div>
                <div>
                  <b>{d.record.quoting.keenest_on} of {d.record.quoting.lines_quoted}</b>
                  <span className="muted small">Lines they were cheapest on</span>
                </div>
                <div>
                  <b>
                    {d.record.quoting.avg_reply_days === null
                      ? "Not known"
                      : `${d.record.quoting.avg_reply_days} days`}
                  </b>
                  <span className="muted small">To reply on average</span>
                </div>
          </div>
        )}
      </Panel>

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "invoices" && (
      <Panel title="Invoices" count={d?.invoices.length}
             empty={d ? "Nothing has been billed by this supplier yet. "
                        + "Record one with the button beside this heading, "
                        + "or book a delivery in and the invoice comes "
                        + "with it."
                      : undefined}
             /* PRIMARY, NOT GHOST. A ghost button has no fill and no border:
                the one thing this panel invites somebody to do was drawn as
                grey text in the corner and read as a caption. "you didnt
                color other buttons in there like 'Record an invoice', it
                needs to be blue like other buttons so that it can be
                identified." */
             aside={mayInvoice && !billing ? (
               <button type="button" className="btn primary small"
                       onClick={() => setBilling(true)}>
                 <Plus size={14} weight="bold" /> Record an invoice
               </button>
             ) : undefined}>
        {/* THE PANEL COULD LIST INVOICES AND FILE PAPER AGAINST ONE THAT
            WAS ALREADY THERE, AND NOT PUT ONE THERE. The only way in was a
            goods receipt, which is right for a delivery and wrong for the
            half of a wholesaler's billing that arrives without one. */}
        {billing && (
          <SupplierInvoiceNew supplierId={id!} onAdded={load}
                              onClose={() => setBilling(false)} />
        )}
        <table className="dt">
          <thead>
            <tr>
              <Th>Invoice</Th><Th>Dated</Th><Th>Due</Th>
              <Th className="num">Total</Th><Th className="num">Outstanding</Th>
              <Th>Status</Th><Th>Order</Th><Th>Their invoice</Th>
            </tr>
          </thead>
          {!d ? (
            <GhostRows cols={8} rows={3}
                       widths={["60%", "50%", "50%", "45%", "45%", "40%",
                                "35%", "45%"]} />
          ) : (
            <tbody>
              {d.invoices.map((i) => (
                <tr key={i.id}>
                  <td className="mono">
                    <EntityLink kind="invoice" id={i.id}>{i.invoice_number}</EntityLink>
                  </td>
                  <td>{fmtDate(i.invoice_date)}</td>
                  <td>{i.due_date ? fmtDate(i.due_date) : "No date"}</td>
                  <td className="num">{money(i.total)}</td>
                  <td className="num">
                    {i.outstanding > 0.005 ? money(i.outstanding)
                      : <span className="muted">Settled</span>}
                  </td>
                  <td><span className="badge">{sentence(i.status)}</span></td>
                  <td className="mono">
                    <EntityLink kind="order" id={i.order_id}>
                      {i.order_id ? `#${i.order_id}` : "none"}
                    </EntityLink>
                  </td>
                  {/* THE PAPER BEHIND THE FIGURES. A creditor's query weeks
                      later - "your invoice says 1,240 and we have 1,204" -
                      is settled by opening it, not by re-reading the
                      keying.
                      ONE CONTROL THAT OPENS A DIALOG, rather than an "Open"
                      link beside an "Attach" label. The link was an
                      `<a href>` at an absolute API address and answered 401
                      every time, because an anchor carries no Authorization
                      header - so the only route to a filed invoice was
                      broken, and looked exactly like no invoice being
                      filed. */}
                  <td className="sd-paper-cell">
                    <button type="button"
                            className={`btn small ${i.has_paper ? "secondary" : "ghost"}`}
                            onClick={() => setPaper({
                              what: "invoice",
                              reference: i.invoice_number,
                              path: `/api/payables/invoices/${i.id}/paper`,
                              uploadTo: `/api/payables/invoices/${i.id}/paper`,
                              paper: i.paper, mayFile: mayInvoice })}>
                      {i.has_paper
                        ? <><FilePdf size={14} weight="fill" /> Open it</>
                        : <><Paperclip size={13} /> Not on file</>}
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>
      )}

      {tab === "orders" && (
        <Panel title="Orders" count={d?.orders.length}
               empty={d ? "No order has been raised with this supplier." : undefined}
               /* A LINK, NOT A DIALOG. Raising an order is a screen of its
                  own - a basket of lines against a shelf - and a second
                  one here would be a second place for the two to drift.
                  This is the door to it, which the tab had none of. */
               aside={d ? (
                 <Link className="btn primary small" to="/orders">
                   <Plus size={14} weight="bold" /> Raise an order
                 </Link>
               ) : undefined}>
          <table className="dt">
            <thead>
              <tr>
                <Th>Order</Th><Th>Status</Th>
                {/* What THEY said, beside what actually happened. Two
                    different facts and worth comparing: a wholesaler
                    who promises Tuesday and delivers Friday every time
                    is a different problem from one who never promises. */}
                <Th>They said</Th><Th>Received</Th>
                <Th className="num">Value</Th>
              </tr>
            </thead>
            {!d ? (
              <GhostRows cols={5} rows={3} secondLine={[2]}
                         widths={["60%", "45%", "70%", "50%", "40%"]} />
            ) : (
              <tbody>
                {d.orders.map((o) => (
                  <tr key={o.id}>
                    <td className="mono">
                      <EntityLink kind="order" id={o.id}>{o.order_number}</EntityLink>
                    </td>
                    <td><span className="badge">{sentence(o.status)}</span></td>
                    <td className="small">
                      {o.acknowledged_at ? (
                        <>
                          {o.promised_date
                            ? <>due {fmtDate(o.promised_date)}</>
                            : "confirmed, no date given"}
                          {o.lines_short > 0 && (
                            <div className="muted small">
                              {o.lines_short} line(s) short
                            </div>
                          )}
                          {o.supplier_note && (
                            <div className="muted small wrap">{o.supplier_note}</div>
                          )}
                        </>
                      ) : o.status === "sent" ? (
                        <span className="muted">Not confirmed yet</span>
                      ) : (
                        <span className="muted">Not asked</span>
                      )}
                    </td>
                    <td>{o.received_at ? fmtDate(o.received_at)
                                       : <span className="muted">Not yet</span>}</td>
                    <td className="num">{money(o.value)}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      )}

      {tab === "payments" && (
        <Panel title="Payments" count={d?.payments.length}
               empty={d ? "Nothing has been paid to this supplier." : undefined}
               aside={mayPay && d ? (
                 <button type="button" className="btn primary small"
                         onClick={() => setPaying(true)}>
                   <Plus size={14} weight="bold" /> Record a payment
                 </button>
               ) : undefined}>
          <table className="dt">
            <thead>
              <tr><Th>Paid</Th><Th>Method</Th><Th>Reference</Th>
                  <Th className="num">Amount</Th><Th>Receipt</Th></tr>
            </thead>
            {!d ? (
              <GhostRows cols={5} rows={3}
                         widths={["50%", "45%", "60%", "40%", "45%"]} />
            ) : (
              <tbody>
                {d.payments.map((p) => (
                  <tr key={p.id}>
                    <td>{fmtDate(p.paid_on)}</td>
                    <td>{p.method}</td>
                    <td className="mono">{p.reference || "none"}</td>
                    <td className="num">{money(p.amount)}</td>
                    {/* The other half of the file: the invoice says what was
                        owed, this says it was paid. A supplier chasing a
                        settled invoice is answered by sending it back. Same
                        dialog, same dead link it replaces. */}
                    <td className="sd-paper-cell">
                      <button type="button"
                              className={`btn small ${p.has_receipt ? "secondary" : "ghost"}`}
                              onClick={() => setPaper({
                                what: "receipt",
                                reference: p.reference || `Payment ${p.id}`,
                                path: `/api/payables/payments/${p.id}/receipt`,
                                uploadTo: `/api/payables/payments/${p.id}/receipt`,
                                paper: p.paper, mayFile: mayPay })}>
                        {p.has_receipt
                          ? <><FilePdf size={14} weight="fill" /> Open it</>
                          : <><Paperclip size={13} /> Not on file</>}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      )}

      {/* WHICH PAYMENT COVERED WHICH INVOICES. Its own tab, beside the two
          lists it reconciles rather than stacked under both of them. */}
      {tab === "reconcile" && (
        <SupplierReconcile supplierId={id!} mayPay={mayPay} onChanged={load} />
      )}

      {tab === "contacts" && (
        <SupplierContacts supplierId={id!} mayEdit={mayManage} />
      )}

      {tab === "supplies" && (
      <Panel title="What they supply" count={d?.supplies.length}
             empty={d ? "Nothing has been received from this supplier yet, so there is nothing to list."
                      : undefined}
             aside={<span className="muted small">
               Taken from what has actually been delivered
             </span>}>
        <table className="dt">
          <thead>
            <tr><Th>Medicine</Th><Th className="num">Units received</Th><Th className="num">Last cost</Th></tr>
          </thead>
          {!d ? (
            <GhostRows cols={3} rows={3} widths={["80%", "40%", "40%"]} />
          ) : (
            <tbody>
              {d.supplies.map((s) => (
                <tr key={s.product_id}>
                  <td>
                    <EntityLink kind="product" id={s.product_id}>{s.product}</EntityLink>
                  </td>
                  <td className="num">{s.units_received}</td>
                  <td className="num">{money(s.last_cost)}</td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>
      )}

      {paying && d && (
        <PaySupplier
          supplierId={d.id}
          supplier={d.name}
          owed={d.owed}
          /* Oldest first, which is the order a payment is allocated in and
             the order `PaySupplier` expects. Only what is still owed: a
             settled invoice on a payment dialog is a line nobody can do
             anything with. */
          invoices={d.invoices
            .filter((i) => i.outstanding > 0.005)
            .slice()
            .sort((a, b) => (a.invoice_date || "").localeCompare(
              b.invoice_date || ""))
            .map((i) => ({
              invoice_id: i.id, invoice_number: i.invoice_number,
              invoice_date: i.invoice_date, due_date: i.due_date || "",
              outstanding: i.outstanding, days_overdue: 0,
              status: i.status,
            }))}
          onClose={() => setPaying(false)}
          onPaid={() => { setPaying(false); load(); }} />
      )}

      {paper && (
        <SupplierPaper
          what={paper.what}
          reference={paper.reference}
          path={paper.path}
          uploadTo={paper.uploadTo}
          paper={paper.paper}
          mayFile={paper.mayFile}
          /* Reload the account and shut the dialog: `paper` is a snapshot of
             the row it was opened from, so leaving it open after a new file
             lands would go on showing the one it replaced. */
          onFiled={() => { load(); setPaper(null); }}
          onClose={() => setPaper(null)} />
      )}
    </RecordPage>
  );
}
