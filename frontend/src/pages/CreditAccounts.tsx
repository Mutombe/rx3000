/** Credit accounts — the people and institutions this pharmacy bills rather
 *  than charges at the counter.
 *
 *  AN ACCOUNT IS A PAYER. Every other screen in this product asks who took the
 *  medicine; this one asks who pays for it, and the whole feature exists
 *  because those are not always the same. A hospital sends a patient, the
 *  patient is a real person with a real record, and the bill goes elsewhere.
 *
 *  WHAT THIS SCREEN IS FOR, AND WHAT IT IS NOT.
 *
 *  Opening an account is a decision to carry somebody's credit, made once, at
 *  a desk, by somebody who may commit the pharmacy to it — `account.open`.
 *  Charging a bill to one happens at a counter many times a day and is not
 *  done here at all. That split is deliberate: one question would mean a
 *  cashier who can bill a hospital can also invent one.
 *
 *  THE LIMIT WARNS AND DOES NOT REFUSE. This is the owner's decision and it
 *  is the right one — a refusal at the counter, with the medicine already in
 *  a bag and the patient in front of you, is a refusal that gets worked
 *  around, and the pharmacy's judgement about a hospital it has dealt with
 *  for ten years is better than a number somebody typed in once. So the limit
 *  is shown everywhere it bears on a decision and enforced nowhere. Closing
 *  the account is the only hard stop, and it is a deliberate act.
 *
 *  THE FOURTH THING CALLED "ACCOUNT" IN THIS PRODUCT, hence the longer
 *  name and the `/credit-accounts` route. `Account` is the chart of
 *  accounts, `PatientAccount` is a patient's phone login for the mobile
 *  app, and `/accounts` is the CRM's Key Accounts - companies and
 *  contacts. None of them is a debtor. A page at the obvious name would
 *  have replaced a live screen.
 *
 *  A CLOSED ACCOUNT IS NOT A DELETED ONE. What is owed on it is usually the
 *  reason it is being closed, so it stays readable and stays collectable.
 */
import { useCallback, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { Buildings, Coins, DownloadSimple, Printer, Plus, Prohibit,
  ArrowCounterClockwise, X } from "@phosphor-icons/react";
import { api, currentCurrency, errorText, fmtDate, money } from "../api";
import { letterhead } from "../letterhead";
import { printAccountStatement } from "../accountPaper";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import Select from "../components/Select";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useConfirm } from "../components/Confirm";
import { EmptyRow } from "../components/Empty";
import Th from "../components/Th";
import { CreditAccount } from "../hooks/useAccountSearch";
import { usePatientSearch } from "../hooks/usePatientSearch";

interface Answer {
  items: CreditAccount[];
  total_owed: number;
  over_limit: number;
}

/** One unpaid bill on an account. */
interface Bill {
  sale_id: number;
  sale_number: string;
  created_at: string;
  total: number;
  owed: number;
  days: number;
  overdue?: boolean;
  patient: string;
}

/** A slice of a payment, as the server proposes splitting it. */
interface Slice {
  sale_id: number;
  sale_number: string;
  owed: number;
  amount: number;
  clears: boolean;
}

interface Statement {
  account: CreditAccount;
  items: Bill[];
  owed: number;
  credit: number;
  net: number;
  buckets: Record<string, number>;
  overdue: number;
  payments: {
    reference_no: string; taken_at: string; amount: number;
    currency_code: string; amount_in_base: number; instrument: string;
    reference: string; unallocated: number; cleared: number;
  }[];
}

/** What the money on an account is, said in one word and one colour.
 *
 *  ASKED FOR AS "what is due, what has taken too long, what is too much",
 *  which is three different questions a column of figures cannot answer. A
 *  reader scanning forty accounts for the ones to chase today was reading
 *  forty amounts and doing the arithmetic against forty different terms.
 *
 *  The order matters and it is the order of the trouble:
 *
 *    - over the limit comes first, because it is the one that should stop
 *      somebody charging more to it this morning;
 *    - then past terms, with how far past, because that is the sentence
 *      somebody has to say on the telephone and be right about;
 *    - then owing within terms, which is normal and must not look like a
 *      problem - a screen where everything is amber is a screen nobody
 *      reads;
 *    - then nothing owed, which is a state and not an absence.
 */
function standing(a: CreditAccount): { tone: string; says: string } {
  if (a.balance <= 0.005) return { tone: "idle", says: "nothing owed" };
  if (a.over_limit) return { tone: "danger", says: "over the limit" };
  const days = a.oldest_days ?? null;
  if (a.past_terms && days !== null) {
    // Ninety days is the point at which this stops being late and starts
    // being a debt somebody has to decide what to do about.
    return { tone: days >= 90 ? "danger" : "warn", says: `${days} days old` };
  }
  return { tone: "ok", says: "within terms" };
}

const BLANK = {
  name: "",
  /** WHICH PATIENT RECORD IS THIS ACCOUNT, where the account is a person.
   *
   *  Null for an institution - a hospital has a contact, not a patient
   *  record - and that is the common case. But where it IS a person, this is
   *  the only thing that tells the dispensary the patient in front of it is
   *  billed rather than charged, and until now nothing on this screen could
   *  set it. */
  holder_patient_id: null as number | null,
  holder: "",
  credit_limit: "",
  terms_days: "30",
  contact_name: "",
  contact_phone: "",
  contact_email: "",
  address: "",
  notes: "",
};

export default function CreditAccounts() {
  /* ONE ACCOUNT, BY ADDRESS. `/credit-accounts/:id` is the same screen with
     that account's statement open, which is what makes a credit account
     linkable from anywhere else in the product. Closing the statement goes
     back to the list rather than leaving a URL pointing at something that
     is no longer on screen. */
  const { id: wanted } = useParams();
  const goTo = useNavigate();
  const [answer, setAnswer] = useState<Answer | null>(null);
  /** The read failed, which is not the same as there being no accounts.
   *  A page that draws an empty table after a failed request tells a
   *  manager this pharmacy bills nobody, and somebody acts on that. */
  const [failed, setFailed] = useState(false);
  const [showClosed, setShowClosed] = useState(false);
  const [opening, setOpening] = useState(false);
  const [editing, setEditing] = useState<CreditAccount | null>(null);
  const [form, setForm] = useState(BLANK);
  /** The account whose statement is open, and what it says. */
  const [viewing, setViewing] = useState<CreditAccount | null>(null);
  const [statement, setStatement] = useState<Statement | null>(null);
  const [statementFailed, setStatementFailed] = useState(false);
  /** The PDF is built on the server and takes a moment, so the
   *  button says so rather than looking like it did nothing. */
  const [making, setMaking] = useState(false);
  /** Collecting: what is being handed over, and how it would be split. */
  const [collecting, setCollecting] = useState(false);
  const [taking, setTaking] = useState({ amount: "", method: "cash",
                                         reference: "", notes: "" });
  const [split, setSplit] = useState<Slice[] | null>(null);
  const [leftOver, setLeftOver] = useState(0);
  /** Who holds the account, while the form is open. Its own search so it
   *  cannot be confused with the list's filter box. */
  const holderSearch = usePatientSearch();
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(() => {
    api.get<Answer>(`/api/accounts?include_closed=${showClosed ? 1 : 0}`)
      .then((found) => { setAnswer(found); setFailed(false); })
      .catch(() => { setAnswer(null); setFailed(true); });
  }, [showClosed]);

  useEffect(() => { load(); }, [load]);

  /* THE ADDRESS DECIDES WHAT IS OPEN, not a click.
     Keyed on the id in the URL and on the rows having arrived, so landing
     on `/credit-accounts/41` from a link elsewhere opens 41 as soon as the
     list can say which one that is. An id that is not in the list is left
     alone rather than guessed at: the account may be closed, and the list
     will say so once "include closed" is on. */
  useEffect(() => {
    if (!wanted) return;
    const asked = (answer?.items ?? []).find((a) => String(a.id) === wanted);
    if (asked && asked.id !== viewing?.id) setViewing(asked);
  }, [wanted, answer, viewing]);

  /** Shut the statement AND the address it was opened by. */
  const shut = useCallback(() => {
    setViewing(null);
    if (wanted) goTo("/credit-accounts", { replace: true });
  }, [wanted, goTo]);

  /** Read the statement whenever an account is opened. */
  useEffect(() => {
    setStatement(null);
    setStatementFailed(false);
    if (!viewing) return;
    let stale = false;
    api.get<Statement>(`/api/accounts/${viewing.id}/statement`)
      .then((s) => { if (!stale) setStatement(s); })
      .catch(() => { if (!stale) setStatementFailed(true); });
    return () => { stale = true; };
  }, [viewing?.id]);

  /** HOW THIS MONEY WOULD BE SPLIT, SHOWN BEFORE IT IS TAKEN.
   *
   *  A split nobody saw is a split nobody can dispute, and the first time a
   *  payer disagrees about which month was settled the pharmacy has no way
   *  to answer them. Asked of the server rather than worked out here, so
   *  what is shown is what will happen. */
  useEffect(() => {
    const amount = Number(taking.amount) || 0;
    if (!viewing || !collecting || amount <= 0) {
      setSplit(null); setLeftOver(0); return;
    }
    let stale = false;
    api.get<{ proposed: Slice[]; unallocated: number }>(
      `/api/accounts/${viewing.id}/owing?amount=${amount}`)
      .then((r) => {
        if (stale) return;
        setSplit(r.proposed || []);
        setLeftOver(r.unallocated || 0);
      })
      .catch(() => { if (!stale) { setSplit(null); setLeftOver(0); } });
    return () => { stale = true; };
  }, [viewing?.id, collecting, taking.amount]);

  /** Print the statement that is open. */
  /** The statement as a file, to attach to an email.
   *
   *  A DOWNLOAD AND NOT A NEW TAB. The cash-up sheet opens in a tab, which
   *  is right for something somebody reads and closes. This one exists to be
   *  attached to an email to a hospital's accounts office, so it goes to the
   *  downloads folder with a name that will still mean something there in an
   *  hour: the account and the day, not "statement.pdf".
   *
   *  Fetched rather than linked, because the API needs the session's own
   *  header and a bare href carries none - a link would open a tab asking
   *  for a login.
   */
  async function pdf() {
    if (!viewing) return;
    setMaking(true);
    try {
      const file = await api.blob(
        `/api/accounts/${viewing.id}/statement.pdf`);
      const url = URL.createObjectURL(file.body);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename || `statement-${viewing.account_number}.pdf`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      toast.ok(`${link.download} saved.`);
    } catch (e) {
      toast.error(errorText(e, "That statement could not be produced."));
    } finally {
      setMaking(false);
    }
  }

  async function paper() {
    if (!viewing || !statement) return;
    const head = await letterhead();
    const { symbol, decimals } = currentCurrency();
    const money = (v: number) => `${symbol}${v.toFixed(decimals ?? 2)}`;
    await printAccountStatement(head, {
      name: viewing.name,
      account_number: viewing.account_number,
      contact_name: viewing.contact_name,
      address: viewing.address,
      terms_days: viewing.terms_days,
      items: statement.items,
      owed: statement.owed,
      credit: statement.credit,
      net: statement.net,
      overdue: statement.overdue,
      buckets: statement.buckets,
      payments: statement.payments,
    }, money);
  }

  async function collect() {
    if (!viewing) return;
    try {
      const said = await api.post<{ message: string }>(
        `/api/accounts/${viewing.id}/payments`, {
          amount: Number(taking.amount) || 0,
          currency_code: "",
          method: taking.method,
          reference: taking.reference.trim(),
          notes: taking.notes.trim(),
        });
      toast.ok(said.message);
      setCollecting(false);
      setTaking({ amount: "", method: "cash", reference: "", notes: "" });
      // Both move: the statement behind it and the balance on the list.
      api.get<Statement>(`/api/accounts/${viewing.id}/statement`)
        .then(setStatement).catch(() => setStatementFailed(true));
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  function openForm(account: CreditAccount | null) {
    setEditing(account);
    setForm(account ? {
      name: account.name,
      holder_patient_id: account.holder_patient_id,
      holder: account.holder || "",
      credit_limit: account.credit_limit == null ? "" : String(account.credit_limit),
      terms_days: String(account.terms_days ?? 30),
      contact_name: account.contact_name || "",
      contact_phone: account.contact_phone || "",
      contact_email: account.contact_email || "",
      address: account.address || "",
      notes: account.notes || "",
    } : BLANK);
    setOpening(true);
  }

  async function save() {
    const body = {
      name: form.name.trim(),
      // Sent on every save, including as null, so clearing it clears it.
      holder_patient_id: form.holder_patient_id,
      // EMPTY IS NO LIMIT, NOT A LIMIT OF NOTHING. A pharmacy that has not
      // decided a ceiling must not thereby be warned about every charge.
      credit_limit: form.credit_limit.trim() === ""
        ? null : Number(form.credit_limit),
      terms_days: Number(form.terms_days) || 0,
      contact_name: form.contact_name.trim(),
      contact_phone: form.contact_phone.trim(),
      contact_email: form.contact_email.trim(),
      address: form.address.trim(),
      notes: form.notes.trim(),
    };
    try {
      if (editing) {
        await api.put(`/api/accounts/${editing.id}`, body);
        toast.ok(`${body.name} saved.`);
      } else {
        await api.post("/api/accounts", body);
        toast.ok(`${body.name} is open and can be billed.`);
      }
      setOpening(false);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function close(account: CreditAccount) {
    const ok = await confirm({
      title: `Close ${account.name}?`,
      body: (
        <>Nothing further can be charged to it.{" "}
          {account.balance > 0
            ? <>The <b>{money(account.balance)}</b> already owed stays on the
                books and can still be collected.</>
            : <>It owes nothing.</>}
          {" "}It can be opened again.</>
      ),
      confirmLabel: "Close it",
    });
    if (!ok) return;
    try {
      const said = await api.post<{ message: string }>(
        `/api/accounts/${account.id}/close`, {});
      toast.ok(said.message);
      load();
    } catch (e) { toast.error(errorText(e)); }
  }

  async function reopen(account: CreditAccount) {
    try {
      await api.post(`/api/accounts/${account.id}/reopen`, {});
      toast.ok(`${account.name} is open again.`);
      load();
    } catch (e) { toast.error(errorText(e)); }
  }

  const rows = answer?.items ?? [];

  return (
    <div className="page">
      <PageHead
        title="Accounts"
        sub="Who this pharmacy bills rather than charges at the counter."
        count={<><Figure ready={!!answer} w="8ch">
          {answer && (answer.total_owed > 0
            ? money(answer.total_owed) : "Nothing")}
        </Figure>{" "}owed in all</>}
        take={
          <button className="btn" onClick={() => openForm(null)}>
            <Plus size={14} weight="bold" /> Open an account
          </button>
        }
      />

      {failed && (
        <div className="alert error">
          The accounts could not be read, so this page is not saying there are
          none. Try again before telling anybody they have no account.
        </div>
      )}

      <div className="card">
        <label className="check set-below">
          <input type="checkbox" checked={showClosed}
                 onChange={(e) => setShowClosed(e.target.checked)} />
          <span>Show closed accounts</span>
        </label>

        {!answer && !failed ? <TableSkeleton rows={4} cols={5} /> : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Account</Th>
                <Th align="right">Owed</Th>
                <Th align="right">Limit</Th>
                <Th>Terms</Th>
                <Th>Contact</Th>
                <Th align="right">{""}</Th>
              </tr>
            </thead>
            <tbody>
              {rows.length === 0 && !failed && (
                <EmptyRow cols={6} title="No accounts yet">
                  Open one for a hospital or a customer who settles monthly,
                  and their bills can go to it instead of being collected at
                  the till.
                </EmptyRow>
              )}
              {rows.map((a) => (
                <tr key={a.id} className={a.usable ? "" : "is-muted"}>
                  <td>
                    {/* THE NAME GOES SOMEWHERE. It was the only thing on this
                        row that was not a link, on a screen whose whole job
                        is to send somebody to one account. */}
                    <EntityLink kind="credit_account" id={a.id}>
                      {a.name}
                    </EntityLink>
                    <div className="muted small mono">{a.account_number}</div>
                    {a.holder && (
                      <div className="muted small">Held by {a.holder}</div>
                    )}
                    {!a.usable && <span className="badge muted">Closed</span>}
                  </td>
                  <td className="num">
                    {a.balance > 0 ? <b>{money(a.balance)}</b> : "nothing"}
                    {/* The figure says how much; this says what KIND of
                        money it is, which is what somebody scanning the
                        column is actually looking for. */}
                    <div className={`state ${standing(a).tone}`}>
                      {standing(a).says}
                    </div>
                  </td>
                  <td className="num">
                    {/* NO LIMIT IS A FACT, NOT A BLANK. A dash here would be
                        read as "nobody has set one" and as "none allowed" by
                        two different people on the same day. */}
                    {a.credit_limit == null
                      ? <span className="muted">no limit set</span>
                      : (
                        <>
                          {money(a.credit_limit)}
                          {a.over_limit && (
                            <div className="muted small">past it</div>
                          )}
                        </>
                      )}
                  </td>
                  <td>{a.terms_days} days</td>
                  <td>
                    {a.contact_name || a.contact_phone || (
                      <span className="muted">nobody named</span>
                    )}
                    {a.contact_phone && a.contact_name && (
                      <div className="muted small">{a.contact_phone}</div>
                    )}
                  </td>
                  <td className="actions">
                    <button className="btn small secondary"
                            onClick={() => setViewing(a)}>Statement</button>
                    <button className="btn small secondary"
                            onClick={() => openForm(a)}>Edit</button>
                    {a.usable ? (
                      <button className="btn small ghost" onClick={() => close(a)}>
                        <Prohibit size={13} /> Close
                      </button>
                    ) : (
                      <button className="btn small ghost" onClick={() => reopen(a)}>
                        <ArrowCounterClockwise size={13} /> Reopen
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {viewing && (
        <div className="modal-backdrop" onClick={shut}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={shut} />
            <h3>{viewing.name}</h3>
            <div className="muted small mono set-below">
              {viewing.account_number}
            </div>

            {statementFailed && (
              <div className="alert error">
                That statement could not be read, so nothing here is a
                statement about what they owe. Try again before telling
                anybody their account is clear.
              </div>
            )}

            {!statement && !statementFailed ? <TableSkeleton rows={3} cols={4} /> : null}

            {statement && (
              <>
                <div className="strip set-below">
                  <div>
                    <span className="strip-label">Owed</span>
                    <span className="strip-figure">
                      {statement.owed > 0 ? money(statement.owed) : "nothing"}
                    </span>
                  </div>
                  <div>
                    <span className="strip-label">Overdue</span>
                    <span className="strip-figure">
                      {statement.overdue > 0
                        ? money(statement.overdue) : "none"}
                    </span>
                  </div>
                  {/* HELD, NOT NETTED AWAY. A payer is entitled to see that
                      the pharmacy is sitting on money of theirs. */}
                  {statement.credit > 0.005 && (
                    <div>
                      <span className="strip-label">Paid in advance</span>
                      <span className="strip-figure">
                        {money(statement.credit)}
                      </span>
                    </div>
                  )}
                </div>

                {/* HOW OLD THE DEBT IS, which is the thing somebody chasing
                    it has to be able to say and be right about. */}
                <div className="strip set-below">
                  {([["current", "Under 30 days"], ["30", "30-59 days"],
                     ["60", "60-89 days"], ["90", "90-119 days"],
                     ["older", "120 days and over"]] as [string, string][])
                    .map(([key, label]) => (
                    <div key={key}>
                      <span className="strip-label">{label}</span>
                      {/* NOTHING IS SAID IN WORDS, NOT AS A DASH. A bucket
                          with no money in it is a real answer and a good one;
                          a dash leaves the reader to decide whether it means
                          nought or means nobody looked. */}
                      <span className="strip-figure">
                        {statement.buckets[key] > 0
                          ? money(statement.buckets[key]) : "nothing"}
                      </span>
                    </div>
                  ))}
                </div>

                {/* SET BELOW, like the two strips above it. It sat flush
                    against the ageing strip while they were spaced from each
                    other, so the last of the three read as part of the
                    second rather than as its own thing. */}
                <table className="dt set-below">
                  <thead>
                    <tr>
                      <Th>Bill</Th>
                      <Th>For</Th>
                      <Th align="right">Owed</Th>
                      <Th align="right">Age</Th>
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
                          <b>{b.sale_number}</b>
                          <div className="muted small">
                            {fmtDate(b.created_at)}
                          </div>
                        </td>
                        <td>{b.patient}</td>
                        <td className="num"><b>{money(b.owed)}</b></td>
                        <td className="num">
                          {b.days} days
                          {b.overdue && (
                            <div className="muted small">past terms</div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>

                {statement.payments.length > 0 && (
                  <>
                    <h4>Payments</h4>
                    <table className="dt">
                      <tbody>
                        {statement.payments.slice(0, 8).map((p) => (
                          <tr key={p.reference_no}>
                            <td>
                              <b>{p.reference_no}</b>
                              <div className="muted small">
                                {fmtDate(p.taken_at)}
                                {p.reference ? ` \u00b7 ${p.reference}` : ""}
                              </div>
                            </td>
                            <td className="num">
                              {money(p.amount)}
                              {p.currency_code !== "USD" ? ` ${p.currency_code}` : ""}
                            </td>
                            <td className="muted small">
                              cleared {p.cleared}{" "}
                              bill{p.cleared === 1 ? "" : "s"}
                              {p.unallocated > 0.005
                                ? `, ${money(p.unallocated)} held` : ""}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </>
                )}

                <div className="modal-actions">
                  <button className="btn secondary"
                          onClick={shut}>Close</button>
                  {/* THE ONE ARTEFACT THAT LEAVES THE BUILDING. A hospital
                      pays against a statement, read by somebody who has
                      never seen these screens. See `accountPaper.ts`. */}
                  <button className="btn secondary" onClick={paper}>
                    <Printer size={14} weight="bold" /> Print statement
                  </button>
                  {/* THE ONE THAT IS ACTUALLY SENT. Printing is right at the
                      counter; a statement is read three weeks later in
                      another building, and what the pharmacy needs is a file
                      to attach to an email. */}
                  <button className="btn secondary" onClick={pdf}
                          disabled={making}>
                    <DownloadSimple size={14} weight="bold" />{" "}
                    {making ? "Making the PDF…" : "Download PDF"}
                  </button>
                  <button className="btn" onClick={() => setCollecting(true)}>
                    <Coins size={14} weight="bold" /> Take a payment
                  </button>
                </div>
              </>
            )}
          </div>
        </div>
      )}

      {collecting && viewing && (
        <div className="modal-backdrop" onClick={() => setCollecting(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setCollecting(false)} />
            <h3>Take a payment \u2014 {viewing.name}</h3>
            <div className="form-row">
              <div className="field">
                <label htmlFor="pay-amount">Amount handed over</label>
                <input id="pay-amount" type="number" inputMode="decimal"
                       autoFocus value={taking.amount}
                       onChange={(e) => setTaking({ ...taking, amount: e.target.value })} />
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
                     placeholder="cheque number, transfer reference\u2026"
                     onChange={(e) => setTaking({ ...taking, reference: e.target.value })} />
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

      {opening && (
        <div className="modal-backdrop" onClick={() => setOpening(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setOpening(false)} />
            <h3>
              <Buildings size={16} />{" "}
              {editing ? `Edit ${editing.name}` : "Open an account"}
            </h3>
            <div className="field">
              <label htmlFor="acct-name">Name</label>
              <input id="acct-name" value={form.name}
                     placeholder="Parirenyatwa Group of Hospitals"
                     onChange={(e) => setForm({ ...form, name: e.target.value })} />
            </div>
            {/* WHO THIS ACCOUNT IS, where it is a person.
                The dispensary offers "On account" when the patient on its
                screen holds one, and this is the only place that link can be
                made. Without it the button cannot appear for anybody - which
                is what it had been doing. */}
            <div className="field">
              <label htmlFor="acct-holder">The patient this account is for</label>
              {form.holder_patient_id ? (
                <div className="product-pick is-current">
                  <span>{form.holder || "this patient"}</span>
                  <button type="button" className="btn small ghost"
                          onClick={() => setForm({ ...form, holder_patient_id: null,
                                                   holder: "" })}>
                    <X size={13} weight="bold" /> Not a person
                  </button>
                </div>
              ) : (
                <>
                  <input id="acct-holder" value={holderSearch.q}
                         placeholder="search by name, or leave empty for a company"
                         onChange={(e) => holderSearch.setQ(e.target.value)} />
                  {holderSearch.failed && (
                    <p data-said className="hint is-warn">
                      The patient list could not be searched just now, so this
                      is not an answer about anybody.
                    </p>
                  )}
                  {holderSearch.hits.map((p) => (
                    <button type="button" key={p.id} className="product-pick"
                            onClick={() => {
                              setForm({ ...form, holder_patient_id: p.id,
                                        holder: `${p.first_name} ${p.last_name}`.trim() });
                              holderSearch.clear();
                            }}>
                      <span>{p.first_name} {p.last_name}</span>
                      <span className="muted small">{p.phone || "no phone"}</span>
                    </button>
                  ))}
                </>
              )}
              <p data-said className="hint">
                An institution has a contact below instead. A person named here
                is offered <b>On account</b> at the dispensary the moment they
                are selected, which is the only way that happens.
              </p>
            </div>
            <div className="form-row">
              <div className="field">
                <label htmlFor="acct-limit">Credit limit</label>
                <input id="acct-limit" type="number" inputMode="decimal"
                       value={form.credit_limit} placeholder="leave empty for none"
                       onChange={(e) => setForm({ ...form, credit_limit: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="acct-terms">Pays within</label>
                <input id="acct-terms" type="number" value={form.terms_days}
                       onChange={(e) => setForm({ ...form, terms_days: e.target.value })} />
              </div>
            </div>
            {/* SAID ONCE, WHERE THE NUMBER IS TYPED. Somebody setting a limit
                is entitled to know what it will do, and finding out later
                that it does not stop anything is finding out the hard way. */}
            <p data-said className="hint">
              The limit is a warning, not a barrier. A counter that passes it
              is told, and the sale goes through — a refusal with the medicine
              already bagged is a refusal somebody works around. To stop an
              account being billed at all, close it.
            </p>
            <div className="form-row">
              <div className="field">
                <label htmlFor="acct-contact">Who to ask for payment</label>
                <input id="acct-contact" value={form.contact_name}
                       onChange={(e) => setForm({ ...form, contact_name: e.target.value })} />
              </div>
              <div className="field">
                <label htmlFor="acct-phone">Phone</label>
                <input id="acct-phone" value={form.contact_phone}
                       onChange={(e) => setForm({ ...form, contact_phone: e.target.value })} />
              </div>
            </div>
            <div className="field">
              <label htmlFor="acct-email">Email</label>
              <input id="acct-email" value={form.contact_email}
                     onChange={(e) => setForm({ ...form, contact_email: e.target.value })} />
            </div>
            <div className="field">
              <label htmlFor="acct-notes">Notes</label>
              <textarea id="acct-notes" rows={2} value={form.notes}
                        onChange={(e) => setForm({ ...form, notes: e.target.value })} />
            </div>
            <div className="modal-actions">
              <button className="btn secondary" onClick={() => setOpening(false)}>
                Cancel
              </button>
              <BusyButton onClick={save} disabled={!form.name.trim()}>
                {editing ? "Save" : "Open it"}
              </BusyButton>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
