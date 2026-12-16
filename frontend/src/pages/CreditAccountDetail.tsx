/** One credit account: what it owes, how old that is, and everything that
 *  has ever happened on it.
 *
 *  WHY THIS IS A PAGE AND NOT THE MODAL IT REPLACES.
 *
 *  Asked for from the counter: "each creditor should have a detail page where
 *  there will be credit history". The statement used to open as a dialog over
 *  the list, which suited a glance at what was owed and suited nothing else.
 *  A dialog cannot be left open beside a telephone call, cannot be scrolled
 *  through while somebody reads out a cheque number, and - the reason it had
 *  to move - cannot hold the history, because a timeline of two years of
 *  bills is not a thing to read in a box over a table.
 *
 *  WHAT THE HISTORY IS FOR. The statement answers what is owed today. It says
 *  nothing about the bills that were paid, which is most of a relationship
 *  with a hospital and the only thing that tells somebody whether this payer
 *  is reliable or merely currently quiet.
 *
 *  NO RUNNING BALANCE DOWN THE HISTORY, and the server refuses to compute one
 *  for the same reason: a balance carried down this column would be a second
 *  arithmetic for the same money and would disagree with the figure at the top
 *  of this page the first time a bill was settled at the till rather than
 *  against the account. Each event states only what is true of it alone.
 */
import { useDownloads } from "../downloads";
import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ArrowDown, ArrowUp, Coins, DownloadSimple, PencilSimple, Printer,
  Receipt } from "@phosphor-icons/react";
import { api, currentCurrency, errorText, fmtDate, money } from "../api";
import { letterhead } from "../letterhead";
import { printAccountStatement } from "../accountPaper";
import { EntityLink } from "../components/Filters";
import RecordPage from "../components/RecordPage";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import Select from "../components/Select";
import InfoHint from "../components/InfoHint";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { EmptyRow } from "../components/Empty";
import Th from "../components/Th";
import { CreditAccount } from "../hooks/useAccountSearch";
import { standing } from "../creditStanding";
import { useSession } from "../session";

interface Bill {
  sale_id: number; sale_number: string; created_at: string;
  total: number; owed: number; days: number;
  overdue?: boolean; patient: string;
}

interface Slice {
  sale_id: number; sale_number: string; owed: number;
  amount: number; clears: boolean;
}

interface Statement {
  account: CreditAccount;
  items: Bill[];
  owed: number; credit: number; net: number;
  buckets: Record<string, number>;
  overdue: number;
  brought_forward: null | {
    as_at: string; total: number; source: string; note: string;
  };
  payments: {
    reference_no: string; taken_at: string; amount: number;
    currency_code: string; amount_in_base: number; instrument: string;
    reference: string; unallocated: number; cleared: number;
  }[];
}

/** One thing that happened on the account. */
interface Event {
  kind: "charged" | "paid" | "brought";
  at: string | null;
  ref: string;
  sale_id: number | null;
  amount: number;
  /* charged */
  paid?: number; owed?: number; settled?: boolean; status?: string;
  who?: string;
  /* paid */
  given?: number; currency_code?: string; instrument?: string;
  reference?: string; held?: number; cleared?: number;
  /* brought */
  source?: string; note?: string;
}

interface History {
  account: CreditAccount;
  events: Event[];
  over: number; charged: number; bills_settled: number;
  payments: number; capped: boolean;
}

const AGEING: [string, string][] = [
  ["current", "Under 30 days"], ["30", "30-59 days"], ["60", "60-89 days"],
  ["90", "90-119 days"], ["older", "120 days and over"],
];

export default function CreditAccountDetail() {
  const { id } = useParams();
  const session = useSession();
  const toast = useToast();
  const { fetchFile } = useDownloads();

  const [statement, setStatement] = useState<Statement | null>(null);
  const [history, setHistory] = useState<History | null>(null);
  /** The read failed, which is NOT the same as an account with no history.
   *  A page that draws an empty timeline after a failed request tells
   *  somebody this hospital has never been billed, and they act on it. */
  const [failed, setFailed] = useState("");
  const [historyFailed, setHistoryFailed] = useState(false);
  const [making, setMaking] = useState(false);
  const [collecting, setCollecting] = useState(false);
  const [taking, setTaking] = useState({ amount: "", method: "cash",
                                         reference: "", notes: "" });
  const [split, setSplit] = useState<Slice[] | null>(null);
  const [leftOver, setLeftOver] = useState(0);

  const read = useCallback(() => {
    if (!id) return;
    api.get<Statement>(`/api/accounts/${id}/statement`)
      .then((s) => { setStatement(s); setFailed(""); })
      .catch((e) => setFailed(errorText(
        e, "That account could not be opened.")));
    api.get<History>(`/api/accounts/${id}/history`)
      .then((h) => { setHistory(h); setHistoryFailed(false); })
      .catch(() => setHistoryFailed(true));
  }, [id]);

  useEffect(() => { read(); }, [read]);

  /** HOW THIS MONEY WOULD BE SPLIT, SHOWN BEFORE IT IS TAKEN. A split
   *  nobody saw is a split nobody can dispute. Asked of the server rather
   *  than worked out here, so what is shown is what will happen. */
  useEffect(() => {
    const amount = Number(taking.amount) || 0;
    if (!id || !collecting || amount <= 0) {
      setSplit(null); setLeftOver(0); return;
    }
    let stale = false;
    api.get<{ proposed: Slice[]; unallocated: number }>(
      `/api/accounts/${id}/owing?amount=${amount}`)
      .then((r) => {
        if (stale) return;
        setSplit(r.proposed || []);
        setLeftOver(r.unallocated || 0);
      })
      .catch(() => { if (!stale) { setSplit(null); setLeftOver(0); } });
    return () => { stale = true; };
  }, [id, collecting, taking.amount]);

  const account = statement?.account || history?.account || null;
  const mayCollect = session.can("account.collect");
  const mayOpen = session.can("account.open");

  async function pdf() {
    if (!account) return;
    setMaking(true);
    try {
      // Through the shell: an anchor click saves nothing in a WebView.
      await fetchFile(`/api/accounts/${account.id}/statement.pdf`,
                      `Statement for ${account.account_number}`,
                      `statement-${account.account_number}.pdf`);
    } catch (e) {
      toast.error(errorText(e, "That statement could not be produced."));
    } finally { setMaking(false); }
  }

  /* THE SPREADSHEET, WHICH IS A DIFFERENT DOCUMENT FROM THE PDF.
   *
   * The PDF is read, signed and filed, so it caps the carried-over ledger
   * at forty transactions - one of these accounts holds 1,850 and nobody
   * reads that on paper. An accounts office settling the account wants
   * exactly those 1,850 rows in something they can sort and filter against
   * their own ledger. Capped at nothing, one row per item. */
  async function excel() {
    if (!account) return;
    setMaking(true);
    try {
      await fetchFile(`/api/accounts/${account.id}/statement.xlsx`,
                      `Statement for ${account.account_number}`,
                      `statement-${account.account_number}.xlsx`);
    } catch (e) {
      toast.error(errorText(e, "That spreadsheet could not be produced."));
    } finally { setMaking(false); }
  }

  async function paper() {
    if (!account || !statement) return;
    const head = await letterhead();
    const { symbol, decimals } = currentCurrency();
    const show = (v: number) => `${symbol}${v.toFixed(decimals ?? 2)}`;
    await printAccountStatement(head, {
      name: account.name,
      account_number: account.account_number,
      contact_name: account.contact_name,
      address: account.address,
      terms_days: account.terms_days,
      items: statement.items,
      owed: statement.owed,
      credit: statement.credit,
      net: statement.net,
      overdue: statement.overdue,
      buckets: statement.buckets,
      payments: statement.payments,
    }, show);
  }

  async function collect() {
    if (!account) return;
    try {
      const said = await api.post<{ message: string }>(
        `/api/accounts/${account.id}/payments`, {
          amount: Number(taking.amount) || 0,
          currency_code: "",
          method: taking.method,
          reference: taking.reference.trim(),
          notes: taking.notes.trim(),
        });
      toast.ok(said.message);
      setCollecting(false);
      setTaking({ amount: "", method: "cash", reference: "", notes: "" });
      // Both move: what is owed, and the history that now has a payment in it.
      read();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  const how = account ? standing(account) : null;

  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Debtor Accounts", to: "/credit-accounts" },
              { label: account?.name ?? "This account" }]}
      eyebrow="Credit account"
      title={account?.name ?? ""}
      copy={{ value: account?.account_number, what: "account number" }}
      subtitle={account ? (
        <>
          {account.holder
            ? <>Held by {account.holder}</>
            : <>An institution, not a person</>}
          {!account.usable && <> &middot; <b>closed</b></>}
        </>
      ) : undefined}
      loading={!statement && !failed}
      error={failed || undefined}
      meta={account ? [
        { label: "Pays within", value: `${account.terms_days} days` },
        { label: "Credit limit",
          value: account.credit_limit == null
            ? <span className="muted">no limit set</span>
            : <>{money(account.credit_limit)}
                {account.headroom != null && (
                  <span className="muted small">
                    {" "}&middot; {account.headroom >= 0
                      ? `${money(account.headroom)} left`
                      : `${money(-account.headroom)} past it`}
                  </span>
                )}</> },
        { label: "Who to ask for payment",
          value: account.contact_name || account.contact_phone
            || <span className="muted">Nobody named</span> },
        { label: "Phone",
          value: account.contact_phone
            ? <a href={`tel:${account.contact_phone}`}>{account.contact_phone}</a>
            : <span className="muted">Not on file</span> },
      ] : undefined}
      /* THE FOUR FIGURES, EACH HELD OPEN WHILE IT IS BEING WORKED OUT.
         `Figure` rather than an empty string: a highlight with nothing in
         it collapses, and four of them collapsing and then filling moves
         everything under this header. See `scoped-loading-is-the-rule` -
         the labels are known from the first frame and are drawn at once. */
      facts={[
        { label: "Owed now",
          value: <Figure ready={!!statement} w="8ch">
            {statement && (statement.owed > 0
              ? money(statement.owed) : "Nothing")}
          </Figure>,
          tone: how?.tone === "danger" ? "bad"
            : how?.tone === "warn" ? "warn" : undefined,
          hint: how ? how.says : undefined },
        { label: "Past terms",
          value: <Figure ready={!!statement} w="8ch">
            {statement && (statement.overdue > 0
              ? money(statement.overdue) : "None")}
          </Figure>,
          tone: statement && statement.overdue > 0 ? "bad" : undefined,
          hint: `Measured against this account's own ${
            account?.terms_days ?? 0} days.` },
        { label: "Paid in advance",
          value: <Figure ready={!!statement} w="8ch">
            {statement && (statement.credit > 0.005
              ? money(statement.credit) : "Nothing held")}
          </Figure>,
          hint: "Money taken that no bill needed. Held, not netted away: a "
                + "payer is entitled to see the pharmacy is sitting on it." },
        { label: "Billed, over this history",
          value: <Figure ready={!!history} w="8ch">
            {history && money(history.charged)}
          </Figure>,
          hint: history
            ? `${history.over} bill${history.over === 1 ? "" : "s"}, of which `
              + `${history.bills_settled} settled, and ${history.payments} `
              + `payment${history.payments === 1 ? "" : "s"} taken.`
            : undefined },
      ]}
      actions={
        <>
          {mayOpen && (
            <Link className="btn secondary"
                  to={`/credit-accounts?edit=${account?.id ?? ""}`}>
              <PencilSimple size={14} weight="bold" /> Edit
            </Link>
          )}
          {/* THE ONE ARTEFACT THAT LEAVES THE BUILDING. A hospital pays
              against a statement, read by somebody who has never seen these
              screens. See `accountPaper.ts`. */}
          <button className="btn secondary" onClick={paper}
                  disabled={!statement}>
            <Printer size={14} weight="bold" /> Print statement
          </button>
          {/* THE ONE THAT IS ACTUALLY SENT. Printing is right at the counter;
              a statement is read three weeks later in another building. */}
          <button className="btn secondary" onClick={pdf} disabled={making}>
            <DownloadSimple size={14} weight="bold" />{" "}
            {making ? "Making the PDF..." : "Download PDF"}
          </button>
          {/* AND THE SAME THING AS A SPREADSHEET, with every carried-over
              row on it rather than the forty the document prints. */}
          <button className="btn secondary" onClick={excel} disabled={making}>
            <DownloadSimple size={14} weight="bold" /> Download Excel
          </button>
          {/* TAKING THE MONEY IS A CASHIER'S ACT, which is why a till
              operator reaching this page can do it and cannot edit the
              account above. `account.collect` and `account.open` are two
              different questions and the server holds both. */}
          {mayCollect && (
            <button className="btn" onClick={() => setCollecting(true)}>
              <Coins size={14} weight="bold" /> Take a payment
            </button>
          )}
        </>
      }
    >
      {statement?.brought_forward && (
        <div className="card">
          <h3>Brought forward</h3>
          {/* SAID OUT LOUD, not folded into the bills. Somebody reading this
              has to be able to see which part of what is owed was carried in
              from the old system and never had an invoice here. */}
          <p data-said className="hint">
            <b>{money(statement.brought_forward.total)}</b> came across
            {statement.brought_forward.source
              ? ` from ${statement.brought_forward.source}` : ""} as at{" "}
            {fmtDate(statement.brought_forward.as_at)}, in the age that system
            gave it. It is not re-aged from the day of the import.
            {statement.brought_forward.note
              ? ` ${statement.brought_forward.note}` : ""}
          </p>
        </div>
      )}

      {/* HOW OLD THE DEBT IS, which is the thing somebody chasing it has to
          be able to say and be right about. */}
      <div className="card">
        <h3>How old it is</h3>
        <div className="strip">
          {AGEING.map(([key, label]) => (
            <div key={key}>
              <span className="strip-label">{label}</span>
              {/* NOTHING IS SAID IN WORDS, NOT AS A DASH. A bucket with no
                  money in it is a real answer and a good one. */}
              <span className="strip-figure">
                {!statement ? "" : (statement.buckets[key] || 0) > 0
                  ? money(statement.buckets[key]) : "nothing"}
              </span>
            </div>
          ))}
        </div>
      </div>

      <div className="card">
        <h3>Still outstanding</h3>
        {!statement ? <TableSkeleton rows={3} cols={4} /> : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Bill</Th><Th>For</Th>
                <Th align="right">Owed</Th><Th align="right">Age</Th>
              </tr>
            </thead>
            <tbody>
              {statement.items.length === 0 && (
                <EmptyRow cols={4} title="Nothing outstanding">
                  Every bill on this account has been paid.
                </EmptyRow>
              )}
              {statement.items.map((b) => (
                <tr key={b.sale_id}>
                  <td>
                    <EntityLink kind="sale" id={b.sale_id}>
                      {b.sale_number}
                    </EntityLink>
                    <div className="muted small">{fmtDate(b.created_at)}</div>
                  </td>
                  <td><span className="tone-person">{b.patient}</span></td>
                  <td className="num"><b>{money(b.owed)}</b></td>
                  <td className="num">
                    {b.days} days
                    {b.overdue && <div className="muted small">past terms</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      <div className="card">
        <h3>
          Credit history
          <InfoHint label="What this history is and is not">
            <p>
              Every bill charged to this account and every payment taken
              against it, newest first. The bills that were paid are here
              too, which is the point: what is outstanding is the panel
              above, and it says nothing about whether this payer settles.
            </p>
            <p>
              There is no running balance down the column, deliberately. A
              bill can be settled at the till instead of against the account,
              so a balance worked out from this list alone would disagree with
              the figure at the top of this page. Each line says only what is
              true of it on its own.
            </p>
          </InfoHint>
        </h3>
        {historyFailed && (
          <div className="alert error">
            The history could not be read, so this is not saying nothing has
            happened on this account. Try again before telling anybody it has
            never been billed.
          </div>
        )}
        {!history && !historyFailed ? <TableSkeleton rows={5} cols={4} /> : null}
        {history && (
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th><Th>What</Th>
                <Th align="right">Amount</Th><Th>Where it stands</Th>
              </tr>
            </thead>
            <tbody>
              {history.events.length === 0 && (
                <EmptyRow cols={4} title="Nothing has happened yet">
                  Nothing has been charged to this account and nothing has
                  been paid against it.
                </EmptyRow>
              )}
              {history.events.map((e, i) => (
                <tr key={`${e.kind}-${e.ref}-${i}`}>
                  <td>
                    {e.at ? fmtDate(e.at)
                      : <span className="muted">no date recorded</span>}
                  </td>
                  <td>
                    {e.kind === "charged" ? (
                      <>
                        <span className="state ok ca-ev">
                          <ArrowUp size={12} weight="bold" /> Charged
                        </span>
                        {" "}
                        {e.sale_id
                          ? <EntityLink kind="sale" id={e.sale_id}>
                              {e.ref}
                            </EntityLink>
                          : <b>{e.ref}</b>}
                        <div className="muted small">{e.who}</div>
                      </>
                    ) : e.kind === "paid" ? (
                      <>
                        <span className="state idle ca-ev">
                          <ArrowDown size={12} weight="bold" /> Paid
                        </span>
                        {" "}<b>{e.ref}</b>
                        <div className="muted small">
                          {e.instrument || "payment"}
                          {e.reference ? ` · ${e.reference}` : ""}
                        </div>
                      </>
                    ) : (
                      <>
                        <span className="state warn ca-ev">
                          <Receipt size={12} weight="bold" /> Brought forward
                        </span>
                        <div className="muted small">
                          {e.source || "from the old system"}
                        </div>
                      </>
                    )}
                  </td>
                  <td className="num">
                    <b>{money(e.amount)}</b>
                    {e.kind === "paid" && e.currency_code
                     && e.currency_code !== "USD" && (
                      <div className="muted small">
                        {money(e.given ?? 0)} {e.currency_code} handed over
                      </div>
                    )}
                  </td>
                  <td>
                    {e.kind === "charged" ? (
                      e.settled
                        ? <span className="state ok">settled</span>
                        : <>
                            <span className="state warn">
                              {money(e.owed ?? 0)} still owed
                            </span>
                            {(e.paid ?? 0) > 0.005 && (
                              <div className="muted small">
                                {money(e.paid ?? 0)} paid
                              </div>
                            )}
                          </>
                    ) : e.kind === "paid" ? (
                      <>
                        cleared {e.cleared ?? 0}{" "}
                        bill{(e.cleared ?? 0) === 1 ? "" : "s"}
                        {(e.held ?? 0) > 0.005 && (
                          <div className="muted small">
                            {money(e.held ?? 0)} held as credit
                          </div>
                        )}
                      </>
                    ) : (
                      <span className="muted">
                        no invoice here, carried in
                      </span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        {history?.capped && (
          <p data-said className="hint">
            The oldest bills are not shown: this history stops at the most
            recent 300. What is owed at the top of the page counts all of them.
          </p>
        )}
      </div>

      {collecting && account && (
        <div className="modal-backdrop" onClick={() => setCollecting(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setCollecting(false)} />
            <h3>Take a payment &mdash; {account.name}</h3>
            <div className="form-row">
              <div className="field">
                <label htmlFor="pay-amount">Amount handed over</label>
                <input id="pay-amount" type="number" inputMode="decimal"
                       autoFocus value={taking.amount}
                       onChange={(e) => setTaking({ ...taking,
                                                    amount: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="pay-method">How</label>
                <Select id="pay-method" value={taking.method}
                        onChange={(v) => setTaking({ ...taking, method: v })}
                        options={[
                          { value: "cash", label: "Cash" },
                          { value: "card", label: "Card" },
                          { value: "mobile_money", label: "Mobile money" },
                          { value: "direct", label: "Direct deposit" },
                        ]} />
              </div>
            </div>
            <div className="field">
              <label htmlFor="pay-ref">Reference</label>
              <input id="pay-ref" value={taking.reference}
                     placeholder="cheque number, transfer reference"
                     onChange={(e) => setTaking({ ...taking,
                                                  reference: e.target.value })} />
            </div>

            {/* WHAT THIS MONEY WILL CLEAR, BEFORE IT IS TAKEN. Oldest first,
                which is what a pharmacy means by paying off an account - and
                shown, because a payer who disagrees about which month was
                settled has to be answerable. */}
            {split && split.length > 0 && (
              <>
                <p data-said className="hint">
                  Oldest bills first. This is what the payment will clear.
                </p>
                <table className="dt">
                  <tbody>
                    {split.map((s) => (
                      <tr key={s.sale_id}>
                        <td>{s.sale_number}</td>
                        <td className="num muted">owes {money(s.owed)}</td>
                        <td className="num"><b>{money(s.amount)}</b></td>
                        <td className="muted small">
                          {s.clears ? "clears it" : "part of it"}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </>
            )}
            {leftOver > 0.005 && (
              <p data-said className="hint is-warn">
                {money(leftOver)} is more than this account owes. It will be
                taken and held as credit against their next bill, and it is
                counted in today's drawer either way.
              </p>
            )}
            {Number(taking.amount) > 0 && split && split.length === 0
              && leftOver <= 0.005 && (
              <p data-said className="hint">
                This account has nothing outstanding.
              </p>
            )}

            <div className="modal-actions">
              <button className="btn secondary"
                      onClick={() => setCollecting(false)}>Cancel</button>
              <BusyButton onClick={collect}
                          disabled={!(Number(taking.amount) > 0)}>
                Take it
              </BusyButton>
            </div>
          </div>
        </div>
      )}
    </RecordPage>
  );
}
