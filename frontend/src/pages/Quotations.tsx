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
import { useNavigate } from "react-router-dom";
import { DownloadSimple, FileText, Plus } from "@phosphor-icons/react";

import { api, errorText, money, prefetch } from "../api";
import { applyFilters, emptyFilters, FilterBar, FilterState }
  from "../components/Filters";
import PageHead from "../components/PageHead";
import { Panel } from "../components/RecordPage";
import BusyButton from "../components/BusyButton";
import { EmptyRow } from "../components/Empty";
import { Figure, GhostTableRows } from "../components/Skeleton";
import Pagination from "../components/Pagination";
import RowLink, { RowActions } from "../components/RowLink";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import { useCan } from "../session";
import { useDownloads } from "../downloads";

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
  /* HOW MANY THERE ARE, WHICH IS NOT HOW MANY ARE ON SCREEN.
   *
   * The list asked for 500 and filtered what came back, so a pharmacy past
   * five hundred quotations had the oldest silently missing and nothing on
   * the screen said so - `services/paging` was written about exactly that:
   * "a list endpoint that silently truncates is worse than one that
   * refuses, because it returns something that looks complete". */
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(25);
  const [total, setTotal] = useState<number | null>(null);
  const toast = useToast();
  const navigate = useNavigate();
  const mayQuote = useCan("stock.price");
  const { fetchFile } = useDownloads();

  const load = useCallback(() => {
    /* THE PAGE IS A WINDOW ON THE SERVER'S LIST, so the narrowing has to
     * happen there too. Filtering a page of 25 in the browser would hide
     * rows that match and show a pager counting rows nobody can see. The
     * endpoint has taken `q`, `status`, `start` and `end` all along. */
    const params = new URLSearchParams({
      limit: String(perPage), offset: String((page - 1) * perPage),
    });
    if (filters.q.trim()) params.set("q", filters.q.trim());
    if (filters.dims.status) params.set("status", filters.dims.status);
    if (filters.from) params.set("start", filters.from);
    if (filters.to) params.set("end", filters.to);
    api.get<{ quotations: Row[]; total: number }>(`/api/quotations?${params}`)
      .then((r) => { setRows(r.quotations || []); setTotal(r.total ?? 0); })
      .catch((e) => { toast.error(errorText(e)); setRows([]); setTotal(0); });
  }, [toast, page, perPage, filters]);

  useEffect(load, [load]);

  /* A NARROWED LIST STARTS AT ITS FIRST PAGE. Without this, typing a search
   * while on page 4 asks the server for rows 76-100 of a result that has
   * three, and the screen goes empty on a search that matched. */
  useEffect(() => { setPage(1); }, [filters, perPage]);

  /* THE SERVER HAS ALREADY NARROWED THIS. `applyFilters` stays as a second
   * pass over the page in hand, so a filter the endpoint does not know about
   * still works and the two can never disagree about a row it does know. */
  const shown = useMemo(
    () => applyFilters(rows || [], filters, {
      search: (r) => [r.number, r.customer_name, r.their_reference],
      date: (r) => r.quoted_on,
      dims: { status: (r) => r.status },
    }),
    [rows, filters]);

  const pages = Math.max(1, Math.ceil((total ?? 0) / perPage));
  const meta = {
    total: total ?? 0, page, pages, per_page: perPage,
    showing_from: (total ?? 0) === 0 ? 0 : (page - 1) * perPage + 1,
    showing_to: Math.min((total ?? 0), page * perPage),
  };

  /** The paper, straight off the row.
   *
   *  Through `fetchFile` and not an `<a download>`: in the desktop app an
   *  anchor does nothing at all - no folder, no download manager, no error -
   *  which is why the detail page's buttons were once dead on every till and
   *  alive in a browser. The server names the file. */
  async function downloadOne(r: Row) {
    await fetchFile(`/api/quotations/${r.id}/pdf`,
                    `${r.number} as PDF`, `${r.number}.pdf`);
  }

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
      /* ONE ROUND TRIP, THEN STRAIGHT TO THE EDITOR.
         This used to post, get a number back, and then search the list for
         that number to find the id - so pressing New quotation meant waiting
         on two requests while the button spun on this page. The editor
         already draws itself as skeletons with the furniture in place
         (`QuotationDetail` does it properly), so the right thing is to get
         there and let it fill, not to hold somebody here. */
      const made = await api.post<{ id?: number; number: string }>(
        "/api/quotations", {});
      if (made.id) navigate(`/quotations/${made.id}`);
      else {
        /* An older server that does not send the id back. Said rather than
           silently falling into the old two-request path, because a
           quotation that exists and cannot be opened is worth knowing
           about. */
        toast.error("The quotation was made but this server did not say "
                    + "which one, so it could not be opened. It is on the "
                    + "list below.");
        load();
      }
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className="page">
      {/* THE SAME RULE AS THE PANEL BELOW, and the title badge was still
          breaking it: `shown.length` is 0 before the answer arrives, so the
          page opened with a confident "0" beside its heading and then
          corrected itself to 62. A number drawn instantly is believed; a
          shape that says "coming" is not. Undefined until there is one. */}
      <PageHead
        title="Quotations"
        sub="Prices offered to companies and clinics"
        count={total ?? undefined}
        hint={"A quotation holds the prices on it until the date it names. "
          + "Search by our number, the customer, or their own reference."}
      />

      {/* THE RAIL, WHICH THIS PAGE DID NOT HAVE.
          `FilterBar` returns a bare fragment - it draws the controls and
          nothing around them - so used on its own here its search box, date
          range, Standing dropdown and the New quotation button were four
          direct children of `.page`, which is `display: block`. Measured:
          every one of the rail's own properties was absent. No border, no
          hairlines between segments, no per-segment padding, so the button sat
          flush against the dropdown with 0px between them; and no
          `margin-bottom`, so the second row of wrapped controls ended 2px
          above the list it filters.

          Every other caller is wrapped - eight in a `.dt-filters` of their own
          and three handed to `DataTable` as its `toolbar`, which wraps them at
          `DataTable.tsx:760`. This was the only page out of eleven.

          NOT YET GUARDED. `qa/a-filter-rail-is-one-height.mjs` and
          `qa/a-button-row-owns-its-own-gap.mjs` both measure rails that
          exist; neither asks whether a page has one at all, which is why this
          went unseen. The check that would have caught it is: no
          `.filter-search`, `.filter-range` or `.filter-dim` is a direct
          child of `.page`. */}
      <div className="dt-filters">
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
      </div>

      {/* SCOPED, which means the furniture is drawn at once and only the
          figures wait.

          `count` was `shown.length`, which is 0 before the answer arrives -
          so the panel opened saying "Quotations 0" in full confidence and
          then corrected itself. A wrong number drawn instantly is worse than
          a shape that says "coming": nobody doubts a number. It is undefined
          while `total` is null, so the panel draws no count at all until
          there is one, and the money beside it is a `Figure` of its own
          width rather than an empty space that fills in and shoves the
          heading sideways. */}
      <Panel
        title="Quotations"
        count={total ?? undefined}
        aside={
          <span className="muted">
            <Figure ready={rows !== null} w="14ch">
              {totals.length > 0
                ? totals.map(([cur, sum]) => `${cur} ${money(sum)}`).join(" · ")
                : null}
            </Figure>
          </span>
        }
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
              {/* `th.actions`, which is how every other action column in
                  the product is headed: the width is declared on the HEADER
                  because `table-layout: fixed` sizes a column from the first
                  row alone and a rule on the body cell is read and ignored.
                  Named for a screen reader, which a bare `<th />` is not. */}
              <th className="actions"><span className="sr-only">Download</span></th>
            </tr>
          </thead>
          <tbody>
            {/* ROWS ONLY: this is already inside a <tbody>, and a whole
                <table> dropped into one draws a second set of headings
                inside anonymous table boxes. */}
            {rows === null && <GhostTableRows rows={6} cols={8} />}
            {rows !== null && shown.length === 0 && (
              <EmptyRow
                cols={8}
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
              /* THE WHOLE ROW OPENS IT, the way a dispensing history row
                 opens its script. Asked for: "the table rows need to be
                 clickable - if I click it I need to be able to enter inside
                 the quotation and edit any part of the body of the row, just
                 like how we do it in dispensary history".

                 Only the number was a link before, which is a target the
                 width of eight characters on a row forty times that. */
              <RowLink key={r.id} to={`/quotations/${r.id}`}
                       prefetch={(to) => prefetch(
                         `/api/quotations/${to.split("/").pop()}`)}>
                <td className="col-code">{r.number}</td>
                <td className="col-name">
                  {r.customer_name
                    ? <span className="tone-person">{r.customer_name}</span>
                    : <span className="muted">nobody named yet</span>}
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
                {/* THE PAPER, WITHOUT OPENING THE QUOTATION FIRST. Asked
                    for: "in the right of the standing column there should be
                    a download button".

                    `RowActions` and not a bare `<td>`: this sits inside a
                    row that navigates, and a click on the button must not
                    also open the quotation. That wrapper is what stops the
                    click, rather than every caller remembering to. */}
                <RowActions>
                  <button
                    className="icon-btn"
                    aria-label={`Download ${r.number} as a PDF`}
                    title="Download the PDF"
                    onClick={() => downloadOne(r)}
                  >
                    <DownloadSimple size={15} />
                  </button>
                </RowActions>
              </RowLink>
            ))}
          </tbody>
        </table>
        {/* ON ITS OWN ANSWER. Drawn once the server has said how many there
            are - before that there is no page count to show, and a pager
            reading "1 of 1" that becomes "1 of 7" is the same confident
            wrong number the count above used to be. */}
        {total !== null && total > 0 && (
          <Pagination
            meta={meta}
            onPage={setPage}
            onPerPage={(size) => { setPerPage(size); setPage(1); }}
            noun="quotation"
          />
        )}
      </Panel>
    </div>
  );
}
