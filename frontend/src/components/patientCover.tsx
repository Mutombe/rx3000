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
 *  WHY THESE THREE AND NOT THE FUNDER'S FIELDS. The medical-aid panel shows
 *  the funder's own record above ours, and that is theirs: its entire value is
 *  that it can disagree with us. Typing over their answer would make the
 *  screen agree with itself and prove nothing. The scheme, the member number
 *  and the dependant code are ours, they are what a card in somebody's hand is
 *  checked against, and they are the three that are wrong when a funder
 *  refuses a membership that is perfectly in force.
 */
import { ReactNode, useEffect, useState } from "react";
import { api, errorText } from "../api";
import { draftOf, payloadOf } from "./PatientForm";
import Select from "./Select";
import { useToast } from "./Toast";
import type { MedicalAid, Patient } from "../types";

/** The two that are simply typed. The scheme is a list and has its own cell. */
const TYPED: Record<string, { label: string; absent: string }> = {
  medical_aid_number: { label: "Member no.", absent: "Not on file" },
  dependent_code: { label: "Dependant", absent: "Not set" },
};

export interface CoverFacts {
  /** The scheme, as a searchable list of the ones this pharmacy bills. */
  scheme: ReactNode;
  /** The member number, typed over in place. */
  memberNumber: ReactNode;
  /** The dependant code, typed over in place. */
  dependant: ReactNode;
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

  function typedCell(field: "medical_aid_number" | "dependent_code"): ReactNode {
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
            ...schemes.map((s) => ({
              value: String(s.id),
              label: s.name,
              hint: s.scheme_code || undefined,
            })),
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

  return {
    scheme: schemeCell(),
    memberNumber: typedCell("medical_aid_number"),
    dependant: typedCell("dependent_code"),
    saving,
  };
}
