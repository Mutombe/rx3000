/** The general ledger — trial balance, journal, and subledger reconciliation.
 *
 *  Every figure here is a link to what produced it. A trial balance line that
 *  cannot be opened is exactly the point where "follow your data" breaks for
 *  the person who needs it most: an accountant looking at a number that seems
 *  wrong wants the entries behind it, not a filter they have to build by hand.
 */
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, money, prefetchRoute, errorText  } from "../api";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import Statements from "../components/Statements";
import CashFlow from "../components/CashFlow";
import AgedAnalysis from "../components/AgedAnalysis";
import RowLink, { RowActions } from "../components/RowLink";
import { Block, Refreshable, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import ExpiryProvision from "../components/ExpiryProvision";
import Pagination, { Paged } from "../components/Pagination";
import { useClientPage } from "../hooks/useClientPage";
import BusyButton from "../components/BusyButton";
import BankReconcile from "../components/BankReconcile";
import ExportButton from "../components/ExportButton";
import { applyFilters, emptyFilters, EntityLink, FilterBar, FilterState,
         hasAnyFilter } from "../components/Filters";
import { useDebounced } from "../hooks/useDebounced";
import NewJournal from "../components/NewJournal";
import ChartOfAccounts from "../components/ChartOfAccounts";
import PastelExport from "../components/PastelExport";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import Th from "../components/Th";
import { BookOpen, Plus } from "@phosphor-icons/react";
import { useRowPicker } from "../hooks/useRowPicker";

interface TbLine {
  code: string; name: string; type: string; subledger: string;
  debit: number; credit: number; balance: number;
}
interface TrialBalance {
  lines: TbLine[]; total_debit: number; total_credit: number;
  difference: number; balanced: boolean; message: string;
}
interface Entry {
  id: number; reference: string; period_code: string; entry_date: string;
  description: string; source: string; source_id: number | null;
  status: string; total: number;
}
interface Recon {
  subledger: string; control_balance: number; subledger_total: number;
  difference: number; reconciled: boolean; unattributed_lines: number;
  message: string;
  parties: { party_type: string; party_id: number | null; balance: number }[];
}
/** Which sources, periods and statuses the ledger actually holds.
 *
 *  Asked of the server rather than written down here. A hardcoded list of
 *  sources is a filter that silently omits whatever the product started
 *  posting last: the screen offers four, the books hold six, and the two
 *  missing ones cannot be reached with nothing on screen to say they exist.
 */
interface Facets {
  sources: { value: string; count: number }[];
  periods: { value: string; count: number }[];
  statuses: { value: string; count: number }[];
}
interface Unposted {
  count: number; message: string;
  sales: { sale_id: number; sale_number: string; total: number }[];
}
interface UnpostedReceipts {
  count: number; message: string;
  orders: { order_id: number; order_number: string; supplier: string;
            value: number; received_at: string | null }[];
}

type Tab = "chart" | "trial" | "income" | "balance" | "cash" | "ageing" | "journal" | "recon" | "bank" | "unposted" | "provision" | "pastel";

/** The four control accounts a pharmacy's books are argued from. Named here so
 *  the screen can tell a reconciliation that failed from one it never had. */
const RECONCILIATIONS = ["debtors", "creditors", "stock", "vat"];

/** What each control account is called on a screen somebody reads.
 *
 *  THESE WERE PRINTED RAW. The cards read "debtors", "creditors", "stock",
 *  "vat" - lowercase column values, the last of them an initialism spelled as
 *  a word - on the one screen in the product an accountant opens to argue with
 *  the books. A key in a dictionary is not a label.
 */
const CONTROL_NAMES: Record<string, string> = {
  debtors: "Debtors", creditors: "Creditors", stock: "Stock", vat: "VAT",
};

/** A stored value said as English: `daily_takings` as "Daily takings".
 *
 *  The journal's sources are asked of the ledger rather than written down
 *  here, which is the only way the filter cannot omit one - and the price of
 *  that is that what comes back is a column value. So it is said properly on
 *  the way to the screen rather than hardcoded into a list that would go
 *  stale. VAT stays VAT. */
function said(value: string) {
  const words = String(value || "").replace(/_/g, " ").trim();
  if (!words) return "";
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export default function Ledger() {
  const [tb, setTb] = useState<TrialBalance | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [jMeta, setJMeta] = useState<Paged<Entry> | null>(null);
  const [jPage, setJPage] = useState(1);
  const [jSize, setJSize] = useState(50);
  /* THE JOURNAL IS NARROWED ON THE SERVER, because it is paged on the server:
     filtering the fifty rows in hand would narrow one page of forty-three and
     report "3 of 50" while the other 2,079 entries sat unexamined. The same
     parameters go to the export, so the file is what the screen was showing -
     see `ledger.narrow_journal`, which both of them go through. */
  const [jFilters, setJFilters] = useState<FilterState>(emptyFilters);
  /* Typing is not a request per keystroke. 250ms, the product's own default. */
  const jQuery = useDebounced(jFilters.q, 250);
  const [facets, setFacets] = useState<Facets | null>(null);
  const [jLoading, setJLoading] = useState(true);
  /* THE SEARCH AND THE ACCOUNT TYPE, over the trial balance. It arrives whole
     - eighty-odd accounts in one payload - so this one is narrowed in the
     browser, which is why there is no page to reset and no request to make. */
  const [tbFilters, setTbFilters] = useState<FilterState>(emptyFilters);
  const [recon, setRecon] = useState<Record<string, Recon>>({});
  const [reconFailed, setReconFailed] = useState<string[]>([]);
  const [unposted, setUnposted] = useState<Unposted | null>(null);
  /* The count and the total beside this table are computed over the whole set by
     the endpoint, never over the visible page. A footer that quietly totals one
     page is the most misleading thing a ledger screen can do. */
  const unpostedPage = useClientPage(unposted?.sales ?? [], 25);
  const [receipts, setReceipts] = useState<UnpostedReceipts | null>(null);
  const [postingUnknown, setPostingUnknown] = useState(false);
  const receiptPage = useClientPage(receipts?.orders ?? [], 25);
  const [journalling, setJournalling] = useState(false);
  /* The chart, for the journal form. The trial balance already carries every
     account with a code and a name, so it is read off that rather than fetched
     a second time. */
  const accounts = (tb?.lines ?? []).map((l) => ({
    code: l.code, name: l.name, type: l.type,
  }));
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  const TABS: TabDef<Tab>[] = [
    // First, because it is the question asked before any figure is read:
    // where does this go. Everything after it is an answer about amounts.
    { key: "chart", label: "Chart of accounts",
      hint: "Every account in the business, grouped as a balance sheet groups them" },
    { key: "trial", label: "Trial balance", count: tb?.lines.length ?? null,
      hint: "Every account with a movement, and the proof the books balance" },
    { key: "income", label: "Income statement",
      hint: "Revenue, cost of sales and profit for the financial year" },
    { key: "balance", label: "Balance sheet",
      hint: "What the pharmacy owns and owes at a date" },
    { key: "cash", label: "Cash flow",
      hint: "Why the bank balance moved, which profit alone never explains" },
    { key: "ageing", label: "Aged analysis",
      hint: "How old the money owed is, and who is sitting on it" },
    // THE WHOLE JOURNAL, NOT THIS PAGE OF IT. This counted `entries.length`,
    // which is the rows in hand - so a ledger of 2,129 entries wore a badge
    // reading 50, and a filtered one wore the page size again.
    { key: "journal", label: "Journal", count: jMeta?.total ?? null,
      hint: "Every posting, with what caused it" },
    { key: "recon", label: "Reconciliation" },
    // Beside the statements, because it is the entry that makes the balance
    // sheet honest rather than a stock report that happens to mention money.
    { key: "provision", label: "Expiry provision" },
    { key: "bank", label: "Bank statement",
      hint: "What the bank says against what the ledger says" },
    { key: "unposted", label: "Not posted",
      // No badge at all rather than a nought, when either half could not be
      // read. A nought on this tab is the reason a manager never opens it.
      count: postingUnknown
        ? undefined
        : (unposted?.count ?? 0) + (receipts?.count ?? 0),
      hint: "Sales and deliveries the ledger has not caught up with" },
    // Last, because it is what happens after everything else is right. The
    // pharmacy's accountant keeps the financials in Pastel and wants a file,
    // not a login.
    { key: "pastel", label: "To Pastel",
      hint: "The journal as a file the accountant's Pastel can import" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "trial");

  /** What the journal is narrowed to, as the server wants it.
   *
   *  One object, built once, and handed to BOTH the request and the export
   *  button. A file narrowed differently from the screen above it is worse
   *  than no file: the rows look like rows and nobody can see which question
   *  they answer. */
  const jNarrowing = useMemo(() => ({
    source: jFilters.dims.source || undefined,
    status: jFilters.dims.status || undefined,
    period_code: jFilters.dims.period || undefined,
    // The export endpoint's date parameters are `since`/`until`, the ledger's
    // are `date_from`/`date_to`, and both are sent so neither has to know
    // which button is reading them.
    date_from: jFilters.from || undefined,
    date_to: jFilters.to || undefined,
    since: jFilters.from || undefined,
    until: jFilters.to || undefined,
    q: jQuery.trim() || undefined,
  }), [jFilters.dims.source, jFilters.dims.status, jFilters.dims.period,
       jFilters.from, jFilters.to, jQuery]);

  function load() {
    setLoading(true);
    api.get<TrialBalance>("/api/ledger/trial-balance").then(setTb)
      .catch((e) => toast.error(errorText(e))).finally(() => setLoading(false));
    const narrowed = new URLSearchParams({
      page: String(jPage), per_page: String(jSize),
    });
    for (const [key, value] of Object.entries(jNarrowing)) {
      // Only the ledger's own spellings; `since`/`until` belong to the file.
      if (value && key !== "since" && key !== "until") narrowed.set(key, value);
    }
    setJLoading(true);
    api
      .get<Paged<Entry>>(`/api/ledger/entries/paged?${narrowed.toString()}`)
      .then((r) => {
        setEntries(r.items);
        setJMeta(r);
        if (r.page !== jPage) setJPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setJLoading(false));
    // Both halves were silent, and both empty states assert that everything has
    // reached the ledger. The comment below is about asking only half the
    // question; a failed read answered the whole of it wrongly.
    setPostingUnknown(false);
    api.get<Unposted>("/api/ledger/unposted")
      .then(setUnposted).catch(() => setPostingUnknown(true));
    // The purchase-side twin. Its own docstring says the two together answer
    // "is the ledger a complete picture of the business" — this screen was
    // asking only the sales half, so a manager reading "nothing outstanding"
    // was reading half a sentence.
    api.get<UnpostedReceipts>("/api/ledger/unposted-receipts")
      .then(setReceipts).catch(() => setPostingUnknown(true));
    // Four reconciliations, and a failed one used simply to leave its card out.
    // Three cards where four belong is not something anybody counts, so the
    // check that was never run looked like a check that passed.
    setReconFailed([]);
    for (const name of RECONCILIATIONS) {
      api.get<Recon>(`/api/ledger/subledgers/${name}/reconcile`)
        .then((r) => setRecon((all) => ({ ...all, [name]: r })))
        .catch(() => setReconFailed((f) => (f.includes(name) ? f : [...f, name])));
    }
  }
  useEffect(load, [jPage, jSize, jNarrowing]);

  /* A NARROWING PUTS YOU BACK ON PAGE ONE. Filtering while on page 12 of 43
     asks the server for page 12 of a set that now has two pages, which answers
     an empty table - and an empty table after typing reads as "no such entry"
     rather than as "you are past the end". */
  useEffect(() => { setJPage(1); }, [jNarrowing]);

  /* The filter selects, once. Not reloaded with the table: which sources exist
     does not change because somebody typed in the search box. */
  useEffect(() => {
    api.get<Facets>("/api/ledger/entries/facets").then(setFacets).catch(() => {
      /* The selects simply do not appear. A filter list that could not be read
         must not be drawn half-populated, which would offer three sources and
         hide the fourth with nothing saying so. */
    });
  }, []);

  async function postReceipt(orderId: number) {
    const res = await api
      .post<{ posted: boolean; reason?: string; reference?: string }>(
        `/api/ledger/post-receipt/${orderId}`)
      .catch((e) => { toast.error(errorText(e)); return null; });
    if (!res) return;
    if (res.posted) toast.ok(`Posted as ${res.reference}.`);
    else toast.warn(res.reason || "Not posted.");
    load();
  }

  async function postSale(saleId: number) {
    const res = await api
      .post<{ posted: boolean; reason?: string; reference?: string }>(
        `/api/ledger/post-sale/${saleId}`)
      .catch((e) => { toast.error(errorText(e)); return null; });
    if (!res) return;
    if (res.posted) toast.ok(`Posted as ${res.reference}.`);
    else toast.warn(res.reason || "Not posted.");
    load();
  }

  /** The trial balance, narrowed. */
  const tbShown = useMemo(
    () => applyFilters(tb?.lines ?? [], tbFilters, {
      search: (l) => [l.code, l.name, l.type, l.subledger],
      dims: { type: (l) => l.type },
    }),
    [tb?.lines, tbFilters]);
  const tbNarrowed = hasAnyFilter(tbFilters);
  /** The sums over what is on screen.
   *
   *  A TRIAL BALANCE BALANCES; A SLICE OF ONE DOES NOT, and the footer used to
   *  carry the server's whole-ledger totals with no regard for a filter. Under
   *  a narrowing the footer states the subtotal of the narrowing and says so,
   *  and the balanced claim is withheld - "Balances" under four accounts out
   *  of eighty-one is a statement about the ledger printed beneath something
   *  that is not the ledger. */
  const tbSums = useMemo(() => ({
    debit: tbShown.reduce((n, l) => n + l.debit, 0),
    credit: tbShown.reduce((n, l) => n + l.credit, 0),
  }), [tbShown]);
  /** Every account type present, for the select. Read off the trial balance
   *  itself rather than written down, for the same reason the journal's
   *  sources are. */
  const tbTypes = useMemo(
    () => [...new Set((tb?.lines ?? []).map((l) => l.type).filter(Boolean))]
            .sort()
            .map((t) => [t, t[0].toUpperCase() + t.slice(1)] as [string, string]),
    [tb?.lines]);

  /** The account code carrying a subledger's control balance, if known.
   *
   *  Read off the trial balance rather than hardcoded: which account is the
   *  debtors control is a decision in the chart of accounts, and a code
   *  written into a screen is a link that breaks silently the day somebody
   *  renumbers it. Empty when the trial balance has not landed. */
  const controlCode = (subledger: string) =>
    (tb?.lines ?? []).find((l) => l.subledger === subledger)?.code ?? "";

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(tbShown, (l) => l.code, { noun: "account" });
  return (
    <div className="page">
      <PageHead
        title="General ledger"
        sub={tb
          ? tb.balanced
            ? `Balanced. ${money(tb.total_debit)} debits against ${money(tb.total_credit)} credits.`
            : tb.message
          : ""}
        /* An accountant does not read a trial balance on a screen; they take it
           away and tie it to something else. Which dataset leaves follows
           whichever tab is open, so the button is never a guess. */
        take={(tab === "trial" || tab === "journal" || tab === "recon"
               || tab === "chart") ? (
          <ExportButton
            dataset={tab === "journal" ? "journal"
              : (tab === "recon" || tab === "chart") ? "accounts" : "trial-balance"}
            /* WHAT THE SCREEN WAS NARROWED TO, SENT WITH IT.
               The journal's file was `query(JournalEntry).limit(5000)` with no
               filters and no ordering: narrow to October, press Export, and
               get an arbitrary five thousand entries in insertion order. The
               trial balance's was the whole chart whatever was searched for.
               `method` is where the export endpoint reads an account type -
               one generic parameter, read by each screen as its own. */
            params={tab === "journal" ? jNarrowing
              : tab === "trial" ? { q: tbFilters.q.trim() || undefined,
                                    method: tbFilters.dims.type || undefined }
              : undefined}
            title={tab === "journal" && hasAnyFilter(jFilters)
              ? "The journal as narrowed on screen"
              : tab === "trial" && tbNarrowed
              ? "The trial balance as narrowed on screen"
              : undefined}
          />
        ) : undefined}
        reports={
          <ReportsPicker module="Finance" first={[
            "trial_balance", "journal", "income_statement_report",
            "balance_sheet_report", "vat_return"
          ]} />
        }
        /* Almost everything here is posted by something else, and that is
           right, but a bank charge nothing raised, a correction, an owner's
           drawing all need a hand. The endpoint has existed since the ledger
           was written and the only way to reach it was curl. */
        primary={
          <button className="btn primary" onClick={() => setJournalling(true)}><Plus size={14} weight="bold" /> 
            New journal
          </button>
        }
      />

      {journalling && (
        <NewJournal
          accounts={accounts}
          onClose={() => setJournalling(false)}
          onPosted={load}
        />
      )}

      {tb && !tb.balanced && <div className="alert error">{tb.message}</div>}
      {unposted?.count ? <div className="alert warn">{unposted.message}</div> : null}

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "chart" && <ChartOfAccounts />}
      {tab === "pastel" && <PastelExport onFixMapping={() => setTab("chart")} />}
      {tab === "income" && <Statements kind="income" />}
      {tab === "balance" && <Statements kind="balance" />}
      {tab === "cash" && <CashFlow />}
      {tab === "ageing" && <AgedAnalysis />}

      {tab === "trial" && (
        <Refreshable
          loading={loading}
          /* WHAT IS ON SCREEN, not what was fetched. With `tb.lines` here a
             search matching nothing fell through to the skeleton's empty state
             and said the trial balance was empty, which is a statement about
             the books rather than about the search. */
          hasData={!!tbShown.length || tbNarrowed}
          skeleton={<TableSkeleton cols={6}
            headers={["Code", "Account", "Type", "Debit", "Credit", "Balance"]}
            widths={["6ch", "22ch", "10ch", "10ch", "10ch", "10ch"]} />}
        >
          {/* EIGHTY-ONE ACCOUNTS AND NO WAY TO REACH ONE. The question put to
              a trial balance is almost never "read me the chart": it is "what
              is 2100 at" or "show me the expenses". Narrowed in the browser,
              because the whole thing arrives in one payload - so there is no
              page to reset and no request to make, and the footer below
              re-adds what is on screen rather than quoting the server's
              whole-ledger figures under a slice of it. */}
          <div className="dt-filters">
            <FilterBar
              value={tbFilters} onChange={setTbFilters}
              placeholder="Find an account by code or name…"
              dimensions={tbTypes.length > 1
                ? [{ key: "type", label: "Type", options: tbTypes }] : []}
            />
            <span className="muted dt-count">
              {tbNarrowed
                ? `${tbShown.length} of ${tb?.lines.length ?? 0} accounts`
                : `${tb?.lines.length ?? 0} account${
                    tb?.lines.length === 1 ? "" : "s"}`}
            </span>
          </div>
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
              {pick.head}
                  <Th>Code</Th><Th>Account</Th><Th>Type</Th>
                  <Th className="num">Debit</Th><Th className="num">Credit</Th>
                  <Th className="num">Balance</Th>
                </tr>
              </thead>
              <tbody>
                {tbShown.map((l) => (
                  <RowLink key={l.code} to={`/ledger/accounts/${l.code}`}>
                {pick.cell(l)}
                    <td className="mono">{l.code}</td>
                    <td>
                      {l.name}
                      {l.subledger && <span className="badge">{l.subledger}</span>}
                    </td>
                    <td className="muted">{l.type}</td>
                    <td className="num">{l.debit ? money(l.debit) : "none"}</td>
                    <td className="num">{l.credit ? money(l.credit) : "none"}</td>
                    <td className="num">{money(l.balance)}</td>
                  </RowLink>
                ))}
                {tb && !tbShown.length && tbNarrowed && (
                  <tr>
                    <td colSpan={7} className="muted pad">
                      No account matches that. The ledger still holds{" "}
                      {tb.lines.length}; this is the search, not the books.
                    </td>
                  </tr>
                )}
                {tb && !!tbShown.length && (
                  /* A TRIAL BALANCE BALANCES; A SLICE OF ONE DOES NOT.
                     This row carried the server's whole-ledger totals and the
                     word "Balances" whatever was on screen above it, so four
                     expense accounts out of eighty-one sat under a claim about
                     the whole ledger and a pair of figures that did not add up
                     to the column they footed. Under a narrowing it re-adds
                     what is shown, says it is a subtotal, and withholds the
                     balanced claim entirely - because a subset of a trial
                     balance has no business balancing. */
                  <tr className="total-row">
                    <td colSpan={3}>
                      {tbNarrowed
                        ? `Subtotal of these ${tbShown.length}`
                        : "Totals"}
                    </td>
                    <td className="num">
                      {money(tbNarrowed ? tbSums.debit : tb.total_debit)}
                    </td>
                    <td className="num">
                      {money(tbNarrowed ? tbSums.credit : tb.total_credit)}
                    </td>
                    {/* A trial balance that balances is the whole point of the
                        column, so it says so. A dash here read as a figure
                        nobody had worked out. */}
                    <td className="num">
                      {tbNarrowed
                        ? <span className="muted">Part of the ledger</span>
                        : tb.balanced
                        ? <span className="muted">Balances</span>
                        : money(tb.difference)}
                    </td>
                  </tr>
                )}
              </tbody>
                  {pick.bar}
      </table>
          </div>
        </Refreshable>
      )}

      {tab === "journal" && (
        <>
        {/* THE FILTERS A JOURNAL IS READ WITH, which it had none of.
            2,129 entries, 43 pages, and the only way to reach the one somebody
            was querying was to turn pages until it appeared. Narrowed on the
            SERVER, because the table is paged on the server: filtering the
            fifty rows in hand would narrow one page of forty-three and report
            "3 of 50" with the other 2,079 entries unexamined.

            The selects are built from what the ledger holds - see
            `/api/ledger/entries/facets` - so a source the product starts
            posting tomorrow is filterable tomorrow, and a filter can never
            offer four of six with nothing saying so. */}
        <div className="dt-filters">
          <FilterBar
            value={jFilters} onChange={setJFilters}
            placeholder="Find a reference or a description…"
            showDates
            dimensions={[
              ...(facets?.sources.length
                ? [{ key: "source", label: "Source",
                     options: facets.sources.map((f) =>
                       [f.value, `${said(f.value)} (${f.count})`] as
                         [string, string]) }]
                : []),
              ...((facets?.periods.length ?? 0) > 1
                ? [{ key: "period", label: "Period",
                     options: facets!.periods.map((f) =>
                       [f.value, `${f.value} (${f.count})`] as
                         [string, string]) }]
                : []),
              /* ONLY WHEN THERE IS A CHOICE. On a book with nothing reversed
                 every entry is "posted", and a select offering one value is a
                 control that cannot change the answer. */
              ...((facets?.statuses.length ?? 0) > 1
                ? [{ key: "status", label: "Status",
                     options: facets!.statuses.map((f) =>
                       [f.value, `${said(f.value)} (${f.count})`] as
                         [string, string]) }]
                : []),
            ]}
          />
          <span className="muted dt-count">
            {/* NARROWED FROM WHAT. A bare "431 entries" under a filter reads
                as the size of the ledger. The whole figure is the sum of the
                status counts, which is every entry there is. */}
            {!jMeta ? <Block w={92} h={12} /> : hasAnyFilter(jFilters) ? (
              `${jMeta.total} of ${
                facets?.statuses.reduce((n, f) => n + f.count, 0)
                ?? jMeta.total} entries`
            ) : (
              `${jMeta.total} entr${jMeta.total === 1 ? "y" : "ies"}`
            )}
          </span>
        </div>
        <Refreshable
          /* THE JOURNAL'S OWN REQUEST, not the trial balance's. `loading` is
             set by the trial balance, so turning a page or typing in the
             search left the old rows on screen with nothing moving. */
          loading={jLoading}
          hasData={entries.length > 0 || hasAnyFilter(jFilters)}
          skeleton={<TableSkeleton cols={6}
            headers={["Reference", "Date", "Period", "Description", "Source",
                      "Total"]} />}
        >
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
                  <Th>Reference</Th><Th>Date</Th><Th>Period</Th>
                  <Th>Description</Th><Th>Source</Th><Th className="num">Total</Th>
                </tr>
              </thead>
              <tbody>
                {entries.map((e) => (
                  <RowLink key={e.id} to={`/ledger/entries/${e.id}`} prefetch={prefetchRoute}
                    className={e.status === "reversed" ? "row-flag" : ""}>
                    <td className="mono">{e.reference}</td>
                    <td>{fmtDate(e.entry_date)}</td>
                    <td className="mono">{e.period_code}</td>
                    <td>
                      {e.description}
                      {e.status === "reversed" && <span className="badge warn">Reversed</span>}
                    </td>
                    <td className="muted">{said(e.source)}</td>
                    <td className="num">{money(e.total)}</td>
                  </RowLink>
                ))}
              </tbody>
            </table>
          </div>
          {jMeta && jMeta.total === 0 && (
            /* WHICH OF THE TWO IT IS. "No journal entries for this period"
               was printed whether a filter was on or not, so a search that
               matched nothing said the books were empty. */
            <div className="empty">
              {hasAnyFilter(jFilters)
                ? "Nothing in the journal matches that. The filters are "
                  + "above; the books are not empty."
                : "Nothing has been posted to the journal yet."}
            </div>
          )}
          {jMeta && jMeta.total > 0 && (
            <Pagination
              meta={jMeta}
              noun="journal entries"
              onPage={setJPage}
              onPerPage={(n) => { setJSize(n); setJPage(1); }}
            />
          )}
        </Refreshable>
        </>
      )}

      {tab === "recon" && (
        /* ITS OWN GRID, NOT THE HUB'S. `.recon-grid` is written for the
           reconciliation hub's six cards and gives four control accounts
           three columns and an orphan; and because these are `.card`s, each
           one carried a card's own 16px bottom margin inside a 16px grid gap,
           so the rows sat 31px apart and the columns 16. Measured. */
        <div className="recon-controls">
          {RECONCILIATIONS.filter((name) => recon[name]).map((name) => {
            const r = recon[name];
            return (
            <div key={name} className={`card ${r.reconciled ? "" : "card-flag"}`}>
              {/* NAMED, not keyed. This printed the column value: "debtors",
                  "creditors", "stock", "vat". */}
              <h3>{CONTROL_NAMES[name] ?? said(name)}</h3>
              <p className={r.reconciled ? "muted" : "alert error small"}>{r.message}</p>
              <dl className="kv">
                <dt>Control account</dt><dd className="num">{money(r.control_balance)}</dd>
                <dt>Subledger</dt><dd className="num">{money(r.subledger_total)}</dd>
                <dt>Difference</dt><dd className="num">{money(r.difference)}</dd>
                {!!r.unattributed_lines && (
                  <>
                    <dt>Unattributed</dt>
                    <dd className="num">{money(r.unattributed_lines)}</dd>
                  </>
                )}
              </dl>
              {/* THE LINES BEHIND THE FIGURE. A control account that does not
                  agree with its subledger is argued from its movements, and
                  there was no way out of this card to them.

                  ONLY WHERE THE CODE IS KNOWN. The code is read off the trial
                  balance, which is fetched separately and may not have landed;
                  a link built anyway would read `/ledger/accounts/` and open a
                  404 on the one screen somebody opens to chase a difference. */}
              {controlCode(name) && (
                <Link className="btn secondary sm"
                      to={`/ledger/accounts/${controlCode(name)}`}>
                  Open the control account
                </Link>
              )}
            </div>
            );
          })}
          {reconFailed.map((name) => (
            <div key={name} className="card card-flag">
              <h3>{CONTROL_NAMES[name] ?? said(name)}</h3>
              <p data-said className="alert warn small">
                This one could not be reconciled, so nothing here says the
                control account and the subledger agree. Reload the page.
              </p>
            </div>
          ))}
        </div>
      )}

      {tab === "provision" && (
        <div className="card">
          <div className="card-head">
            <h3>Provision against short-dated stock</h3>
          </div>
          <ExpiryProvision />
        </div>
      )}

      {tab === "unposted" && (
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr><Th>Sale</Th><Th className="num">Total</Th><th className="actions" /></tr>
            </thead>
            <tbody>
              {/* Paged in the browser, because the endpoint deliberately returns
                  the whole set: the figure beside this table is the total value
                  waiting to be posted, and that has to be summed over all of it.
                  What was wrong was rendering all of it. Two hundred rows with
                  no way to move through them. */}
              {unpostedPage.items.map((s) => (
                <tr key={s.sale_id}>
                  <td className="mono"><EntityLink kind="sale" id={s.sale_id}>{s.sale_number}</EntityLink></td>
                  <td className="num">{money(s.total)}</td>
                  <RowActions>
                    <BusyButton className="btn secondary sm" onClick={() => postSale(s.sale_id)}><BookOpen size={14} weight="bold" /> 
                      Post
                    </BusyButton>
                  </RowActions>
                </tr>
              ))}
              {postingUnknown ? (
                <tr><td colSpan={3} className="muted pad">
                  What has not been posted could not be read, so this is not a
                  statement that everything has. Reload the page.
                </td></tr>
              ) : !unposted?.count && (
                <tr><td colSpan={3} className="muted pad">
                  Every settled sale has reached the ledger.
                </td></tr>
              )}
            </tbody>
          </table>
          <Pagination meta={unpostedPage.meta} onPage={unpostedPage.setPage} />

          {/* The other half. A ledger missing its purchases overstates profit
              exactly as much as one missing its sales understates it, and this
              screen used to report only the second. */}
          <h3 className="set-apart">Deliveries not posted</h3>
          <table className="dt">
            <thead>
              <tr>
                <Th>Order</Th><Th>Supplier</Th><Th>Received</Th>
                <Th className="num">Value</Th><th className="actions" />
              </tr>
            </thead>
            <tbody>
              {receiptPage.items.map((o) => (
                <tr key={o.order_id}>
                  <td className="mono">
                    <EntityLink kind="order" id={o.order_id}>{o.order_number}</EntityLink>
                  </td>
                  <td>{o.supplier}</td>
                  <td>{o.received_at ? fmtDate(o.received_at) : "No date"}</td>
                  <td className="num">{money(o.value)}</td>
                  <RowActions>
                    <BusyButton className="btn secondary sm" onClick={() => postReceipt(o.order_id)}><BookOpen size={14} weight="bold" /> 
                      Post
                    </BusyButton>
                  </RowActions>
                </tr>
              ))}
              {postingUnknown ? (
                <tr><td colSpan={5} className="muted pad">
                  The deliveries waiting to be posted could not be read either.
                </td></tr>
              ) : !receipts?.count && (
                <tr><td colSpan={5} className="muted pad">
                  Every delivery has reached the ledger.
                </td></tr>
              )}
            </tbody>
          </table>
          <Pagination meta={receiptPage.meta} onPage={receiptPage.setPage} />
        </div>
      )}

      {/* Lifted into a component so Reconciliation can show the same screen.
          It stays here too: an accountant closing a month works down the
          ledger's tabs and should not be sent somewhere else halfway. */}
      {tab === "bank" && <BankReconcile />}
    </div>
  );
}
