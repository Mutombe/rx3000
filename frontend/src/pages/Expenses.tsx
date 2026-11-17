/** What the pharmacy spent, and what it looks like against what it took.
 *
 *  WHY A SCREEN RATHER THAN THE LEDGER
 *
 *  The ledger has had a full expense side since the chart of accounts was
 *  seeded, and the income statement has always been able to draw revenue
 *  against expenses properly. What was missing was a door: the only way into
 *  those accounts was a balanced journal entry - two lines, debits equal to
 *  credits, the right code on each side - and a manager paying the landlord
 *  does not have that and never will.
 *
 *  So nothing was ever posted, so every expense account read nought, so the
 *  income statement said this pharmacy spends nothing and keeps every cent of
 *  its margin. An empty report is the worst kind of wrong, because it looks
 *  like an answer.
 *
 *  This asks for what a person knows - what it was for, how much, which shop,
 *  how it was paid - and writes the double entry behind it. The ledger stays
 *  the truth; this is the only thing anybody has to learn.
 */
import { useCallback, useEffect, useState } from "react";
import {
  ArrowClockwise, Bank, Plus, Receipt, Scales, Warning,
} from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import ExportButton from "../components/ExportButton";
import ModalClose from "../components/ModalClose";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import DateField from "../components/DateField";
import Th from "../components/Th";

const WINDOWS = [
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last quarter" },
  { value: "365", label: "Last year" },
];

interface Kind {
  code: string; name: string; section: string; is_cost_of_sales: boolean;
}
interface Against {
  days: number; from: string; to: string;
  sales: number; cost_of_sales: number; operating_expenses: number;
  gross_profit: number; net_profit: number;
  expense_rate: number | null; gross_margin: number | null;
  net_margin: number | null; recorded: boolean; said: string;
  lines: { code: string; name: string; section: string; amount: number }[];
}
interface Spent {
  id: number; reference: string; spent_on: string | null; what: string;
  description: string; amount: number; paid_how: string;
  status: string; journal_reference: string; recorded_by: string | null;
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function Expenses() {
  const toast = useToast();
  const [days, setDays] = useState("30");
  const [said, setSaid] = useState<Against | null>(null);
  const [rows, setRows] = useState<Spent[]>([]);
  const [kinds, setKinds] = useState<Kind[]>([]);
  const [paidHow, setPaidHow] = useState<{ key: string; label: string }[]>([]);
  const [error, setError] = useState("");
  const [spinning, setSpinning] = useState(false);

  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    account_code: "", amount: "", spent_on: today(), description: "",
    paid_how: "cash", reference_number: "",
  });

  const load = useCallback(() => {
    setSpinning(true);
    Promise.allSettled([
      api.get<Against>(`/api/insight/expenses?days=${days}`).then(setSaid),
      api.get<{ expenses: Spent[] }>("/api/expenses?limit=200")
        .then((d) => setRows(d.expenses)),
      api.get<{ kinds: Kind[]; paid_how: { key: string; label: string }[] }>(
        "/api/expenses/kinds")
        .then((d) => { setKinds(d.kinds); setPaidHow(d.paid_how); }),
    ]).then((out) => {
      const fell = out.find((r) => r.status === "rejected");
      setError(fell ? errorText((fell as PromiseRejectedResult).reason,
                                "The expenses could not be read.") : "");
      window.setTimeout(() => setSpinning(false), 300);
    });
  }, [days]);
  useEffect(() => { load(); }, [load]);

  function save() {
    setBusy(true);
    api.post("/api/expenses", {
      ...form,
      amount: Number(form.amount),
    })
      .then((r) => {
        toast.ok(String((r as { said?: string }).said || "Recorded."));
        setOpen(false);
        setForm({ account_code: "", amount: "", spent_on: today(),
                  description: "", paid_how: "cash", reference_number: "" });
        load();
      })
      .catch((e) => toast.error(errorText(e, "That expense was not recorded.")))
      .finally(() => setBusy(false));
  }

  const operating = kinds.filter((k) => !k.is_cost_of_sales);

  return (
    <>
      <PageHead
        title="Expenses"
        hint="What was spent, and what it looks like against what was taken"
        also={
          <>
            <Select value={days} onChange={setDays} options={WINDOWS} />
            <ExportButton dataset="expenses-vs-sales" params={{ days }}
                          title="Spent against taken, as a file" />
            <button className="btn secondary" onClick={load}>
              <ArrowClockwise size={15} className={spinning ? "spin" : ""} />
              {" "}Refresh
            </button>
          </>
        }
        primary={
          <button className="btn primary" onClick={() => setOpen(true)}>
            <Plus size={14} weight="bold" /> Record an expense
          </button>
        }
      />

      {error && <div className="alert error">{error}</div>}

      {/* NOTHING RECORDED IS NOT NOTHING SPENT, and it is said before any
          figure, because the figures below are arithmetically perfect and
          lead a reader to exactly the wrong conclusion. */}
      {said && !said.recorded && (
        <div className="alert warn">
          <Warning size={16} weight="fill" /> {said.said}
        </div>
      )}

      <div className="grid cols-4">
        <div className="card stat hero">
          <div className="label">Taken</div>
          <div className="value accent">
            <Figure ready={!!said} w="9ch">{said && money(said.sales)}</Figure>
          </div>
          <div className="hint">
            {said && <>{fmtDate(said.from)} to {fmtDate(said.to)}</>}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Spent on running the business</div>
          <div className="value">
            <Figure ready={!!said} w="9ch">
              {said && money(said.operating_expenses)}
            </Figure>
          </div>
          <div className="hint">
            {said?.expense_rate === null
              ? <span className="muted">Nothing was taken, so there is no rate</span>
              : said && `${said.expense_rate}% of the till`}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Gross profit</div>
          <div className="value">
            <Figure ready={!!said} w="9ch">{said && money(said.gross_profit)}</Figure>
          </div>
          <div className="hint">
            {said?.gross_margin === null
              ? <span className="muted">No sales to measure against</span>
              : said && `${said.gross_margin}% margin`}
          </div>
        </div>
        <div className="card stat">
          <div className="label">Left after expenses</div>
          <div className={`value ${said && said.net_profit < 0 ? "neg" : ""}`}>
            <Figure ready={!!said} w="9ch">{said && money(said.net_profit)}</Figure>
          </div>
          <div className="hint">
            {said?.net_margin === null
              ? <span className="muted">No sales to measure against</span>
              : said && `${said.net_margin}% of what came in`}
          </div>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3><Scales size={17} /> Where it went</h3>
            <span className="muted small">
              Read off the journal, so an expense a bookkeeper posted directly
              counts the same as one recorded here.
            </span>
          </div>
        </div>
        {said && said.lines.length === 0 ? (
          <div className="empty">
            <b>Nothing is posted against an expense account in this window</b>
            <p>{said.said}</p>
          </div>
        ) : (
          <table className="dt">
            <thead>
              <tr>
                <Th>What</Th><Th>Kind</Th>
                <Th className="num">Amount</Th>
                <Th className="num">Share of the till</Th>
              </tr>
            </thead>
            {!said ? <GhostRows cols={4} rows={4} /> : (
              <tbody>
                {said.lines.map((l) => (
                  <tr key={l.code}>
                    <td><b>{l.name}</b> <span className="muted mono">{l.code}</span></td>
                    <td>{l.section === "cogs" ? "Cost of sales" : "Operating expense"}</td>
                    <td className="num">{money(l.amount)}</td>
                    <td className="num">
                      {said.sales > 0
                        ? `${Math.round(l.amount / said.sales * 1000) / 10}%`
                        : <span className="muted">Nothing was taken</span>}
                    </td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        )}
      </div>

      <div className="card">
        <div className="card-head">
          <div>
            <h3><Receipt size={17} /> Recorded here</h3>
            <span className="muted small">
              Each one has a journal entry behind it. The reference is how to
              find it in the ledger.
            </span>
          </div>
        </div>
        {rows.length === 0 ? (
          <div className="empty">
            <b>Nothing has been recorded yet</b>
            <p>
              Rent, wages, electricity and the taxi fare out of the drawer all
              belong here. Until one is written down, every report in this
              system believes the pharmacy keeps the whole of its margin.
            </p>
          </div>
        ) : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Reference</Th><Th>When</Th><Th>What for</Th>
                <Th>Paid</Th><Th className="num">Amount</Th>
                <Th>Journal</Th><Th>Recorded by</Th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={r.status === "void" ? "row-muted" : ""}>
                  <td className="mono">{r.reference}</td>
                  <td>{r.spent_on ? fmtDate(r.spent_on) : ""}</td>
                  <td>
                    <b>{r.what}</b>
                    {r.description && r.description !== r.what && (
                      <div className="cell-note">{r.description}</div>
                    )}
                  </td>
                  <td>{r.paid_how === "credit" ? "On account" : r.paid_how}</td>
                  <td className="num">{money(r.amount)}</td>
                  <td className="mono muted">
                    {r.journal_reference || "Not posted"}
                  </td>
                  <td className="muted">{r.recorded_by || ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {open && (
        <div className="modal-backdrop" onClick={() => setOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setOpen(false)} />
            <h2><Bank size={18} /> Record an expense</h2>
            <div>
              <div className="field">
                <label htmlFor="ex-what">What was it for</label>
                <Select value={form.account_code}
                        onChange={(v) => setForm({ ...form, account_code: v })}
                        options={operating.map((k) => ({ value: k.code,
                                                         label: k.name }))} />
                <span className="hint">
                  Read off this pharmacy's own chart of accounts. Add one
                  there and it appears here.
                </span>
              </div>
              <div className="field">
                <label htmlFor="ex-amount">How much</label>
                <input id="ex-amount" inputMode="decimal" value={form.amount}
                       onChange={(e) => setForm({ ...form, amount: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="ex-when">When</label>
                {/* The house date field, not the browser's. A native
                    calendar is a different height and a different shape on
                    every platform, and this product does not let one
                    through anywhere - see `one-control-one-height`. */}
                <DateField id="ex-when" value={form.spent_on}
                           onChange={(e) => setForm({ ...form,
                                                      spent_on: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="ex-how">How it was paid</label>
                <Select value={form.paid_how}
                        onChange={(v) => setForm({ ...form, paid_how: v })}
                        options={paidHow.map((p) => ({ value: p.key,
                                                       label: p.label }))} />
                <span className="hint">
                  Cash out of the drawer is also why a drawer is short, and
                  the cash-up looks for exactly this.
                </span>
              </div>
              <div className="field">
                <label htmlFor="ex-note">Note</label>
                <input id="ex-note" maxLength={200} value={form.description}
                       placeholder="Who it was paid to, or what it covers"
                       onChange={(e) => setForm({ ...form, description: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="ex-ref">Receipt or invoice number</label>
                <input id="ex-ref" maxLength={60} value={form.reference_number}
                       onChange={(e) => setForm({ ...form,
                         reference_number: e.target.value })} />
              </div>
            </div>
            <div className="modal-actions">
              <button type="button" className="btn secondary"
                      onClick={() => setOpen(false)}>Cancel</button>
              <button type="button" disabled={busy
                        || !form.account_code || !form.amount}
                      onClick={save}>Record it</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
