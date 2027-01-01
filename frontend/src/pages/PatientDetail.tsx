import { howItWasPaid } from "../howPaid";
import PaidBadge from "../components/PaidBadge";
import ModalClose from "../components/ModalClose";
import { useCallback, useEffect, useState } from "react";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import TermSelect from "../components/TermSelect";
import { draftOf, payloadOf } from "../components/PatientForm";
import RecordPage from "../components/RecordPage";
import { Link, useParams } from "react-router-dom";
import { api, fmtDate, fmtDateTime, money, errorText, prefetchRoute } from "../api";
import { rowTone } from "../claimVerdict";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import AiStreamBlock from "../components/AiStreamBlock";
import ConsentPanel from "../components/ConsentPanel";
import PageTabs, { TabDef, usePageTabs } from "../components/PageTabs";
import LabelSheet from "../components/LabelSheet";
import { useLabelPrinter } from "../hooks/useLabelPrinter";
import { MedicalAid, Patient, Prescription, Sale, TimelineEntry } from "../types";
import { DRAFT_SCRIPT } from "../terms";
import Select from "../components/Select";
import { useToast } from "../components/Toast";
import ClaudeIcon from "../components/ClaudeIcon";
import { CalendarBlank, Check, CheckSquare, Eye, PaperPlaneTilt, Paperclip, PencilSimple, PencilSimpleLine, PhoneCall, Plus, Printer, X } from "@phosphor-icons/react";
import ScriptPaper from "../components/ScriptPaper";
import AlterScript from "../components/AlterScript";

import { EntityLink } from "../components/Filters";
import RowLink from "../components/RowLink";
import { usePharmacy } from "../hooks/usePharmacy";
import SharePortalLink, { PortalLink } from "../components/SharePortalLink";
import PatientPortalPreview from "../components/PatientPortalPreview";
import InsuranceStanding from "../components/InsuranceStanding";
import RepeatValue from "../components/RepeatValue";
import Person from "../components/Person";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";
type Tab = "scripts" | "history" | "sales" | "contact" | "tax" | "consent";

interface HistoryLine {
  id: number;
  collected_at: string | null;
  date: string; product: string; strength: string; quantity: number;
  dosage: string; is_repeat: boolean; rx_number: string; dispensed_by: string;
  // The ids behind the three names above. The endpoint held all of them and
  // sent none, so every name in the history table was a dead end.
  product_id: number | null;
  prescription_id: number | null;
  dispensed_by_id: number | null;
  /** WHAT THIS HANDOVER COST AND WHO CARRIED IT.
   *
   *  Four states, and they are not degrees of one thing. `cash` is a line no
   *  funder was asked about. `covered`, `short` and `refused` are three
   *  answers to a question that WAS asked, and a short line is not a lesser
   *  covered one - it is the one somebody has to collect on.
   *
   *  Empty where the dispensing has no sale line behind it at all: a
   *  to-follow handed over later, or a bag withdrawn. Saying "cash" there
   *  would be a claim about money nobody took. */
  paid_by?: "" | "cash" | "covered" | "short" | "refused";
  line_total?: number | null;
  sale_id?: number | null;
  claim_id?: number | null;
  claim_number?: string;
  claim_status?: string;
  /** THE SALE'S SHORTFALL, NOT THE LINE'S, and named that way. A funder
   *  answers a claim as a whole far more often than line by line here, so
   *  splitting it per medicine would be inventing a figure. */
  sale_patient_pays?: number | null;
  currency?: string;
  /** How much paper is already on the script this came off. */
  documents?: number;
}

/** The word on the row, and the colour behind it.
 *
 *  THE WORDS ARE THE COUNTER'S, NOT THE DATABASE'S. "covered" is what a
 *  funder did; "Aid paid" is what the person reading this needs to know.
 *  And a tone is never the only carrier - the word is there in ink for
 *  anyone who cannot tell the two greens apart.
 */
const PAID_BY: Record<string, { word: string; tone: string; why: string }> = {
  cash: { word: "Cash", tone: "is-cash",
          why: "No medical aid was asked about this medicine. The patient "
               + "paid for it at the till." },
  covered: { word: "Aid paid", tone: "is-ok",
             why: "The claim was answered and left nothing at the till." },
  short: { word: "Shortfall", tone: "is-short",
           why: "The claim was answered in part. The rest was asked for at "
                + "the till." },
  refused: { word: "Refused", tone: "is-refused",
             why: "The funder refused the claim, so the whole of it fell to "
                  + "the patient." },
};

export default function PatientDetail() {
  const { id } = useParams();
  const toast = useToast();
  const pharmacy = usePharmacy();
  const [link, setLink] = useState<PortalLink | null>(null);
  /** The reprint dialog, for a till with no printer set — which is also where
   *  the printer gets chosen, so it is the right place to land. */
  const [reprint, setReprint] = useState<number | null>(null);
  /** The script whose paperwork is open, from the history table.
   *
   *  Attaching and reading a script's paper existed only on the dispensing
   *  console - the one place the script is already in somebody's hand. A
   *  funder query six months later starts on the patient, so it is here too,
   *  and it is the same dialog rather than a second one that drifts. */
  const [paperFor, setPaperFor] =
    useState<{ prescriptionId: number; rxNumber: string } | null>(null);
  /** The script being altered, from the prescriptions table. Same modal the
   *  scripts page opens, for the same reason: one way to correct a script. */
  const [alterRx, setAlterRx] = useState<number | null>(null);
  const label = useLabelPrinter(setReprint);
  const [asPatient, setAsPatient] = useState<any | null>(null);
  const [patient, setPatient] = useState<Patient | null>(null);
  const [clinical, setClinical] =
    useState<{ allergies: string; chronic_conditions: string } | null>(null);
  /* NULL UNTIL THE ANSWER LANDS, RATHER THAN EMPTY FROM THE START.
   *
   *  An empty array is a claim: it says this patient has no prescriptions, has
   *  bought nothing, has never been dispensed to. These start as nothing at
   *  all, so the tabs below can tell "we have not been told" apart from "there
   *  is none", and only the second one is ever said out loud. */
  const [scripts, setScripts] = useState<Prescription[] | null>(null);
  const [sales, setSales] = useState<Sale[] | null>(null);
  const [history, setHistory] = useState<HistoryLine[] | null>(null);
  const [tax, setTax] = useState<any>(null);
  const [log, setLog] = useState<TimelineEntry[] | null>(null);
  const [logForm, setLogForm] = useState(
    { activity_type: "call", subject: "", body: "", due_at: "" });
  /* FIVE READS, NOT ONE OF THEM CAUGHT.
   *
   *  This is a patient's clinical record, and its three tabs said "No
   *  prescriptions on file", "Nothing dispensed yet" and "No purchases yet"
   *  whether the answer was nought or the question was never asked. A dispenser
   *  checks this screen before handing medicine over; being told a patient has
   *  had nothing when they have had six months of it is the worst sentence in
   *  this product. The tab counts read nought for the same reason, so nobody
   *  even opened the tab to find out.
   *
   *  `missing` names the parts that could not be read, so each section can say
   *  so in its own words and the counts can go blank rather than lie. */
  const [missing, setMissing] = useState<Record<string, boolean>>({});
  const lost = (part: string) => () => setMissing((m) => ({ ...m, [part]: true }));

  const TABS: TabDef<Tab>[] = [
    { key: "scripts", label: "Prescriptions",
      count: missing.scripts ? undefined : scripts?.length ?? null },
    { key: "history", label: "Dispensing History",
      count: missing.history ? undefined : history?.length ?? null },
    { key: "sales", label: "Purchases",
      count: missing.sales ? undefined : sales?.length ?? null },
    // Every conversation this pharmacy has had with them. The record of the
    // medicine was here; the record of the phone calls about it was not, so
    // "I rang her twice about that repeat" lived in one person's memory.
    { key: "contact", label: "Contact log", count: log?.length ?? null },
    { key: "tax", label: "Tax statement" },
    // On the patient record, because that is where somebody stands when they
    // say "stop sending me those" — not buried in a settings screen.
    { key: "consent", label: "Consent" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "scripts");

  /** The two reads a dialog on this page can invalidate.
   *
   *  NAMED, BECAUSE SOMETHING NOW CHANGES THEM. Filing paper against a script
   *  changes the count on its row; altering a script changes the row itself.
   *  Both used to be impossible from here, so the page loaded once and was
   *  right for ever. A dialog that changes a record and leaves the list
   *  behind it stale is worse than one that cannot change it at all: the
   *  screen then disagrees with the thing the person just did.
   */
  const reloadHistory = () =>
    api.get<HistoryLine[]>(`/api/reports/patient/${id}/history`)
      .then(setHistory).catch(lost("history"));
  const reloadAll = () => Promise.all([
    api.get<Prescription[]>(`/api/prescriptions?patient_id=${id}`)
      .then(setScripts).catch(lost("scripts")),
    reloadHistory(),
  ]);

  useEffect(() => {
    setMissing({});
    api.get<Patient>(`/api/patients/${id}`).then(setPatient).catch(lost("patient"));
    api.get<Prescription[]>(`/api/prescriptions?patient_id=${id}`)
      .then(setScripts).catch(lost("scripts"));
    api.get<Sale[]>(`/api/patients/${id}/sales`).then(setSales).catch(lost("sales"));
    void reloadHistory();
    api.get(`/api/reports/patient/${id}/tax`).then(setTax).catch(lost("tax"));
    loadLog();
  }, [id]);

  /* ABOVE THE REFUSAL BELOW, AND IT HAS TO BE. React counts the hooks a
     component calls and requires the same number every render, so a hook
     after an early return is one fewer the moment that return is taken: the
     screen throws error #300 and goes blank instead of saying what went
     wrong. A page written to explain a failure politely cannot survive it. */
  /** The schemes this pharmacy bills, asked for the first time somebody opens
   *  the cover for editing and not before: most visits to a record do not
   *  touch it, and a page that fetches a list nobody reads is a page that
   *  feels slow for no one's benefit. */
  const [schemes, setSchemes] = useState<MedicalAid[] | null>(null);
  const loadSchemes = useCallback(() => {
    if (schemes) return;
    api.get<MedicalAid[]>("/api/medical-aids").then(setSchemes).catch(() => {
      // An empty list reads as "this pharmacy bills nobody", which is a
      // different and wrong answer, so it stays null and says so.
      toast.error("The schemes could not be loaded.");
    });
  }, [schemes, toast]);

  if (!patient && missing.patient)
    return (
      <div className="page">
        <div className="alert error">This patient&rsquo;s record could not be read.</div>
        <p data-said className="muted pad">
          Nothing on this screen is a statement about them. Check the connection
          and open the record again.
        </p>
      </div>
    );

  /* THE PAGE USED TO WAIT ON THE PATIENT BEFORE DRAWING ANY OF ITSELF.
   *
   * A `DetailSkeleton` stood here and threw the whole screen away until the
   * record came back: the trail, the word Patient, the six tab names, the
   * identifier labels, the three buttons, the heading of every card and the
   * column heads of all four tables. None of that is an answer from the
   * server. Every one of those words is written a few lines below this and is
   * the same for every patient who has ever been opened, so withholding them
   * bought nothing and cost the reader the one thing the screen could have
   * told them for free: what they were waiting for.
   *
   * So the render below runs with `patient` possibly null. Only the values
   * pulse. */

  function loadLog() {
    api.get<TimelineEntry[]>(`/api/crm/timeline?patient_id=${id}`)
      // A patient nobody has ever rung has no timeline, and that is not an
      // error worth showing anybody.
      .then(setLog).catch(() => setLog([]));
  }

  async function logContact() {
    try {
      await api.post("/api/crm/activities", {
        activity_type: logForm.activity_type,
        subject: logForm.subject.trim(),
        body: logForm.body.trim(),
        // A date turns it from something that happened into something owed.
        due_at: logForm.due_at ? `${logForm.due_at}T09:00:00` : null,
        patient_id: Number(id),
      });
      toast.ok(logForm.due_at ? "Saved, and it will come up on that date."
                              : "Logged against this patient.");
      setLogForm({ activity_type: "call", subject: "", body: "", due_at: "" });
      loadLog();
    } catch (e) {
      toast.error(errorText(e, "That could not be logged. Nothing was saved."));
    }
  }

  /** Open the share sheet, rather than copying silently.
   *
   *  This used to put the URL on the clipboard and say so in a toast, which
   *  asks the person at the counter to remember the number, open WhatsApp,
   *  find the chat and paste — four steps with a patient standing there, and
   *  the message that eventually goes is a bare URL nobody opens.
   */
  async function sendPortalLink() {
    try {
      setLink(await api.post<PortalLink>(
        `/api/portal-admin/links/patient/${id}`));
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  /** See the portal as they see it.
   *
   *  "It does not show my tablets" cannot be answered from a description, and
   *  asking the patient to read their code down the telephone teaches them to
   *  give it away. Their record, through a staff session already audited.
   */
  async function viewAsPatient() {
    try {
      setAsPatient(await api.get<any>(
        `/api/portal-admin/patient/${id}/preview`));
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  function openClinical() {
    if (!patient) return;
    setClinical({
      allergies: patient.allergies ?? "",
      chronic_conditions: patient.chronic_conditions ?? "",
    });
  }

  /** Save the two clinical fields without disturbing the rest of the record.
   *
   *  The patient endpoint replaces the whole object, so this sends the patient
   *  it already has with the two fields changed. Sending only the two would
   *  answer 422 for the missing name, and worse, a partial write here would
   *  quietly blank a caregiver's phone number.
   */
  /** Keep one changed fact, from wherever on this page it was changed.
   *
   *  `PUT /api/patients/{id}` REPLACES rather than patches: anything left out
   *  of the body is cleared on the patient. So the whole record goes, with the
   *  one field swapped, through the same two helpers the form itself uses —
   *  which is also what stops this drifting from the form as the form grows.
   */
  async function saveOne(field: string, value: unknown) {
    if (!patient) return;
    const saved = await api.put<Patient>(`/api/patients/${patient.id}`,
      { ...payloadOf(draftOf(patient)), [field]: value });
    setPatient(saved);
  }


  async function saveClinical() {
    if (!patient || !clinical) return;
    try {
      // Closed before the write, not after it. A record being created
      // or edited costs a click if it fails, and the list is what
      // confirms it either way.
      setClinical(null);
      const saved = await api.put<Patient>(`/api/patients/${patient.id}`, {
        ...patient,
        medical_aid_id: patient.medical_aid_id ?? null,
        allergies: clinical.allergies,
        chronic_conditions: clinical.chronic_conditions,
      });
      setPatient(saved);
      toast.ok("Updated.");
    } catch (e) {
      // Said once. The second half repeated the first and added nothing.
      toast.error(errorText(e, "That could not be saved."));
    }
  }

  /** The medical expense statement, as something a patient can hand to ZIMRA.
   *
   *  A tax authority is the least forgiving reader a pharmacy has. A screen
   *  print with a browser header on it is not a statement from a pharmacy; it
   *  is a picture of one, and a patient who submits it gets the deduction
   *  refused and comes back cross. This is the same figures on the pharmacy's
   *  letterhead, addressed to the patient, with the tax year stated.
   */
  async function printTaxStatement() {
    if (!tax) return;
    const head = await letterhead();
    printDocument(head, {
      kind: "Medical expense statement",
      to: [patient ? `${patient.first_name} ${patient.last_name}` : "Patient",
           patient?.address ?? "", patient?.phone ?? ""].filter(Boolean),
      meta: [
        { label: "Tax year", value: String(tax.tax_year) },
        { label: "Total spent", value: money(tax.total_spent) },
        { label: "Medical aid paid", value: money(tax.total_medical_aid_paid) },
        { label: "Out of pocket", value: money(tax.total_out_of_pocket),
          strong: true },
      ],
      columns: [
        { key: "date", label: "Date", width: "24mm" },
        { key: "invoice", label: "Invoice", width: "28mm" },
        { key: "items", label: "Dispensed" },
        { key: "total", label: "Total", numeric: true, width: "24mm" },
        { key: "aid", label: "Aid paid", numeric: true, width: "24mm" },
        { key: "own", label: "Out of pocket", numeric: true, width: "28mm" },
      ],
      rows: tax.lines.map((l: any) => ({
        date: l.date, invoice: l.invoice, items: l.items.join(", "),
        total: money(l.total), aid: money(l.medical_aid_paid),
        own: money(l.out_of_pocket),
      })),
      totals: {
        items: "Total for the year",
        total: money(tax.total_spent),
        aid: money(tax.total_medical_aid_paid),
        own: money(tax.total_out_of_pocket),
      },
      note: "Issued at the patient's request in support of a medical expenses "
          + "claim. Only amounts actually paid by the patient appear in the "
          + "out-of-pocket column.",
    });
  }

  return (
    <RecordPage
      loading={!patient}
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Patients", to: "/patients" },
              { label: patient
                  ? `${patient.first_name} ${patient.last_name}`
                  : "Opening the record" }]}
      eyebrow="Patient"
      title={patient ? `${patient.first_name} ${patient.last_name}` : null}
      /* WAS ONE GREY LINE WITH DOTS BETWEEN FIVE DIFFERENT KINDS OF FACT.
         "PT260900073 · DOB 03 Mar, 1979 · 07719116611 · AHSS Zimbabwe
         #HD-1166 · 0 loyalty pts" is a sentence to be read, not a set of
         fields to be scanned: nothing said which number was the profile
         number, so the eye had to parse the format of each one to find out.
         A counter assistant reads this header to quote a number down a
         telephone. */
      /* The optional identifiers keep their labels while the record is on its
         way. Which of them this patient carries is an answer; that a patient
         record has a profile number and an ID number is not. */
      meta={[
        ...(!patient || patient.profile_number
          ? [{ label: "Profile", value: patient?.profile_number ?? "", mono: true }]
          : []),
        ...(!patient || patient.id_number
          ? [{ label: "ID number", value: patient?.id_number ?? "", mono: true,
               edit: patient && {
                 label: "ID number", current: patient.id_number ?? "",
                 save: (v: string) => saveOne("id_number", v),
               } || undefined }]
          : []),
        { label: "Date of birth",
          value: patient ? fmtDate(patient.date_of_birth) : "",
          edit: patient && {
            label: "Date of birth", kind: "date" as const,
            current: patient.date_of_birth ?? "",
            save: (v: string) => saveOne("date_of_birth", v || null),
          } || undefined },
        { label: "Phone",
          value: !patient ? ""
            : patient.phone
            ? <a href={`tel:${patient.phone}`}>{patient.phone}</a>
            : <span className="muted">Not on file</span>,
          edit: patient && {
            label: "Phone", kind: "tel" as const, current: patient.phone ?? "",
            save: (v: string) => saveOne("phone", v),
          } || undefined },
        // Plain text: there is no scheme record to open. Every other kind on
        // this header has a page behind it, and inventing a link that goes
        // nowhere is worse than a name that does not pretend to be one.
        // THE SCHEME, CHANGED HERE. A patient changing cover is the single
        // most common correction a pharmacy makes to a record, and it was six
        // steps and two page loads away from the screen that shows it.
        { label: "Medical aid",
          value: !patient ? ""
            : patient.medical_aid
            // AND WHAT THE FUNDER SAYS ABOUT IT, not just what we hold.
            //
            // The name and the number are this pharmacy's own record, and
            // being able to read them back says nothing about whether the
            // card works. The mark asks the funder - and asking is what
            // writes `funder_fund_code`, the fund their own platform names.
            // Everything downstream reads that column: the fingerprint, the
            // claim and the price. Until it was asked somewhere other than
            // the dispensing counter, a patient registered at the front desk
            // reached their first fingerprint with it empty, and the print
            // went under a guessed fund. Not one of eighteen sent that way
            // matched.
            //
            // The explanation lives behind the icon, which is where a
            // standing explanation belongs by the tenth visit.
            ? <span className="pd-cover">
                {`${patient.medical_aid.name} #${patient.medical_aid_number}`}
                <InsuranceStanding patientId={patient.id} variant="icon" />
              </span>
            : <span className="muted">Private patient</span>,
          edit: patient && {
            label: "Medical aid", kind: "select" as const,
            onOpen: loadSchemes,
            current: patient.medical_aid ? String(patient.medical_aid.id) : "",
            options: [
              { value: "", label: "Private", hint: "Pays for themselves" },
              ...(schemes ?? []).map((s) => ({
                value: String(s.id), label: s.name,
                hint: s.scheme_code || undefined,
              })),
            ],
            save: (v: string) =>
              saveOne("medical_aid_id", v === "" ? null : Number(v)),
          } || undefined },
        { label: "Loyalty",
          value: patient ? `${patient.loyalty_points} pts` : "" },
      ]}
      actions={
        <>
          {/* The patient travels with the link. This was a bare `/dispense`,
              so pressing it from somebody's record opened an empty dispensary
              and the first thing you did was search for the person you had
              just been reading about. */}
          <Link to={patient ? `/dispense?patient=${patient.id}` : "/dispense"}
                className="btn primary"><Plus size={14} weight="bold" /> 
            New script
          </Link>
          <button className="btn secondary" onClick={viewAsPatient}><Eye size={14} weight="bold" /> 
            See it as they do
          </button>
          <button className="btn secondary" onClick={sendPortalLink}><PaperPlaneTilt size={14} weight="bold" /> 
            Send portal link
          </button>
        </>
      }
    >
      {/* Registered although they matched somebody already on file. Said on the
          record itself, so whoever next opens either one can check, and a merge
          review has somewhere to start. */}
      {patient?.possible_duplicate_of_id && (
        <div className="alert warn dup-flag" role="note">
          <span>
            Registered as a different person from a patient they matched.{" "}
            <Link to={`/patients/${patient.possible_duplicate_of_id}`}>Open that record</Link>{" "}
            to compare before relying on either history.
          </span>
        </div>
      )}

      {/* The banner is where anybody looks for this, so it is also where it is
          changed. Editing a patient's allergies used to be possible only from a
          small icon on the list page, and once the list rows became links,
          clicking a patient took you here, to a screen that showed the allergy
          and gave you no way to correct it. */}
      {!patient ? (
        /* Whether somebody is allergic to anything is the single worst thing
           on this screen to be wrong about, so the line holds its place and
           says nothing at all until the record is actually in. */
        <p className="muted"><Figure ready={false} w="38ch">{null}</Figure></p>
      ) : (patient.allergies || patient.chronic_conditions) ? (
        <div className="error-banner">
          {patient.allergies && <>⚠ Allergies: <b>{patient.allergies}</b>&nbsp;&nbsp;</>}
          {patient.chronic_conditions && <>· Chronic: {patient.chronic_conditions}</>}
          <button className="btn ghost small" onClick={openClinical}><PencilSimple size={14} weight="bold" /> Change</button>
        </div>
      ) : (
        <p className="muted">
          No allergies or chronic conditions recorded.{" "}
          <button className="btn ghost small" onClick={openClinical}><Check size={14} weight="bold" /> Record them</button>
        </p>
      )}

      {clinical && patient && (
        <div className="modal-backdrop" onClick={() => setClinical(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
          <ModalClose onClose={() => setClinical(null)} />
            <h2>{patient.first_name} {patient.last_name}
              <InfoHint>
                Both of these are read by the system, not only by people. An
                allergy here stops a dispensing of anything that matches it,
                and a chronic condition moves this patient's repeats up the
                queue. So they are picked from a list rather than typed, and a
                spelling cannot quietly switch the check off.
              </InfoHint>
            </h2>
            <label className="field">
              Allergies
              <TermSelect
                kind="allergy"
                value={clinical.allergies}
                onChange={(v) => setClinical({ ...clinical, allergies: v })}
                placeholder="Search allergies, or add a new one"
              />
            </label>
            <label className="field">
              Chronic conditions
              <TermSelect
                kind="condition"
                value={clinical.chronic_conditions}
                onChange={(v) => setClinical({ ...clinical, chronic_conditions: v })}
                placeholder="Search conditions, or add a new one"
              />
            </label>
            <div className="modal-actions">
              <BusyButton onClick={saveClinical}>Save</BusyButton>
            </div>
          </div>
        </div>
      )}

      <div className="card">
        <h3><ClaudeIcon size={16} /> AI clinical summary</h3>
        <AiStreamBlock
          path={`/api/ai/patient-summary/${id}/stream`}
          label="Generate summary"
          title="Patient summary"
          context={`Patient #${id}`}
          empty="A hand-over summary of this patient's medication history and counselling points, written as it is thought."
        />
      </div>

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {tab === "scripts" && (
        <div className="card">
          {/* Read before said: could not be read, then not told yet, then
              genuinely none. A screen that has not been answered must never
              report that there is nothing. */}
          {missing.scripts ? (
            <div className="empty">
              The prescriptions could not be read. This is not a statement that
              they have none on file.
            </div>
          ) : (
            <>
              {/* ONE HEAD, HOWEVER MANY SCRIPTS.
                  Every script used to carry its own table and its own copy of
                  these seven headings, which tied the column names to a number
                  only the server knows: how many scripts there are. So the one
                  part of this tab that is written down here could not be drawn
                  until the answer landed. Each script is a `<tbody>` under a
                  single head now, so the names are on screen from the first
                  frame and the columns line up down the whole record instead
                  of being measured afresh under every Rx number. */}
              <table className="set-close">
                {/* What each line is worth per collection, and what the rest of
                    the script is worth behind it. A patient record that lists
                    four repeats and no money cannot answer the one question a
                    shop asks about a patient. What they are worth if they keep
                    coming back, and what walks out with them if they do not. */}
                <thead><tr>{/* The count, the repeats, the date and the refill setting know their
                      size. The medicine and its directions do not, and the
                      directions are the longest text on this screen. */}
                  <Th>Medication</Th>
                  <Th className="wrap">Dosage</Th>
                  <Th className="num rx-qty">Qty</Th>
                  <Th className="rx-repeats">Repeats</Th>
                  <Th className="num">Worth</Th>
                  <Th className="rx-next">Next repeat</Th>
                  <Th className="rx-refill">Auto-refill</Th>
                </tr></thead>
                {!scripts ? <GhostRows cols={7} rows={3} /> : scripts.map((rx) => (
                  <tbody key={rx.id}>
                    {/* The number was plain text on the one screen where
                        somebody is looking at a patient's scripts and wants to
                        open one. Every other screen in the product links an Rx
                        number; this did not. An N-Repeat carries a draft
                        reference instead of an Rx number, and rendered blank
                        here, so a half-captured script showed as a date and a
                        doctor with nothing to identify it. */}
                    {/* THE CONTROLS GET A COLUMN, like every other row of
                        controls in the product. They were trailing the
                        doctor's name inside a `colSpan={7}` cell, so their
                        position moved with the length of the prescriber's
                        name and nothing lined up down the table - reported
                        as "i dont see any order here, should action buttons
                        be in their own column". */}
                    <tr className="rx-script">
                      <td colSpan={6}>
                        <EntityLink kind="prescription" id={rx.id}>
                          <b className="script-id">
                            {rx.rx_number || rx.draft_ref || `#${rx.id}`}
                          </b>
                        </EntityLink>
                        {!rx.rx_number && (
                          <span className="badge warn set-beside">
                            {DRAFT_SCRIPT}
                          </span>
                        )}
                        {" · "}{fmtDate(rx.date_prescribed)} · {rx.doctor?.name}
                      </td>
                      <td className="actions rx-script-acts">
                        {/* This went to the browser's print dialog and
                            nowhere else, on a till with a label roll plugged
                            into it. Held-back labels are still named rather
                            than silently missing from the sheet, which is
                            what `sendLabels` returns them for: somebody is
                            standing there with the box. */}
                        <button className="ghost small"
                                disabled={label.busy(rx.id)}
                                onClick={() => void label.print(rx.id)}
                                aria-label={label.says} title={label.says}>
                          <Printer size={13} weight="bold" />
                        </button>
                        {/* CORRECT IT FROM HERE, which is where somebody
                            reading a patient's scripts notices the thing
                            that is wrong. Until now they had to find the
                            script again on another screen to change a
                            quantity or a direction.

                            THE SAME DIALOG THE SCRIPTS PAGE OPENS, opened
                            the same way - straight onto this row's script,
                            so its picker is skipped. Somebody who pressed
                            Alter on a script has already said which one
                            they mean, and a second editor for one script is
                            a second place for the two to disagree.

                            NOT ON A DRAFT. `alter_script` refuses one in
                            words - "This is still a draft, edit it rather
                            than altering it" - so offering the button there
                            is offering a refusal. */}
                        {!!rx.rx_number && (
                          <button className="ghost small"
                                  onClick={() => setAlterRx(rx.id)}
                                  aria-label={`Alter ${rx.rx_number}`}
                                  title={"Correct this script - a quantity, "
                                         + "the directions, the diagnosis, or "
                                         + "the medicine itself"}>
                            <PencilSimpleLine size={13} weight="bold" />
                          </button>
                        )}
                      </td>
                    </tr>
                    {rx.items.map((i) => (
                      <tr key={i.id}>
                        <td><EntityLink kind="product" id={i.product_id}>{i.product?.name} {i.product?.strength}</EntityLink></td>
                        {/* Directions are a sentence, not a value. Truncated to
                            fit a column they lose the half that says when and
                            how, so this one wraps — the opt-out the table system
                            keeps for exactly this. */}
                        <td className="wrap">{i.dosage_instructions || "none"}</td>
                        <td className="num">{i.quantity}</td>
                        <td>{i.repeats_used}/{i.repeats_allowed}</td>
                        <td className="num">
                          <RepeatValue
                            value={(i.product?.unit_price ?? 0) * (i.quantity ?? 0)}
                            remaining={(i.product?.unit_price ?? 0) * (i.quantity ?? 0)
                              * Math.max(0, (i.repeats_allowed ?? 0) - (i.repeats_used ?? 0))} />
                        </td>
                        <td>{fmtDate(i.next_repeat_date)}</td>
                        <td>{i.auto_refill ? <span className="badge ok">Yes</span> : "none"}</td>
                      </tr>
                    ))}
                  </tbody>
                ))}
              </table>
              {scripts && scripts.length === 0 && (
                <div className="empty">No prescriptions on file</div>
              )}
            </>
          )}
        </div>
      )}

      {tab === "history" && (
        <div className="card">
          <table>
            <thead><tr><Th>Date</Th><Th>Medication</Th><Th className="num">Qty</Th><Th>Dosage</Th><Th>Type</Th><Th>Paid</Th><Th className="num">Charged</Th><Th>Script</Th>{/* THE PAPERCLIP GETS A COLUMN OF ITS OWN.
                    It sat inside the Script cell and was invisible: that cell
                    ellipsises a long Rx number and the button went with the
                    overflow, so the one control added to this table could not
                    be reached. A column cannot be clipped by its neighbour. */}
              <Th className="hist-paper-col" aria-label="Paper on the script" />
              <Th>By</Th></tr></thead>
            {!history ? <GhostRows cols={10} rows={3} /> : (
            <tbody>
              {history.map((h, i) => (
                // Every name in this row is a record. They were all printed as
                // text while the endpoint held the ids and sent none of them,
                // so "which script was this?" meant leaving the patient and
                // searching by number.
                // The row opens the handover itself. Every name on it opened
                // something and the row opened nothing, which is the same
                // fault the comment above describes, one level up.
                /* AND THE MARK DOWN THE LEFT, the same one the dispensing
                   history draws, from the same function - see
                   `claimVerdict`. The Paid column beside it is the word; this
                   is what carries at arm's length while scrolling. A handover
                   with no claim behind it gets no mark, which is itself the
                   answer to "was there a claim on this one". */
                <RowLink key={i} to={`/dispensings/${h.id}`}
                         className={rowTone(h.claim_status || "",
                                            h.sale_patient_pays || 0)}
                         prefetch={prefetchRoute}>
                  <td>{fmtDateTime(h.date)}</td>
                  <td>
                    <EntityLink kind="product" id={h.product_id}>
                      {h.product} {h.strength}
                    </EntityLink>
                  </td>
                  <td className="num">{h.quantity}</td>
                  <td>{h.dosage}</td>
                  <td>{h.is_repeat ? <span className="badge">Repeat</span> : <span className="badge muted">Original</span>}</td>
                  {/* WHO CARRIED IT. The history said what left the shelf and
                      nothing about the money, so "did the aid cover this?" -
                      the question a counter actually asks of a patient's
                      past - meant opening every handover in turn.

                      The claim number is on the word where there is one, so
                      the row goes to the claim as well as to the handover. */}
                  <td>
                    {h.paid_by && PAID_BY[h.paid_by] ? (
                      <span className={`hist-paid ${PAID_BY[h.paid_by].tone}`}
                            title={PAID_BY[h.paid_by].why
                                   + (h.claim_number
                                      ? ` Claim ${h.claim_number}.` : "")}>
                        {PAID_BY[h.paid_by].word}
                      </span>
                    ) : (
                      /* NEVER A DASH. A handover with no sale behind it is a
                         to-follow or a withdrawn bag, and the row says which
                         kind of nothing it is. */
                      <span className="muted" title={"Nothing was charged for "
                        + "this handover - it has no sale line behind it, so "
                        + "it is a to-follow or a bag that was taken back."}>
                        Not charged
                      </span>
                    )}
                  </td>
                  <td className="num">
                    {h.line_total === null || h.line_total === undefined
                      ? <span className="muted">not charged</span>
                      : money(h.line_total)}
                    {/* AND WHAT THE TILL ASKED FOR, where the aid left
                        something. The figure is the SALE's, not this line's -
                        a funder answers the claim as a whole far more often
                        than line by line - so it says so rather than
                        pretending to be per medicine. */}
                    {h.paid_by === "short" && !!h.sale_patient_pays && (
                      <small className="hist-shortfall"
                             title={"What the till asked for on the whole "
                                    + "sale behind this handover, not this "
                                    + "medicine alone."}>
                        {money(h.sale_patient_pays)} at the till
                      </small>
                    )}
                  </td>
                  <td className="mono">
                    <EntityLink kind="prescription" id={h.prescription_id}>
                      {h.rx_number}
                    </EntityLink>
                  </td>
                  {/* THE PAPER, FROM THE HISTORY. Attaching and reading a
                      script's paperwork existed only on the dispensing
                      console, which is the one place the script is already
                      in somebody's hand. A query six months later starts
                      here. The count is on the button so it answers
                      "is there any" before it is pressed. */}
                  <td className="hist-paper-col">
                    {!!h.prescription_id && (
                      <button type="button" className="hist-paper"
                              title={h.documents
                                ? `${h.documents} on file for this script`
                                : "Nothing is filed against this script yet"}
                              aria-label={h.documents
                                ? `${h.documents} document(s) on ${h.rx_number}`
                                : `Attach paper to ${h.rx_number}`}
                              onClick={(e) => {
                                e.preventDefault(); e.stopPropagation();
                                setPaperFor({ prescriptionId: h.prescription_id!,
                                              rxNumber: h.rx_number });
                              }}>
                        <Paperclip size={12} weight="bold" />
                        {h.documents ? ` ${h.documents}` : ""}
                      </button>
                    )}
                  </td>
                  <td>
                    <EntityLink kind="staff" id={h.dispensed_by_id}><Person name={h.dispensed_by} /></EntityLink>
                  </td>
                </RowLink>
              ))}
            </tbody>
            )}
          </table>
          {missing.history ? (
            <div className="empty">
              The dispensing history could not be read. Do not treat this as a
              patient who has had nothing; reload before dispensing.
            </div>
          ) : history?.length === 0 && (
            <div className="empty">Nothing dispensed yet</div>
          )}
        </div>
      )}

      {tab === "sales" && (
        <div className="card">
          <table>
            <thead><tr><Th>Date</Th><Th>Invoice</Th><Th>Items</Th><Th>Payment</Th><Th className="num">Total</Th><Th>Status</Th></tr></thead>
            {!sales ? <GhostRows cols={6} rows={3} /> : (
            <tbody>
              {sales.map((s) => (
                <tr key={s.id}>
                  <td>{fmtDateTime(s.created_at)}</td>
                  <td className="mono">
                    <EntityLink kind="sale" id={s.id}>{s.sale_number}</EntityLink>
                  </td>
                  <td>{s.items.map((i) => i.description).join(", ")}</td>
                  <td><PaidBadge sale={s} /></td>
                  <td className="num">{money(s.total)}</td>
                  <td><span className={`badge ${s.status === "paid" ? "ok" : s.status === "void" ? "danger" : "warn"}`}>{s.status}</span></td>
                </tr>
              ))}
            </tbody>
            )}
          </table>
          {missing.sales ? (
            <div className="empty">
              The purchases could not be read, so this is not a statement that
              they have bought nothing.
            </div>
          ) : sales?.length === 0 && (
            <div className="empty">No purchases yet</div>
          )}
        </div>
      )}

      {tab === "tax" && missing.tax && (
        <div className="empty">
          The tax statement could not be produced. Nothing here is a figure
          about what they have spent.
        </div>
      )}
      {tab === "tax" && !missing.tax && (
        <div className="card">
          {/* The statement's own words, the three tile labels and the six
              column heads are the same on every patient's tax year. Only the
              year and the figures are an answer. */}
          <h3>
            Medical expense statement, tax year{" "}
            <Figure ready={!!tax} w="4ch">{tax?.tax_year}</Figure>
          </h3>
          <div className="grid cols-3" style={{ margin: "14px 0" }}>
            <div className="card stat"><div className="label">Total spent</div><div className="value"><Figure ready={!!tax} w="9ch">{tax && money(tax.total_spent)}</Figure></div></div>
            <div className="card stat"><div className="label">Medical aid paid</div><div className="value"><Figure ready={!!tax} w="9ch">{tax && money(tax.total_medical_aid_paid)}</Figure></div></div>
            <div className="card stat"><div className="label">Out of pocket</div><div className="value accent"><Figure ready={!!tax} w="9ch">{tax && money(tax.total_out_of_pocket)}</Figure></div></div>
          </div>
          <table>
            <thead><tr><Th>Date</Th><Th>Invoice</Th><Th>Items</Th><Th className="num">Total</Th><Th className="num">Aid paid</Th><Th className="num">Out of pocket</Th></tr></thead>
            {!tax ? <GhostRows cols={6} rows={3} /> : (
            <tbody>
              {tax.lines.map((l: any, i: number) => (
                <tr key={i}>
                  <td>{l.date}</td><td className="mono">{l.invoice}</td>
                  <td>{l.items.join(", ")}</td>
                  <td className="num">{money(l.total)}</td>
                  <td className="num">{money(l.medical_aid_paid)}</td>
                  <td className="num">{money(l.out_of_pocket)}</td>
                </tr>
              ))}
            </tbody>
            )}
          </table>
          <div className="set-below">
            <button className="secondary" disabled={!tax}
                    onClick={printTaxStatement}>
              Print statement
            </button>
          </div>
        </div>
      )}

      {tab === "contact" && (
        <>
          <div className="card">
            <div className="card-head">
              <h3>Log a contact</h3>
              <span className="muted small">
                Whoever picks this record up next reads what you write here.
              </span>
            </div>
            <div className="form-row">
              <div className="field">
                <label>What happened</label>
                <Select
                  value={logForm.activity_type}
                  onChange={(v) => setLogForm({ ...logForm, activity_type: v })}
                  options={[
                    { value: "call", label: "Phone call" },
                    { value: "sms", label: "Text message" },
                    { value: "email", label: "Email" },
                    { value: "meeting", label: "Spoke at the counter" },
                    { value: "note", label: "Note" },
                    { value: "task", label: "Something to do" },
                  ]}
                />
              </div>
              <div className="field">
                <label>In a line</label>
                <input
                  value={logForm.subject}
                  onChange={(e) => setLogForm({ ...logForm, subject: e.target.value })}
                  placeholder="e.g. Rang about the metformin repeat. No answer"
                />
              </div>
              <div className="field">
                <label>Come back to it on</label>
                <DateField value={logForm.due_at}
                       onChange={(e) => setLogForm({ ...logForm, due_at: e.target.value })} />
                <span className="field-hint">
                  {logForm.due_at
                    ? "It stays open until somebody ticks it off."
                    : "Leave empty if it is already done."}
                </span>
              </div>
            </div>
            <div className="field">
              <label>Anything else</label>
              <textarea rows={2} value={logForm.body}
                        onChange={(e) => setLogForm({ ...logForm, body: e.target.value })}
                        placeholder="optional" />
            </div>
            <div className="modal-actions">
              <BusyButton disabled={logForm.subject.trim().length < 3}
                          onClick={logContact}>
                Log it
              </BusyButton>
            </div>
          </div>

          <div className="card">
            <h3>Everything said to this patient</h3>
            {/* "Nobody has ever rung her" is a strong thing to tell somebody,
                and it waits until the timeline has actually come back. */}
            {log?.length === 0 && (
              <div className="empty">
                Nobody has recorded a conversation with this patient. Calls about
                a late repeat, a counselling point, a complaint. None of it is
                anywhere until somebody writes it down.
              </div>
            )}
            <table className="dt">
              {!log ? <GhostRows cols={3} rows={3} widths={["30%", "70%", "40%"]} /> : (
              <tbody>
                {log.map((t) => (
                  <tr key={t.id}>
                    <td style={{ width: 30 }}>
                      {t.type === "task" ? <CheckSquare size={14} />
                        : t.type === "call" ? <PhoneCall size={14} />
                        : t.type === "meeting" ? <CalendarBlank size={14} />
                        : <PencilSimpleLine size={14} />}
                    </td>
                    <td>
                      <b>{t.subject}</b>
                      {t.body && <div className="muted small wrap">{t.body}</div>}
                      <div className="muted small">
                        {t.owner ?? "system"} · {fmtDateTime(t.created_at)}
                        {t.completed_at && " · done"}
                      </div>
                    </td>
                    <td className="actions">
                      {/* Only what is still owed gets a button. Everything else
                          is history and needs nothing doing to it. */}
                      {t.due_at && !t.completed_at && (
                        <>
                          <span className="badge warn">due {fmtDate(t.due_at)}</span>
                          <BusyButton className="btn small secondary" onClick={async () => {
                            await api.post(`/api/crm/activities/${t.id}/complete`, {});
                            loadLog();
                          }}><Check size={14} weight="bold" /> Mark done</BusyButton>
                        </>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
              )}
            </table>
          </div>
        </>
      )}

      {tab === "consent" && (
        <div className="card">
          <div className="card-head">
            <h3>What they have agreed to</h3>
          </div>
          <ConsentPanel subjectType="patient" subjectId={Number(id)} />
        </div>
      )}
      {link && (
        <SharePortalLink link={link} pharmacy={pharmacy.name}
          patientId={Number(id)} onClose={() => setLink(null)}
          onNewCode={(code) => setLink((l) => (l ? { ...l, code } : l))} />
      )}
      {asPatient && (
        <PatientPortalPreview record={asPatient}
          onClose={() => setAsPatient(null)} />
      )}
      {reprint !== null && (
        <LabelSheet rxId={reprint} onClose={() => setReprint(null)} />
      )}
      {/* THE SCRIPT'S PAPERWORK, FROM THE HISTORY ROW. The same dialog the
          dispensing console opens, so there is one way to file a script and
          one way to read what is on it. `onChanged` reloads the history so
          the count on the button is right the moment the dialog closes -
          otherwise it goes stale under the person who just changed it. */}
      {paperFor && (
        <ScriptPaper script={{ prescriptionId: paperFor.prescriptionId,
                               rxNumber: paperFor.rxNumber,
                               patient: patient
                                 ? `${patient.first_name} ${patient.last_name}`.trim()
                                 : "" }}
                     onChanged={() => void reloadHistory()}
                     onClose={() => setPaperFor(null)} />
      )}
      {/* AND CORRECTING ONE, straight onto the script the button was on. */}
      {alterRx !== null && (
        <AlterScript rxId={alterRx}
                     onClose={() => setAlterRx(null)}
                     onAltered={() => { setAlterRx(null); void reloadAll(); }} />
      )}
    </RecordPage>
  );
}
