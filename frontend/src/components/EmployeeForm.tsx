/** Adding somebody to the staff file, or correcting their record.
 *
 *  GROUPED THE WAY SOMEBODY IS ACTUALLY TAKEN ON, not the way the table is
 *  laid out. Forty-nine columns in one flat list is a form nobody finishes,
 *  and the half that gets filled in is whichever half is at the top. So it is
 *  five sections in the order the paperwork arrives:
 *
 *    who they are      from the ID they hand over.
 *    the job           what they were taken on to do, and until when.
 *    registration      THE ONE THAT CLOSES A PHARMACY, so it is not buried
 *                      at the bottom with the bank details.
 *    paying them       bank, NSSA, ZIMRA BP. Needed before the first payroll
 *                      and not before.
 *    next of kin       asked once, needed on the worst day.
 *
 *  ONLY TWO FIELDS ARE REQUIRED - a first and a last name. Everything else
 *  can be filled in later, because the alternative is that somebody who
 *  started this morning does not get a record until the file is complete, and
 *  then there is no record at all. A thin record that exists beats a perfect
 *  one that was abandoned halfway down.
 */
import { useState } from "react";
import { Check, UserPlus } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import { useToast } from "./Toast";
import Field, { FormRow, CheckRow } from "./Field";
import Select from "./Select";
import InfoHint from "./InfoHint";

export interface Saved { id: number; name: string }

/** Everything the server will take. Sent whole on a PATCH, because the
 *  endpoint replaces the record - a partial body would blank the fields this
 *  form was not showing. */
export interface Draft {
  first_name: string; last_name: string; other_names: string;
  known_as: string; national_id: string; date_of_birth: string;
  gender: string; marital_status: string;
  phone: string; email: string; address: string; town: string;
  next_of_kin: string; next_of_kin_phone: string;
  next_of_kin_relationship: string;
  job_title: string; department: string;
  employment_type: string; engaged_on: string;
  probation_ends_on: string; contract_ends_on: string;
  status: string; left_on: string; leaving_reason: string;
  registration_body: string; registration_number: string;
  registration_expires_on: string; qualifications: string;
  bank_name: string; bank_branch: string;
  account_name: string; account_number: string;
  nssa_number: string; tax_number: string;
  pension_number: string; medical_aid_number: string;
  paye_applies: boolean; nssa_applies: boolean; tax_note: string;
  notes: string;
}

export const BLANK: Draft = {
  first_name: "", last_name: "", other_names: "", known_as: "",
  national_id: "", date_of_birth: "", gender: "", marital_status: "",
  phone: "", email: "", address: "", town: "",
  next_of_kin: "", next_of_kin_phone: "", next_of_kin_relationship: "",
  job_title: "", department: "", employment_type: "permanent",
  engaged_on: "", probation_ends_on: "", contract_ends_on: "",
  status: "active", left_on: "", leaving_reason: "",
  registration_body: "", registration_number: "",
  registration_expires_on: "", qualifications: "",
  bank_name: "", bank_branch: "", account_name: "", account_number: "",
  nssa_number: "", tax_number: "", pension_number: "",
  medical_aid_number: "", paye_applies: true, nssa_applies: true,
  tax_note: "", notes: "",
};

export default function EmployeeForm({
  existing, employeeId, onClose, onSaved,
}: {
  existing?: Draft;
  employeeId?: number;
  onClose: () => void;
  onSaved: (made: Saved, says: string) => void;
}) {
  const [d, setD] = useState<Draft>(existing ?? BLANK);
  const [err, setErr] = useState("");
  const toast = useToast();
  const editing = employeeId != null;

  function set<K extends keyof Draft>(key: K, value: Draft[K]) {
    setD((old) => ({ ...old, [key]: value }));
  }

  /** Dates go up as null rather than as an empty string.
   *
   *  A blank `<input type="date">` reads "" and the API wants a date or
   *  nothing; sending "" fails validation with a message about date parsing
   *  that tells nobody which of eight date fields was left empty. */
  function body() {
    const out: Record<string, unknown> = { ...d };
    for (const key of ["date_of_birth", "engaged_on", "probation_ends_on",
      "contract_ends_on", "left_on", "registration_expires_on"]) {
      if (!out[key]) out[key] = null;
    }
    return out;
  }

  async function save() {
    if (!d.first_name.trim() || !d.last_name.trim()) {
      setErr("A first and a last name, which is the least that makes a "
             + "record somebody can find again. Everything else can wait.");
      return;
    }
    setErr("");
    try {
      const res = await (editing
        ? api.patch<Saved & { says: string }>(
            `/api/hr/employees/${employeeId}`, body())
        : api.post<Saved & { says: string }>("/api/hr/employees", body()));
      onSaved(res, res.says);
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="emp-title" onClick={onClose}>
      <div className="modal emp-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="attach-head">
          <span className="attach-chip"><UserPlus size={15} weight="bold" /></span>
          <div>
            <h2 id="emp-title">
              {editing ? `${d.first_name} ${d.last_name}`.trim()
                       : "Add somebody to the staff file"}
            </h2>
            <p className="muted">
              A first and a last name is all that is needed now.
              {" "}
              <InfoHint label="Why so little is required">
                A record that exists beats a perfect one that was abandoned
                halfway down. Somebody who started this morning should have a
                record this morning; the bank details are needed before the
                first payroll and not before, and the payroll says so by name
                rather than leaving them off it.
              </InfoHint>
            </p>
          </div>
        </div>

        {err && <p className="alert danger">{err}</p>}

        <div>
          {/* ---- who they are ------------------------------------------ */}
          <h3 className="form-head">Who they are</h3>
          <FormRow>
            <Field label="First name" span={4} required>
              <input value={d.first_name}
                     onChange={(e) => set("first_name", e.target.value)} />
            </Field>
            <Field label="Last name" span={4} required>
              <input value={d.last_name}
                     onChange={(e) => set("last_name", e.target.value)} />
            </Field>
            {/* WHAT PEOPLE ACTUALLY CALL THEM, kept separately from the legal
                name. A payslip and a contract need the name on the ID; the
                screen everybody reads should say the name everybody uses, and
                conflating the two means one of them is wrong somewhere. */}
            <Field label="Known as" span={4}
                   hint="What the shop calls them, if it is not the above">
              <input value={d.known_as}
                     onChange={(e) => set("known_as", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Other names" span={4}>
              <input value={d.other_names}
                     onChange={(e) => set("other_names", e.target.value)} />
            </Field>
            <Field label="National ID" span={4}>
              <input value={d.national_id}
                     onChange={(e) => set("national_id", e.target.value)}
                     placeholder="63-123456A63" />
            </Field>
            <Field label="Date of birth" span={4}>
              <input type="date" value={d.date_of_birth}
                     onChange={(e) => set("date_of_birth", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Phone" span={4}>
              <input value={d.phone}
                     onChange={(e) => set("phone", e.target.value)} />
            </Field>
            <Field label="Email" span={4}>
              <input type="email" value={d.email}
                     onChange={(e) => set("email", e.target.value)} />
            </Field>
            <Field label="Town" span={4}>
              <input value={d.town}
                     onChange={(e) => set("town", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Address" span={12}>
              <input value={d.address}
                     onChange={(e) => set("address", e.target.value)} />
            </Field>
          </FormRow>

          {/* ---- the job ------------------------------------------------ */}
          <h3 className="form-head">The job</h3>
          <FormRow>
            <Field label="Job title" span={4}>
              <input value={d.job_title}
                     onChange={(e) => set("job_title", e.target.value)}
                     placeholder="Pharmacist, dispensary assistant, driver" />
            </Field>
            <Field label="Department" span={4}>
              <input value={d.department}
                     onChange={(e) => set("department", e.target.value)}
                     placeholder="Dispensary, front shop, delivery" />
            </Field>
            <Field label="Engagement" span={4}>
              <Select
                value={d.employment_type}
                onChange={(v) => set("employment_type", v)}
                ariaLabel="Employment type"
                options={[
                  { value: "permanent", label: "Permanent" },
                  { value: "contract", label: "Fixed-term contract" },
                  { value: "casual", label: "Casual" },
                  { value: "locum", label: "Locum" },
                  { value: "attachment", label: "Attachment student" },
                ]}
              />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Started on" span={4}
                   hint="Leave accrues from this date">
              <input type="date" value={d.engaged_on}
                     onChange={(e) => set("engaged_on", e.target.value)} />
            </Field>
            <Field label="Probation ends" span={4}>
              <input type="date" value={d.probation_ends_on}
                     onChange={(e) => set("probation_ends_on", e.target.value)} />
            </Field>
            {/* ONLY MEANINGFUL ON A FIXED TERM, and shown as such rather than
                sitting there inviting somebody to put an end date on a
                permanent job. */}
            <Field
              label="Contract ends"
              span={4}
              hint={d.employment_type === "contract"
                ? "A date that passes without a decision is itself a decision"
                : "Only for a fixed term; a permanent job has no end date"}
            >
              <input type="date" value={d.contract_ends_on}
                     disabled={d.employment_type === "permanent"}
                     onChange={(e) => set("contract_ends_on", e.target.value)} />
            </Field>
          </FormRow>
          {editing && (
            <FormRow>
              <Field label="Standing" span={4}>
                <Select
                  value={d.status}
                  onChange={(v) => set("status", v)}
                  ariaLabel="Employment standing"
                  options={[
                    { value: "active", label: "Active" },
                    { value: "on_leave", label: "On leave" },
                    { value: "suspended", label: "Suspended" },
                    { value: "resigned", label: "Resigned" },
                    { value: "dismissed", label: "Dismissed" },
                    { value: "retired", label: "Retired" },
                  ]}
                />
              </Field>
              <Field label="Last day" span={4}
                     hint="They are still paid for the days they worked">
                <input type="date" value={d.left_on}
                       onChange={(e) => set("left_on", e.target.value)} />
              </Field>
              <Field label="Why they left" span={4}>
                <input value={d.leaving_reason}
                       onChange={(e) => set("leaving_reason", e.target.value)} />
              </Field>
            </FormRow>
          )}

          {/* ---- registration ------------------------------------------ */}
          <h3 className="form-head">
            Professional registration
            {" "}
            <InfoHint label="Why this is not at the bottom">
              A pharmacist whose practising certificate has lapsed may not
              dispense, and it is the pharmacy the regulator acts against, not
              the pharmacist. Certificates here run to the calendar year, so
              every one expires on the same day — the risk is not one person
              forgetting, it is the whole dispensary lapsing at once over a
              public holiday. Put the expiry in and the diary gives sixty
              days' notice.
            </InfoHint>
          </h3>
          <FormRow>
            <Field label="Registered with" span={4}>
              <Select
                value={d.registration_body}
                onChange={(v) => set("registration_body", v)}
                ariaLabel="Registration body"
                clearable
                placeholder="Not registered"
                options={[
                  { value: "", label: "Not registered" },
                  { value: "PCZ", label: "PCZ — Pharmacists Council" },
                  { value: "AHPCZ", label: "AHPCZ — Allied Health" },
                  { value: "MCAZ", label: "MCAZ — Medicines Control" },
                ]}
              />
            </Field>
            <Field label="Registration number" span={4}>
              <input value={d.registration_number}
                     onChange={(e) => set("registration_number", e.target.value)} />
            </Field>
            <Field label="Expires" span={4}
                   hint="Sixty days' notice comes off this date">
              <input type="date" value={d.registration_expires_on}
                     onChange={(e) =>
                       set("registration_expires_on", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Qualifications" span={12}>
              <input value={d.qualifications}
                     onChange={(e) => set("qualifications", e.target.value)}
                     placeholder="BPharm (UZ) 2019" />
            </Field>
          </FormRow>

          {/* ---- paying them ------------------------------------------- */}
          <h3 className="form-head">Paying them</h3>
          <FormRow>
            <Field label="Bank" span={4}>
              <input value={d.bank_name}
                     onChange={(e) => set("bank_name", e.target.value)} />
            </Field>
            <Field label="Branch" span={4}>
              <input value={d.bank_branch}
                     onChange={(e) => set("bank_branch", e.target.value)} />
            </Field>
            <Field label="Account number" span={4}>
              <input value={d.account_number}
                     onChange={(e) => set("account_number", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Account name" span={4}
                   hint="If the account is not in their own name">
              <input value={d.account_name}
                     onChange={(e) => set("account_name", e.target.value)} />
            </Field>
            <Field label="NSSA number" span={4}>
              <input value={d.nssa_number}
                     onChange={(e) => set("nssa_number", e.target.value)} />
            </Field>
            <Field label="ZIMRA BP number" span={4}>
              <input value={d.tax_number}
                     onChange={(e) => set("tax_number", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Pension number" span={6}>
              <input value={d.pension_number}
                     onChange={(e) => set("pension_number", e.target.value)} />
            </Field>
            <Field label="Medical aid number" span={6}>
              <input value={d.medical_aid_number}
                     onChange={(e) => set("medical_aid_number", e.target.value)} />
            </Field>
          </FormRow>
          {/* THE TWO SWITCHES THAT CHANGE EVERY PAYSLIP, so they say what
              turning them off means rather than reading as settings. */}
          <CheckRow checked={d.paye_applies}
                    onChange={(v) => set("paye_applies", v)}>
            PAYE is withheld from their pay
          </CheckRow>
          <CheckRow checked={d.nssa_applies}
                    onChange={(v) => set("nssa_applies", v)}>
            Social security is deducted and matched by the pharmacy
          </CheckRow>
          {(!d.paye_applies || !d.nssa_applies) && (
            <FormRow>
              <Field
                label="Why not"
                span={12}
                hint="Printed on the payslip, so the person reading it knows
                      it is deliberate rather than an error"
              >
                <input value={d.tax_note}
                       onChange={(e) => set("tax_note", e.target.value)}
                       placeholder="Non-resident contractor; taxed at source" />
              </Field>
            </FormRow>
          )}

          {/* ---- next of kin ------------------------------------------- */}
          <h3 className="form-head">
            Next of kin
            {" "}
            <InfoHint label="Why this is asked now">
              It is asked once, on a quiet day, and it is needed on the worst
              one. A pharmacy that has to look for it is looking for it in an
              emergency.
            </InfoHint>
          </h3>
          <FormRow>
            <Field label="Name" span={4}>
              <input value={d.next_of_kin}
                     onChange={(e) => set("next_of_kin", e.target.value)} />
            </Field>
            <Field label="Phone" span={4}>
              <input value={d.next_of_kin_phone}
                     onChange={(e) => set("next_of_kin_phone", e.target.value)} />
            </Field>
            <Field label="Relationship" span={4}>
              <input value={d.next_of_kin_relationship}
                     onChange={(e) =>
                       set("next_of_kin_relationship", e.target.value)} />
            </Field>
          </FormRow>
          <FormRow>
            <Field label="Anything else worth recording" span={12}>
              <input value={d.notes}
                     onChange={(e) => set("notes", e.target.value)} />
            </Field>
          </FormRow>
        </div>

        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" busyLabel="Saving…"
                      onClick={save}>
            <Check size={14} weight="bold" />{" "}
            {editing ? "Save the record" : "Add to the staff file"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
