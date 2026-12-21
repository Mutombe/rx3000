import { billingMix, customerTenders, howItWasPaid, inAnotherCurrency } from "../howPaid";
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
import { ArrowLeft, ArrowUUpLeft, CreditCard, Printer, Receipt, UserCircle } from "@phosphor-icons/react";
import { useStepUp, CANCELLED } from "../components/StepUp";
import CorrectTender from "../components/CorrectTender";
import { useCan } from "../session";
import { useConfirm } from "../components/Confirm";
import ReturnLines from "../components/ReturnLines";
import { useToast } from "../components/Toast";
import { useRowWork } from "../hooks/useRowWork";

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
  const [returning, setReturning] = useState(false);
  const { guarded, prompt } = useStepUp();
  const confirm = useConfirm();
  const toast = useToast();
  const work = useRowWork();

  // Authority over a record somebody else may already have reconciled
  // against, which is the question `cash.reconcile` asks. The endpoint is
  // gated on the same capability; this only decides whether the button is
  // drawn, because a control that refuses after it is pressed teaches people
  // to stop trusting the ones that do not.
  const mayCorrect = useCan("cash.reconcile");
  const [correcting, setCorrecting] = useState(false);

  function load() {
    api.get<Sale>(`/api/pos/sales/${id}`).then(setSale).catch((e) => setError(e.message));
  }
  useEffect(load, [id]);

  const reversed = sale?.status === "void" || sale?.status === "credited";

  /** Undo a sale.
   *
   *  ONE OPERATION, WHERE THERE USED TO BE TWO. A receipt filed with the
   *  revenue authority could never be withdrawn, so this screen read the
   *  filing first and offered a credit note instead of a void - and refused
   *  to act at all when that read failed, because offering the wrong one was
   *  worse than offering neither.
   *
   *  Nothing is filed any more. A void returns the stock to the batches it
   *  came from and reverses the claim, which is the whole of what reversing a
   *  sale means here, so there is no second path and nothing to look up
   *  before pressing.
   */
  async function reverse() {
    if (!sale) return;
    const ok = await confirm({
      title: "Void this sale?",
      body: <>The stock returns to the batches it came from and any claim is
             reversed.</>,
      confirmLabel: "Void it",
      destructive: true,
    });
    if (!ok) return;
    // Reversing a sale puts stock back and moves money. It takes a moment, and
    // the page said nothing while it did, so the only way to know whether it
    // had gone was to press it again - which on a void is the worst possible
    // second press.
    const result = await work.run(sale.id, "Reversing the sale…",
      () => guarded(
        "sale.void",
        (token) => api.post<any>(`/api/pos/sales/${sale.id}/void`, {}, token),
        `Void ${sale.sale_number}`,
      ),
      { failed: `${sale.sale_number} was not reversed. It stands as it was.` });
    if (result === undefined || result === CANCELLED) return;
    toast.ok(`${sale.sale_number} voided and the stock returned.`);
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
        `/api/pos/sales/${it.id}/transfer-to-account`,
        // No account named here: the server falls back to the one the sale
        // already carries and otherwise refuses with what to do about it,
        // which this page shows as written.
        {}),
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
        // AND IT FOLLOWS THEM, SO THE PAYMENTS ARE WHAT GET CORRECTED.
        //
        // This refused outright, which was true as far as it went and left
        // nowhere to go. A card payment rung up as cash is a fact that is
        // wrong: the sale reads cash for ever, the day's takings-by-method
        // is out in two directions at once, and the ledger has the money in
        // the cash account a bookkeeper reconciles against the bank. The
        // refusal now names the route instead of being the end of the road.
        { label: "Paid by", value: tender,
          edit: sale && {
            label: "Paid by", current: tender,
            refuse: "This is read from the payments actually taken against "
                    + "this sale, so it follows them rather than being set. "
                    + (mayCorrect
                       ? "If it was taken on something else, use “Correct "
                         + "how it was paid” above — that corrects the "
                         + "payment, and the books with it."
                       : "If it was taken on something else, a manager can "
                         + "correct the payment itself."),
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
          {/* Only on a sale that has actually been paid for: there is no
              instrument to correct on one nobody has settled. */}
          {mayCorrect && sale && (sale.tenders || []).some((t) => !t.is_change)
            && (
            <button className="btn secondary" onClick={() => setCorrecting(true)}>
              <CreditCard size={14} weight="bold" /> Correct how it was paid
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
          {/* One label, because there is one reversal. It used to read
              "Credit note" on a filed sale and wait for the filing to load
              before it knew which it was. */}
          {sale && !reversed && (
            <button className="btn danger" onClick={reverse}>
              <ArrowUUpLeft size={13} weight="bold" /> Void this sale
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
          /* TENDERED, IN THE MONEY IT WAS TENDERED IN.
             `amount_tendered` is a base figure, as every figure on a sale is,
             so a bill settled on a ZiG card showed "$43.00" on the one row
             somebody opens this page to check — and the ZWG 1,505.00 the
             customer was actually charged appeared nowhere on the screen.
             Asked for as "why is Kusangaya Tsitsi's sale still labelled as
             USD in history and in the sale's detail page".

             Where the payment came in another currency, that currency leads
             and the base figure becomes the hint: the first question is what
             the customer handed over, and the second is what the shop counts
             it as. A sale paid in the shop's own money is unchanged. */
          { label: "Tendered",
            value: (() => {
              const foreign = customerTenders(sale).filter(inAnotherCurrency);
              const codes = new Set(foreign.map((t) => t.currency_code));
              if (foreign.length === 0 || codes.size !== 1) {
                return money(sale.amount_tendered);
              }
              const code = [...codes][0];
              const face = foreign.reduce((n, t) => n + Number(t.amount || 0), 0);
              return money(face, `${code} `);
            })(),
            hint: (() => {
              const foreign = customerTenders(sale).filter(inAnotherCurrency);
              const codes = new Set(foreign.map((t) => t.currency_code));
              /* `money` supplies the base currency's own symbol, so the base
                 code is not needed in words here and is not hard-coded. */
              const said = foreign.length && codes.size === 1
                ? `at ${foreign[0].rate_used}, which is `
                  + `${money(sale.amount_tendered)}`
                : "";
              if (sale.change_due) {
                return [said, `change ${money(sale.change_due)}`]
                  .filter(Boolean).join(", ");
              }
              return said || tender;
            })() },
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
      {correcting && sale && (
        <CorrectTender saleId={sale.id} saleNumber={sale.sale_number}
          tenders={sale.tenders ?? []}
          onCancel={() => setCorrecting(false)}
          onDone={() => { setCorrecting(false); load(); }} />
      )}
      {prompt}
    </RecordPage>
  );
}
