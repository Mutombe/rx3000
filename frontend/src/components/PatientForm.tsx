/** Add a patient wherever you find out they are not on file.
 *
 *  This form lived inside the Patients page, which meant that every other
 *  place a patient is needed, the dispensary, the till, a claim, could only
 *  say "no match" and leave. The person is at the counter with a script in
 *  their hand; sending the dispenser to another screen to type a name loses
 *  the basket, the queue position and usually the thread of what they were
 *  doing. So the form is a component and the pages that need it open it in
 *  place.
 *
 *  Two things it does that a dialog lifted out of a page usually forgets:
 *
 *  **It hands the saved patient back.** The point of creating somebody
 *  mid-dispensing is to carry straight on dispensing to them, so `onSaved`
 *  receives the record and the caller selects it. A modal that closes and
 *  leaves you to search for what you just made is barely better than the
 *  navigation it replaced.
 *
 *  **It says it is saving.** Creating a patient is one round trip, and on a
 *  Zimbabwean connection one round trip is long enough to press the button
 *  twice, which is how a register acquires duplicates of the people who were
 *  in the biggest hurry.
 */
import { FormEvent, useEffect, useRef, useState } from "react";
import { api, errorText, fmtDate } from "../api";
import ModalClose from "./ModalClose";
import { useOptimistic } from "../hooks/useOptimistic";
import { useDebounced } from "../hooks/useDebounced";
import BusyButton from "./BusyButton";
import Checkbox from "./Checkbox";
import Select from "./Select";
import { societyOptions } from "../schemeLabel";
import TermSelect from "./TermSelect";
import WhichDependant, { Known } from "./WhichDependant";
import { MedicalAid, Patient } from "../types";
import { useToast } from "./Toast";
import InfoHint from "./InfoHint";
import { X } from "@phosphor-icons/react";
import DateField from "./DateField";

export const EMPTY_PATIENT = {
  first_name: "", last_name: "", id_number: "", date_of_birth: "",
  phone: "", email: "", address: "", allergies: "", chronic_conditions: "",
  medical_aid_id: "" as string | number, medical_aid_number: "", dependent_code: "00",
  caregiver_name: "", caregiver_phone: "", caregiver_relationship: "",
  contact_caregiver_first: false,
};

export type PatientDraft = typeof EMPTY_PATIENT;

/** Turn whatever was typed into the search box into a first and last name.
 *
 *  Somebody who has already typed "Tendai Moyo" looking for a patient should
 *  not have to type it again in two fields. One word is a surname, because
 *  that is how a pharmacy queue is called.
 */
export function draftFrom(query: string): PatientDraft {
  const words = (query || "").trim().split(/\s+/).filter(Boolean);
  if (words.length === 0) return { ...EMPTY_PATIENT };
  if (words.length === 1) return { ...EMPTY_PATIENT, last_name: words[0] };
  return {
    ...EMPTY_PATIENT,
    first_name: words[0],
    last_name: words.slice(1).join(" "),
  };
}

/** Somebody already on file, as this form's fields.
 *
 *  Here rather than at each call site because there are now three: the patient
 *  register's pencil, the dispensary's patient card, and this form's own
 *  duplicate review. Three hand-written copies of fifteen field names is three
 *  places for a new field to be forgotten, and the one that forgets it silently
 *  blanks that field on save — `PUT /api/patients/{id}` replaces the record
 *  rather than patching it, so a field missing from the draft is a field
 *  cleared on the patient.
 *
 *  Nulls become empty strings because these are form inputs and a controlled
 *  input given null is an uncontrolled input that React complains about.
 */
export function draftOf(p: Patient): PatientDraft {
  return {
    first_name: p.first_name ?? "", last_name: p.last_name ?? "",
    id_number: p.id_number ?? "", date_of_birth: p.date_of_birth ?? "",
    phone: p.phone ?? "", email: p.email ?? "", address: p.address ?? "",
    allergies: p.allergies ?? "", chronic_conditions: p.chronic_conditions ?? "",
    medical_aid_id: p.medical_aid_id ?? "",
    medical_aid_number: p.medical_aid_number ?? "",
    dependent_code: p.dependent_code ?? "00",
    caregiver_name: p.caregiver_name ?? "",
    caregiver_phone: p.caregiver_phone ?? "",
    caregiver_relationship: p.caregiver_relationship ?? "",
    contact_caregiver_first: p.contact_caregiver_first ?? false,
  };
}

/** This form's fields as the API wants them.
 *
 *  Exported because the dispensary's patient card now saves single fields in
 *  place, and `PUT /api/patients/{id}` REPLACES the record: it has to send the
 *  whole of it, shaped exactly as this form would. Two shapes of the same
 *  payload is how a field gets blanked by whichever one forgot it.
 */
export function payloadOf(form: PatientDraft) {
  return {
    ...form,
    date_of_birth: form.date_of_birth || null,
    medical_aid_id: form.medical_aid_id === "" ? null : Number(form.medical_aid_id),
  };
}

/** Somebody on file who may be the person being registered, and why. */
interface DuplicateMatch {
  id: number;
  profile_number: string | null;
  first_name: string;
  last_name: string;
  id_number: string;
  date_of_birth: string | null;
  phone: string;
  reasons: string[];
  strength: "strong" | "likely";
}

export default function PatientForm({
  open, initial, editing, onClose, onSaved, title,
}: {
  open: boolean;
  /** Prefill — usually what somebody had already typed into a search box. */
  initial?: Partial<PatientDraft>;
  /** The record being changed, where this is an edit rather than a creation. */
  editing?: Patient | null;
  onClose: () => void;
  /** The saved patient, so the caller can carry on with them. */
  onSaved: (patient: Patient) => void;
  title?: string;
}) {
  const [form, setForm] = useState<PatientDraft>({ ...EMPTY_PATIENT });
  const [aids, setAids] = useState<MedicalAid[]>([]);
  /** Whether the schemes have been READ, as distinct from being empty.
   *  Without this the field drew "No schemes are on file yet" for the
   *  length of one fetch every time the modal opened - a sentence that
   *  is both wrong and alarming, flashing under the control. An empty
   *  list and an unread list are different facts; this is the second
   *  place in this file to have to learn that. */
  const [aidsRead, setAidsRead] = useState(false);
  /** Bumped to put the membership question NOW: the number has been left,
   *  or Enter was pressed in it. */
  const [askNow, setAskNow] = useState(0);
  /** Whether a question is in flight, for the spinner on the dependant
   *  code - the field that is about to fill itself. */
  const [workingOut, setWorkingOut] = useState(false);
  /** An answer that arrived while somebody was typing the code themselves.
   *
   *  THEY COEXIST, AND WHOEVER FINISHES FIRST GOES IN. Snatching the field
   *  out from under a person mid-keystroke is the rudest thing a form can
   *  do, so an answer that lands while they are in that box waits here and
   *  is applied when they leave it or save - at which point, if what they
   *  typed disagrees with the medical aid, the medical aid wins, because
   *  the medical aid is who adjudicates the claim. */
  const [waiting, setWaiting] = useState<string>("");
  const [inTheCode, setInTheCode] = useState(false);
  const [aidsUnknown, setAidsUnknown] = useState(false);
  const toast = useToast();
  const run = useOptimistic();
  /** Who on file may already be this person — null until asked.
   *
   *  Registration used to save without looking, and with fourteen thousand
   *  patients a second record is not hypothetical: a surname typed with a
   *  trailing space, an ID without its hyphens. A second record splits one
   *  person's allergies, repeat counts and claims across two, and nobody sees
   *  the whole of either. (CareXpress To-Be blueprint §6, §7.) */
  const [matches, setMatches] = useState<DuplicateMatch[] | null>(null);
  const reviewRef = useRef<HTMLElement>(null);

  /** WHO THIS MIGHT ALREADY BE, ASKED WHILE THEY TYPE RATHER THAN ON THE PRESS.
   *
   *  Registering already closes the dialog on the press and writes behind it.
   *  The wait was in front of that: `save` asked `/api/patients/duplicates`
   *  and AWAITED it with the form still up, so every Add Patient cost a round
   *  trip before anything moved, and on a shop link that is seconds. Reported
   *  from the counter:
   *
   *      "its the same thing with the JIT modal for the patient in the
   *      dispensary console, why is it not close fast once the Add patient or
   *      updated patient button is clicked ... WE WANT TO SAVE TIME HERE"
   *
   *  The look itself is not optional - the server refuses an unreviewed match
   *  and this form exists to show WHO matched, which a flattened error
   *  sentence cannot. So it is asked earlier instead of faster: a debounced
   *  request on the five fields it reads, while the name is still being typed,
   *  so the answer is in hand by the time anybody presses anything.
   *
   *  Keyed on those five fields, so an answer about a different name is never
   *  used for this one. Where the keys do not match - they typed and pressed
   *  inside the debounce - `save` asks exactly as it did before, which is the
   *  old behaviour and not a shortcut past the review. */
  const looked = useRef<{ key: string; found: DuplicateMatch[] } | null>(null);
  const whoKey = JSON.stringify([form.first_name.trim().toLowerCase(),
                                 form.last_name.trim().toLowerCase(),
                                 (form.id_number || "").trim(),
                                 (form.date_of_birth || "").trim(),
                                 (form.phone || "").trim()]);
  const settledWho = useDebounced(whoKey, 300);
  useEffect(() => {
    // Only while registering: editing an existing record does not ask this
    // question at all, and a name needs both halves before it is a name.
    if (!open || editing) return;
    if (!form.first_name.trim() || !form.last_name.trim()) return;
    let live = true;
    const asking = whoKey;
    api.post<DuplicateMatch[]>("/api/patients/duplicates", payloadOf(form))
      .then((found) => { if (live) looked.current = { key: asking, found }; })
      // Left unanswered rather than remembered as "nobody matched": `save`
      // then asks for itself, which is the slow path and the correct one.
      .catch(() => { if (live && looked.current?.key === asking) {
        looked.current = null;
      } });
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [settledWho, open, editing]);
  // Brought into view when it appears. Somebody who scrolled down to fill in
  // the caregiver has the top of the form out of sight, and a review they
  // cannot see is the same as no review — the button just changes its words.
  useEffect(() => {
    if (matches && matches.length) {
      reviewRef.current?.scrollIntoView({ block: "start", behavior: "smooth" });
    }
  }, [matches]);

  // Reset every time it opens. A dialog that keeps the last person's details
  // is how a nurse's telephone number ends up on a stranger's record.
  useEffect(() => {
    if (!open) return;
    setMatches(null);
    setForm({ ...EMPTY_PATIENT, ...(initial ?? {}) });
  }, [open, JSON.stringify(initial ?? {})]);

  useEffect(() => {
    if (!open) return;
    // An empty list and an unread list look identical in a dropdown, and the
    // dropdown's own first option says "Private (none)". So a failed read
    // filed a scheme member as a cash patient, and their claims were never
    // raised. The field has to say which of the two it is.
    setAidsUnknown(false);
    api.get<MedicalAid[]>("/api/medical-aids")
      .then((rows) => { setAids(rows); setAidsRead(true); })
      .catch(() => { setAids([]); setAidsUnknown(true); setAidsRead(true); });
  }, [open]);

  if (!open) return null;

  // THE HELD ANSWER IS PART OF THE DRAFT, not something `save` patches in.
  // Patching it in meant mutating the state object so that this turn's
  // read would see it - which works, once, and is exactly the kind of
  // thing that stops working when somebody adds a second caller.
  const bodyOf = () => payloadOf(
    waiting ? { ...form, dependent_code: waiting } : form);

  /** Register, behind a dialog that has already gone.
   *
   *  The press is the decision. Everything after it - writing the record,
   *  being told the profile number - is news, and news does not need the
   *  form held open in front of somebody who is standing at a counter with
   *  the next person waiting.
   *
   *  `body` is taken before the shut, because `form` belongs to a component
   *  that is about to unmount and reading it inside the work would be reading
   *  state nobody owns any more. */
  function register(confirmedDistinct: boolean) {
    const body = {
      ...bodyOf(),
      confirmed_distinct: confirmedDistinct,
      possible_duplicate_of_id: confirmedDistinct ? (matches?.[0]?.id ?? null) : null,
    };
    const called = `${form.first_name} ${form.last_name}`;
    run({
      shut: onClose,
      work: async () => {
        const saved = await api.post<Patient>("/api/patients", body);
        toast.ok(`${called} added`
          + (saved.profile_number ? ` as ${saved.profile_number}.` : "."));
        onSaved(saved);
      },
      // THE FORM IS GONE BY THE TIME THIS IS READ, so it says what is true
      // afterwards rather than what was being attempted. A dispenser who
      // believes a patient was registered will go looking for them on the
      // next script and find nothing.
      failed: `${called} was not added. Nothing was saved, so the details `
            + `need entering again.`,
    });
  }

  async function save(e?: FormEvent) {
    e?.preventDefault();
    // AN ANSWER THAT WAS WAITING IS APPLIED BEFORE ANYTHING IS SENT. It is
    // held only while somebody is typing in the code box; saving from
    // inside that box would otherwise file the typed one and silently drop
    // the medical aid's, which is the whole fault this was built to end.
    if (waiting) setForm((f) => ({ ...f, dependent_code: waiting }));
    try {
      if (editing) {
        const body = bodyOf();
        const called = `${form.first_name} ${form.last_name}`;
        const was = editing;
        run({
          shut: onClose,
          work: async () => {
            const saved = await api.put<Patient>(`/api/patients/${was.id}`, body);
            toast.ok(`${called} updated.`);
            onSaved(saved);
          },
          failed: `${called} was not changed, and the record still reads as `
                + `it did before.`,
        });
        return;
      }
      // Look before registering. The server refuses a match that has not been
      // reviewed, but it can only say so in a sentence; the list of who matched
      // and why has to be asked for, so that it can be shown.
      if (matches === null) {
        // The answer the debounced look already has, where it is about this
        // person. Otherwise ask, exactly as before.
        const ready = looked.current?.key === whoKey ? looked.current : null;
        const found = ready
          ? ready.found
          : await api.post<DuplicateMatch[]>("/api/patients/duplicates", bodyOf());
        if (found.length) { setMatches(found); return; }
      } else if (matches.length) {
        return;                       // the choice is waiting in the panel
      }
      register(false);
    } catch (err) {
      // THE DUPLICATE LOOK IS THE ONE THING THAT STILL HOLDS THIS FORM, and
      // it holds it on purpose: it decides whether the form has anything
      // left to show. If the look itself fails, the form stays open with
      // what was typed in it, because closing on a failure means retyping a
      // whole record over a member number that was too long.
      toast.error(errorText(err, "That patient could not be saved."));
    }
  }

  /** It is them: carry on with the record that already exists. */
  async function useExisting(id: number) {
    run({
      shut: onClose,
      work: async () => {

        const existing = await api.get<Patient>(`/api/patients/${id}`);
        toast.ok(`Using ${existing.first_name} ${existing.last_name}`);
        onSaved(existing);
      },
      failed: "That record could not be opened.",
    });
  }

  /** It is not them: register, and keep the match for a merge review. */
  function registerAnyway() { register(true); }

  /** Take what the medical aid already knows, into the blanks only.
   *
   *  WHY THIS IS SAFE TO DO WITHOUT ASKING. These are the funder's own
   *  record of their own member, arriving in the same reply that settled the
   *  dependant code - not a reading of anything, so there is nothing to
   *  check and nobody to confirm with. The counter was copying them off one
   *  screen into another, which is the work being complained about.
   *
   *  AND WHY IT ONLY EVER FILLS A BLANK. Anything already in a field was put
   *  there by somebody looking at the card, and a card beats a funder's file
   *  - people move house and change numbers faster than a medical aid is
   *  told. The name is deliberately NOT among these: where the match was
   *  approximate the two spellings differ, and choosing between them is the
   *  counter's, not ours.
   *
   *  Returns what it filled, so the control can say so. A field that fills
   *  itself in silence is the same fault as a code that changes in silence.
   */
  function takeWhatTheyKnow(theirs: Known): string[] {
    // EVERY BOX THE FUNDER CAN FILL, which is eleven of this form's
    // twelve - the twelfth being allergies, which no medical aid holds.
    //
    // It was four. The address in particular came back in every reply and
    // was dropped on the floor two lines from the box it belonged in, so a
    // counter typed out an address the medical aid had just sent us.
    const offered: [keyof PatientDraft, string | undefined, string][] = [
      ["date_of_birth", theirs.date_of_birth, "date of birth"],
      ["id_number", theirs.id_number, "ID number"],
      ["phone", theirs.phone, "phone number"],
      ["email", theirs.email, "email"],
      ["address", theirs.address, "address"],
    ];
    const give: Partial<PatientDraft> = {};
    const did: string[] = [];

    // THE NAME, CORRECTED TO THEIRS - which is the one exception to the
    // blanks-only rule below, and it is deliberate.
    //
    //     "WE CANT AFFORD TO FAIL A LOOKUP BECUASE OF THE USER'S SPELLING
    //      ERROR ON USERNAMES [you just auto correct]"
    //
    // The medical aid's spelling is the one the claim is adjudicated
    // against, so ours being different is not a second opinion - it is a
    // typo waiting to refuse a fingerprint. It is only ever applied where
    // the funder's answer was matched to this person, or where somebody
    // tapped their name, so it cannot rename a patient on a guess.
    const plain = (text: unknown) =>
      String(text ?? "").toLowerCase().replace(/[^a-z]/g, "");
    const theirFirst = String(theirs.first_name ?? "").trim();
    const theirLast = String(theirs.last_name ?? "").trim();
    if (theirFirst && theirLast
        && (plain(theirFirst) !== plain(form.first_name)
            || plain(theirLast) !== plain(form.last_name))) {
      give.first_name = theirFirst;
      give.last_name = theirLast;
      // Named as a correction rather than as a fill, because a name
      // changing under somebody is the one autofill worth a second look.
      did.push(`name to ${theirFirst} ${theirLast}`);
    }

    for (const [key, value, label] of offered) {
      const held = String((form as Record<string, unknown>)[key] ?? "").trim();
      const said = String(value ?? "").trim();
      if (held || !said) continue;
      (give as Record<string, unknown>)[key] = said;
      did.push(label);
    }
    // COMPUTED OUT HERE, NOT INSIDE THE UPDATER. An updater runs twice under
    // StrictMode, so a list built inside one comes back doubled and the
    // sentence names the date of birth twice.
    if (did.length) setForm((f) => ({ ...f, ...give }));
    return did;
  }

  // Changing what was typed changes who it might match, so the last answer
  // stops applying and the next save asks again.
  const set = (k: keyof PatientDraft) => (e: any) => {
    setForm({ ...form, [k]: e.target.value });
    setMatches(null);
  };
  const ready = form.first_name.trim() !== "" && form.last_name.trim() !== "";

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <form className="modal modal-wide patient-form" onClick={(e) => e.stopPropagation()}
            /* ENTER GOES TO THE NEXT FIELD, NOT TO THE SERVER.
               In a form, Enter submits - so a counter working down the
               fields by keyboard, as they do, posted a half-typed patient
               from the second box. Enter now moves on, which is what the
               key means to everybody using it, and Save is still a press
               on Save. A textarea keeps Enter, because there it is a
               newline, and so does any button. */
            onKeyDown={(e) => {
              if (e.key !== "Enter" || e.shiftKey) return;
              const el = e.target as HTMLElement;
              if (!(el instanceof HTMLInputElement)) return;
              if (el.type === "submit" || el.type === "button") return;
              e.preventDefault();
              const boxes = [...e.currentTarget.querySelectorAll<HTMLElement>(
                "input:not([type=hidden]):not([disabled]), select, textarea")]
                .filter((b) => b.offsetParent !== null);
              const next = boxes[boxes.indexOf(el) + 1];
              next?.focus();
              if (next instanceof HTMLInputElement) next.select();
            }}
            onSubmit={save}>
        <ModalClose onClose={onClose} />
        <h2>{title ?? (editing ? "Edit patient" : "New patient")}</h2>

        {/* Who may already be this person. At the top, where the eye already
            is. It sat above the buttons at first, which on this form is below
            the caregiver section: the panel was on the page and out of sight,
            and all a dispenser saw was the button changing to "They're a
            different person" with no reason visible. */}
        {matches && matches.length > 0 && (
          <section className="dup-review" aria-live="polite" ref={reviewRef}>
            <h3>
              {matches.length === 1
                ? "This may be someone already on file"
                : `These ${matches.length} may already be on file`}
              <InfoHint>
                A second record splits one person's allergies, repeats and
                claims. If it's them, use their record.
              </InfoHint>
            </h3>
            <ul className="dup-list">
              {matches.map((m) => (
                <li key={m.id} className={`dup-item is-${m.strength}`}>
                  <div className="dup-who">
                    <div>
                      <b>{m.first_name} {m.last_name}</b>
                      {m.profile_number && <span className="mono muted"> {m.profile_number}</span>}
                    </div>
                    <div className="muted dup-facts">
                      {[m.id_number && `ID ${m.id_number}`,
                        m.date_of_birth && `Born ${fmtDate(m.date_of_birth)}`,
                        m.phone].filter(Boolean).join(" · ")}
                    </div>
                    <div className="dup-reasons">
                      {m.reasons.map((r) => (
                        <span key={r} className={`badge ${m.strength === "strong" ? "danger" : "warn"}`}>{r}</span>
                      ))}
                    </div>
                  </div>
                  <button type="button" className="btn secondary" onClick={() => useExisting(m.id)}>
                    Use this patient
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}


        <div className="form-row">
          <div className="field span-6"><label>First name</label>
            <input data-caps required autoFocus value={form.first_name} onChange={set("first_name")} /></div>
          <div className="field span-6"><label>Last name</label>
            <input data-caps required value={form.last_name} onChange={set("last_name")} /></div>
        </div>
        {/* THE CARD, DIRECTLY UNDER THE NAME, because those four fields
            together are the whole of a lookup and nothing between them is
            needed to put one.

              "these fields should come just after [firstname and lastname]"

            The medical aid and the membership number are the only two a
            person types; the dependant code below them is an ANSWER, filled
            from what the aid says, and it sits here so it can be seen
            filling itself rather than discovered later down a form. */}
        <div className="form-row">
          <div className="field span-6">
            <label>Medical aid</label>
            {/* A NAME, like every other scheme picker in the product.
                `Select` renders role="combobox" and takes its accessible name
                from `ariaLabel`; this call site never passed one, so the
                control announced itself as nothing. Tenders and the claims
                filter both name theirs. The visible <label> above is a
                sibling of a div, not of the button, so it was never going to
                supply it. */}
            <Select
              ariaLabel="Medical aid"
              value={String(form.medical_aid_id ?? "")}
              onChange={(v) => setForm((f) => ({ ...f, medical_aid_id: v }))}
              // ONE ENTRY PER SOCIETY, not one per funder row. Six of
              // these rows are Cimas and five are First Mutual, differing
              // by currency and mechanism - both of which the medical aid
              // itself decides, which is why nobody should have been
              // asking a patient whether their card is USD or ZiG. Every
              // row is still searched by name, code and fund, so
              // "Cellmed Zwl Manual" still lands on Cellmed. See
              // `societyOptions`.
              options={[{ value: "", label: "Private (none)" },
                        ...societyOptions(aids, form.medical_aid_id)]}
            />
            {aidsUnknown && (
              <p data-said className="hint is-warn">
                The schemes on file could not be read, so this list is empty for
                a reason that has nothing to do with this patient. Save the rest
                and set the scheme once the list comes back.
              </p>
            )}
            {aidsRead && !aidsUnknown && aids.length === 0 && (
              <p data-said className="hint">
                No schemes are on file yet. Add them under Medical Aids and this
                list fills itself.
              </p>
            )}
          </div>
          {/* NAMED LABELS, because these two were not attached to anything.
              A sibling <label> with no `htmlFor` is a caption: a screen
              reader reads the field as unlabelled, clicking the word does
              not focus the box, and nothing can find them by name. The
              dispensary console already does this properly for the same two
              fields - `aid-member` and `aid-dep` - so this is the form
              catching up with it rather than a new idea. */}
          <div className="field span-4">
            <label htmlFor="pt-aid-member">Member number</label>
            <input id="pt-aid-member" value={form.medical_aid_number}
                   onBlur={() => setAskNow((n) => n + 1)}
                   onChange={set("medical_aid_number")} /></div>
          <div className="field span-2">
            <label htmlFor="pt-aid-dep">Dep.</label>
            {/* THE SPINNER GOES ON THE THING BEING WORKED OUT. Somebody who
                has just tabbed into this box is looking at this box, and a
                busy mark anywhere else is one they will not see. It does
                not disable the field: they may type their own code over
                the top and the two race, which is the point. */}
            <div className="dep-working">
              <input id="pt-aid-dep" value={form.dependent_code}
                     title="Dependant code. 00 for the principal member"
                     onFocus={() => setInTheCode(true)}
                     onBlur={() => {
                       setInTheCode(false);
                       if (waiting) {
                         setForm((f) => ({ ...f, dependent_code: waiting }));
                         setWaiting("");
                       }
                     }}
                     onChange={set("dependent_code")} />
              {workingOut && (
                <span className="dep-spin" role="status"
                      aria-label="Asking the medical aid which dependant code this is" />
              )}
            </div></div>
        </div>
        {/* AND THE CODE WORKED OUT RATHER THAN GUESSED AT.
            The name is already above this, so in the ordinary case this
            fills the field by itself; where the funder names several people
            it offers them and the code follows whoever is tapped. See
            `WhichDependant`. */}
        {String(form.medical_aid_id ?? "") && (
          <div className="form-row">
            <div className="field span-12">
              <WhichDependant
                schemeId={form.medical_aid_id}
                memberNumber={form.medical_aid_number}
                dependentCode={form.dependent_code}
                firstName={form.first_name}
                lastName={form.last_name}
                // So the answer can say when the funder placed this
                // membership on a different fund from the row that was
                // picked - which on this register is common, and is how a
                // US dollar card came to be read as a ZiG one.
                aidName={aids.find((a) => String(a.id)
                                   === String(form.medical_aid_id))?.name || ""}
                auto
                askNow={askNow}
                onBusy={setWorkingOut}
                onPick={(code) => {
                  if (inTheCode) { setWaiting(code); return; }
                  setForm((f) => ({ ...f, dependent_code: code }));
                }}
                onKnown={takeWhatTheyKnow} />
            </div>
          </div>
        )}

        <div className="form-row">
          <div className="field span-6"><label>ID number</label>
            <input value={form.id_number} onChange={set("id_number")} /></div>
          <div className="field span-6"><label>Date of birth</label>
            <DateField value={form.date_of_birth} onChange={set("date_of_birth")} /></div>
        </div>
        <div className="form-row">
          <div className="field span-6"><label>Phone</label>
            <input value={form.phone} onChange={set("phone")} placeholder="07…" /></div>
          <div className="field span-6"><label>Email</label>
            <input type="email" value={form.email} onChange={set("email")} /></div>
        </div>
        <div className="field"><label>Address</label>
          <input value={form.address} onChange={set("address")} /></div>

        <div className="form-row">
          {/* Picked, not typed. The dispensing check reads this field and
              matches it against product names and ingredients, so a misspelt
              allergy is a blocking warning that never fires. */}
          <div className="field span-6">
            <label>Allergies</label>
            <TermSelect kind="allergy" value={form.allergies}
              onChange={(v) => setForm((f) => ({ ...f, allergies: v }))}
              placeholder="Search allergies, or add a new one" />
          </div>
          <div className="field span-6">
            <label>Chronic conditions</label>
            <TermSelect kind="condition" value={form.chronic_conditions}
              onChange={(v) => setForm((f) => ({ ...f, chronic_conditions: v }))}
              placeholder="Search conditions, or add a new one" />
          </div>
        </div>

        <h4 className="form-section">Caregiver
          <InfoHint>
            Left blank for a patient who manages their own medicine. Filled
            in, this is who gets the reminder, signs for a delivery and takes
            the follow-up call.
          </InfoHint>
        </h4>
        <div className="form-row">
          <div className="field span-4"><label>Name</label>
            <input value={form.caregiver_name} onChange={set("caregiver_name")} /></div>
          <div className="field span-4"><label>Phone</label>
            <input value={form.caregiver_phone} onChange={set("caregiver_phone")} placeholder="+263…" /></div>
          <div className="field span-4"><label>Relationship</label>
            <input value={form.caregiver_relationship} onChange={set("caregiver_relationship")} placeholder="e.g. daughter" /></div>
        </div>
        <div className="check-row">
          <Checkbox
            checked={form.contact_caregiver_first}
            onChange={(v) => setForm({ ...form, contact_caregiver_first: v })}
            disabled={!form.caregiver_phone.trim()}
          >
            Contact the caregiver first
            {/* Meaningless without a number to ring, so it cannot be ticked
                until there is one. Said as its own sentence: as a fragment
                beginning with a comma it wrapped onto a second line and read
                as a stray clause with nothing in front of it. */}
            {!form.caregiver_phone.trim() && (
              <span className="check-why">Needs a caregiver phone number first</span>
            )}
          </Checkbox>
        </div>

        <div className="modal-actions">
          {matches && matches.length > 0 ? (
            // Registering past a match is allowed — namesakes exist — but it is
            // a stated choice, not the same button pressed a second time.
            <BusyButton type="button" className="btn primary" disabled={!ready}
                        busyLabel="Adding…" onClick={registerAnyway}>
              They're a different person. Add them
            </BusyButton>
          ) : (
            // NOT type="submit", which saved the patient TWICE. A submit button
            // runs its own onClick and then submits the form, and this form's
            // onSubmit is `save` as well, so one press sent two requests.
            // BusyButton's "a second press is not a second request" guard does
            // not catch it: both fire on the same tick, before the busy state it
            // checks has been set.
            //
            // Measured on the dispensary's edit: two PUT /api/patients/1, both
            // 200. Harmless on an edit, which is the same record written twice;
            // on the register's Add it is two rows for one person, which is the
            // fault this form keeps a duplicate check to prevent.
            //
            // Pressing Enter in a field still saves, through the form's own
            // onSubmit. That is the path this button gives up, not the
            // behaviour.
            <BusyButton type="button" className="btn primary" disabled={!ready}
                        busyLabel={editing ? "Saving…" : "Checking…"}
                        onClick={() => save()}>
              {editing ? "Save patient" : "Add patient"}
            </BusyButton>
          )}
        </div>
      </form>
    </div>
  );
}
