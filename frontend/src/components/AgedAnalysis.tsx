/** How old the money is, and who is sitting on it.
 *
 *  A total is nearly useless on its own. A pharmacy owed 80,000 is in good
 *  health if all of it is current and in trouble if half of it is past ninety
 *  days, and the same number appears on the balance sheet either way. The
 *  buckets are the report; the total is the footnote.
 *
 *  Two decisions worth stating:
 *
 *  **The oldest column carries the weight.** Money past ninety days is the
 *  money that needs a phone call today, so it is emphasised rather than left as
 *  one number among five in a row of identical cells. A report where nothing
 *  stands out is a report nobody acts on.
 *
 *  **A settled party disappears.** Anyone whose balance nets to zero is not a
 *  debtor any more, and leaving them in pads the list with rows that need no
 *  action, which is how a list stops being read.
 */
import { useEffect, useState } from "react";
import { TableSearch, useSearch } from "./Filters";
import { Printer } from "@phosphor-icons/react";
import { api, fmtDate, money } from "../api";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import { Block, Figure, GhostRows } from "./Skeleton";
import Th from "./Th";
import DateField from "./DateField";

interface Party {
  party_type: string; party_id: number | null; name: string;
  buckets: Record<string, number>; total: number;
}
interface Ageing {
  subledger: string; as_at: string; buckets: string[];
  parties: Party[]; totals: Record<string, number>;
  total: number; overdue: number; overdue_percent: number;
}

/** How many bands to hold open before the server has named them. Four is what
 *  both subledgers return; a band more or less only changes the width of the
 *  ghost, never a heading the reader could misread. */
const BUCKET_PLACEHOLDERS = [0, 1, 2, 3];

const LEDGERS: { key: string; label: string; blurb: string }[] = [
  { key: "debtors", label: "Owed to us",
    blurb: "Patients and medical schemes who have not paid yet." },
  { key: "creditors", label: "Owed by us",
    blurb: "Suppliers waiting to be paid." },
];

export default function AgedAnalysis() {
  const [subledger, setSubledger] = useState("debtors");
  const [asof, setAsof] = useState(() => new Date().toISOString().slice(0, 10));
  const [data, setData] = useState<Ageing | null>(null);
  /* Aged debtors and creditors: one row an account, and it is read to chase
     ONE of them. The list only grows with the business. */
  const { q, setQ, shown } = useSearch(data?.parties ?? [], (p) => [p.name]);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null); setError("");
    api.get<Ageing>(`/api/ledger/ageing/${subledger}?asof=${asof}`)
      .then(setData)
      .catch((e) => setError(e?.message || "That ageing report could not be built."));
  }, [subledger, asof]);

  const active = LEDGERS.find((l) => l.key === subledger);

  /** The ageing as a document: the one a bookkeeper walks into a meeting with.
   *
   *  The bucket columns are built from whatever the server sent rather than
   *  hard-coded, so a change to the bands on the server does not silently
   *  produce a printed report with the wrong headings on the right figures,
   *  which is the worst kind of wrong a financial document can be.
   */
  async function print() {
    if (!data) return;
    const head = await letterhead();
    const buckets = data.buckets;
    printDocument(head, {
      kind: subledger === "debtors" ? "Aged debtors" : "Aged creditors",
      meta: [
        { label: "As at", value: fmtDate(data.as_at) },
        { label: "Accounts", value: String(data.parties.length) },
        { label: "Past due", value: `${money(data.overdue)} · ${data.overdue_percent}%` },
        { label: "Total outstanding", value: money(data.total), strong: true },
      ],
      columns: [
        { key: "name", label: "Account" },
        ...buckets.map((b) => ({ key: b, label: b, numeric: true, width: "24mm" })),
        { key: "__total", label: "Total", numeric: true, width: "26mm" },
      ],
      rows: data.parties.map((party) => ({
        name: party.name,
        ...Object.fromEntries(buckets.map((b) => [b, money(party.buckets[b] ?? 0)])),
        __total: money(party.total),
      })),
      totals: {
        name: "Total",
        ...Object.fromEntries(buckets.map((b) => [b, money(data.totals[b] ?? 0)])),
        __total: money(data.total),
      },
      note: subledger === "debtors"
        ? "Amounts shown are what remains unpaid at the date above, aged from "
          + "the date of the sale or claim."
        : "Amounts shown are what remains unpaid at the date above, aged from "
          + "each invoice's due date where terms are recorded.",
    });
  }

  return (
    <div className="card">
      <div className="st-controls">
        <div className="seg">
          {LEDGERS.map((l) => (
            <button
              key={l.key}
              className={subledger === l.key ? "on" : ""}
              onClick={() => setSubledger(l.key)}
            >
              {l.label}
            </button>
          ))}
        </div>
        <label className="st-control">
          <span>As at</span>
          <DateField value={asof} onChange={(e) => setAsof(e.target.value)} />
        </label>
        {active && <span className="muted">{active.blurb}</span>}
        <button className="btn secondary small" onClick={print} disabled={!data}
                style={{ marginLeft: "auto" }}
                  aria-label="Print the aged analysis" title="Print the aged analysis">
          <Printer size={15} /></button>
      </div>

      {/* SCOPED LOADING.
       *
       * The whole report used to be replaced by a grey table while the server
       * added it up, which withheld three things that were never in doubt: the
       * three summary labels, the Account and Total column heads, and the search
       * box over the list. None of those are fetched. Only the money is, so only
       * the money pulses.
       *
       * The bucket heads are the exception and stay ghosted: the bands are the
       * server's to name, and inventing "30 days" here would be a heading that
       * might not match the figures under it, which is the worst kind of wrong a
       * financial document can be. */}
      {error ? (
        <div className="empty">{error}</div>
      ) : (
        <>
          <div className="age-summary">
            <div className="age-stat">
              <span className="age-stat-label">Total outstanding</span>
              <span className="age-stat-value mono">
                <Figure ready={!!data} w="9ch">{data && money(data.total)}</Figure>
              </span>
            </div>
            <div className={`age-stat${data && data.overdue > 0 ? " is-warn" : ""}`}>
              <span className="age-stat-label">Past due</span>
              <span className="age-stat-value mono">
                <Figure ready={!!data} w="9ch">{data && money(data.overdue)}</Figure>
              </span>
              <span className="age-stat-hint">
                <Figure ready={!!data} w="3ch">{data?.overdue_percent}</Figure>% of the book
              </span>
            </div>
            <div className="age-stat">
              <span className="age-stat-label">Accounts</span>
              <span className="age-stat-value mono">
                <Figure ready={!!data} w="3ch">{data?.parties.length}</Figure>
              </span>
            </div>
          </div>

          {/* The order of these arms matters: "every account is settled" is
              reachable only once the server has actually answered. A screen
              that has been told nothing must not report that there is nothing. */}
          {data && data.parties.length === 0 ? (
            <div className="empty">
              Nothing outstanding at {data.as_at}. Every account is settled.
            </div>
          ) : (
            <>
            <TableSearch value={q} onChange={setQ}
                         placeholder="Find an account…"
                         ready={!!data}
                         shown={shown.length} total={data?.parties.length ?? 0} />
            <div className="age-scroll">
              <table className="age-table">
                <thead>
                  <tr>
                    <Th>Account</Th>
                    {data
                      ? data.buckets.map((b) => (
                          <th
                            key={b}
                            className={`st-amount${b === "90 days" || b === "120+ days" ? " is-old" : ""}`}
                          >
                            {b}
                          </th>
                        ))
                      : BUCKET_PLACEHOLDERS.map((i) => (
                          <th key={i} className="st-amount"><Block w="7ch" h={12} /></th>
                        ))}
                    <Th className="st-amount">Total</Th>
                  </tr>
                </thead>
                {!data ? (
                  <GhostRows cols={2 + BUCKET_PLACEHOLDERS.length} rows={6}
                             widths={["70%", "60%", "60%", "60%", "60%", "70%"]} />
                ) : (
                <tbody>
                  {shown.map((p) => (
                    <tr key={`${p.party_type}-${p.party_id}`}>
                      <td>
                        {p.name}
                        {p.party_type && p.party_type !== "(none)" && (
                          <span className="badge muted st-badge">{p.party_type}</span>
                        )}
                      </td>
                      {data.buckets.map((b) => {
                        const value = p.buckets[b] ?? 0;
                        const old = b === "90 days" || b === "120+ days";
                        return (
                          <td
                            key={b}
                            className={`mono st-amount${old && value ? " is-old" : ""}${
                              value ? "" : " is-nil"
                            }`}
                          >
                            {/* The word, not 0.00. A column of zeros is visual
                                noise that hides the figures that matter. */}
                            {value ? money(value) : "none"}
                          </td>
                        );
                      })}
                      <td className="mono st-amount age-row-total">{money(p.total)}</td>
                    </tr>
                  ))}
                </tbody>
                )}
                <tfoot>
                  <tr>
                    <td>Total</td>
                    {data
                      ? data.buckets.map((b) => (
                          <td
                            key={b}
                            className={`mono st-amount${
                              (b === "90 days" || b === "120+ days") && data.totals[b] ? " is-old" : ""
                            }`}
                          >
                            {data.totals[b] ? money(data.totals[b]) : "none"}
                          </td>
                        ))
                      : BUCKET_PLACEHOLDERS.map((i) => (
                          <td key={i} className="mono st-amount">
                            <Block w="7ch" h="1em" className="sk-val" />
                          </td>
                        ))}
                    <td className="mono st-amount">
                      <Figure ready={!!data} w="8ch">{data && money(data.total)}</Figure>
                    </td>
                  </tr>
                </tfoot>
              </table>
            </div>
            </>
          )}
        </>
      )}
    </div>
  );
}
