/** The paper behind one claim, openable from wherever the claim is.
 *
 *  WHY THIS IS A COMPONENT AND NOT A SCREEN
 *
 *  All of this already worked. Uploading a photograph, filing it against a
 *  claim, sending it to the switch, taking it off again and keeping a record
 *  of who did — every part of it has been in the server and on one screen for
 *  a while. What it did not have was a door.
 *
 *  A pharmacy does not go looking for "the prescriptions screen". It is
 *  standing in front of a claim — the one the console just captured, the one
 *  the funder's message asked about, the one in the captured-claims history
 *  that is being queried — and the thing it wants to do is attach the page
 *  the doctor wrote on. So the dialog moved out of the screen it was born in
 *  and is opened from four places, and the screen is now one of them rather
 *  than the only one.
 *
 *  It fetches everything it needs from the claim's own id. The header facts
 *  are passed because the caller already has them on the row that was
 *  clicked, and are each optional: a caller that only knows the id draws a
 *  header that says so rather than an empty line.
 */
import { useCallback, useEffect, useState } from "react";
import { CaretRight, Check, FileArrowUp, LinkSimple, Paperclip, Warning }
  from "@phosphor-icons/react";

import { api, errorText, fmtDateTime } from "../api";
import ModalClose from "./ModalClose";
import TheirWords from "./TheirWords";
import BusyButton from "./BusyButton";
import FileDrop from "./FileDrop";
import { PaperFileRow, PaperThumb, usePaperFile } from "./PaperFile";
import Person from "./Person";
import Select from "./Select";
import { Block } from "./Skeleton";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";

export type PaperLink = {
  id: number;
  claim_id: number;
  claim_number: string;
  document_id: number;
  file_name: string;
  at: string;
  by: string;
  removed_at: string | null;
  removed_by: string;
  removed_reason: string;
  /** The upload row itself, so a document whose hour ran out can be
    *  offered again. Null where this claim never went to a switch. */
  upload_id: number | null;
  upload_state: string;
  upload_said: string;
  uploaded_at: string | null;
  /* Only on the history, where a row stands on its own and has to say who it
     is about without a claim beside it. */
  patient?: string;
  patient_id?: number | null;
  kind_said?: string;
};

export type PaperDocument = {
  id: number;
  kind: string;
  kind_said: string;
  file_name: string;
  mime_type: string;
  bytes: number;
  sha256: string;
  note: string;
  at: string;
  by: string;
  prescription_id: number | null;
  patient_id: number | null;
  cannot_send: string;
  links?: PaperLink[];
  link?: PaperLink;
};

/** What a document can be, in the words a dispenser would use.
 *
 *  The server's own list is `script_documents.KINDS`; this is the offer made
 *  on screen, and the two are kept in the same order on purpose.
 */
export const KINDS: [string, string][] = [
  ["prescription", "The doctor's prescription"],
  ["authorisation", "An authorisation from the funder"],
  ["identity", "The member's card or identity"],
  ["other", "Something else"],
];

/** What the switch has done with an upload, in words rather than its own. */
export const UPLOAD_WORDS: Record<string, string> = {
  uploaded: "The funder has it",
  waiting: "Queued, not sent yet",
  missed: "The hour ran out before it went",
  unsendable: "Cannot be sent in this format",
};

export function sizeOf(bytes: number): string {
  if (!bytes) return "size not recorded";
  if (bytes < 1024) return `${bytes} bytes`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / 1048576).toFixed(1)} MB`;
}

/** How much paper is on a claim, said rather than counted at the reader.
 *
 *  Shared so the four lists that now carry this column cannot come to four
 *  different ways of saying "none", which is the column that matters.
 */
export function paperWords(documents: number): string {
  if (!documents) return "Nothing attached";
  return documents === 1 ? "One document" : `${documents} documents`;
}

/** Past this many on file, the question changes from "what is there" to "is
 *  the one from March there", and a box to type in beats a list to scroll. */
const SEARCHABLE_AT = 6;

/** How many fit in the open list before it starts to scroll, which is what
 *  the count under it is there to say. Kept beside the height in the
 *  stylesheet; the two describe the same box. */
const SHOWN_UNSCROLLED = 3;

export type ClaimFacts = {
  claimId: number;
  claimNumber?: string;
  patient?: string;
  memberNumber?: string;
  scheme?: string;
  at?: string;
};

/** One claim's paper: what is on it, what else is on file, and a way to add. */
/** Put one file against one claim, with nothing on screen.
 *
 *  THE DIALOG IS NOT WHERE THE WORK IS.
 *
 *  Attaching paper to a claim that has none is: choose the file, send it.
 *  Everything else the dialog offers - the note, the kind, the existing
 *  documents to link instead, what the funder said - is about a claim that
 *  already has paper. Making somebody open a dialog, find the drop zone,
 *  choose the file, press Upload and then close the dialog, for each of a
 *  list of claims, is four acts of furniture around one act of work.
 *
 *  So the list's button does this directly and the dialog is kept for the
 *  second visit, when there IS something to look at. One upload path, used
 *  by both: a second `fetch` with its own field names would be a second
 *  thing to keep in step with the server.
 */
export async function fileItAgainstTheClaim(
  claimId: number, file: File, kind = "prescription", note = "",
): Promise<{ said?: string }> {
  const form = new FormData();
  form.append("file", file);
  form.append("kind", kind);
  form.append("note", note);
  // The claim is all this sends; the server reads the script and the patient
  // off it rather than trusting a screen to agree.
  form.append("claim_id", String(claimId));
  return api.post<{ said?: string }>("/api/claiming/documents", form);
}

export default function ClaimPaper({ claim, onClose, onChanged }: {
  claim: ClaimFacts;
  onClose: () => void;
  /** Told after anything is filed or taken off, so a list behind the dialog
   *  can redraw its own count rather than go stale under it. */
  onChanged?: () => void;
}) {
  const toast = useToast();
  const { open: openFile } = usePaperFile();
  const [documents, setDocuments] = useState<PaperDocument[] | null>(null);
  const [onFile, setOnFile] = useState<PaperDocument[]>([]);
  const [failed, setFailed] = useState("");
  /** The upload currently being offered again, so its own button says so
   *  and no second press lands while the first is in the air. */
  const [sending, setSending] = useState<number | null>(null);
  /** WHAT THE SWITCH WROTE BACK ABOUT THE LAST FILE SENT.
   *
   *  It used to go into a toast and vanish with it. NH263 answer an upload
   *  with their own messages per file - the virus scan, the store, the claim
   *  it was filed against - and that is the evidence their conformance test
   *  asks for, which means it has to still be on the screen when somebody
   *  reaches for a screenshot. It is about the file just sent rather than
   *  about the claim, so it lives here and not on the document's own card.
   *
   *  ONLY EVER THEIR SENTENCE NOW. This was set from `said`, which carries
   *  their words where they sent any and this product's own account of its
   *  filing where they did not - "Sent to Alliance Health Options and filed
   *  here", quoted under "Alliance Health Options sent back". So the server
   *  publishes the two separately and this holds theirs alone, which is also
   *  why it can be empty on a perfectly successful upload: NH263 answered
   *  and this is the one panel that does not speak for them. */
  const [theirs, setTheirs] = useState("");
  /** Whose words those are, as the server named them. */
  const [whose, setWhose] = useState("");

  /** What a filing answered with, their part kept apart from ours. */
  type Filed = { said?: string; their_message?: string; funder_name?: string };

  function keep(r: Filed) {
    setTheirs(r.their_message || "");
    setWhose(r.funder_name || "");
  }

  const [file, setFile] = useState<File | null>(null);
  /* THE DROP ZONE KEEPS ITS OWN NAME AND SIZE, so after a successful upload
     it still showed the file that had just gone while the button beside it
     was disabled - the screen saying "a file is chosen" and "choose a file"
     at the same time. Remounting it is the whole reset. */
  const [slot, setSlot] = useState(0);
  const [kind, setKind] = useState("prescription");
  const [note, setNote] = useState("");
  /* SHUT UNLESS ASKED FOR. See the note beside where it is drawn: what a
     patient has on file grows without limit and this dialog does not. */
  const [spareOpen, setSpareOpen] = useState(false);
  const [hunt, setHunt] = useState("");

  const load = useCallback(() => {
    api.get<{ documents: PaperDocument[]; on_file: PaperDocument[] }>(
      `/api/claiming/claims/${claim.claimId}/documents`)
      .then((r) => { setDocuments(r.documents); setOnFile(r.on_file); })
      .catch((e) => {
        setDocuments([]);
        setFailed(errorText(e, "That claim's documents could not be read."));
      });
  }, [claim.claimId]);

  useEffect(() => { load(); }, [load]);

  /* What is on this claim now, as against what was taken off it again. Both
     are shown: "this was attached and then removed on Tuesday" is the answer
     somebody is looking for, and leaving it out would say there was never
     anything there. */
  const here = (documents || []).filter((d) => !d.link?.removed_at);
  const gone = (documents || []).filter((d) => d.link?.removed_at);
  const linked = new Set(here.map((d) => d.id));
  const spare = onFile.filter((d) => !linked.has(d.id));
  /* WHAT THE SEARCH IS AGAINST: the filename and what the page is, which are
     the two things somebody half-remembers. Not the date, because a date is
     typed every way there is and matching "2 Nov" against "02 Nov, 2026" is a
     search that quietly finds nothing. */
  const needle = hunt.trim().toLowerCase();
  const found = needle
    ? spare.filter((d) => `${d.file_name} ${d.kind_said}`
        .toLowerCase().includes(needle))
    : spare;

  async function upload() {
    if (!file) {
      setFailed("Choose a photograph or a scan first.");
      return;
    }
    try {
      const r = await fileItAgainstTheClaim(
        claim.claimId, file, kind, note) as Filed;
      setFile(null);
      setSlot((n) => n + 1);
      setNote("");
      setFailed("");
      keep(r);
      toast.ok(r.said || "Filed against the claim.");
      load();
      onChanged?.();
    } catch (e) {
      setFailed(errorText(e, "That file could not be uploaded."));
    }
  }

  async function linkExisting(id: number) {
    try {
      const r = await api.post<Filed>(
        `/api/claiming/documents/${id}/link`, { claim_id: claim.claimId });
      keep(r);
      toast.ok(r.said || "Filed against the claim.");
      load();
      onChanged?.();
    } catch (e) {
      setFailed(errorText(e, "That document could not be linked."));
    }
  }

  /** Offer a document to the switch again, after its hour ran out.
   *
   *  THE DOCUMENT, NOT THE CLAIM. Nothing is billed twice by pressing this:
   *  at worst the switch says there is no such claim to attach it to, and
   *  that answer is itself worth having - their API has no call that reports
   *  a claim's state, so until somebody offers them a document, "has this
   *  claim been reversed" cannot be asked at all.
   */
  async function sendAgain(link: PaperLink) {
    if (!link.upload_id) return;
    setSending(link.upload_id);
    try {
      const r = await api.post<{ sent: boolean; said: string }>(
        `/api/claiming/documents/uploads/${link.upload_id}/try-again`, {});
      if (r.sent) toast.ok("The funder has it.");
      // THEIR WORDS, NOT A TIDIER SENTENCE OF OURS. This is the one screen
      // built to quote the switch, and their refusal is the whole reason
      // somebody pressed the button.
      else toast.warn(r.said || "The switch would not take it.");
      load();
      onChanged?.();
    } catch (e) {
      setFailed(errorText(e, "That document could not be sent again."));
    } finally {
      setSending(null);
    }
  }

  async function remove(link: PaperLink) {
    try {
      await api.post(`/api/claiming/documents/links/${link.id}/remove`,
        { reason: "" });
      toast.ok("Taken off the claim. What the funder already has, it keeps.");
      load();
      onChanged?.();
    } catch (e) {
      setFailed(errorText(e, "That document could not be taken off."));
    }
  }

  const said = [
    claim.memberNumber,
    claim.scheme,
    claim.at ? fmtDateTime(claim.at) : "",
  ].filter(Boolean).join(" · ");

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal modal-wide cp-modal"
           role="dialog" aria-modal="true"
           aria-label={`Paper on claim ${claim.claimNumber || claim.claimId}`}
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        {/* THE HEADER IS ONE BAND WITH TWO SIDES, AND IT IS THE DIALOG'S OWN
            TITLE RATHER THAN A PANEL ABOVE IT.
            It was three stacked lines in the top left - eyebrow, claim number,
            then the patient and the scheme in grey - inside a <div> of its
            own, so it had none of the header band every other dialog in this
            product has: no bleed to the edges, no rule across the full width,
            and a close button that had nothing to be level with.

            What the dialog IS goes left, whose claim it is goes right, and
            both sit on one line: the left is the name of the thing and its
            reference, the right is the three facts that identify it. Nothing
            is centred, nothing is stacked, and the corner control is level
            with both because the band is the same band as everywhere else. */}
        <h2 className="cp-head">
          <span className="cp-eyebrow">
            <Paperclip size={13} weight="bold" /> The paper behind this claim
          </span>
          <span className="cp-no">
            {claim.claimNumber || `Claim ${claim.claimId}`}
          </span>
          <span className="cp-head-who">
            <Person name={claim.patient || ""}
                    absent="No patient on the claim" />
            {said && <span className="muted">{said}</span>}
          </span>
        </h2>

        {failed && <div className="alert error">{failed}</div>}

        <div className="cp-grid">
          <section className="cp-side">
            <h4>Add the paper
              <InfoHint>
                Photographed on an earlier visit. A repeat is linked to the
                same page rather than photographed again.
              </InfoHint>
            </h4>
            <FileDrop
              key={slot}
              raw
              accept=""
              label="photograph or scan"
              hint={"A photograph, a scan, a PDF — anything. NH263 take PDF "
                + "and JPEG; anything else is kept here and says so."}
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
              File it against this claim
            </BusyButton>

            {/* WHAT THIS PATIENT HAS ON FILE IS NOT A LIST, IT IS AN ARCHIVE.
                Drawn open and whole, it was every page ever photographed for
                this person stacked under the upload form - a patient on a
                chronic repeat accumulates one a month, and after a year the
                thing the dialog is for has been pushed off the bottom of a
                modal that does not grow.

                So it is shut, and it says how many. Opened, it is a fixed
                height that scrolls rather than a column that pushes, and past
                a handful it can be searched - because by then the question
                has stopped being "what is there" and become "is the one from
                March there". */}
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
                              {d.kind_said} · {fmtDateTime(d.at)}
                            </div>
                            <BusyButton className="btn small ghost"
                                        icon={LinkSimple}
                                        onClick={() => linkExisting(d.id)}>
                              Link to this claim
                            </BusyButton>
                          </li>
                        ))}
                      </ul>
                    )}
                    {/* HOW MANY ARE OUT OF SIGHT, because a list that scrolls
                        inside a dialog gives no other clue that it does. */}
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
            <h4>On this claim</h4>
            {/* WHAT CAME BACK FROM THE LAST FILE SENT, in their words and not
                in ours. Above the cards rather than on one of them, because
                it is the answer to the act of sending rather than a fact
                about the document - and because it has to still be there
                when somebody screenshots this dialog for NH263. */}
            <TheirWords who={whose || claim.scheme || "The switch"}
                        said={theirs} />
            {/* THE SHAPE OF THE ANSWER, NOT THE WORD "READING".
                A sentence in grey is a placeholder: it says something is
                coming. These are the cards that are coming - the page, then
                its name, what it is, and where the funder has got to with it -
                so when they arrive nothing on this side of the dialog moves. */}
            {documents === null && (
              <div aria-busy="true">
                {[0, 1].map((i) => (
                  <article key={i} className="cp-doc cp-doc-ghost">
                    <span className="pf-thumb cp-thumb-ghost"><Block w="100%" h="100%" /></span>
                    <div className="cp-doc-body">
                      <div className="cp-doc-head">
                        <Block w="52%" h={15} />
                        <Block w={74} h={26} round="md" />
                      </div>
                      <Block w="68%" h={12} />
                      <Block w="40%" h={12} />
                    </div>
                  </article>
                ))}
              </div>
            )}
            {documents !== null && here.length === 0 && (
              <div className="empty small">
                <b>Nothing is filed against this claim.</b>
                <p>
                  A funder querying it would be told the prescription is in a
                  box in the storeroom.
                </p>
              </div>
            )}
            {here.map((d) => (
              <article key={d.id} className="cp-doc">
                {/* THE PAGE ITSELF, BESIDE WHAT IS SAID ABOUT IT. The question
                    asked while a funder is on the telephone is "is that the
                    right page", and a filename has never once answered it. */}
                <PaperThumb file={d} onOpen={() => openFile(d)} />
                <div className="cp-doc-body">
                  <div className="cp-doc-head">
                    <PaperFileRow file={d} />
                    <button className="btn small ghost"
                            onClick={() => d.link && remove(d.link)}>
                      Take it off
                    </button>
                  </div>
                  <p className="muted small">
                    {d.kind_said} · {sizeOf(d.bytes)} · {fmtDateTime(d.at)}
                    {d.by ? ` · ${d.by}` : ""}
                  </p>
                  {d.note && <p className="cp-doc-note">{d.note}</p>}
                  {d.link?.upload_state === "uploaded" ? (
                    <p className="ok small">
                      <Check size={13} weight="bold" /> The funder has it
                      {d.link.uploaded_at
                        ? `, sent ${fmtDateTime(d.link.uploaded_at)}` : ""}
                    </p>
                  ) : d.link?.upload_state ? (
                    <p className="warn small">
                      <Warning size={13} weight="bold" />{" "}
                      {UPLOAD_WORDS[d.link.upload_state] || d.link.upload_state}
                      {d.link.upload_said ? `: ${d.link.upload_said}` : ""}
                    </p>
                  ) : (
                    <p className="muted small">
                      Filed here. This claim was not sent to a switch that
                      takes documents, so there was nowhere to upload it to.
                    </p>
                  )}
                  {/* AND A WAY TO OFFER IT AGAIN.
                      `claim_documents.work` only ever looks at rows that are
                      waiting, and the hour moves a row to `missed`, so until
                      this there was nowhere for a document to go once its
                      window had shut - while the file itself is still held
                      here in full. 43 of them were, across 38 claims, every
                      one refused 403 for a scope the sign-in was not asking
                      for.

                      NOT WHILE IT IS STILL QUEUED. A waiting row is already
                      being attempted every few minutes, and a button that
                      does what is happening anyway invites somebody to press
                      it and believe it helped. */}
                  {d.link?.upload_id
                   && (d.link.upload_state === "missed"
                       || d.link.upload_state === "unsendable") && (
                    <p className="cp-doc-again">
                      <button className="btn small secondary"
                              disabled={sending === d.link.upload_id}
                              onClick={() => d.link && sendAgain(d.link)}>
                        {sending === d.link.upload_id
                          ? "Sending\u2026" : "Send it to them again"}
                      </button>
                      <span className="muted small">
                        This sends the document, not the claim, so nothing is
                        billed twice. If the funder has already reversed the
                        claim, they will say so.
                      </span>
                    </p>
                  )}
                  {/* OURS, AND SAID AS OURS. This is RX5000's own check
                      against the two formats NH263 publish, and it runs before
                      anything is sent - so the file never reached them and
                      they have said nothing about it. "The switch would not
                      take this file" put our refusal in their mouth, which on
                      the one screen built to quote them is the wrong way
                      round. */}
                  {d.cannot_send && (
                    <p className="warn small">
                      Not sent, and NH263 have not seen it: {d.cannot_send}.
                      This pharmacy checked it here against the formats they
                      accept.
                    </p>
                  )}
                </div>
              </article>
            ))}

            {/* THIS CLAIM'S OWN LINKING HISTORY, under what is on it now. The
                screen-wide history answers "what did we attach on Tuesday";
                this answers the question asked while looking at one claim,
                which is why a document that was here on Monday is not. */}
            {gone.length > 0 && (
              <>
                <h4>Taken off again</h4>
                <ul className="cp-list cp-gone">
                  {gone.map((d) => (
                    <li key={d.id}>
                      <b>{d.file_name}</b>
                      <div className="muted small">
                        Linked {fmtDateTime(d.link?.at || "")}
                        {d.link?.by ? ` by ${d.link.by}` : ""}, taken off{" "}
                        {fmtDateTime(d.link?.removed_at || "")}
                        {d.link?.removed_by ? ` by ${d.link.removed_by}` : ""}
                        {d.link?.removed_reason
                          ? ` · ${d.link.removed_reason}`
                          : " · no reason was recorded"}
                      </div>
                    </li>
                  ))}
                </ul>
              </>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
