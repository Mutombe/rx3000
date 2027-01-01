/** Every movement of cash, in order, with the balance after each one.
 *
 *  The schedule this pharmacy keeps by hand: a date, what it was, a
 *  reference, what went out, what came in, and the balance. Cash-ups coming
 *  in; salaries, purchases and deposits going out.
 *
 *  ONLY MONEY THAT WAS IN A DRAWER OR A TIN. A card payment and a wallet
 *  transfer arrive in the bank and never touch either, so a balance that
 *  included them could not be counted against the notes in front of
 *  somebody - which is the only thing this schedule is for. Said on the
 *  screen as well as in `services/cashbook`, because the first question
 *  anybody asks of a cash figure is why it is smaller than the takings.
 */
import { useCallback, useEffect, useState } from "react";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import DateField from "../components/DateField";
import Th from "../components/Th";
import RefreshButton from "../components/RefreshButton";
import ExportButton from "../components/ExportButton";
import { Link } from "react-router-dom";
import { Highlights } from "../components/record";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { api, errorText, fmtDate, money } from "../api";
import { useSession } from "../session";

interface Row {
  on: string; what: string; reference: string; branch: string;
  received: number; disbursed: number; balance: number; kind: string;
}
interface Book {
  rows: Row[]; currency: string; since: string; until: string;
  opening: number; received: number; disbursed: number; closing: number;
}

function iso(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`
       + `-${String(d.getDate()).padStart(2, "0")}`;
}

export default function Cashbook() {
  const session = useSession();
  const today = new Date();
  const [since, setSince] = useState(iso(new Date(today.getFullYear(),
                                                  today.getMonth(), 1)));
  const [until, setUntil] = useState(iso(today));
  const [branch, setBranch] = useState("");
  const [book, setBook] = useState<Book | null>(null);
  const [failed, setFailed] = useState("");
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    const params = new URLSearchParams({
      since, until, ...(branch ? { branch_id: branch } : {}),
    });
    api.get<Book>(`/api/ledger/cashbook?${params}`)
      .then((b) => { setBook(b); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "The cash book could not be loaded.")))
      .finally(() => setLoading(false));
  }, [since, until, branch]);

  useEffect(() => { load(); }, [load]);

  const canSee = session.me?.branches ?? [];

  return (
    <div className="page">
      <PageHead
        title="Cash Book"
        hint="Every movement of cash, in order, with the balance after each
              one. Notes only - a card payment or a wallet transfer arrives
              in the bank and never reaches a drawer."
      />

      <Highlights items={loading ? [
        { label: "Opened on", value: <Figure ready={false} w="9ch">{null}</Figure> },
        { label: "Received", value: <Figure ready={false} w="9ch">{null}</Figure> },
        { label: "Disbursed", value: <Figure ready={false} w="9ch">{null}</Figure> },
        { label: "Balance", value: <Figure ready={false} w="9ch">{null}</Figure> },
      ] : [
        { label: "Opened on", value: money(book?.opening ?? 0),
          hint: "everything before this window" },
        { label: "Received", value: money(book?.received ?? 0),
          hint: "cash-ups and floats back" },
        { label: "Disbursed", value: money(book?.disbursed ?? 0),
          hint: "the tin, expenses and suppliers paid in cash" },
        { label: "Balance", value: money(book?.closing ?? 0),
          hint: "what should be countable" },
      ]} />

      <section className="card">
        <div className="filter-bar">
          {canSee.length > 1 && (
            <span className="filter-dim">
              <Select value={branch} onChange={setBranch} ariaLabel="Branch"
                      options={[
                        { value: "", label: "Every branch I can see" },
                        ...canSee.map((b) => ({ value: String(b.id),
                                                label: b.name })),
                      ]} />
            </span>
          )}
          {/* Named, spaced and with the rail's width used: the shape the
              supplier statement bar settled on. See `.filter-for`. */}
          <span className="filter-for">Period</span>
          <span className="filter-range">
            <DateField value={since} onChange={(e) => setSince(e.target.value)}
                       ariaLabel="From" />
            <span className="muted reg-to">to</span>
            <DateField value={until} onChange={(e) => setUntil(e.target.value)}
                       ariaLabel="To" />
          </span>
          <span className="spacer" />
          <RefreshButton onRefresh={load} what="the cash book" />
          {/* OFF THE SCREEN AND INTO A FILE, which it could not do.
              A cash book that can be narrowed by branch and by date and
              then only read off the glass is a cash book somebody retypes
              into a spreadsheet every month end. Same window, same branch:
              the file answers the question on screen. */}
          <ExportButton dataset="cashbook" label="Export"
                        params={{ since, until,
                                  ...(branch ? { branch_id: branch } : {}) }} />
        </div>

        {/* WHERE THE LINES COME FROM, AND THEREFORE WHERE TO GO.
            Nothing on this page could be added or changed and nothing said
            why - reported as "i dont see any practical, CRUD buttons".
            The reason is real: every row here is DERIVED from a document
            somewhere else, and a figure typed straight into a cash book has
            nothing behind it. So rather than a button that would invent an
            entry, this says plainly what writes each kind of row and takes
            you there. The Source column on each line names which. */}
        <p className="cb-sources">
          Every line here is written by something else.
          {" "}<Link to="/till-expenses">Till payouts and top-ups</Link>
          {" · "}<Link to="/expenses">Expenses paid in cash</Link>
          {" · "}<Link to="/payables">Cash paid to suppliers</Link>
          {" · "}<Link to="/shifts">Cash-ups</Link>
        </p>

        {failed && <div className="alert error" role="alert">{failed}</div>}

        {loading ? <TableSkeleton rows={8} cols={6} /> : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Date</Th><Th>Description</Th><Th>Source</Th><Th>Ref</Th>
                <Th className="num">Disbursed</Th>
                <Th className="num">Received</Th>
                <Th className="num">Balance</Th>
              </tr>
            </thead>
            <tbody>
              {(book?.rows ?? []).map((r, n) => (
                <tr key={`${r.on}-${n}`}
                    className={r.kind === "opening" ? "cb-opening" : undefined}>
                  <td>{r.kind === "opening" ? fmtDate(r.on) : fmtDate(r.on)}</td>
                  {/* WHAT IT WAS, IN FULL. The table's standing ellipsis
                      is right for a medicine name and wrong here: "SALARIES
                      (CHARMAINE, VANESSA, EMMY)" clipped to "SALARIES
                      (CHARMAI…" loses the only part anybody is reading the
                      line for. */}
                  <td className="cb-what">
                    {r.what}
                    {r.branch && <span className="muted small"> · {r.branch}</span>}
                  </td>
                  {/* WHICH BOOK WROTE THIS LINE. It has always been on the
                      row - `kind` - and was never drawn, so a figure
                      somebody wanted to question gave no clue where to go
                      and look for it. */}
                  <td>
                    {r.kind === "opening"
                      ? <span className="muted">Brought forward</span>
                      : <span className="badge muted">{r.kind}</span>}
                  </td>
                  {/* NEVER A DASH. A dash is a shrug: it does not say
                      whether there was no reference or nobody typed one. */}
                  <td className="mono">
                    {r.reference || <span className="muted">None given</span>}
                  </td>
                  <td className="num neg">
                    {r.disbursed ? money(r.disbursed) : ""}
                  </td>
                  <td className="num">
                    {r.received ? money(r.received) : ""}
                  </td>
                  <td className="num strong">{money(r.balance)}</td>
                </tr>
              ))}
              {book && book.rows.length <= 1 && (
                <tr>
                  <td colSpan={7} className="muted pad">
                    No cash moved between these dates. Takings on a card or a
                    wallet are not in this book - they never reached a drawer.
                  </td>
                </tr>
              )}
            </tbody>
            {book && book.rows.length > 1 && (
              <tfoot>
                <tr>
                  <td colSpan={4} className="strong">Totals</td>
                  <td className="num strong neg">{money(book.disbursed)}</td>
                  <td className="num strong">{money(book.received)}</td>
                  <td className="num strong">{money(book.closing)}</td>
                </tr>
              </tfoot>
            )}
          </table>
        )}
      </section>
    </div>
  );
}
