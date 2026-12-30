/** Which payment covered which invoices.
 *
 *  THE CASE THIS IS FOR. Paying one invoice you have in front of you is
 *  already handled - the payment is recorded with its allocation. What had
 *  nowhere to go is the ordinary one: a round figure paid on account, the
 *  supplier's statement arriving a fortnight later, and somebody sitting
 *  down to work out which invoices it covered. Those payments stayed "on
 *  account" for ever and the invoices they had settled stayed outstanding.
 *
 *  ONE PAYMENT AT A TIME, DELIBERATELY. A grid of every payment against
 *  every invoice is how a spreadsheet does this and it is why the
 *  spreadsheet gets it wrong: the question being answered is always "what
 *  did THIS money pay for", and the figures that matter are what is left on
 *  the payment and what is left on each invoice.
 *
 *  THE WHOLE SPLIT IS SENT. Reconciling is a thing people get wrong twice
 *  before getting it right, so changing it replaces rather than adds - what
 *  is on the screen is what is stored, and a second attempt corrects the
 *  first instead of compounding it.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { api, errorText, fmtDate, money } from "../api";
import { Panel } from "./RecordPage";
import { GhostRows } from "./Skeleton";
import BusyButton from "./BusyButton";
import Th from "./Th";
import { useToast } from "./Toast";

interface OpenInvoice {
  id: number; invoice_number: string; invoice_date: string;
  due_date: string | null; total: number; settled: number;
  outstanding: number; status: string; has_paper: boolean;
}
interface Against { invoice_id: number; invoice_number: string; amount: number }
interface Payment {
  id: number; paid_on: string; amount: number; method: string;
  reference: string; allocated: number; on_account: number;
  has_receipt: boolean; against: Against[];
}
interface View {
  supplier: string; invoices: OpenInvoice[]; payments: Payment[];
  owed: number; on_account: number;
}

export default function SupplierReconcile({ supplierId, mayPay, onChanged }: {
  supplierId: number | string;
  mayPay: boolean;
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [view, setView] = useState<View | null>(null);
  const [chosen, setChosen] = useState<number | null>(null);
  const [split, setSplit] = useState<Record<number, string>>({});

  const load = useCallback(() => {
    api.get<View>(`/api/payables/suppliers/${supplierId}/reconcile`)
      .then(setView)
      .catch(() => setView(null));
  }, [supplierId]);

  useEffect(() => { load(); }, [load]);

  const payment = view?.payments.find((p) => p.id === chosen) ?? null;

  /** Opening a payment starts from what it ALREADY covers, so somebody
   *  correcting one line does not have to retype the other four. */
  function open(p: Payment) {
    setChosen(p.id);
    setSplit(Object.fromEntries(p.against.map((a) =>
      [a.invoice_id, String(a.amount)])));
  }

  const put = useMemo(
    () => Object.values(split).reduce((n, v) => n + (Number(v) || 0), 0),
    [split]);
  const over = payment ? put - payment.amount > 0.005 : false;

  async function save() {
    if (!payment) return;
    try {
      const said = await api.post<{ on_account: number; invoices: number }>(
        `/api/payables/payments/${payment.id}/allocate`,
        { allocations: Object.entries(split)
            .map(([id, amount]) => ({ invoice_id: Number(id),
                                      amount: Number(amount) || 0 }))
            .filter((a) => a.amount > 0) });
      toast.ok(said.on_account > 0.005
        ? `Put against ${said.invoices} invoice(s). `
          + `${money(said.on_account)} is still on account.`
        : `Put against ${said.invoices} invoice(s). Nothing left on account.`);
      setChosen(null);
      setSplit({});
      load();
      onChanged?.();
    } catch (e) {
      toast.error(errorText(e, "That could not be put against the invoices."));
    }
  }

  return (
    // THE COUNT IS THE PAYMENTS, NOT THE UNPLACED ONES. `Panel` hides its
    // children when the count is nought, and counting only what is still on
    // account meant that the moment a pharmacy finished reconciling, the
    // panel showing what they had done disappeared - taking with it the
    // only way to correct it.
    <Panel
      title="Reconcile"
      hint="Which payment covered which invoices. A payment made on account
            can be matched afterwards, and moved if it was matched wrongly."
      count={view?.payments.length}
      empty={view && view.payments.length === 0
        ? "Nothing has been paid to this supplier, so there is nothing to "
          + "reconcile."
        : undefined}
    >
      {view === null ? (
        <table className="dt">
          <tbody><GhostRows cols={5} rows={3}
                            widths={["45%", "40%", "40%", "40%", "30%"]} /></tbody>
        </table>
      ) : (
        <>
          <p className="muted small">
            {money(view.owed)} outstanding;{" "}
            {money(view.on_account)} paid and not yet put against anything.
          </p>

          <table className="dt">
            <thead>
              <tr>
                <Th>Paid</Th><Th>Reference</Th>
                <Th className="num">Amount</Th>
                <Th className="num">On account</Th>
                <Th>Against</Th><Th>{" "}</Th>
              </tr>
            </thead>
            <tbody>
              {view.payments.map((p) => (
                <tr key={p.id}>
                  <td>{fmtDate(p.paid_on)}</td>
                  <td className="mono">
                    {p.reference || <span className="muted">none</span>}
                  </td>
                  <td className="num">{money(p.amount)}</td>
                  <td className="num">
                    {p.on_account > 0.005
                      ? <b>{money(p.on_account)}</b>
                      : <span className="muted">all of it placed</span>}
                  </td>
                  <td>
                    {p.against.length
                      ? p.against.map((a) => a.invoice_number).join(", ")
                      : <span className="muted">nothing yet</span>}
                  </td>
                  <td className="num">
                    {mayPay && (
                      <button type="button" className="btn ghost small"
                              onClick={() => open(p)}>
                        {p.against.length ? "Change" : "Put it against…"}
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>

          {payment && (
            <div className="sr-split">
              <h4>
                {money(payment.amount)} paid {fmtDate(payment.paid_on)}
                {payment.reference && <span className="mono"> · {payment.reference}</span>}
              </h4>
              {view.invoices.length === 0 ? (
                <p className="muted">
                  Nothing is outstanding at this supplier, so there is
                  nothing for this payment to settle. It stays on account.
                </p>
              ) : (
                <table className="dt">
                  <thead>
                    <tr>
                      <Th>Invoice</Th><Th>Dated</Th>
                      <Th className="num">Outstanding</Th>
                      <Th className="num">Put against it</Th>
                      <Th>{" "}</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {view.invoices.map((i) => (
                      <tr key={i.id}>
                        <td className="mono">{i.invoice_number}</td>
                        <td>{fmtDate(i.invoice_date)}</td>
                        <td className="num">
                          {i.outstanding > 0.005
                            ? money(i.outstanding)
                            : <span className="muted">settled</span>}
                        </td>
                        <td className="num">
                          <input className="sr-amount" type="number" min={0}
                                 step="0.01"
                                 aria-label={`Amount against ${i.invoice_number}`}
                                 value={split[i.id] ?? ""}
                                 onChange={(e) => setSplit((was) => ({
                                   ...was, [i.id]: e.target.value }))} />
                        </td>
                        <td>
                          {/* The common case is "this one, in full". */}
                          <button type="button" className="btn ghost small"
                                  onClick={() => setSplit((was) => ({
                                    ...was,
                                    [i.id]: String(Math.min(
                                      i.outstanding,
                                      payment.amount
                                      - Object.entries(was)
                                        .filter(([k]) => Number(k) !== i.id)
                                        .reduce((n, [, v]) => n + (Number(v) || 0), 0),
                                    ).toFixed(2)) }))}>
                            All of it
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}

              <div className="sr-foot">
                <span className={over ? "neg" : undefined}>
                  {money(put)} of {money(payment.amount)} placed
                  {over
                    ? " — that is more than was paid."
                    : `, ${money(payment.amount - put)} left on account.`}
                </span>
                <span className="sr-acts">
                  <BusyButton className="btn primary small" busyLabel="Saving…"
                              disabled={over} onClick={save}>
                    Save how it was spent
                  </BusyButton>
                  <button type="button" className="btn ghost small"
                          onClick={() => { setChosen(null); setSplit({}); }}>
                    Never mind
                  </button>
                </span>
              </div>
            </div>
          )}
        </>
      )}
    </Panel>
  );
}
