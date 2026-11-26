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
import { useCallback, useEffect, useMemo, useState } from "react";
import {
  ArrowClockwise, Bank, Plus, Prohibit, Receipt, Scales, Warning,
} from "@phosphor-icons/react";
import { api, errorText, fmtDate, money } from "../api";
import { Figure, GhostRows } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { emptyFilters, FilterBar, FilterState, hasAnyFilter }
  from "../components/Filters";
import ExportButton from "../components/ExportButton";
import ModalClose from "../components/ModalClose";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import DateField from "../components/DateField";
import Th from "../components/Th";
import { useCan } from "../session";

/** How far back. `0` means everything, which the server works out from the
 *  oldest journal line rather than from an invented date, so the window it
 *  names is a window that exists.
 *
 *  Today and All were both asked for and neither was expressible: `days` was
 *  clamped between 1 and 365, so one day could not be said and a pharmacy's
 *  whole history is longer than a year. */
const WINDOWS = [
  { value: "1", label: "Today" },
  { value: "7", label: "Last 7 days" },
  { value: "30", label: "Last 30 days" },
  { value: "90", label: "Last quarter" },
  { value: "365", label: "Last year" },
  { value: "0", label: "All of it" },
];

const PAGE = 50;

/** The first day of a window, as the server would compute it. The list has to
 *  ask for the SAME range the figures above it are drawn from, or the two
 *  halves of this screen describe different periods and say nothing about it. */
function windowStart(days: string): string {
  if (days === "0") return "";          // no floor: everything
  const n = Math.max(1, Number(days) || 1);
  const d = new Date();
  d.setDate(d.getDate() - (n - 1));
  return d.toISOString().slice(0, 10);
}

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
  account_code: string; description: string; amount: number; paid_how: string;
  status: string; journal_reference: string; recorded_by: string | null;
  reference_number: string; notes: string;
}
interface Listing {
  expenses: Spent[]; matched: number; total: number; offset: number;
}

function today(): string {
  return new Date().toISOString().slice(0, 10);
}

export default function Expenses() {
  const toast = useToast();
  const [days, setDays] = useState("30");
  const [said, setSaid] = useState<Against | null>(null);
  const [rows, setRows] = useState<Spent[]>([]);
  const [matched, setMatched] = useState(0);
  const [spent, setSpent] = useState(0);
  const [shown, setShown] = useState(PAGE);
  const [listing, setListing] = useState(false);
  /* The filter bar's own state. Its From and To override the window above,
     which the card head says in words rather than leaving somebody to work
     out why two parts of one screen disagree. */
  const [filters, setFilters] = useState<FilterState>(emptyFilters);
  const mayVoid = useCan("expenses.void");
  const [voiding, setVoiding] = useState<Spent | null>(null);
  const [why, setWhy] = useState("");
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

  /** What the list is being asked for. The window sets the range; the filter
   *  bar's own From and To override it, which the card head says in words. */
  const query = useMemo(() => {
    const p = new URLSearchParams();
    p.set("limit", String(shown));
    const from = filters.from || windowStart(days);
    if (from) p.set("since", from);
    if (filters.to) p.set("until", filters.to);
    if (filters.q.trim()) p.set("q", filters.q.trim());
    const dim = (k: string) => filters.dims[k] || "";
    if (dim("paid_how")) p.set("paid_how", dim("paid_how"));
    if (dim("account_code")) p.set("account_code", dim("account_code"));
    if (dim("status")) p.set("status", dim("status"));
    return p.toString();
  }, [days, filters, shown]);

  /* THE FIGURES, off the journal, for the window alone. Kept out of the list
     fetch so that a keystroke in the search box does not refetch an income
     statement, and so that neither half can be left describing a different
     period from the other. */
  const loadFigures = useCallback(() => {
    setSpinning(true);
    Promise.allSettled([
      api.get<Against>(`/api/insight/expenses?days=${days}`).then(setSaid),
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

  /* THE LIST, narrowed, with the total of everything that matched - not of
     the rows that came back. A sum of one page answers nothing and looks as
     though it answers something. */
  const loadList = useCallback(() => {
    setListing(true);
    api.get<Listing>(`/api/expenses?${query}`)
      .then((d) => {
        setRows(d.expenses);
        setMatched(d.matched);
        setSpent(d.total);
      })
      .catch((e) => setError(errorText(e, "The expenses could not be read.")))
      .finally(() => setListing(false));
  }, [query]);

  const load = useCallback(() => { loadFigures(); loadList(); },
                           [loadFigures, loadList]);
  useEffect(() => { loadFigures(); }, [loadFigures]);
  useEffect(() => { loadList(); }, [loadList]);
  /* A narrowed list starts at the top again. Without this, narrowing while
     three pages deep asks for 150 rows of a set that now holds four. */
  useEffect(() => { setShown(PAGE); }, [days, filters]);

  function voidIt() {
    if (!voiding) return;
    setBusy(true);
    api.post(`/api/expenses/${voiding.id}/void`, { reason: why.trim() })
      .then(() => {
        toast.ok(`${voiding.reference} was reversed.`);
        setVoiding(null);
        setWhy("");
        load();
      })
      .catch((e) => toast.error(errorText(e, "That could not be reversed.")))
      .finally(() => setBusy(false));
  }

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
  const windowLabel = WINDOWS.find((w) => w.value === days)?.label ?? "This window";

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
          {/* WHICH PERIOD THIS LIST IS ACTUALLY SHOWING.
              The figures above are drawn for the window; this list can be
              narrowed inside it. Both of those are reasonable and the two of
              them differing SILENTLY is not - which is what happened on every
              visit before, when the window drove the figures and the list
              simply fetched the 200 newest rows. */}
          <div className="head-figures">
            <div>
              <div className="label">
                {filters.from || filters.to ? "Dates you set" : windowLabel}
              </div>
              <div className="value">
                <Figure ready={!listing} w="7ch">
                  {matched.toLocaleString()}
                </Figure>
                <span className="muted small">
                  {matched === 1 ? " expense" : " expenses"}
                </span>
              </div>
            </div>
            <div>
              <div className="label">Coming to</div>
              <div className="value">
                <Figure ready={!listing} w="9ch">{money(spent)}</Figure>
              </div>
            </div>
          </div>
        </div>

        {/* The house bar, so Clear tells the truth about every control
            including the window, and so this screen narrows the way the rest
            of the product narrows. The filters run on the SERVER: the list is
            paged, so narrowing it here would narrow the page that happened to
            arrive and call that the answer. */}
        <div className="dt-filters">
          <FilterBar
            value={filters} onChange={setFilters} showDates
            placeholder="Search a reference, a note, a receipt number…"
            extras={{ active: days !== "30",
                      clear: () => setDays("30") }}
            dimensions={[
              { key: "account_code", label: "What for",
                options: kinds.map((k) => [k.code, k.name] as [string, string]) },
              { key: "paid_how", label: "Paid",
                options: paidHow.map((h) => [h.key, h.label] as [string, string]) },
              { key: "status", label: "Standing",
                options: [["recorded", "Recorded, not posted"],
                          ["posted", "Posted to the ledger"],
                          ["void", "Reversed"],
                          ["all", "Reversed ones too"]] },
            ]}
          />
        </div>

        {rows.length === 0 ? (
          /* TWO DIFFERENT FINDINGS, and they were one sentence. "Nothing has
             been recorded" is the one that makes every report in this system
             wrong; "nothing matches what you asked for" means the filters are
             doing their job. Telling somebody the first when the second is
             true sends them to record an expense they already recorded. */
          hasAnyFilter(filters) || days !== "30" ? (
            <div className="empty">
              <b>No expense matches what you asked for</b>
              <p>
                {matched === 0 && (filters.q.trim()
                  ? `Nothing in ${windowLabel.toLowerCase()} mentions "${filters.q.trim()}".`
                  : `Nothing was recorded in ${windowLabel.toLowerCase()} matching these filters.`)}
                {" "}Widen the window or clear the filters above.
              </p>
            </div>
          ) : (
            <div className="empty">
              <b>Nothing has been recorded yet</b>
              <p>
                Rent, wages, electricity and the taxi fare out of the drawer all
                belong here. Until one is written down, every report in this
                system believes the pharmacy keeps the whole of its margin.
              </p>
            </div>
          )
        ) : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Reference</Th><Th>When</Th><Th>What for</Th>
                <Th>Paid</Th><Th className="num">Amount</Th>
                <Th>Journal</Th><Th>Recorded by</Th>
                {mayVoid && <Th />}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id} className={r.status === "void" ? "row-muted" : ""}>
                  <td className="mono">
                    {r.reference}
                    {r.status === "void" && (
                      <div className="cell-note">Reversed</div>
                    )}
                  </td>
                  <td>{r.spent_on ? fmtDate(r.spent_on) : ""}</td>
                  <td>
                    <b>{r.what}</b>
                    {r.description && r.description !== r.what && (
                      <div className="cell-note">{r.description}</div>
                    )}
                    {r.reference_number && (
                      <div className="cell-note muted">
                        Receipt {r.reference_number}
                      </div>
                    )}
                  </td>
                  <td>{r.paid_how === "credit" ? "On account" : r.paid_how}</td>
                  <td className="num">{money(r.amount)}</td>
                  <td className="mono muted">
                    {r.journal_reference || "Not posted"}
                  </td>
                  <td className="muted">{r.recorded_by || ""}</td>
                  {mayVoid && (
                    <td className="actions">
                      {r.status !== "void" && (
                        <button className="btn secondary small"
                                onClick={() => { setVoiding(r); setWhy(""); }}>
                          <Prohibit size={14} /> Reverse
                        </button>
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        )}

        {/* WHAT IS NOT BEING SHOWN, which is the point of this row rather
            than the button. The list used to ask for 200 and show whatever
            arrived, so a pharmacy with more than that in the window was
            missing some with nothing on screen to say so. */}
        {rows.length > 0 && matched > rows.length && (
          <div className="dt-more">
            <span className="muted small">
              Showing {rows.length.toLocaleString()} of{" "}
              {matched.toLocaleString()}
            </span>
            <button className="btn secondary" disabled={listing}
                    onClick={() => setShown(shown + PAGE)}>
              Show {Math.min(PAGE, matched - rows.length)} more
            </button>
          </div>
        )}
      </div>

      {voiding && (
        <div className="modal-backdrop" onClick={() => setVoiding(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setVoiding(null)} />
            <h2><Prohibit size={18} /> Reverse {voiding.reference}</h2>
            <p className="muted">
              {money(voiding.amount)} against {voiding.what}
              {voiding.spent_on && <> on {fmtDate(voiding.spent_on)}</>}.
            </p>
            {/* NOT A DELETE, and the word "void" reads like one. Both the
                expense and its reversal stay on the books, which is what an
                auditor wants to find. */}
            <p className="muted small">
              The journal entry behind it is reversed and both entries stay on
              the books. Nothing is deleted.
            </p>
            <div className="field">
              <label htmlFor="ex-why">Why it is being reversed</label>
              <input id="ex-why" maxLength={200} value={why}
                     placeholder="Recorded twice, wrong amount, wrong account"
                     onChange={(e) => setWhy(e.target.value)} />
              <span className="hint">
                A reversal with no reason is a second entry nobody can account
                for a year later, so this is required.
              </span>
            </div>
            <div className="modal-actions">
              <button type="button" className="btn secondary"
                      onClick={() => setVoiding(null)}>Cancel</button>
              <button type="button" disabled={busy || why.trim().length < 4}
                      onClick={voidIt}>Reverse it</button>
            </div>
          </div>
        </div>
      )}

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
