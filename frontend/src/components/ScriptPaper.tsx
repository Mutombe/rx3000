/** The paper behind one script, whoever paid for it.
 *
 *  WHY THIS EXISTS BESIDE `ClaimPaper`
 *
 *  Attaching the doctor's writing was reachable only through a claim.
 *  `ClaimPaper` is built on `claimId` and files through `ClaimDocumentLink`,
 *  so a prescription paid in cash, by card or on an account had nowhere to
 *  keep its own page — even though `script_documents.prescription_id` has
 *  pointed straight at the script since the first day and nothing read it
 *  back.
 *
 *  That is the wrong way round. A pharmacy keeps the page because an
 *  inspector may ask, because a dispute about what was handed over is settled
 *  by the doctor's writing and not by our typing, and because a cash patient
 *  claims it back themselves and comes to us for the paperwork eighteen
 *  months later. A claim is one reason to keep the page. It was being treated
 *  as the only one.
 *
 *  WHAT IS DELIBERATELY NOT HERE
 *
 *  Everything about a funder. No upload state, no switch messages, no "what
 *  they said", no sending. There is nobody to send it to: this is the
 *  pharmacy's own file. A script that also raised a claim still has
 *  `ClaimPaper` for that side, and both readings are true — this says what is
 *  on file for the script, that says what the funder would be sent.
 *
 *  It borrows `ClaimPaper`'s own classes rather than bringing a second set of
 *  styles for the same dialog in a different hat.
 */
import { useCallback, useEffect, useState } from "react";
import { CaretRight, FileArrowUp, LinkSimple, Paperclip, Prohibit }
  from "@phosphor-icons/react";

import { api, errorText, fmtDateTime } from "../api";
import BusyButton from "./BusyButton";
import FileDrop from "./FileDrop";
import InfoHint from "./InfoHint";
import ModalClose from "./ModalClose";
import { PaperFileRow } from "./PaperFile";
import Person from "./Person";
import Select from "./Select";
import { Block } from "./Skeleton";
import { useToast } from "./Toast";

/** What a pharmacy is actually handed. Free text on the server for the same
 *  reason the compliance kinds are: somebody will be given something nobody
 *  anticipated and should not wait for a release to file it. */
const KINDS: [string, string][] = [
  ["prescription", "The doctor's prescription"],
  ["authorisation", "An authorisation"],
  ["identity", "Identity or a card"],
  ["other", "Something else"],
];

/** Past this many on the patient's shelf, the question stops being "what is
 *  there" and becomes "is the one from March there". Same figure as
 *  `ClaimPaper`, because it is the same list in the same box. */
const SEARCHABLE_AT = 6;
const SHOWN_UNSCROLLED = 3;

type Filed = {
  id: number;
  kind: string;
  kind_said?: string;
  file_name: string;
  mime_type?: string;
  bytes?: number;
  note?: string;
  at?: string;
  by?: string;
  prescription_id?: number | null;
};

export type ScriptFacts = {
  prescriptionId: number;
  /** Both optional, and both usually left out. The dialog's own request
   *  carries the script number and the patient, so a caller that only has an
   *  id does not have to go and find them - and cannot pass the wrong ones.
   *  Given, they are drawn while the request is in flight so the header does
   *  not appear a beat after the dialog. */
  rxNumber?: string;
  patient?: string;
};

/** Put one file against one script, with nothing on screen.
 *
 *  The same reasoning as `fileItAgainstTheClaim`: attaching paper to a script
 *  that has none is choose the file, send it. Everything else the dialog
 *  offers is about a script that already has paper, so the one-press path
 *  does not make anybody open a dialog to use it.
 */
export async function fileItAgainstTheScript(
  prescriptionId: number, file: File, kind = "prescription", note = "",
): Promise<{ document?: { id: number } }> {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", kind);
  form.append("note", note);
  // The script is all this sends. The server reads the patient off it rather
  // than trusting a screen to agree with it.
  form.append("prescription_id", String(prescriptionId));
  return api.post("/api/claiming/documents", form);
}

/** How many pages are on a script, for a button that says so. */
export async function paperOnTheScript(prescriptionId: number): Promise<number> {
  const said = await api.get<{ documents: unknown[] }>(
    `/api/claiming/prescriptions/${prescriptionId}/documents`);
  return said.documents.length;
}

export default function ScriptPaper({ script, onClose, onChanged }: {
  script: ScriptFacts;
  onClose: () => void;
  /** Told after anything is filed or taken off, so the screen behind can
   *  redraw its own count rather than go stale under it. */
  onChanged?: () => void;
}) {
  const toast = useToast();
  const [on, setOn] = useState<Filed[] | null>(null);
  const [whose, setWhose] = useState<{ rx: string; patient: string }>({
    rx: script.rxNumber || "", patient: script.patient || "" });
  const [spare, setSpare] = useState<Filed[]>([]);
  const [failed, setFailed] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [kind, setKind] = useState("prescription");
  const [note, setNote] = useState("");
  /** Bumped to give `FileDrop` a fresh one after a successful upload, so the
   *  last file's name is not still sitting in it looking unsent. */
  const [slot, setSlot] = useState(0);
  const [spareOpen, setSpareOpen] = useState(false);
  const [hunt, setHunt] = useState("");

  const load = useCallback(() => {
    setFailed("");
    api.get<{ documents: Filed[]; on_file: Filed[];
              rx_number?: string; patient?: string }>(
      `/api/claiming/prescriptions/${script.prescriptionId}/documents`)
      .then((said) => {
        setOn(said.documents);
        setSpare(said.on_file || []);
        setWhose((was) => ({ rx: said.rx_number || was.rx,
                             patient: said.patient || was.patient }));
      })
      .catch((e) => {
        setOn([]);
        setFailed(errorText(e, "What is on file could not be read."));
      });
  }, [script.prescriptionId]);

  useEffect(load, [load]);

  function changed() {
    load();
    onChanged?.();
  }

  async function upload() {
    if (!file) return;
    try {
      await fileItAgainstTheScript(script.prescriptionId, file, kind, note);
      toast.ok(`${file.name} is on file against this script.`);
      setFile(null); setNote(""); setSlot((n) => n + 1);
      changed();
    } catch (e) {
      toast.error(errorText(e, "That file could not be kept."));
    }
  }

  async function attach(id: number) {
    try {
      await api.post(
        `/api/claiming/prescriptions/${script.prescriptionId}/documents/${id}`,
        {});
      toast.ok("Filed against this script.");
      changed();
    } catch (e) {
      toast.error(errorText(e, "That page could not be filed here."));
    }
  }

  async function detach(id: number, name: string) {
    try {
      await api.post(`/api/claiming/documents/${id}/off-script`, {});
      // SAID PLAINLY, BECAUSE IT IS NOT A DELETE. A dispenser who has just
      // taken a page off the wrong script needs to know the page still
      // exists, or they photograph it again.
      toast.ok(`${name} is off this script and still on the patient's file.`);
      changed();
    } catch (e) {
      toast.error(errorText(e, "That page could not be taken off."));
    }
  }

  const found = hunt.trim()
    ? spare.filter((d) => `${d.file_name} ${d.kind_said || d.kind}`
        .toLowerCase().includes(hunt.trim().toLowerCase()))
    : spare;

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide cp-modal"
           role="dialog" aria-modal="true"
           aria-label={`Paper on script ${whose.rx
                        || script.prescriptionId}`}
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2 className="cp-head">
          <span className="cp-eyebrow">
            <Paperclip size={13} weight="bold" /> The paper behind this script
          </span>
          <span className="cp-no">
            {whose.rx || `Script ${script.prescriptionId}`}
          </span>
          <span className="cp-head-who">
            <Person name={whose.patient}
                    absent="No patient on the script" />
          </span>
          {/* SAID ON THE DIALOG, NOT BEHIND THE ICON.
              The house rule is that a standing explanation goes behind an
              info icon, and the one under "Add the paper" still does. This
              is not that. Opened from the dispensing history, this dialog is
              one row away from the IDENTICAL dialog for a claim, where
              filing a page means the funder can be sent it - and the two
              look the same, open the same way and take the same file. Six
              words saying which of the two somebody is in is not furniture;
              it is the only thing on screen that distinguishes them, and
              without it the obvious reading of filing a page here is that
              it has gone somewhere. It has not. There is nobody to send it
              to. */}
          <span className="cp-head-only">
            Kept on file here. Nothing is sent to a funder.
          </span>
        </h2>

        {failed && <div className="alert error">{failed}</div>}

        <div className="cp-grid">
          <section className="cp-side">
            <h4>Add the paper
              <InfoHint>
                Kept here whoever paid. A cash patient claiming it back comes
                for this page, and so does anybody asking what was dispensed.
              </InfoHint>
            </h4>
            <FileDrop
              key={slot}
              raw
              accept=""
              label="photograph or scan"
              hint="A photograph, a scan, a PDF — anything at all is kept."
              maxMb={16}
              onFile={(_text, _name, chosen) => setFile(chosen || null)}
            />
            <label className="field">
              <span>What it is</span>
              <Select value={kind} onChange={setKind} ariaLabel="What it is"
                      options={KINDS.map(([v, l]) => ({ value: v, label: l }))} />
            </label>
            <label className="field">
              <span>A note, if it needs one</span>
              <input value={note} maxLength={300}
                     onChange={(e) => setNote(e.target.value)}
                     placeholder="Page 2 of 2, or who handed it in" />
            </label>
            <BusyButton className="btn primary" icon={FileArrowUp}
                        onClick={upload} busyLabel="Uploading…"
                        disabled={!file}>
              File it against this script
            </BusyButton>

            {/* SHUT, AND IT SAYS HOW MANY. A patient on a chronic repeat
                accumulates a page a month, and drawn open it pushes the thing
                the dialog is for off the bottom of a modal that does not
                grow. */}
            {spare.length > 0 && (
              <div className="cp-spare">
                <button type="button" className="cp-spare-head"
                        aria-expanded={spareOpen}
                        onClick={() => setSpareOpen((was) => !was)}>
                  <CaretRight size={13} weight="bold"
                              className={spareOpen ? "cp-caret open" : "cp-caret"} />
                  <span>Already on file for this patient</span>
                  <span className="cp-count">{spare.length}</span>
                </button>

                {spareOpen && (
                  <>
                    {spare.length > SEARCHABLE_AT && (
                      <input className="cp-spare-find" value={hunt}
                             onChange={(e) => setHunt(e.target.value)}
                             aria-label="Search what is on file"
                             placeholder="Search by name or what it is" />
                    )}
                    {found.length === 0 ? (
                      <p className="muted small">
                        Nothing on file matches “{hunt.trim()}”.
                      </p>
                    ) : (
                      <ul className="cp-list cp-spare-list">
                        {found.map((d) => (
                          <li key={d.id}>
                            <PaperFileRow file={d} />
                            <div className="muted small">
                              {d.kind_said || d.kind}
                              {d.at ? ` · ${fmtDateTime(d.at)}` : ""}
                            </div>
                            <BusyButton className="btn small ghost"
                                        icon={LinkSimple}
                                        onClick={() => attach(d.id)}>
                              File it against this script
                            </BusyButton>
                          </li>
                        ))}
                      </ul>
                    )}
                    {found.length > SHOWN_UNSCROLLED && (
                      <p className="muted small">
                        {found.length} pages — the list scrolls.
                      </p>
                    )}
                  </>
                )}
              </div>
            )}
          </section>

          <section className="cp-main">
            <h4>On this script{on ? ` · ${on.length}` : ""}</h4>
            {on === null ? (
              <Block h="4rem" />
            ) : on.length === 0 ? (
              <div className="empty">
                <p>
                  No page is on file against this script yet. Photograph the
                  prescription while it is still in your hand.
                </p>
              </div>
            ) : (
              <ul className="cp-list">
                {on.map((d) => (
                  <li key={d.id}>
                    <PaperFileRow file={d} />
                    <div className="muted small">
                      {d.kind_said || d.kind}
                      {d.at ? ` · ${fmtDateTime(d.at)}` : ""}
                      {d.by ? ` · ${d.by}` : ""}
                    </div>
                    {d.note && <div className="muted small">{d.note}</div>}
                    {/* OFF, NOT DELETED, and the word says so. */}
                    <BusyButton className="btn small ghost"
                                icon={Prohibit}
                                busyLabel="Taking it off…"
                                onClick={() => detach(d.id, d.file_name)}>
                      Take it off this script
                    </BusyButton>
                  </li>
                ))}
              </ul>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
