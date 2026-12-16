/** The patient did not go through with it.
 *
 *  WHY A DIALOG AND NOT A BUTTON
 *
 *  This removes rows. The dispensing goes, the bill is withdrawn, the claim is
 *  cancelled and the stock comes back — four things at once, and three of them
 *  are awkward to undo. So the server is asked what would happen, the answer
 *  is read, and only then is anything written. Every figure shown here is the
 *  sale's own; nothing in this file works one out.
 *
 *  WHAT IT ASKS FOR, AND WHAT IT DOES NOT
 *
 *  A reason, because a script that is dispensed and un-dispensed twice in a
 *  week is a thing a manager needs to see the reason for, and a blank is not
 *  one. It is not required — a dispenser with a queue should not be held at a
 *  text box — and the trail says "The patient did not go through with it."
 *  where nobody typed anything, which is true and is the common case.
 *
 *  And one decision that genuinely cannot be worked out: whether the script
 *  dies with the bag. A patient who refused today's price may be back on
 *  Friday with the money, or may never come back at all, and nothing in the
 *  system knows which. It defaults to cancelling, because that is what the
 *  pharmacy asked for and what the refusal usually means.
 */
import { useEffect, useState } from "react";
import { Prohibit, Warning } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import ModalClose from "./ModalClose";
import { WITHDRAWN_REASONS } from "../reversal";

interface Line {
  dispensing_id: number;
  /** Every handover of this medicine on the bag. The server groups the list
   *  by medicine - a bag with two handovers of one drug drew the same
   *  sentence twice, and both of them answered "what am I putting back"
   *  wrongly: it is the total, once. See `non_dispense._by_medicine`. */
  dispensing_ids?: number[];
  product: string;
  quantity: number;
  schedule: number;
}

interface Plan {
  sale_id: number;
  sale_number: string;
  sale_total: number;
  patient_owes: number;
  scheme_pays: number;
  claim_id: number | null;
  claim_status: string;
  funder_holds_it: boolean;
  lines: Line[];
  scripts: { id: number; rx_number: string }[];
}

interface Props {
  /** Any dispensing on the bag. The whole bag is what comes back. */
  dispensingId: number;
  onClose: () => void;
  /** The list reloads; the row is gone. The sale is named because the work
   *  chip in the corner may still be offering to take this very bag back, and
   *  the caller would otherwise have to work out which sale it was. */
  onDone: (said: string, saleId: number) => void;
}

export default function NotDispensed({ dispensingId, onClose, onDone }: Props) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [refused, setRefused] = useState("");
  const [reason, setReason] = useState("");
  const [killScript, setKillScript] = useState(true);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let live = true;
    api.get<Plan>(`/api/dispensing/${dispensingId}/not-dispensed`)
      .then((d) => { if (live) setPlan(d); })
      .catch((e: any) => { if (live) setRefused(errorText(e)); });
    return () => { live = false; };
  }, [dispensingId]);

  async function go() {
    setBusy(true);
    try {
      const res = await api.post<{ said: string }>(
        `/api/dispensing/${dispensingId}/not-dispensed`,
        { reason, cancel_script: killScript });
      onDone(res.said, plan?.sale_id ?? 0);
    } catch (e: any) {
      setRefused(errorText(e));
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-label="Not dispensed"
         onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <form className="modal modal-narrow"
            onSubmit={(e) => { e.preventDefault(); if (plan && !busy) void go(); }}>
        <ModalClose onClose={onClose} />
        <h2><Prohibit size={18} /> Not dispensed</h2>

        {!plan && !refused && <p className="muted">Reading the bag…</p>}

        {/* A REFUSAL IS THE WHOLE ANSWER. The server's sentence says which
            route to use instead, so nothing is added to it here. */}
        {refused && <p className="alert error">{refused}</p>}

        {plan && (
          <>
            {/* WHAT IT COSTS, AS FIGURES RATHER THAN INSIDE A SENTENCE.
                The money was buried in prose - "INV261200648 is withdrawn,
                and $54.00 stops being owed at the till" - so the two numbers
                that decide whether somebody presses the button had to be
                read out of a paragraph. They are a pair of labelled figures
                now, which is how every other total in this product is drawn
                and why this dialog did not look like the rest of it. */}
            <dl className="nd-figures">
              <div>
                <dt>Withdrawing</dt>
                <dd className="mono">{plan.sale_number}</dd>
              </div>
              <div>
                <dt>Stops being owed</dt>
                <dd>{money(plan.patient_owes)}</dd>
              </div>
              {plan.scheme_pays > 0.005 && (
                <div>
                  <dt>Cancelled with it</dt>
                  <dd>{money(plan.scheme_pays)}
                    <span className="muted small"> the scheme's share</span>
                  </dd>
                </div>
              )}
            </dl>

            {/* BACK ON THE SHELF, SAID ONCE AT THE TOP INSTEAD OF ON EVERY
                ROW. Five lines each ending in the same three words is five
                readings of one fact; the heading carries it and the rows
                carry what differs. */}
            <p className="nd-heading">Back on the shelf</p>
            <ul className="nd-shelf">
              {plan.lines.map((l) => (
                <li key={l.dispensing_id}>
                  <span className="nd-qty">{l.quantity}</span>
                  <span className="nd-med">{l.product}</span>
                  {l.schedule >= 5 && (
                    <span className="badge warn sm">S{l.schedule}</span>
                  )}
                  {/* Only where one medicine was handed over more than once,
                      because then the single figure above is a total and a
                      reader is entitled to know it. */}
                  {(l.dispensing_ids?.length ?? 1) > 1 && (
                    <span className="muted small">
                      {l.dispensing_ids!.length} handovers
                    </span>
                  )}
                </li>
              ))}
            </ul>

            {/* THE ONE THING THE FUNDER IS NOT TOLD. Saying it here, before
                the act, is the difference between a pharmacy that knows it
                has a claim to withdraw and one that finds out at
                reconciliation. */}
            {plan.funder_holds_it && (
              <p className="alert warn">
                <Warning size={14} /> The funder is holding this claim and is
                not told by this. Reverse it from the claim's own screen as
                well, or it will come back at reconciliation.
              </p>
            )}

            <label className="field">
              <span>Why</span>
              <input value={reason} autoFocus
                     placeholder="The patient did not go through with it"
                     onChange={(e) => setReason(e.target.value)} />
            </label>
            {/* ONE TAP, THE WAY THE REVERSAL ASKS. Asked for: "it should have
                fast selectors like the claim reverse modal so that a user can
                just select and withdraw". The same `cf-suggest` chips the
                confirm dialog draws, so the two reason boxes in this product
                behave identically - they FILL the field and hand the cursor
                back, because the chip is the common half of the answer and
                anything after it is the half that matters.

                OUTSIDE the label, deliberately: a button inside one takes the
                label's click as well as its own, so every chip fires twice
                and the second fire moves the caret. */}
            <div className="cf-suggests">
              {WITHDRAWN_REASONS.map((s) => (
                <button type="button" key={s}
                        className={`cf-suggest${
                          reason.trim().toLowerCase() === s.toLowerCase()
                            ? " on" : ""}`}
                        onClick={() => setReason(s)}>{s}</button>
              ))}
            </div>

            {/* THE ONE DECISION NOTHING CAN WORK OUT. Said as two outcomes
                rather than as a flag, because "cancel_script" means nothing
                to the person pressing it. */}
            <label className="check">
              <input type="checkbox" checked={killScript}
                     onChange={(e) => setKillScript(e.target.checked)} />
              <span>
                Cancel{" "}
                {plan.scripts.map((s) => s.rx_number).join(", ") || "the script"}{" "}
                as well
                <span className="muted small">
                  {killScript
                    ? " — it cannot be dispensed again without a new script."
                    : " — it goes back to not dispensed, ready for another go."}
                </span>
              </span>
            </label>

            <div className="modal-actions">
              <button type="button" className="btn secondary" onClick={onClose}>
                Leave it as it is
              </button>
              <button type="submit" className="btn danger" disabled={busy}>
                {busy ? "Withdrawing…" : `Withdraw ${plan.sale_number}`}
              </button>
            </div>
          </>
        )}

        {refused && !plan && (
          <div className="modal-actions">
            <button type="button" className="btn secondary" onClick={onClose}>
              Close
            </button>
          </div>
        )}
      </form>
    </div>
  );
}
