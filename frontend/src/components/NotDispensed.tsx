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

interface Line {
  dispensing_id: number;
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
            <p>
              <b>{plan.sale_number}</b> is withdrawn, and{" "}
              <b>{money(plan.patient_owes)}</b> stops being owed at the till.
              {plan.scheme_pays > 0.005 && (
                <> The scheme's {money(plan.scheme_pays)} is cancelled with
                   it.</>
              )}
            </p>

            <ul className="plain-list">
              {plan.lines.map((l) => (
                <li key={l.dispensing_id}>
                  {l.quantity} × {l.product}
                  {l.schedule >= 5 && (
                    <span className="badge warn sm">Schedule {l.schedule}</span>
                  )}
                  <span className="muted small"> back on the shelf</span>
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
              <span>Why (optional)</span>
              <input value={reason} autoFocus
                     placeholder="The patient did not go through with it"
                     onChange={(e) => setReason(e.target.value)} />
            </label>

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
