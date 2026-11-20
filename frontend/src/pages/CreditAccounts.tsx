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
import { Buildings, Plus, Prohibit, ArrowCounterClockwise } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import PageHead from "../components/PageHead";
import ModalClose from "../components/ModalClose";
import BusyButton from "../components/BusyButton";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useConfirm } from "../components/Confirm";
import { EmptyRow } from "../components/Empty";
import Th from "../components/Th";
import { CreditAccount } from "../hooks/useAccountSearch";

interface Answer {
  items: CreditAccount[];
  total_owed: number;
  over_limit: number;
}

const BLANK = {
  name: "",
  credit_limit: "",
  terms_days: "30",
  contact_name: "",
  contact_phone: "",
  contact_email: "",
  address: "",
  notes: "",
};

export default function CreditAccounts() {
  const [answer, setAnswer] = useState<Answer | null>(null);
  /** The read failed, which is not the same as there being no accounts.
   *  A page that draws an empty table after a failed request tells a
   *  manager this pharmacy bills nobody, and somebody acts on that. */
  const [failed, setFailed] = useState(false);
  const [showClosed, setShowClosed] = useState(false);
  const [opening, setOpening] = useState(false);
  const [editing, setEditing] = useState<CreditAccount | null>(null);
  const [form, setForm] = useState(BLANK);
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(() => {
    api.get<Answer>(`/api/accounts?include_closed=${showClosed ? 1 : 0}`)
      .then((found) => { setAnswer(found); setFailed(false); })
      .catch(() => { setAnswer(null); setFailed(true); });
  }, [showClosed]);

  useEffect(() => { load(); }, [load]);

  function openForm(account: CreditAccount | null) {
    setEditing(account);
    setForm(account ? {
      name: account.name,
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
                    <b>{a.name}</b>
                    <div className="muted small mono">{a.account_number}</div>
                    {a.holder && (
                      <div className="muted small">Held by {a.holder}</div>
                    )}
                    {!a.usable && <span className="badge muted">Closed</span>}
                  </td>
                  <td className="num">
                    {a.balance > 0 ? <b>{money(a.balance)}</b> : "nothing"}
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
