/** One account, and everything that moved it.
 *
 *  The page reached from a trial-balance figure that looks wrong. It carries a
 *  running balance down the rows, because the question actually asked is "what
 *  was this account at on the 14th", and a list of movements alone cannot
 *  answer it without the reader doing arithmetic the machine should have done.
 *
 *  Every row opens the journal entry behind it, so the chain runs
 *  trial balance → account → entry → the sale that caused it, without anyone
 *  searching for the same thing twice.
 */
import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import { applyFilters, emptyFilters, FilterBar, FilterState,
         hasAnyFilter } from "../components/Filters";
import ExportButton from "../components/ExportButton";
import { api, fmtDate, money, prefetchRoute, errorText  } from "../api";
import Breadcrumbs from "../components/Breadcrumbs";
import RowLink from "../components/RowLink";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import PageHead from "../components/PageHead";
import Th from "../components/Th";

interface Line {
  entry_id: number; reference: string; entry_date: string; period_code: string;
  description: string; source: string; source_id: number | null; status: string;
  party_type: string; party_id: number | null;
  debit: number; credit: number; balance: number;
}
interface AccountView {
  code: string; name: string; type: string; subledger: string;
  balance: number; opening_balance: number; truncated: boolean;
  line_count: number; lines: Line[];
  /** The window the SERVER applied, echoed back. Optional because the desktop
   *  shell and the API ship separately, so a till on last week's build reads
   *  this screen against today's server and must not break on a field it does
   *  not know. */
  date_from?: string; date_to?: string;
}
/** Which sources the whole ledger holds, for the select. Asked of the server
 *  rather than read off the two hundred lines in hand: a window showing only
 *  November would offer only November's sources, so filtering to a source
 *  absent from the window would be impossible precisely when it is wanted. */
interface Facets { sources: { value: string; count: number }[] }

/** A stored value said as English: `stock_receipt` as "Stock receipt". */
function said(value: string) {
  const words = String(value || "").replace(/_/g, " ").trim();
  return words ? words.charAt(0).toUpperCase() + words.slice(1) : "";
}

export default function AccountLedger() {
  const { code } = useParams();
  const [view, setView] = useState<AccountView | null>(null);
  const [facets, setFacets] = useState<Facets | null>(null);
  /* WHICH NARROWING HAPPENS WHERE, and why it is split.
     The DATES and the SOURCE go to the server, because the server only ever
     sends the latest two hundred lines: no amount of filtering in the browser
     can reach October on an account that has moved three hundred times since.
     The TEXT stays here, because it matches the LINE's own description - "VAT
     on sales", "Settled by cash" - which lives on the journal line rather than
     on the entry, and a server search covering half those fields would be a
     worse search than this one. */
  const [filters, setFilters] = useState<FilterState>(emptyFilters);
  const shown = useMemo(
    // `from` and `to` emptied deliberately: the server has already applied
    // them, and applying them again here would be a second, silent filter
    // nobody could see the effect of.
    () => applyFilters(view?.lines ?? [], { ...filters, from: "", to: "" }, {
      search: (l) => [l.reference, l.description, l.source, l.period_code],
    }),
    [view?.lines, filters]);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  /** What the window is, as both the request and the file want it. */
  const narrowing = useMemo(() => ({
    date_from: filters.from || undefined,
    date_to: filters.to || undefined,
    source: filters.dims.source || undefined,
    // The export endpoint's own spelling for the same two days.
    since: filters.from || undefined,
    until: filters.to || undefined,
  }), [filters.from, filters.to, filters.dims.source]);

  useEffect(() => {
    setLoading(true);
    const narrowed = new URLSearchParams();
    for (const [key, value] of Object.entries(narrowing)) {
      if (value && key !== "since" && key !== "until") narrowed.set(key, value);
    }
    api
      .get<AccountView>(`/api/ledger/accounts/${code}?${narrowed.toString()}`)
      .then(setView)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [code, narrowing]);

  useEffect(() => {
    api.get<Facets>("/api/ledger/entries/facets").then(setFacets).catch(() => {
      /* The source select simply does not appear. Half a list of sources is
         worse than none: it offers three and hides the fourth. */
    });
  }, []);

  return (
    <div className="page">
      <Breadcrumbs
        trail={[
          { label: "Dashboard", to: "/" },
          { label: "General ledger", to: "/ledger" },
          { label: view ? `${view.code} ${view.name}` : String(code) },
        ]}
      />

      <PageHead title={<><span className="mono">{view?.code ?? code}</span> {view?.name ?? ""}</>} sub={view
              ? `${view.type}${view.subledger ? ` · ${view.subledger} control` : ""} · ` +
                `${view.line_count} movement${view.line_count === 1 ? "" : "s"} · ` +
                `balance ${money(view.balance)}` +
                /* THE BALANCE IS THE WINDOW'S, so the window is named beside
                   it. A closing figure for October printed as though it were
                   the account's balance today is the one sentence this screen
                   must not say by accident. */
                (view.date_from || view.date_to
                  ? ` as at ${view.date_to || "today"}`
                  : "")
              : ""}
        /* An accountant reaches this page because a figure looks wrong, and
           then settles the query in a spreadsheet. There was no way to take
           these rows away - and the running balance beside them is the whole
           reason to want them, which is why the file is built by the same
           function the screen reads rather than by a second copy of the
           arithmetic. */
        take={<ExportButton dataset="account-ledger"
                            params={{ code: String(code), ...narrowing }}
                            title={hasAnyFilter(filters)
                              ? "This account as narrowed on screen"
                              : "Every movement on this account"} />} />

      <Refreshable
        loading={loading}
        hasData={!!view?.lines.length}
        skeleton={
          <TableSkeleton cols={7}
            headers={["Entry", "Date", "Description", "Party", "Debit", "Credit",
                      "Balance"]}
            widths={["12ch", "10ch", "24ch", "12ch", "9ch", "9ch", "10ch"]} />
        }
      >
        {/* ONE RAIL. The search box was inside the scroll area with the
            dates nowhere, so the two halves of the same question were in two
            different places and one of them did not exist. */}
        <div className="dt-filters">
          <FilterBar
            value={filters} onChange={setFilters}
            placeholder="Find a reference, a description or a period…"
            showDates
            dimensions={facets?.sources.length
              ? [{ key: "source", label: "Source",
                   options: facets.sources.map((f) =>
                     [f.value, said(f.value)] as [string, string]) }]
              : []}
          />
          <span className="muted dt-count">
            {shown.length === (view?.lines.length ?? 0)
              ? `${shown.length} movement${shown.length === 1 ? "" : "s"}`
              : `${shown.length} of ${view?.lines.length ?? 0}`}
          </span>
        </div>
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr>
                <Th>Entry</Th><Th>Date</Th><Th>Description</Th><Th>Party</Th>
                <Th className="num">Debit</Th><Th className="num">Credit</Th>
                <Th className="num">Balance</Th>
              </tr>
            </thead>
            <tbody>
              {view && view.truncated && (
                /* The window is the latest movements, carried on an opening
                   balance. Saying so is what stops the first figure looking
                   unexplained. */
                <tr className="total-row">
                  <td colSpan={6}>
                    Balance brought forward, showing the most recent {view.line_count}{" "}
                    movements
                  </td>
                  <td className="num">{money(view.opening_balance)}</td>
                </tr>
              )}
              {shown.map((l, i) => (
                <RowLink
                  key={`${l.entry_id}-${i}`}
                  to={`/ledger/entries/${l.entry_id}`}
                  prefetch={prefetchRoute}
                  className={l.status === "reversed" ? "row-flag" : ""}
                >
                  <td className="mono">{l.reference}</td>
                  <td>{fmtDate(l.entry_date)}</td>
                  <td>
                    {l.description}
                    {l.status === "reversed" && <span className="badge warn">Reversed</span>}
                  </td>
                  <td>
                    {l.party_type ? (
                      `${l.party_type}${l.party_id ? ` #${l.party_id}` : ""}`
                    ) : (
                      /* On a control account this is the line that will stop the
                         subledger reconciling, so it is named rather than blank. */
                      <span className="muted">Unattributed</span>
                    )}
                  </td>
                  <td className="num">{l.debit ? money(l.debit) : "none"}</td>
                  <td className="num">{l.credit ? money(l.credit) : "none"}</td>
                  <td className="num">{money(l.balance)}</td>
                </RowLink>
              ))}
              {view && !shown.length && (
                <tr>
                  <td colSpan={7} className="muted pad">
                    {/* WHICH OF THE THREE IT IS. This said "Nothing has moved
                        this account yet" whatever was filtered, so a window on
                        a quiet October read as an account that had never been
                        used. */}
                    {hasAnyFilter(filters)
                      ? "Nothing on this account matches that. The filters "
                        + "are above; the account itself is not empty."
                      : "Nothing has moved this account yet."}
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      </Refreshable>
    </div>
  );
}
