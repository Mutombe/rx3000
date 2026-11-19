import { billingMix, howItWasPaid } from "../howPaid";
import { useCallback, useEffect, useState } from "react";
import { Figure } from "../components/Skeleton";
import RecordPage from "../components/RecordPage";
import { Link, useParams } from "react-router-dom";
import { api, errorText, fmtDateTime, money } from "../api";
import DataTable, { Column } from "../components/DataTable";
import { EntityLink } from "../components/Filters";
import { Highlights } from "../components/record";
import * as labelRun from "../labelRun";
import { Patient, Sale, SaleItem } from "../types";
import { usePharmacy } from "../hooks/usePharmacy";
import { ArrowLeft, ArrowUUpLeft, Printer, Receipt, UserCircle } from "@phosphor-icons/react";
import { useStepUp, CANCELLED } from "../components/StepUp";
import { useConfirm } from "../components/Confirm";
import ReturnLines from "../components/ReturnLines";
import { useToast } from "../components/Toast";
import { useRowWork } from "../hooks/useRowWork";

/** What the tax authority holds against this sale. */
interface FiscalReceipt {
  id: number; receipt_type: string; global_counter: number; status: string;
  verification_url: string; reverses_receipt_id: number | null; total: number;
}

export default function SaleDetail() {
  const pharmacy = usePharmacy();
  const { id } = useParams();
  const [sale, setSale] = useState<Sale | null>(null);
  /** Who the sale could have been for, asked for only when somebody opens the
   *  customer to change it. A till's patient list is long and almost no visit
   *  to a sale touches it. */
  const [patients, setPatients] = useState<Patient[]>([]);
  const loadPatients = useCallback(() => {
    if (patients.length) return;
    api.get<Patient[]>("/api/patients?limit=500").then(setPatients)
      .catch(() => undefined);
  }, [patients.length]);
  const [error, setError] = useState("");
  const [receipts, setReceipts] = useState<FiscalReceipt[]>([]);
  /** Whether the filing could not be read. An empty list means "never filed",
   *  which is a different thing and decides which reversal is offered. */
  const [receiptsUnknown, setReceiptsUnknown] = useState(false);
  const [returning, setReturning] = useState(false);
  const { guarded, prompt } = useStepUp();
  const confirm = useConfirm();
  const toast = useToast();
  const work = useRowWork();

  function load() {
    api.get<Sale>(`/api/pos/sales/${id}`).then(setSale).catch((e) => setError(e.message));
    // Whether this sale was filed decides how it can be reversed, so it is
    // read before anybody presses anything rather than discovered from a 400.
    api.get<FiscalReceipt[]>(`/api/fiscal/receipts?sale_id=${id}`)
      .then((r) => { setReceipts(r); setReceiptsUnknown(false); })
      /* AN EMPTY LIST IS "NEVER FILED", AND THAT ROUTES THE REVERSAL.
       *
       * The comment above says these are read before anybody presses anything
       * precisely so the right reversal is offered. A failed read produced an
       * empty list, which means the same thing as a sale that was never filed
       * with the revenue authority — so the screen would offer a void on a
       * receipt that has been filed, which is the one reversal that is not
       * allowed once it has. */
      .catch(() => { setReceipts([]); setReceiptsUnknown(true); });
  }
  useEffect(load, [id]);

  const filed = receipts.find((r) => r.receipt_type !== "credit_note");
  const creditNote = receipts.find((r) => r.receipt_type === "credit_note");
  const reversed = sale?.status === "void" || sale?.status === "credited";

  /** Undo a sale the right way round.
   *
   *  Two different operations, and which one is legal is not the cashier's
   *  judgement to make. A receipt already filed with ZIMRA can never be
   *  withdrawn: the record stands and a credit note is filed against it. One
   *  that was never filed is simply voided. The server enforces this; until
   *  now it enforced it by returning a 400 telling the caller to POST to a
   *  URL, which is a sentence written for somebody with curl.
   */
  async function reverse() {
    if (!sale) return;
    /* WHETHER IT WAS FILED DECIDES WHICH REVERSAL IS LEGAL, SO NOT KNOWING
     * HAS TO STOP HERE.
     *
     * Everywhere else in this pass a failed read is surfaced and the work
     * carries on, because a checker being down must not stop a pharmacy
     * trading. This one is different: the two reversals are not
     * interchangeable, offering a void on a filed receipt is the one thing
     * ZIMRA does not allow, and the consequence of guessing is a refusal
     * nobody can undo rather than a figure somebody can look up.
     */
    if (receiptsUnknown) {
      toast.error("Whether this sale was filed with ZIMRA could not be read, "
                  + "and that decides whether it is voided or credited. "
                  + "Reload the page and try again.");
      return;
    }
    const ok = await confirm({
      title: filed ? "File a credit note?" : "Void this sale?",
      body: filed
        ? <>Fiscal receipt <b>{filed.global_counter}</b> has been filed with
            ZIMRA and cannot be withdrawn. A credit note will be filed against
            it, the stock returned to the batches it came from, and any claim
            reversed. Both documents stay on the record.</>
        : <>This sale was never filed with ZIMRA, so it can be voided outright.
            The stock returns to the batches it came from and any claim is
            reversed.</>,
      confirmLabel: filed ? "File the credit note" : "Void it",
      destructive: true,
    });
    if (!ok) return;
    // Reversing a sale puts stock back and moves money. It takes a moment, and
    // the page said nothing while it did, so the only way to know whether it
    // had gone was to press it again — which on a void is the worst possible
    // second press.
    const result = await work.run(sale.id,
      filed ? "Filing the credit note…" : "Reversing the sale…",
      () => guarded(
        "sale.void",
        (token) => filed
          ? api.post<any>(`/api/fiscal/credit-note/${sale.id}`, {}, token)
          : api.post<any>(`/api/pos/sales/${sale.id}/void`, {}, token),
        `${filed ? "Credit note against" : "Void"} ${sale.sale_number}`,
      ),
      { failed: `${sale.sale_number} was not reversed. It stands as it was.` });
    if (result === undefined || result === CANCELLED) return;
    toast.ok(filed
      ? "Credit note filed. The original receipt still stands."
      : `${sale.sale_number} voided and the stock returned.`);
    load();
  }

  /** Move an unpaid sale onto the customer's account.
   *
   *  The third thing that can happen to a sale awaiting payment, after being
   *  paid and being voided: the goods have gone, the customer is not paying
   *  today, and the debt should move from "money expected at the door" to
   *  "money owed on an account" — where it can be aged, chased and provided
   *  against. The endpoint has been there since the till was written and no
   *  screen offered it, so in practice a pharmacy either voided a sale that had
   *  actually gone out, or left it pending forever.
   */
  async function toAccount() {
    // Captured, because the narrowing above does not survive into the JSX
    // closure below — TypeScript will not carry it across a callback.
    const it = sale;
    if (!it) return;
    const ok = await confirm({
      title: "Put this sale on the customer's account?",
      body: (
        <>
          <b>{money(it.total)}</b> moves off the till and onto{" "}
          {it.patient
            ? <b>{it.patient.first_name} {it.patient.last_name}</b>
            : "the customer"}'s account, where it will age with everything else
          they owe. The goods stay gone. This is not a reversal.
        </>
      ),
      confirmLabel: "Put it on account",
    });
    if (!ok) return;
    // The server refuses a sale that is not pending and one with no customer
    // attached, and says which. Shown as written: "attach the customer first"
    // is the instruction, and rewording it here would lose it.
    await work.run(it.id, "Putting it on account…",
      () => api.post<{ message?: string }>(
        `/api/pos/sales/${it.id}/transfer-to-account`, {}),
      { ok: (r) => r.message || "On account, and ageing from today.",
        failed: "That sale could not be transferred.",
        after: load });
  }

  if (error)
    return (
      <div className="page">
        {/* A page that could not load says so in place. A toast over a
            blank screen tells nobody what they were looking at. */}
        <div className="alert error">{error}</div>
        <p data-said className="muted pad">
          Nothing was loaded for this record. Check the connection and try again.
        </p>
      </div>
    );
  /* A `DetailSkeleton` stood here and replaced the receipt with two grey
   * cards. What it hid was the trail, the word Sale, the labels Taken, Paid
   * by and Customer, the Front Shop link, the six figure labels in the strip
   * and the five column heads of the lines table. A till receipt has the same
   * shape every time; none of that shape is an answer from the server. It is
   * all drawn at once now and only the figures wait. */

  /** HOW THIS BILL SPLITS. Computed here rather than in two places below,
   *  because the table and the strapline have to agree about it. */
  const mix = billingMix(sale ?? {});

  const cols: Column<SaleItem>[] = [
    { key: "description", header: "Item", sortable: true,
      render: (i) => <EntityLink to={`/products/${i.product_id}`}>{i.description}</EntityLink> },
    /* WHICH COUNTER EACH LINE CAME OVER.
       Asked for from the till, about a script and shop goods on one bill: "if
       we want to see in the detail page we should be able to see everything
       there". Everything was already here - every line, with its money - and
       what was missing was which was which. A shortfall of $23 and a $4
       toothbrush read as two shop lines.

       ONLY WHERE THE SPLIT CAN BE MEASURED. A sale imported from Care Xpress's
       old system carries a script number and not one linked line, so a column
       drawn on those would mark every medicine "Front shop" - which is false,
       and on a page somebody prints for a query it is confidently false. See
       `billingMix`: nothing is concluded from an absence. */
    ...(mix.identified ? [{
      key: "from", header: "From", sortable: false,
      value: (i: SaleItem) => (i.prescription_item_id != null
        ? "Dispensary" : "Front shop"),
      render: (i: SaleItem) => (i.prescription_item_id != null
        ? <span className="badge muted">Dispensary</span>
        : <span className="badge">Front shop</span>),
    } as Column<SaleItem>] : []),
    { key: "quantity", header: "Qty", align: "right", sortable: true, total: (i) => i.quantity },
    { key: "unit_price", header: "Unit", align: "right", sortable: true, render: (i) => money(i.unit_price) },
    { key: "vat_rate", header: "VAT", align: "right", render: (i) => `${Math.round(i.vat_rate * 100)}%` },
    { key: "line_total", header: "Line total", align: "right", sortable: true,
      render: (i) => <b>{money(i.line_total)}</b>,
      total: (i) => i.line_total, totalRender: (n) => money(n) },
  ];

  // What the customer handed over, named. Never "split": the scheme's share
  // is stated separately on this page, by name, so the word added nothing and
  // replaced the one thing somebody opens this page to see. See howPaid.ts.
  const tender = sale ? howItWasPaid(sale) : "";

  return (
    <RecordPage
      loading={!sale}
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Point of sale", to: "/pos" },
              { label: sale ? sale.sale_number : "Opening the receipt" }]}
      eyebrow="Sale"
      title={sale ? <span className="mono">{sale.sale_number}</span> : null}
      meta={[
        // THE MONEY IS FINISHED; WHO IT WAS FOR IS NOT.
        //
        // When a sale was taken, and what it was paid with, are records of
        // money that has already changed hands — the second is read off the
        // tenders rather than stored as a word, so there is nothing to edit
        // even in principle. Both say so when asked.
        { label: "Taken", value: sale ? fmtDateTime(sale.created_at) : "",
          edit: sale && {
            label: "Taken", current: sale.created_at,
            refuse: "This is when the money changed hands. Correcting a sale "
                    + "that was rung up wrongly is a void and a re-ring, so "
                    + "that both halves are on the record.",
          } || undefined },
        { label: "Paid by", value: tender,
          edit: sale && {
            label: "Paid by", current: tender,
            refuse: "This is read from the payments actually taken against "
                    + "this sale, so it follows them rather than being set.",
          } || undefined },
        // AND THE ONE THAT IS. A walk-in rung up at a busy counter has nobody
        // attached; five minutes later the customer produces a loyalty card
        // or asks for it to go on their account. Until now the sale stayed
        // anonymous for ever — the money right, the stock right, and the one
        // fact connecting it to a person missing from their balance, their
        // history and their statement.
        { label: "Customer",
          value: !sale ? ""
            : sale.patient
            ? <EntityLink to={`/patients/${sale.patient_id}`}>
                {sale.patient.first_name} {sale.patient.last_name}
              </EntityLink>
            : <span className="muted">Walk in</span>,
          edit: sale && {
            label: "Customer", kind: "select" as const,
            current: sale.patient_id ? String(sale.patient_id) : "",
            onOpen: loadPatients,
            options: [
              { value: "", label: "Walk in", hint: "Nobody attached" },
              ...patients.map((x) => ({
                value: String(x.id),
                label: `${x.first_name} ${x.last_name}`,
                hint: x.profile_number || undefined,
              })),
            ],
            save: async (v: string) => {
              const saved = await api.put<Sale>(
                `/api/pos/sales/${sale.id}/customer`,
                { patient_id: v === "" ? null : Number(v) });
              setSale(saved);
            },
          } || undefined },
      ]}
      actions={
        <>
          <button className="secondary" disabled={!sale}
                  onClick={() => sale && void labelRun.sendReceipt(sale, pharmacy)
                    .then((complaint) => { if (complaint) toast.warn(complaint); })}
                  aria-label="Print this receipt again" title="Print this receipt again">
            <Printer size={14} weight="bold" />
          </button>
          {sale?.status === "pending" && !sale.transferred_at && (
            <button className="btn secondary" onClick={toAccount}>
              <UserCircle size={14} weight="bold" /> Put on account
            </button>
          )}
          {/* Part of it, rather than all of it. A customer bringing one of
              four things back had no route through this screen: both buttons
              beside it reverse the whole sale, so the till reversed all four
              and rang three up again. New receipt number, claim reversed,
              loyalty earned twice. It was done on paper instead, and the
              stock drifted. */}
          {!reversed && sale?.status === "paid" && (sale.items?.length ?? 0) > 0 && (
            <button className="btn secondary" onClick={() => setReturning(true)}>
              <ArrowUUpLeft size={13} weight="bold" /> Return part
            </button>
          )}
          {/* Which reversal is legal depends on whether this was filed, so the
              button waits for the sale rather than guessing at its own
              label. */}
          {sale && !reversed && (
            <button className="btn danger" onClick={reverse}>
              <ArrowUUpLeft size={13} weight="bold" />
              {filed ? " Credit note" : " Void this sale"}
            </button>
          )}
          <Link to="/pos" className="btn secondary"><ArrowLeft size={13} weight="bold" /> Front Shop</Link>
        </>
      }
    >

      {sale?.transferred_at && (
        // A transferred sale is still `pending`, because it is still unpaid.
        // Without this the record shows the same amber badge as a COD nobody
        // has chased, and the two need different action.
        <div className="alert ok">
          <UserCircle size={16} weight="fill" />
          <span>
            On {sale.patient
              ? `${sale.patient.first_name} ${sale.patient.last_name}'s`
              : "the customer's"} account since {fmtDateTime(sale.transferred_at)}.
            It ages with everything else they owe rather than sitting on the
            till as an unpaid sale.
          </span>
        </div>
      )}

      <div className="card record-hero">
        {/* Six labels that are the same on every receipt this till has ever
            printed, so they are printed at once and the figures alone wait. */}
        <Highlights items={!sale ? [
          { label: "Total", value: <Figure ready={false} w="9ch">{null}</Figure> },
          { label: "Tendered", value: <Figure ready={false} w="9ch">{null}</Figure> },
          { label: "Rung up by", value: <Figure ready={false} w="16ch">{null}</Figure> },
          { label: "Payment taken by", value: <Figure ready={false} w="16ch">{null}</Figure> },
          { label: "Status", value: <Figure ready={false} w="7ch">{null}</Figure> },
          { label: "Loyalty", value: <Figure ready={false} w="6ch">{null}</Figure> },
        ] : [
          { label: "Total", value: money(sale.total), hint: `incl. VAT ${money(sale.vat_amount)}` },
          { label: "Tendered", value: money(sale.amount_tendered),
            hint: sale.change_due ? `change ${money(sale.change_due)}` : tender },
          // Two people, and each answers only for their own half of it: the
          // dispenser who rang it up when the medicine left the shelf, and
          // whoever actually took the money at the front.
          { label: "Rung up by", value: sale.cashier_name || "none" },
          { label: "Payment taken by",
            value: sale.settled_by_name || "Not yet paid",
            hint: sale.settled_at ? fmtDateTime(sale.settled_at) : undefined },
          { label: "Status", value: sale.status,
            hint: <span className={`badge ${sale.status === "paid" ? "ok" : sale.status === "void" ? "danger" : "warn"}`}>
              {sale.status}</span> },
          { label: "Loyalty", value: `${sale.loyalty_points_earned} pts`,
            hint: sale.loyalty_points_redeemed ? `${sale.loyalty_points_redeemed} redeemed` : "earned on this sale" },
        ]} />

        {sale?.payment_method === "card" && (
          <dl className="detail-fields set-below">
            <div><dt>Auth code</dt>
              <dd>{sale.card_auth_code
                ? <span className="mono">{sale.card_auth_code}</span>
                : <span className="badge warn">Not captured, cannot be reconciled</span>}</dd></div>
            <div><dt>Acquirer reference</dt><dd className="mono">{sale.card_reference || "none"}</dd></div>
            <div><dt>Card</dt><dd>{sale.card_last4 ? `${sale.card_scheme || "card"} **** ${sale.card_last4}` : "none"}</dd></div>
            <div><dt>Terminal</dt><dd>{sale.terminal_id || "none"}</dd></div>
            <div><dt>Settlement batch</dt><dd>{sale.card_batch || "none"}</dd></div>
          </dl>
        )}

        {sale?.claim && (
          <div className={sale.claim.status === "approved" ? "success-banner set-below" : "error-banner set-below"}>
            Claim {sale.claim.claim_number}: <b>{sale.claim.status.toUpperCase()}</b>. {sale.claim.response_message}
            {sale.claim.patient_liable > 0 && <> Shortfall <b>{money(sale.claim.patient_liable)}</b>.</>}
          </div>
        )}
      </div>

      {/* What the revenue authority holds. Shown on the sale rather than only
          on the fiscal page, because this is where somebody stands when a
          customer is disputing a receipt. */}
      {receipts.length > 0 && (
        <div className="card">
          <h3><Receipt size={15} /> Filed with ZIMRA</h3>
          <table className="dt">
            <tbody>
              {receipts.map((r) => (
                <tr key={r.id}>
                  <td>
                    <b>{r.receipt_type === "credit_note" ? "Credit note" : "Fiscal receipt"}</b>
                    <div className="muted small mono">no. {r.global_counter}</div>
                  </td>
                  <td className="num">{money(r.total)}</td>
                  <td>
                    <span className={`badge ${r.status === "accepted" ? "ok"
                      : r.status === "rejected" ? "danger" : "warn"}`}>
                      {r.status}
                    </span>
                  </td>
                  <td className="actions">
                    {r.verification_url && (
                      <a className="btn small secondary" href={r.verification_url}
                         target="_blank" rel="noreferrer">Verify</a>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {creditNote && (
            <p className="muted small">
              The original receipt still stands and is still reported. A
              fiscalised sale is credited, never withdrawn. Reports have to be
              able to tell those apart.
            </p>
          )}
        </div>
      )}

      {reversed && !creditNote && (
        <div className="alert warn">
          This sale was voided. It was never filed with ZIMRA, so no credit note
          was needed.
        </div>
      )}

      {/* ONE BILL FOR BOTH, SAID BEFORE THE LINES RATHER THAN LEFT TO BE
          ADDED UP. The table has every line and a reader counting medicines
          against toothbrushes is doing arithmetic the page can do. Only where
          both halves are actually there: on an ordinary sale this is a
          sentence about nothing. */}
      {sale && mix.aggregated && (
        <p className="muted small" data-said>
          <b>One bill for two counters.</b>{" "}
          {money(mix.rxTotal)} was dispensed against{" "}
          {sale.rx_number || "a script"} ({mix.rxLines} line
          {mix.rxLines === 1 ? "" : "s"}), and {money(mix.shopTotal)} of shop
          goods were rung up at the till ({mix.shopLines} line
          {mix.shopLines === 1 ? "" : "s"}). The customer paid once, so there
          is one receipt and one payment against the lot.
        </p>
      )}

      {/* "This sale has no lines" is a finding about a receipt, so it waits
          until there is a receipt to find it in. */}
      <DataTable columns={cols} loading={!sale} rows={sale?.items ?? []}
        rowKey={(i) => i.id} totals
        empty="This sale has no lines" />
      {returning && sale && (
        <ReturnLines saleId={sale.id} items={sale.items ?? []}
          onClose={() => setReturning(false)}
          onDone={load} />
      )}
      {prompt}
    </RecordPage>
  );
}
