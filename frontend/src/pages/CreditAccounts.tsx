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
import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Buildings, Plus, Prohibit,
  ArrowCounterClockwise, X } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { applyFilters, emptyFilters, EntityLink, FilterBar, FilterState,
  FilterToggle } from "../components/Filters";
import PageHead from "../components/PageHead";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useConfirm } from "../components/Confirm";
import { EmptyRow } from "../components/Empty";
import Th from "../components/Th";
import { CreditAccount } from "../hooks/useAccountSearch";
import { useClientPage } from "../hooks/useClientPage";
import Pagination from "../components/Pagination";
import { usePatientSearch } from "../hooks/usePatientSearch";
import { standing } from "../creditStanding";
import { useSession } from "../session";

interface Answer {
  items: CreditAccount[];
  /** Every open account there is, which is not always how many arrived. */
  total?: number;
  /** Whether the list in hand is the whole list. The server used to cap at
      300 against 416 accounts and say nothing, so a quarter of the book was
      not merely off the first page - it was not in the browser, and the
      search over it found nothing either. */
  showing_all?: boolean;
  total_owed: number;
  over_limit: number;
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
  /* ONE ACCOUNT HAS ITS OWN PAGE NOW, at `/credit-accounts/:id`, which is
     `CreditAccountDetail`. This screen is the list and nothing more.

     It used to be both: the same component drew the table and, keyed on an
     id in the address, opened that account's statement as a dialog over it.
     That suited a glance at a balance and suited nothing else, and it could
     not hold what was asked for next - the account's whole credit history,
     which is a timeline of two years of bills and is not a thing to read in
     a box over a table. */
  const [answer, setAnswer] = useState<Answer | null>(null);
  /** The read failed, which is not the same as there being no accounts.
   *  A page that draws an empty table after a failed request tells a
   *  manager this pharmacy bills nobody, and somebody acts on that. */
  const [failed, setFailed] = useState(false);
  const [showClosed, setShowClosed] = useState(false);
  const [filters, setFilters] = useState<FilterState>(emptyFilters);
  const [opening, setOpening] = useState(false);
  const [editing, setEditing] = useState<CreditAccount | null>(null);
  const [form, setForm] = useState(BLANK);
  /** Who holds the account, while the form is open. Its own search so it
   *  cannot be confused with the list's filter box. */
  const holderSearch = usePatientSearch();
  const session = useSession();
  /** WHO MAY DECIDE THE PHARMACY CARRIES SOMEBODY'S DEBT. The server has
   *  always refused anybody else - `account.open` guards open, edit, close
   *  and reopen - but until this screen was opened to till operators nobody
   *  without it could see the buttons, so nothing had to hide them. Now a
   *  cashier reaches this page, and a button that exists only to produce a
   *  403 is worse than no button. */
  const mayOpen = session.can("account.open");
  const [params, setParams] = useSearchParams();
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(() => {
    api.get<Answer>(`/api/accounts?include_closed=${showClosed ? 1 : 0}`)
      .then((found) => { setAnswer(found); setFailed(false); })
      .catch(() => { setAnswer(null); setFailed(true); });
  }, [showClosed]);

  useEffect(() => { load(); }, [load]);

  /* THE FORM, OPENED BY ADDRESS. `/credit-accounts?edit=41` is how the
     account's own page sends somebody back here to correct it: the long
     form lives on this screen and duplicating thirty fields on the detail
     page would be two forms to keep in step. The parameter is dropped as
     soon as it is acted on, so a reload does not reopen it. */
  useEffect(() => {
    const asked = params.get("edit");
    if (!asked) return;
    const row = (answer?.items ?? []).find((a) => String(a.id) === asked);
    if (!row) return;
    openForm(row);
    setParams((next) => { next.delete("edit"); return next; },
              { replace: true });
  }, [params, answer]);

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

  const all = answer?.items ?? [];

  /* SEARCH AND FILTER, ASKED FOR FROM THE COUNTER: "the creditor accounts
     page should have filters and seach functionality". Ninety-nine accounts
     were one unordered table with a single tick box over it, and the
     question somebody actually arrives with is never "show me all of them" -
     it is "what does Parirenyatwa owe" or "who is past their terms".

     NARROWED HERE RATHER THAN AT THE SERVER. The whole list is already in
     hand, with every balance on it, so a round trip per keystroke would buy
     nothing and cost the typing. The server's own `q` stays for the till's
     account picker, which has a different job.

     The standing is computed by `standing()`, the same function that colours
     the column, so a row can never be filtered as late and drawn as within
     terms. */
  const rows = useMemo(() => applyFilters(all, filters, {
    search: (a) => [a.name, a.account_number, a.holder, a.contact_name,
                    a.contact_phone, a.contact_email, a.address],
    dims: {
      standing: (a) => standing(a).tone === "idle" ? "clear"
        : a.over_limit ? "over"
        : a.past_terms ? "late" : "owing",
      open: (a) => a.usable ? "open" : "closed",
    },
  }), [all, filters]);

  /* PAGED, because this screen drew every account it had into the page.
     The debtor list is one payload on purpose — an account's standing is
     worked out from its whole balance against its terms, and the figures in
     the head above are over all of them — so the data stays whole and only
     the render is bounded. 25 a page, the product's own default. */
  const page = useClientPage(rows, 25);

  return (
    <div className="page">
      <PageHead
        title="Debtor Accounts"
        sub="Who this pharmacy bills rather than charges at the counter."
        count={<><Figure ready={!!answer} w="8ch">
          {answer && (answer.total_owed > 0
            ? money(answer.total_owed) : "Nothing")}
        </Figure>{" "}owed in all</>}
        take={mayOpen ? (
          <button className="btn" onClick={() => openForm(null)}>
            <Plus size={14} weight="bold" /> Open an account
          </button>
        ) : undefined}
      />

      {failed && (
        <div className="alert error">
          The accounts could not be read, so this page is not saying there are
          none. Try again before telling anybody they have no account.
        </div>
      )}

      <div className="card">
        {/* THE CLOSED ONES COME FROM THE SERVER AND THE REST DO NOT, which
            is why "Show closed" is a toggle beside the filters rather than
            one of them: a closed account is not in the answer at all until
            it is asked for, so filtering for it client-side would quietly
            find none. It is handed to the bar as an `extras` so that Clear
            tells the truth about it. */}
        <div className="dt-filters">
          <FilterBar
            value={filters} onChange={setFilters}
            placeholder="Search by name, number, contact…"
            extras={{ active: showClosed, clear: () => setShowClosed(false) }}
            dimensions={[
              { key: "standing", label: "Standing",
                options: [["over", "Over the limit"],
                          ["late", "Past their terms"],
                          ["owing", "Owing, within terms"],
                          ["clear", "Nothing owed"]] },
            ]}
          >
            <FilterToggle checked={showClosed} onChange={setShowClosed}
                          hint="Accounts nothing further can be charged to. What is owed on them is still owed.">
              Closed ones too
            </FilterToggle>
          </FilterBar>
          <span className="muted dt-count">
            {rows.length === all.length
              ? `${all.length} account${all.length === 1 ? "" : "s"}`
              : `${rows.length} of ${all.length}`}
          </span>
        </div>

        {!answer && !failed ? <TableSkeleton rows={4} cols={5} /> : (
          <table className="dt">
            <thead>
              <tr>
                <Th>Account</Th>
                <Th align="right">Owed</Th>
                <Th align="right">Limit</Th>
                <Th>Terms</Th>
                <Th>Contact</Th>
                {/* `actions`, AND THE COLUMN HAD NO WIDTH WITHOUT IT.
                    `table-layout: fixed` sizes a column from the header row
                    alone, so the whole `--actions-w` ladder lands on
                    `th.actions` - and this header was six unclassed cells.
                    The table was declaring 19rem for its buttons and nothing
                    was reading it: measured at 1500px, all six columns came
                    out at exactly 226px, the equal share, and Close hung
                    32px past the edge of its cell. */}
                <Th align="right" className="actions">{""}</Th>
              </tr>
            </thead>
            <tbody>
              {/* TWO DIFFERENT ANSWERS, SAID DIFFERENTLY. "No accounts yet"
                  under a filter that has excluded all ninety-nine of them is
                  a lie about the pharmacy, and the reader acts on it. */}
              {rows.length === 0 && !failed && all.length > 0 && (
                <EmptyRow cols={6} title="None match this">
                  {all.length} account{all.length === 1 ? " is" : "s are"} on
                  file. Clear the search or the standing to see them.
                </EmptyRow>
              )}
              {rows.length === 0 && !failed && all.length === 0 && (
                <EmptyRow cols={6} title="No accounts yet">
                  Open one for a hospital or a customer who settles monthly,
                  and their bills can go to it instead of being collected at
                  the till.
                </EmptyRow>
              )}
              {page.items.map((a) => (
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
                  {/* THE AMOUNT AND ITS AGE, WITH AIR BETWEEN THEM.
                      Asked for from the counter: "in the creditors table
                      there should be a space between the amount and the age
                      [$35.50 - 120 days old]". They were a figure and a
                      block directly under it with no gap at all, so a
                      right-aligned cell read as one run of characters -
                      $35.50120 days old - and the dot that is meant to carry
                      the colour for the one man in twelve who cannot see it
                      sat jammed against the digits above.
                      One row now, with a gap, wrapping to two on a narrow
                      column rather than overflowing. */}
                  <td className="num">
                    <span className="ca-owed">
                      {a.balance > 0 ? <b>{money(a.balance)}</b> : "nothing"}
                      {/* The figure says how much; this says what KIND of
                          money it is, which is what somebody scanning the
                          column is actually looking for. */}
                      <span className={`state ${standing(a).tone}`}>
                        {standing(a).says}
                      </span>
                    </span>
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
                    {/* IT GOES TO THE ACCOUNT'S OWN PAGE, which is where the
                        statement, the ageing and the credit history now are.
                        A link rather than a button, so it can be opened in
                        another tab while this list is kept. */}
                    <Link className="btn small secondary"
                          to={`/credit-accounts/${a.id}`}>Open</Link>
                    {mayOpen && (
                      <button className="btn small secondary"
                              onClick={() => openForm(a)}>Edit</button>
                    )}
                    {mayOpen && (a.usable ? (
                      <button className="btn small ghost" onClick={() => close(a)}>
                        <Prohibit size={13} /> Close
                      </button>
                    ) : (
                      <button className="btn small ghost" onClick={() => reopen(a)}>
                        <ArrowCounterClockwise size={13} /> Reopen
                      </button>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <Pagination meta={page.meta} noun="account" onPage={page.setPage} />
        {/* SAID, NOT HIDDEN. The list the screen searches and pages is
            whatever the server sent, so a cap that bites does not merely
            shorten the last page - it removes accounts from the browser
            entirely and the search finds nothing. It used to cap at 300
            against 416 and say nothing at all. If it ever bites again it
            says so, in words, with the figure. */}
        {answer && answer.showing_all === false && (
          <p className="ca-capped">
            This is the first {all.length.toLocaleString()} accounts of{" "}
            {(answer.total ?? all.length).toLocaleString()}. The rest are not
            on this screen and searching will not find them. Tell somebody:
            the list needs raising.
          </p>
        )}
      </div>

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
              <input data-caps id="acct-name" value={form.name}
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
