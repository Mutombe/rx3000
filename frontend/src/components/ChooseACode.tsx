/** Setting a till code where somebody finds out they have not got one.
 *
 *  Not a settings screen wedged into a dialog: it is the only way the moment
 *  works. A pharmacist walks to a cashier's till to approve an override, the
 *  prompt asks for their code, and they have never set one. Without this their
 *  route is to log the cashier out, sign in, find settings, set a code, sign
 *  out, sign the cashier back in — and by then the transaction is gone and the
 *  patient has been standing at a counter watching it happen. So the thing they
 *  are missing is made here, and whatever they were doing is still open behind
 *  it with everything they had typed.
 *
 *  ONE MAKER, TWO PROMPTS. This lived inside the step-up dialog and the till
 *  lock had nothing, so a person the lock refused for having no code was told
 *  "No PIN is set for that person yet" and left with it. Two makers would have
 *  been two sets of rules about what a code may be, and the one on the lock
 *  would have been the newer and thinner of them. It is one component, and the
 *  rules are the server's either way.
 *
 *  THEIR OWN PASSWORD, ALWAYS. A code somebody else chose attributes an action
 *  to the wrong person, which is the only thing a code is for. That holds for a
 *  colleague setting one at a locked till exactly as it holds at a step-up
 *  prompt, so the password is asked for here rather than left to the caller.
 */
import { useState } from "react";
import { ArrowLeft, Key, Warning } from "@phosphor-icons/react";
import { api } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import PinInput from "./PinInput";
import InfoHint from "./InfoHint";

/** Kept beside the dialog that reads it, so "is the code finished" is one fact
 *  rather than a 4 typed in several files that can drift apart. */
export const PIN_LENGTH = 4;

export default function ChooseACode({
  who, comingBackTo, onMade, onBack,
}: {
  /** Whose code, to begin with. Editable, because the person standing at the
   *  till may not be whoever is signed into it. */
  who: string;
  /** What they were doing, named so the dialog can promise they go back to it. */
  comingBackTo: string;
  /** The code exists. The name is whatever the server called them. */
  onMade: (said: { full_name?: string; username?: string }, typed: string) => void;
  onBack: () => void;
}) {
  const [makeAs, setMakeAs] = useState(who);
  const [password, setPassword] = useState("");
  const [newPin, setNewPin] = useState("");
  const [againPin, setAgainPin] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const matched = newPin.length === PIN_LENGTH && againPin.length === PIN_LENGTH;

  async function make(e?: React.FormEvent) {
    e?.preventDefault();
    if (busy) return;
    if (newPin.length !== PIN_LENGTH || againPin.length !== PIN_LENGTH) return;
    if (newPin !== againPin) {
      // Said before the server is asked. A mismatch is not a refusal and should
      // not read like one.
      setError("Those two codes are not the same.");
      setAgainPin("");
      return;
    }
    setBusy(true);
    setError("");
    try {
      const said = await api.post<{ full_name?: string; username?: string }>(
        "/api/auth/pin", { pin: newPin, password, username: makeAs.trim() });
      onMade(said ?? {}, makeAs.trim());
    } catch (err: any) {
      setError(err.message);
      setNewPin("");
      setAgainPin("");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="modal-backdrop" onClick={(e) => e.stopPropagation()}>
      <form className="modal su-make" onClick={(e) => e.stopPropagation()}
            onSubmit={make}>
        <ModalClose onClose={onBack} label="Go back to {comingBackTo}" />
        <h2><Key size={18} weight="fill" /> Choose a code
          <InfoHint>
            Four digits, typed instead of a password when something needs
            approving. It signs one action; it never signs anybody in, so it
            cannot open a session anywhere.
          </InfoHint>
          <InfoHint>
            Not 1234, 0000, or four of the same digit. Those are the first
            three anybody tries. Five wrong attempts locks it for ten minutes.
          </InfoHint>
        </h2>
        <p className="muted small">
          You will come straight back to {comingBackTo}, with everything still
          filled in.
        </p>

        {error && (
          <div className="alert error su-error" role="alert">
            <Warning size={16} weight="fill" />
            <span>{error}</span>
          </div>
        )}

        <label htmlFor="su-make-who">
          Whose code
          <input id="su-make-who" value={makeAs} autoComplete="off" autoFocus={!makeAs}
                 onChange={(e) => setMakeAs(e.target.value)} />
        </label>
        <label htmlFor="su-make-pass">
          {/* Their own password. See the note at the top of this file. */}
          Their password
          <input id="su-make-pass" type="password" value={password} autoComplete="off"
                 autoFocus={!!makeAs}
                 onChange={(e) => setPassword(e.target.value)} />
        </label>

        <div className="su-pin">
          <span className="su-pin-label">New code</span>
          <PinInput length={PIN_LENGTH} value={newPin} disabled={busy}
                    onChange={(v) => { setNewPin(v); setError(""); }} />
        </div>
        <div className="su-pin">
          <span className="su-pin-label">Again</span>
          <PinInput length={PIN_LENGTH} value={againPin} disabled={busy}
                    invalid={matched && newPin !== againPin}
                    onChange={(v) => { setAgainPin(v); setError(""); }} />
        </div>


        <div className="modal-actions">
          <button type="button" className="btn ghost" onClick={onBack}>
            <ArrowLeft size={14} weight="bold" /> Back
          </button>
          {/* NOT `type="submit"` WITH AN `onClick`. The form's `onSubmit` is
              already `make`, and `BusyButton` does not preventDefault - so one
              press ran `make` AND submitted the form, calling it twice. The
              same shape broke the price dialog outright, where the second call
              met the first's authorisation and came back "already used". Here
              `make`'s own busy flag usually caught it, which is a race, not a
              defence. The form still handles Enter. */}
          <BusyButton className="btn primary" busyLabel="Setting it…"
                      disabled={!matched || !password || !makeAs.trim()}
                      onClick={make}>
            Set the code
          </BusyButton>
        </div>
      </form>
    </div>
  );
}
