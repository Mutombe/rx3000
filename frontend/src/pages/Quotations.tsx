/** Quotations given to companies — the list, and the way into a new one.
 *
 *  WHY THIS IS NOT UNDER THE "QUOTES" TAB THAT ALREADY EXISTS. That one is
 *  `/rfqs`: requests for quotation sent TO wholesalers, asking them what they
 *  will charge us. This is the opposite direction — what WE will charge a
 *  clinic — and the two share nothing but the word. Filing a sales quotation
 *  under purchasing is how somebody ends up emailing a hospital a request for
 *  their best price on Ringer Lactate.
 *
 *  WHAT THIS REPLACES. A Word file with the whole quotation pasted into it as
 *  a single PNG. Nothing in it could be searched, totalled, reprinted or
 *  changed, so "what did we quote Parirenyatwa in September" was answered by
 *  opening folders.
 *
 *  SO THE FILTERS ARE THE SCREEN. A quotation is looked for weeks later by
 *  somebody holding one fact: the month, or the customer, or the clinic's own
 *  tender number — which is the one nobody thinks to store, because it is
 *  theirs rather than ours. The search box takes all three.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { FileText, Plus } from "@phosphor-icons/react";

import { api, errorText, money } from "../api";
import { applyFilters, emptyFilters, FilterBar, FilterState }
  from "../components/Filters";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import BusyButton from "../components/BusyButton";
import { EmptyRow } from "../components/Empty";
import { TableSkeleton } from "../components/Skeleton";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import { useCan } from "../session";

interface Row {
  id: number;
  number: string;
  customer_name: string;
  company_id: number | null;
  quoted_on: string;
  valid_until: string | null;
  status: string;
  currency: string;
  total: number;
  lines: number;
  their_reference: string;
  /** Set where the date has passed and nothing marked it so. See the router:
   *  a status that waits for a nightly job is a status that lies on the
   *  morning the job failed. */
  expired_on_its_own?: boolean;
}

const TONE: Record<string, string> = {
  draft: "tone-soft",
  sent: "tone-info",
  accepted: "tone-ok",
  declined: "tone-warn",
  expired: "tone-soft",
};

/** What the status means, in the words somebody would use at the counter. */
const MEANS: Record<string, string> = {
  draft: "still being written — nobody outside has seen it",
  sent: "it has gone to the customer",
  accepted: "they took it",
  declined: "they said no",
  expired: "the date it held until has passed",
};

export default function Quotations() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [filters, setFilters] = useState<FilterState>(emptyFilters);
  const [starting, setStarting] = useState(false);
  const toast = useToast();
  const navigate = useNavigate();
  const mayQuote = useCan("stock.price");

  const load = useCallback(() => {
    api.get<{ quotations: Row[] }>("/api/quotations?limit=500")
      .then((r) => setRows(r.quotations || []))
      .catch((e) => { toast.error(errorText(e)); setRows([]); });
  }, [toast]);

  useEffect(load, [load]);

  const shown = useMemo(
    () => applyFilters(rows || [], filters, {
      search: (r) => [r.number, r.customer_name, r.their_reference],
      date: (r) => r.quoted_on,
      dims: { status: (r) => r.status },
    }),
    [rows, filters]);

  /** The total of what is ON SCREEN, not of everything.
   *
   *  A figure that ignores the filters is the one somebody reads out in a
   *  meeting after narrowing to one customer. Currencies are kept apart
   *  rather than added: a quotation is in the currency it was written in and
   *  there is no rate here to join them with. */
  const totals = useMemo(() => {
    const by = new Map<string, number>();
    for (const r of shown) by.set(r.currency, (by.get(r.currency) || 0) + r.total);
    return [...by.entries()].sort();
  }, [shown]);

  async function startOne() {
    setStarting(true);
    try {
      const made = await api.post<{ number: string }>("/api/quotations", {});
      const fresh = await api.get<{ quotations: Row[] }>(
        `/api/quotations?q=${encodeURIComponent(made.number)}`);
      const id = fresh.quotations?.[0]?.id;
      if (id) navigate(`/quotations/${id}`);
      else { toast.error("The quotation was made but could not be opened."); load(); }
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="page">
      <PageHead
        title="Quotations"
        sub="Prices offered to companies and clinics"
        count={shown.length}
        hint={"A quotation holds the prices on it until the date it names. "
          + "Search by our number, the customer, or their own reference."}
      />

      <FilterBar
        value={filters}
        onChange={setFilters}
        showDates
        placeholder="Number, customer, or their reference"
        dimensions={[{
          key: "status",
          label: "Standing",
          options: Object.keys(TONE).map((s) => [s, s[0].toUpperCase() + s.slice(1)]),
        }]}
      >
        {mayQuote && (
          <BusyButton className="btn primary" onClick={startOne}>
            <Plus size={15} weight="bold" /> New quotation
          </BusyButton>
        )}
      </FilterBar>

      <Panel
        title="Quotations"
        count={shown.length}
        aside={totals.length > 0 && (
          <span className="muted">
            {totals.map(([cur, sum]) => `${cur} ${money(sum)}`).join(" · ")}
          </span>
        )}
      >
        <table className="dt">
          <thead>
            <tr>
              <Th className="col-code">Number</Th>
              <Th className="col-name">Customer</Th>
              <Th className="col-when">Quoted</Th>
              <Th className="col-when">Holds until</Th>
              <Th className="num col-count">Lines</Th>
              <Th className="num col-money">Total</Th>
              <Th className="col-said">Standing</Th>
            </tr>
          </thead>
          <tbody>
            {rows === null && <TableSkeleton rows={6} cols={7} />}
            {rows !== null && shown.length === 0 && (
              <EmptyRow
                cols={7}
                title={rows.length === 0
                  ? "No quotation has been written yet"
                  : "Nothing matches those filters"}
              >
                {rows.length === 0
                  ? "A quotation is a price promised to a company until a date."
                  : "Widen the dates or clear the search."}
              </EmptyRow>
            )}
            {rows !== null && shown.map((r) => (
              <tr key={r.id}>
                <td className="col-code">
                  <Link to={`/quotations/${r.id}`}>{r.number}</Link>
                </td>
                <td className="col-name">
                  {r.customer_name || <span className="muted">nobody named yet</span>}
                  {r.their_reference && (
                    <div className="muted small">Their ref {r.their_reference}</div>
                  )}
                </td>
                <td className="col-when">{r.quoted_on}</td>
                <td className="col-when">
                  {r.valid_until || (
                    /* NEVER A DASH. An expiry nobody set is a price promised
                       with no end, which is a thing somebody has to decide
                       about rather than a blank to skip over. */
                    <span className="muted">no end date was set</span>
                  )}
                </td>
                <td className="num col-count">{r.lines}</td>
                <td className="num col-money">{r.currency} {money(r.total)}</td>
                <td className="col-said">
                  <span className={`pill ${TONE[r.status] || "tone-soft"}`}
                        title={MEANS[r.status] || ""}>
                    {r.status}
                  </span>
                  {r.expired_on_its_own && (
                    <div className="muted small">its date has passed</div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Panel>
    </div>
  );
}
