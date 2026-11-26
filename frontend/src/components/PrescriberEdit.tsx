/** The prescriber on a claim, opened and corrected where the claim is.
 *
 *  WHY THIS EXISTS
 *
 *  NH263 answer a claim whose prescriber they cannot place with NX0309 — "the
 *  prescriber's number on the claim is not one their register knows" — and a
 *  claim that carries a prescriber they cannot identify is adjudicated
 *  against nobody. The fix is one field on one row.
 *
 *  Until now reaching that row from the capture result meant remembering the
 *  doctor's name, leaving the console, finding them in the prescriber list and
 *  coming back to a claim that had been cleared off the screen in the
 *  meantime. So the record is editable from the claim it is wrong on, and the
 *  claim is sent again without going anywhere.
 *
 *  WHAT IT DOES NOT DO
 *
 *  It does not create a prescriber and it does not choose a different one.
 *  Both are real needs and both belong on the script rather than on the
 *  claim: changing WHO prescribed is a clinical fact about the prescription,
 *  and this dialog is for the case where the right prescriber has the wrong
 *  number written against them.
 */
import { useState } from "react";
import { FloppyDisk, X } from "@phosphor-icons/react";

import { api } from "../api";
import ModalClose from "./ModalClose";
import useOptimistic from "../hooks/useOptimistic";
import BusyButton from "./BusyButton";
import InfoHint from "./InfoHint";

export type Prescriber = {
  id: number;
  name: string;
  ahfoz_number: string;
  practice_number: string;
  phone: string;
};

export default function PrescriberEdit({ who, onClose, onSaved }: {
  who: Prescriber;
  onClose: () => void;
  onSaved: (next: Prescriber) => void;
}) {
  const [name, setName] = useState(who.name || "");
  const [ahfoz, setAhfoz] = useState(who.ahfoz_number || "");
  const [practice, setPractice] = useState(who.practice_number || "");
  const [phone, setPhone] = useState(who.phone || "");
  const [failed, setFailed] = useState("");
  const run = useOptimistic();

  function save() {
    setFailed("");
    if (!name.trim()) {
      setFailed("A prescriber needs a name.");
      return;
    }
    const next = {
      ...who, name: name.trim(), ahfoz_number: ahfoz.trim(),
      practice_number: practice.trim(), phone: phone.trim(),
    };
    // SHUT ON THE PRESS, and put the doctor's corrected name on the claim
    // behind it. A dispenser who has just typed an AHFoZ number off a script
    // is holding the script; the dialog has nothing left to tell them.
    run({
      shut: () => { onSaved(next); onClose(); },
      work: async () => {
        // THE PREFIX IS NOT OPTIONAL. `api` fetches BASE + path verbatim, so
        // a path without /api reaches the site rather than the server and
        // comes back 404 - which this dialog would have reported as "that
        // record no longer exists", sending somebody to look for a deleted
        // doctor. The same slip took out Send it again on the capture result.
        await api.put(`/api/doctors/${who.id}`, {
          name: next.name, ahfoz_number: next.ahfoz_number,
          practice_number: next.practice_number, phone: next.phone,
        });
      },
      // The screen behind now shows the corrected doctor, so a refusal has
      // to say the record was NOT changed, or the claim goes out against a
      // name this pharmacy believes it saved.
      failed: "That prescriber was not changed, and the claim still carries "
            + "what was on file before.",
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" role="dialog" aria-label="Correct the prescriber"
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>Correct the prescriber
          <InfoHint>
            What the funder adjudicates this claim against.
          </InfoHint>
          <InfoHint>
            The prescriber's own number, not the pharmacy's.
          </InfoHint>
        </h2>
        <div className="presc-fields">
          {/* THE NUMBER FIRST, because it is the one the funder refused and
              the only reason this dialog is open. The name is above it in
              every other list in the product; here it is the thing being
              identified rather than the thing being changed. */}
          <label className="field">
            <span>AHFoZ number</span>
            <input value={ahfoz} autoFocus
                   onChange={(e) => setAhfoz(e.target.value)}
                   placeholder="The number their register knows them by" />
          </label>
          <label className="field">
            <span>Name</span>
            <input data-caps value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label className="field">
            <span>Practice number</span>
            <input value={practice}
                   onChange={(e) => setPractice(e.target.value)} />
          </label>
          <label className="field">
            <span>Phone</span>
            <input value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          {failed && <p className="presc-failed">{failed}</p>}
        </div>
        <div className="modal-actions">
          <BusyButton className="btn primary" busyLabel="Saving…" onClick={save}>
            <FloppyDisk size={14} weight="bold" /> Save the prescriber
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
