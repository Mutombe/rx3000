/** A supplier: what has been ordered, what has been billed, what has been paid.
 *
 *  The creditor ageing named six suppliers and none of them led anywhere, so
 *  the obvious next question, what is behind this two thousand dollars, had
 *  no answer short of running three reports.
 */
import { useCallback, useEffect, useState } from "react";
import { LinkSimple, Printer } from "@phosphor-icons/react";
import { api, apiBase, errorText, fmtDate, fmtDateTime, money, sentence }
  from "../api";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Block, Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useToast } from "../components/Toast";
import { useParams } from "react-router-dom";
import Th from "../components/Th";
import SupplierContacts from "../components/SupplierContacts";
import SupplierInvoiceNew from "../components/SupplierInvoiceNew";
import DateField from "../components/DateField";
import { useSearchParams } from "react-router-dom";
import SupplierReconcile from "../components/SupplierReconcile";
import FiledPaper from "../components/FiledPaper";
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
}
interface Payment {
  id: number; paid_on: string; amount: number; method: string; reference: string;
  /** The receipt, or the bank's proof the money went. */
  has_receipt: boolean;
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
  const [printing, setPrinting] = useState(false);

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

  const printStatement = async () => {
    setPrinting(true);
    try {
      const [head, doc] = await Promise.all([
        letterhead(),
        api.get<any>(`/api/payables/suppliers/${id}/statement`
                     + (stFrom || stTo
                        ? `?${new URLSearchParams({
                            ...(stFrom ? { since: stFrom } : {}),
                            ...(stTo ? { upto: stTo } : {}),
                          }).toString()}`
                        : "")),
      ]);
      printDocument(head, {
        kind: "Statement of account",
        to: [doc.supplier, doc.contact, doc.phone, doc.email].filter(Boolean),
        meta: [
          { label: "Account", value: doc.account_code },
          { label: "Date", value: fmtDate(doc.to) },
          { label: "Period from", value: fmtDate(doc.from) },
          { label: "Amount due", value: money(doc.amount_due), strong: true },
        ],
        columns: [
          { key: "date", label: "Date", width: "22mm" },
          { key: "reference", label: "Reference", width: "30mm" },
          { key: "description", label: "Description" },
          { key: "debit", label: "Debit", numeric: true, width: "24mm" },
          { key: "credit", label: "Credit", numeric: true, width: "24mm" },
          { key: "balance", label: "Balance", numeric: true, width: "26mm" },
        ],
        opening: {
          description: "Balance brought forward",
          balance: money(doc.brought_forward),
        },
        rows: doc.lines.map((l: any) => ({
          date: fmtDate(l.date),
          reference: l.reference,
          description: l.description,
          debit: l.debit == null ? "" : money(l.debit),
          credit: l.credit == null ? "" : money(l.credit),
          balance: money(l.balance),
        })),
        totals: {
          description: "Closing balance",
          debit: money(doc.debits),
          credit: money(doc.credits),
          balance: money(doc.closing),
        },
        ageing: [
          ...doc.ageing.map((a: any) => ({ label: a.label, value: money(a.value) })),
          { label: "Amount due", value: money(doc.amount_due), strong: true },
        ],
        note: head.terms
          || "Please quote the account number shown above on every remittance.",
      });
    } catch (e) {
      toast.error(errorText(e, "That statement could not be produced."));
    } finally {
      setPrinting(false);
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

  const received = d?.orders.filter((o) => o.status === "received").length ?? 0;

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
          {/* The words carried the progress here: "Preparing…" was how anybody
              knew the statement was being built. With them gone the only
              signal left was the button going grey, which looks exactly like
              a button that is simply disabled — so the mark spins instead,
              the way every other busy control in this product does. */}
          {/* A BARE PRINTER ICON WAS THE WHOLE CONTROL, and it produced
              the account from the beginning of time. Two things wrong with
              that: an icon with no word beside it is not findable -
              "you dont put Statement download, really?" - and a statement
              nobody can narrow is not the document a creditor is sent. The
              endpoint has taken `since` and `upto` since it was written;
              only the screen never asked. */}
          <button className="btn secondary" onClick={() => setStOpen((o) => !o)}>
            <Printer size={15} /> Statement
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
          <div className="filter-bar">
            <span className="filter-range">
              <DateField value={stFrom}
                         onChange={(e) => setStFrom(e.target.value)}
                         ariaLabel="Statement from" />
              <span className="muted reg-to">to</span>
              <DateField value={stTo}
                         onChange={(e) => setStTo(e.target.value)}
                         ariaLabel="Statement to" />
            </span>
            <button className="btn primary small" onClick={printStatement}
                    disabled={printing}>
              {printing ? "Preparing\u2026" : "Statement"}
            </button>
            <button className="btn ghost small"
                    onClick={() => { setStFrom(""); setStTo(""); }}>
              The whole account
            </button>
          </div>
          <p className="muted small">
            {stFrom || stTo
              ? "Only the movements in that window, with the balance brought "
                + "forward at the start of it."
              : "Every movement on the account. Narrow it to send a creditor "
                + "the period they are querying."}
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

      <Panel title="Invoices" count={d?.invoices.length}
             empty={d ? "Nothing has been billed by this supplier yet. "
                        + "Record one with the button beside this heading, "
                        + "or book a delivery in and the invoice comes "
                        + "with it."
                      : undefined}
             aside={mayInvoice && !billing ? (
               <button type="button" className="btn ghost small"
                       onClick={() => setBilling(true)}>
                 Record an invoice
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
                      keying. */}
                  <td>
                    <FiledPaper
                      filed={i.has_paper}
                      what="invoice"
                      href={`${apiBase}/api/payables/invoices/${i.id}/paper`}
                      uploadTo={`/api/payables/invoices/${i.id}/paper`}
                      disabled={!mayInvoice}
                      onFiled={load} />
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>

      <div className="grid cols-2">
        <Panel title="Orders" count={d?.orders.length}
               empty={d ? "No order has been raised with this supplier." : undefined}>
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

        <Panel title="Payments" count={d?.payments.length}
               empty={d ? "Nothing has been paid to this supplier." : undefined}>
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
                        settled invoice is answered by sending it back. */}
                    <td>
                      <FiledPaper
                        filed={p.has_receipt}
                        what="receipt"
                        href={`${apiBase}/api/payables/payments/${p.id}/receipt`}
                        uploadTo={`/api/payables/payments/${p.id}/receipt`}
                        disabled={!mayPay}
                        onFiled={load} />
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </Panel>
      </div>

      {/* WHICH PAYMENT COVERED WHICH INVOICES. Below the two lists it
          reconciles, because it is read after them. */}
      <SupplierReconcile supplierId={id!} mayPay={mayPay} onChanged={load} />

      <SupplierContacts supplierId={id!} mayEdit={mayManage} />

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
    </RecordPage>
  );
}
