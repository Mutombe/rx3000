/** The general ledger — trial balance, journal, and subledger reconciliation.
 *
 *  Every figure here is a link to what produced it. A trial balance line that
 *  cannot be opened is exactly the point where "follow your data" breaks for
 *  the person who needs it most: an accountant looking at a number that seems
 *  wrong wants the entries behind it, not a filter they have to build by hand.
 */
import { useEffect, useState } from "react";
import { api, fmtDate, money, prefetchRoute, errorText  } from "../api";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import Statements from "../components/Statements";
import CashFlow from "../components/CashFlow";
import AgedAnalysis from "../components/AgedAnalysis";
import RowLink, { RowActions } from "../components/RowLink";
import { Refreshable, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import ExpiryProvision from "../components/ExpiryProvision";
import Pagination, { Paged } from "../components/Pagination";
import { useClientPage } from "../hooks/useClientPage";
import BusyButton from "../components/BusyButton";
import BankReconcile from "../components/BankReconcile";
import ExportButton from "../components/ExportButton";
import { EntityLink } from "../components/Filters";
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

export default function Ledger() {
  const [tb, setTb] = useState<TrialBalance | null>(null);
  const [entries, setEntries] = useState<Entry[]>([]);
  const [jMeta, setJMeta] = useState<Paged<Entry> | null>(null);
  const [jPage, setJPage] = useState(1);
  const [jSize, setJSize] = useState(50);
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
    { key: "trial", label: "Trial balance", count: tb?.lines.length ?? null },
    { key: "income", label: "Income statement",
      hint: "Revenue, cost of sales and profit for the financial year" },
    { key: "balance", label: "Balance sheet",
      hint: "What the pharmacy owns and owes at a date" },
    { key: "cash", label: "Cash flow",
      hint: "Why the bank balance moved, which profit alone never explains" },
    { key: "ageing", label: "Aged analysis",
      hint: "How old the money owed is, and who is sitting on it" },
    { key: "journal", label: "Journal", count: loading ? null : entries.length },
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

  function load() {
    setLoading(true);
    api.get<TrialBalance>("/api/ledger/trial-balance").then(setTb)
      .catch((e) => toast.error(errorText(e))).finally(() => setLoading(false));
    api
      .get<Paged<Entry>>(`/api/ledger/entries/paged?page=${jPage}&per_page=${jSize}`)
      .then((r) => {
        setEntries(r.items);
        setJMeta(r);
        if (r.page !== jPage) setJPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)));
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
  useEffect(load, [jPage, jSize]);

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

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(tb?.lines ?? [], (l) => l.code, { noun: "account" });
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
          hasData={!!tb?.lines.length}
          skeleton={<TableSkeleton cols={6}
            headers={["Code", "Account", "Type", "Debit", "Credit", "Balance"]}
            widths={["6ch", "22ch", "10ch", "10ch", "10ch", "10ch"]} />}
        >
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
                {tb?.lines.map((l) => (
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
                {tb && (
                  <tr className="total-row">
                    <td colSpan={3}>Totals</td>
                    <td className="num">{money(tb.total_debit)}</td>
                    <td className="num">{money(tb.total_credit)}</td>
                    {/* A trial balance that balances is the whole point of the
                        column, so it says so. A dash here read as a figure
                        nobody had worked out. */}
                    <td className="num">
                      {tb.balanced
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
        <Refreshable
          loading={loading}
          hasData={entries.length > 0}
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
                    <td className="muted">{e.source}</td>
                    <td className="num">{money(e.total)}</td>
                  </RowLink>
                ))}
              </tbody>
            </table>
          </div>
          {jMeta && jMeta.total === 0 && (
            <div className="empty">No journal entries for this period</div>
          )}
          {jMeta && (
            <Pagination
              meta={jMeta}
              noun="journal entries"
              onPage={setJPage}
              onPerPage={(n) => { setJSize(n); setJPage(1); }}
            />
          )}
        </Refreshable>
      )}

      {tab === "recon" && (
        <div className="recon-grid">
          {Object.entries(recon).map(([name, r]) => (
            <div key={name} className={`card ${r.reconciled ? "" : "card-flag"}`}>
              <h3>{name}</h3>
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
            </div>
          ))}
          {reconFailed.map((name) => (
            <div key={name} className="card card-flag">
              <h3>{name}</h3>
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
          <h3 style={{ marginTop: 22 }}>Deliveries not posted</h3>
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
