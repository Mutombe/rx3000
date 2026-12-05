/** The three facts about somebody's cover, each changed where it is read.
 *
 *  WHY A HOOK AND NOT A COMPONENT.
 *
 *  Two screens show this pharmacy's record of a membership: the patient card,
 *  under "Cover", and the dispensary's medical-aid panel, beside what the
 *  funder answered. They are laid out differently on purpose — the card's
 *  facts sit in its own `ed-facts` list and the panel's sit next to the
 *  funder's record in the same shape as it, so that ours and theirs read as
 *  two columns of one comparison. A single component would force one of those
 *  two to wear the other's furniture.
 *
 *  So the BEHAVIOUR is shared and the markup is not: double-click, change it,
 *  Enter; Escape abandons it; an empty value is a deliberate blank. Both
 *  screens save the same way to the same route, which is the half that matters
 *  — the patient card grew this gesture first and a second hand-written copy
 *  of it in the dispensary would be the one that forgot `payloadOf`, and a PUT
 *  that forgets `payloadOf` clears every field it did not send.
 *
 *  WHY OURS AND NOT THE FUNDER'S FIELDS. The medical-aid panel shows the
 *  funder's own record above ours, and that is theirs: its entire value is
 *  that it can disagree with us. Typing over their answer would make the
 *  screen agree with itself and prove nothing — and it would not even persist,
 *  because `member_standing` writes that record from their next lookup, so an
 *  edit there is overwritten by the funder within one refresh. What is ours is
 *  what a card in somebody's hand is checked against, and it is what is wrong
 *  when a funder refuses a membership that is perfectly in force.
 *
 *  SIX FACTS, NOT THREE, AND THEY LINE UP WITH THEIRS ROW FOR ROW. The funder
 *  panel lists Name, Date of birth, Identity number, Dependant code,
 *  Membership and Fingerprint. The last two are answers about the membership
 *  and only they can give them. The first four are facts about a person that
 *  this pharmacy typed, and when their reply disagrees it is usually ours that
 *  is wrong — a surname off a different card, a date of birth keyed as this
 *  year, an identity number with a transposed pair. Those were readable here
 *  and correctable only from the full patient form, which is the distance
 *  between noticing and fixing. All six are now double-clicked and typed over
 *  in place, so the comparison and the correction are the same act.
 */
import { KeyboardEvent, ReactNode, useEffect, useState } from "react";
import { api, errorText, fmtDate } from "../api";
import DateField from "./DateField";
import { draftOf, payloadOf } from "./PatientForm";
import Select from "./Select";
import { societyOptions } from "../schemeLabel";
import { useToast } from "./Toast";
import type { MedicalAid, Patient } from "../types";

/** Today in the pharmacy's own time, to bound a date of birth.
 *
 *  `toISOString` is UTC, which for the two hours after midnight in Harare is
 *  still yesterday — so a baby registered at 00:30 would have a date of birth
 *  the control called tomorrow and refused. The dispensary console carries its
 *  own copy of this for the same reason. */
function todayHere(d = new Date()): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** The ones that are simply typed. The scheme is a list, the date of birth is
 *  a `DateField`, and the name is two boxes; each of those has its own cell.
 *
 *  `absent` is a sentence and never a dash. "Not on file" is a different fact
 *  from "nobody has looked", and a dash says neither — see the house rule.
 */
const TYPED: Record<string, { label: string; absent: string }> = {
  medical_aid_number: { label: "Member no.", absent: "Not on file" },
  dependent_code: { label: "Dependant", absent: "Not set" },
  id_number: { label: "Identity number", absent: "Not on file" },
};

export interface CoverFacts {
  /** The scheme, as a searchable list of the ones this pharmacy bills. */
  scheme: ReactNode;
  /** The member number, typed over in place. */
  memberNumber: ReactNode;
  /** The dependant code, typed over in place. */
  dependant: ReactNode;
  /** Both names, read as one line and opened as two boxes. */
  name: ReactNode;
  /** The date of birth, through the house's own date control. */
  dateOfBirth: ReactNode;
  /** The identity number, typed over in place. */
  idNumber: ReactNode;
  /** A save is in flight, for a screen that wants to say so. */
  saving: boolean;
}

export function usePatientCover(
  patient: Patient | null | undefined,
  onSaved?: (patient: Patient) => void,
): CoverFacts {
  const toast = useToast();
  /** Which field is open, and what has been typed into it. */
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);
  /** The schemes this pharmacy bills, fetched the first time one is asked
   *  for. Not on open: most times a cover panel is opened nobody changes the
   *  scheme, and a dispensary that fetches a list on every patient glance is
   *  a dispensary that feels slow for a list almost nobody reads. */
  const [schemes, setSchemes] = useState<MedicalAid[] | null>(null);

  // The field closes when the patient under it changes, so a draft typed
  // against one person cannot be saved onto the next.
  useEffect(() => { setEditing(null); }, [patient?.id]);

  useEffect(() => {
    if (editing !== "medical_aid_id" || schemes) return;
    let live = true;
    api.get<MedicalAid[]>("/api/medical-aids")
      .then((all) => { if (live) setSchemes(all); })
      .catch(() => {
        if (!live) return;
        // An empty list would read as "this pharmacy bills nobody", which is a
        // different and wrong answer. Say what happened and close the editor.
        toast.error("The schemes could not be loaded. Nothing was changed.");
        setEditing(null);
      });
    return () => { live = false; };
  }, [editing, schemes, toast]);

  /** Keep one changed fact.
   *
   *  Sends the WHOLE record, because `PUT /api/patients/{id}` replaces rather
   *  than patches: anything left out of the body is cleared on the patient. So
   *  it is this patient as the form would send them, with the one field
   *  replaced, through the same two helpers the form itself uses.
   */
  async function save(field: string, value: unknown, said: string) {
    if (!patient) return;
    setEditing(null);
    setSaving(true);
    try {
      const saved = await api.put<Patient>(`/api/patients/${patient.id}`,
        { ...payloadOf(draftOf(patient)), [field]: value });
      onSaved?.(saved);
      toast.ok(`${said} saved.`);
    } catch (e) {
      // Said, and the old value stays on screen, because a value that silently
      // did not save is one somebody will swear they changed.
      toast.error(errorText(e, "That could not be saved. It is unchanged."));
    } finally {
      setSaving(false);
    }
  }

  const held = (field: string) =>
    String((patient as unknown as Record<string, unknown> | null)?.[field] ?? "");

  /** Keep what was typed, when it actually changed. */
  async function keep(field: string) {
    const typed = draft.trim();
    setEditing(null);
    if (typed === held(field)) return;
    await save(field, typed, TYPED[field]?.label ?? "That");
  }

  function typedCell(
    field: "medical_aid_number" | "dependent_code" | "id_number",
  ): ReactNode {
    const spec = TYPED[field];
    if (editing === field) {
      return (
        <input className="pt-edit" autoFocus type="text" aria-label={spec.label}
               value={draft}
               onChange={(e) => setDraft(e.target.value)}
               onBlur={() => void keep(field)}
               onKeyDown={(e) => {
                 if (e.key === "Enter") { e.preventDefault(); void keep(field); }
                 if (e.key === "Escape") { e.preventDefault(); setEditing(null); }
               }} />
      );
    }
    const now = held(field);
    return (
      <span className="pt-typeable"
            title={`Double-click to change the ${spec.label.toLowerCase()}`}
            onDoubleClick={() => { setDraft(now); setEditing(field); }}>
        {now || <span className="muted">{spec.absent}</span>}
      </span>
    );
  }

  /** The scheme: a searchable list of the ones this pharmacy actually bills.
   *
   *  Private is an option rather than a separate control, because "no scheme"
   *  is an answer to the same question and making it a different gesture is
   *  how a patient ends up on the wrong cover.
   */
  function schemeCell(): ReactNode {
    const now = patient?.medical_aid ? patient.medical_aid.name : "Private";
    if (editing === "medical_aid_id") {
      if (!schemes) return <span className="muted">Loading the schemes…</span>;
      return (
        <Select
          value={patient?.medical_aid ? String(patient.medical_aid.id) : ""}
          ariaLabel="Medical aid"
          searchable
          options={[
            { value: "", label: "Private", hint: "Pays for themselves" },
            // ONE ENTRY PER SOCIETY. The currency and the mechanism that
            // split these rows are what the medical aid itself decides, so
            // they are not a question for whoever is correcting a cover
            // panel. Still searched by every row's name, code and fund,
            // so a row's own name still finds its society. See
            // `societyOptions`.
            ...societyOptions(schemes,
                              patient?.medical_aid ? patient.medical_aid.id : ""),
          ]}
          onChange={(v) => {
            const was = patient?.medical_aid ? String(patient.medical_aid.id) : "";
            if (v === was) return setEditing(null);
            void save("medical_aid_id", v === "" ? null : Number(v),
                      v === "" ? "Private patient" : "Medical aid");
          }} />
      );
    }
    return (
      <span className="pt-typeable" title="Double-click to change the medical aid"
            onDoubleClick={() => setEditing("medical_aid_id")}>
        {now}
      </span>
    );
  }

  /** Both names, because a name is one fact to read and two fields to hold.
   *
   *  Shown as one line so it sits opposite the funder's single "Name" row,
   *  and opened as two boxes so neither has to be guessed at. Splitting a
   *  typed line on its last space would have been one box, and it mangles
   *  every name the region actually has in it — van der Merwe, Ncube Moyo,
   *  a double-barrelled surname — which is precisely the kind of quiet
   *  corruption of somebody's record this panel exists to correct.
   *
   *  Both are saved in ONE request. Saved separately, a dispenser correcting
   *  both would send two PUTs, and the second would be built from a patient
   *  the first had already changed.
   */
  function nameCell(): ReactNode {
    const first = held("first_name");
    const last = held("last_name");
    if (editing === "name") {
      const [draftFirst, draftLast] = draft.split("\u0000");
      const keepName = () => {
        setEditing(null);
        const f = (draftFirst ?? "").trim();
        const l = (draftLast ?? "").trim();
        if (f === first && l === last) return;
        if (!f && !l) {
          // A person with no name at all is not a correction, it is a record
          // nobody can find again. Refused rather than saved empty.
          toast.error("A patient needs a name. Nothing was changed.");
          return;
        }
        void (async () => {
          if (!patient) return;
          setSaving(true);
          try {
            const saved = await api.put<Patient>(`/api/patients/${patient.id}`,
              { ...payloadOf(draftOf(patient)), first_name: f, last_name: l });
            onSaved?.(saved);
            toast.ok("Name saved.");
          } catch (e) {
            toast.error(errorText(e, "That could not be saved. It is unchanged."));
          } finally {
            setSaving(false);
          }
        })();
      };
      const onKeys = (e: KeyboardEvent) => {
        if (e.key === "Enter") { e.preventDefault(); keepName(); }
        if (e.key === "Escape") { e.preventDefault(); setEditing(null); }
      };
      return (
        <span className="pt-edit-pair">
          <input className="pt-edit" autoFocus type="text" aria-label="First name"
                 value={draftFirst ?? ""} placeholder="First name"
                 onChange={(e) => setDraft(`${e.target.value}\u0000${draftLast ?? ""}`)}
                 onKeyDown={onKeys} />
          <input className="pt-edit" type="text" aria-label="Surname"
                 value={draftLast ?? ""} placeholder="Surname"
                 onChange={(e) => setDraft(`${draftFirst ?? ""}\u0000${e.target.value}`)}
                 onKeyDown={onKeys} />
          {/* Kept on a press rather than on blur: moving between the two
              boxes is a blur, and saving there would write a half-corrected
              name and close the editor under somebody's hands. */}
          <button type="button" className="btn ghost small" onClick={keepName}>
            Keep
          </button>
        </span>
      );
    }
    const whole = [first, last].filter(Boolean).join(" ");
    return (
      <span className="pt-typeable" title="Double-click to change the name"
            onDoubleClick={() => {
              setDraft(`${first}\u0000${last}`);
              setEditing("name");
            }}>
        {whole || <span className="muted">No name on file</span>}
      </span>
    );
  }

  /** The date of birth, through `DateField` and never a native date input.
   *
   *  The house rule is that no native calendar survives anywhere: they are a
   *  different height from every other control, they are styled by the
   *  operating system rather than by this product, and the one in Chromium
   *  cannot be reached from the keyboard the way the rest of a form can.
   *  `DateField` is the product's own, and it takes a typed date — which is
   *  what anybody entering a birth year in the 1950s actually does.
   */
  function dobCell(): ReactNode {
    const now = held("date_of_birth");
    if (editing === "date_of_birth") {
      return (
        <DateField
          value={draft}
          autoFocus
          ariaLabel="Date of birth"
          // Nobody is born tomorrow, and a date of birth keyed as this year
          // is the commonest wrong one. The control refuses it rather than
          // the funder refusing the claim three weeks later.
          max={todayHere()}
          onChange={(e) => setDraft(e.target.value)}
          onBlur={() => {
            const typed = draft.trim();
            setEditing(null);
            if (typed === now) return;
            void save("date_of_birth", typed || null, "Date of birth");
          }} />
      );
    }
    return (
      <span className="pt-typeable" title="Double-click to change the date of birth"
            onDoubleClick={() => { setDraft(now); setEditing("date_of_birth"); }}>
        {now
          ? fmtDate(now, "Not on file")
          : <span className="muted">Not on file</span>}
      </span>
    );
  }

  return {
    scheme: schemeCell(),
    memberNumber: typedCell("medical_aid_number"),
    dependant: typedCell("dependent_code"),
    name: nameCell(),
    dateOfBirth: dobCell(),
    idNumber: typedCell("id_number"),
    saving,
  };
}
