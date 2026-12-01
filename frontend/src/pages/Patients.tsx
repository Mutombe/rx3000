import { FormEvent, MouseEvent, useEffect, useState } from "react";
import { useToast } from "../components/Toast";
import RowLink, { RowActions } from "../components/RowLink";
import Person from "../components/Person";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import Pagination, { Paged } from "../components/Pagination";
import { Link } from "react-router-dom";
import { api, fmtDate, prefetchRoute, errorText  } from "../api";
import { Patient } from "../types";
import Select from "../components/Select";
import IconButton from "../components/IconButton";
import PatientForm, { draftOf } from "../components/PatientForm";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import Th from "../components/Th";
import Proportions from "../components/Proportions";
import ExportButton from "../components/ExportButton";
import ImportPatients from "../components/ImportPatients";
import { ChatCircleText, UploadSimple } from "@phosphor-icons/react";
import BulkBar, { SelectAll, SelectRow } from "../components/BulkBar";
import { useSelection } from "../hooks/useSelection";
import JitValue from "../components/JitValue";
import { useFacts } from "../editable";
import MessageThese from "../components/MessageThese";
import { EmptyRow } from "../components/Empty";

const EMPTY = {
  first_name: "", last_name: "", id_number: "", date_of_birth: "",
  phone: "", email: "", address: "", allergies: "", chronic_conditions: "",
  medical_aid_id: "" as string | number, medical_aid_number: "", dependent_code: "00",
  // Who to deal with when it is not the patient. The columns and the worklist
  // that reads them existed; the form had no fields, so nothing was ever set.
  caregiver_name: "", caregiver_phone: "", caregiver_relationship: "",
  contact_caregiver_first: false,
};

/** The columns, and how much each of them holds.
 *
 *  ONE LIST, READ BY BOTH THE GHOST AND THE TABLE. These figures were here
 *  already and only the skeleton could see them, so the placeholder was drawn
 *  in the shape below and the real table divided itself into eight equal
 *  columns — which is why the patient's name clipped while the loyalty
 *  column sat half empty, and why the rows moved sideways as they landed.
 *
 *  The name gets the most because it is two lines long and the thing people
 *  search by; the tick and the buttons get what they measure and no more.
 */
const COLUMNS = ["4rem", "22ch", "14ch", "16ch", "16ch", "14ch", "8ch",
                 "11rem"];
const HEADERS = ["", "Patient", "ID Number", "Contact", "Medical Aid",
                 "Allergies", "Loyalty", ""];

export default function Patients() {
  // The questions a pharmacy walks up to the screen already holding. Each is
  // a whole question, not a field and an operator: a filter nobody can name in
  // a sentence is a filter nobody uses.
  /* ONE LANE, SO THE WHOLE QUESTION IS IN ONE GLANCE.
   *
   * These nine wanted 1,350px and a 1440 laptop gives the row 1,084, so they
   * wrapped onto a second lane and the list below started 40px further down on
   * every screen a counter has. A filter that has to be read in two passes is
   * not nine choices, it is two rows of something.
   *
   * The label is the word on the button; the hint is the sentence, and it is
   * unchanged. "Not Seen in 6 Months" said the whole thing twice, once on the
   * button and once in the tooltip under it. Each of these keeps the word a
   * pharmacist would use and leaves the explaining to the hint. */
  const VIEWS: { key: string; label: string; hint: string }[] = [
    { key: "", label: "All", hint: "Every patient on file" },
    { key: "aid", label: "Medical Aid", hint: "On a scheme, so their claims are raised here" },
    { key: "private", label: "Private", hint: "No scheme on file, so they pay at the counter" },
    { key: "recent", label: "Recent", hint: "Registered in the last 30 days, newest first" },
    { key: "lapsed", label: "Lapsed", hint: "Nothing dispensed to them in six months, which is the only retention signal a pharmacy has" },
    { key: "chronic", label: "Chronic", hint: "A long term condition is recorded against them" },
    { key: "caregiver", label: "Caregiver", hint: "Somebody else gets the reminder and signs for the delivery" },
    // WHO CAN USE THE APP. The four digits a patient is given at the counter
    // are the app's front door, so "who still needs one" is a list the shop
    // works through rather than a fact it discovers one patient at a time.
    { key: "no_app_code", label: "No App Code", hint: "Has a number on file but no four-digit code, so they cannot sign into the app" },
    { key: "app_ready", label: "App Ready", hint: "A number and a code, which is everything the app's sign in asks for" },
  ];

  // THE LIST OPENS ON MEDICAL AID, NOT ON EVERYBODY. Asked for directly.
  // "All" is the larger answer and the less useful one: a patient on a scheme
  // is the one whose record the counter has to be right about, because their
  // claim is raised from it. A private patient pays and leaves. "All" is
  // still the first button in the row with its own count beside it, so the
  // wider list is one tap away rather than gone.
  const [view, setView] = useState("aid");
  const [counts, setCounts] = useState<Record<string, number> | null>(null);
  const [patients, setPatients] = useState<Patient[]>([]);
  const [loading, setLoading] = useState(true);
  const [meta, setMeta] = useState<Paged<Patient> | null>(null);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [q, setQ] = useState("");
  const [showForm, setShowForm] = useState(false);
  const [importing, setImporting] = useState(false);
  const [editing, setEditing] = useState<Patient | null>(null);
  const [form, setForm] = useState({ ...EMPTY });
  const toast = useToast();

  function load() {
    setLoading(true);
    api
      .get<Paged<Patient>>(
        `/api/patients/paged?q=${encodeURIComponent(q)}&view=${view}`
        + `&page=${page}&per_page=${perPage}`,
      )
      .then((r) => {
        setPatients(r.items);
        setMeta(r);
        // The server clamps a page past the end; follow it, or the controls and
        // the data disagree about where we are.
        if (r.page !== page) setPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }

  useEffect(load, [q, view, page, perPage]);
  useEffect(() => setPage(1), [q, view]);
  // Counted against the same search text the list is using, so a number
  // describes what pressing that button would actually do.
  useEffect(() => {
    api.get<Record<string, number>>(`/api/patients/counts?q=${encodeURIComponent(q)}`)
      .then(setCounts)
      .catch(() => setCounts(null));
  }, [q]);

  function openNew() {
    setEditing(null);
    setForm({ ...EMPTY });
    setShowForm(true);
  }

  function openEdit(p: Patient) {
    setEditing(p);
    setForm(draftOf(p));
    setShowForm(true);
  }


  /* WHY SELECTION BELONGS HERE AND NOT ON A SEGMENT SCREEN.
   *
   * Patient Adherence composes to a segment: everybody on a scheme, everybody
   * with a birthday this month. That is right for a campaign and wrong for the
   * thing a pharmacy needs at four o'clock, which is "these eleven" — the ones
   * somebody has just been reading about and recognised by name. No segment
   * can express eleven people picked out by eye, so the ticking has to be on
   * the list where the recognising happens.
   *
   * Ticked rows that leave the list are dropped by the hook, which matters
   * here more than anywhere: this list is paged by the server, so without it
   * a message would go to a page somebody scrolled past. */
  const picked = useSelection(patients, (row) => row.id);
  const [messaging, setMessaging] = useState(false);

  /* CORRECTING A PATIENT FROM THE LIST.
   *
   * What may be changed, and by whom, is asked once for the whole page rather
   * than once per cell -- fifty rows with four correctable cells each is two
   * hundred subscriptions to one answer. The server owns that answer; this
   * page only says which record and which field. See `editable.ts`.
   *
   * `correctable` is asked BEFORE the cell is drawn, because an editable cell
   * has to stop the click that opens the patient and a cell that is not
   * editable must not: a row with a dead patch in the middle of it is worse
   * than one with nothing new in it at all. */
  const facts = useFacts("patient");
  const correctable = (field: string) =>
    Boolean(facts?.facts[field] && !facts.facts[field].refuse);
  const stop = (e: MouseEvent) => e.stopPropagation();
  /** Keep what the server said it kept. The list is the state, so the row is
   *  corrected in it rather than the page being fetched again. */
  const kept = (id: number, field: keyof Patient) => (value: unknown) =>
    setPatients((rows) => rows.map((r) =>
      r.id === id ? ({ ...r, [field]: value } as Patient) : r));

  return (
    <>
      <PageHead
        title="Patients"
        hint="Profiles, medical aid membership, allergies and loyalty"
        // The chip is drawn from the first frame and only its number waits, so
        // the title does not shuffle sideways when the total lands.
        count={<><Figure ready={!!meta} w="6ch">{meta && meta.total.toLocaleString()}</Figure>{" "}on file</>}
        // The list leaves as a spreadsheet: a recall list, a mail merge for a
        // scheme's annual renewal, and the migration off this system if they
        // ever go. The last one is why it carries everything.
        // Work arriving from outside. A pharmacy joining this system has its
        // patients in the one it is leaving, or in a spreadsheet somebody has
        // kept for nine years, and typing four thousand of them in is not a
        // migration plan, it is a reason to stay where they are.
        bring={
          <button className="btn secondary" onClick={() => setImporting(true)}>
            <UploadSimple size={14} /> Import
          </button>
        }
        take={<ExportButton dataset="patients" />}
        reports={
          <ReportsPicker module="Dispensary" first={[
            "patients_by_scheme", "members", "how_it_reaches_people"
          ]} />
        }
        // What somebody walking up to this screen in a hurry is here to do.
        primary={<button onClick={openNew}>New patient</button>}
      />
      <div className="card">
        <div className="toolbar">
          <input type="search" placeholder="Search name, ID number, phone, member no…" value={q} onChange={(e) => setQ(e.target.value)} />
        </div>
        {/* One row of whole questions. The count is on the button because a
            filter that might show nothing is one nobody presses twice, and an
            empty one is dimmed rather than hidden: "no patient has a caregiver
            recorded" is itself worth knowing, and a button that disappears
            says nothing at all. */}
        <div className="pt-views" role="group" aria-label="Filter the patient list">
          {VIEWS.map((v) => {
            const n = counts ? (counts[v.key || "all"] ?? 0) : null;
            const empty = n === 0;
            return (
              <button key={v.key} type="button" title={v.hint}
                      className={`pt-view${view === v.key ? " is-on" : ""}`
                                 + (empty && view !== v.key ? " is-empty" : "")}
                      aria-pressed={view === v.key}
                      onClick={() => setView(v.key)}>
                {v.label}
                {n !== null && <span className="pt-view-count">{n.toLocaleString()}</span>}
              </button>
            );
          })}
        </div>
        <Refreshable
          loading={loading}
          hasData={patients.length > 0}
          skeleton={
            <TableSkeleton pageSize={50} cols={COLUMNS.length}
              headers={HEADERS} widths={COLUMNS} />
          }
        >
        <div className="dt-scroll">
          <table className="dt">
            <Proportions widths={COLUMNS} />
            <thead>
              <tr>
                <SelectAll checked={picked.allChosen} onChange={picked.all} />
                <Th>Patient</Th><Th>ID Number</Th><Th>Contact</Th><Th>Medical Aid</Th>
                <Th>Allergies</Th><Th className="num">Loyalty</Th><th className="actions" />
              </tr>
            </thead>
            <tbody>
              {/* Inside the table, so the columns stay above it. It used to be
                  a block underneath, which left a header row over a void with
                  a sentence below it — and that reads as a screen that failed
                  rather than as a search with no answer. */}
              {/* WHICH EMPTY THIS IS, read from the counts rather than from
                  the filter. The list now opens on Medical Aid, so "a filter
                  is set" stopped meaning "somebody narrowed it": a pharmacy
                  on its first day has a filter set without having touched
                  anything, and this told it to clear a search it never made
                  while never mentioning that it has no patients at all. The
                  honest question is whether the file is empty, and
                  `counts.all` answers it. Until the counts arrive, neither
                  sentence is claimed. */}
              {!loading && patients.length === 0 && (
                <EmptyRow cols={8}
                          title={counts && counts.all === 0
                            ? "No patients are on file yet"
                            : "No patient matches that"}>
                  {counts && counts.all === 0
                    ? "Add the first one, or bring an existing list in from the system you are leaving."
                    : "Clear the search, or choose All above, to see the whole list."}
                </EmptyRow>
              )}
              {patients.map((p) => (
                <RowLink key={p.id} to={`/patients/${p.id}`} prefetch={prefetchRoute}>
                  <SelectRow checked={picked.has(p.id)}
                             onChange={() => picked.toggle(p.id)} />
                  {/* The name was the cell making rows ragged: "Probe 02872A,
                      Allergy…" wrapped to four lines and took its row from 66px to
                      86px. Two clipped lines, each with the full value on hover. */}
                  <td>
                    <Link to={`/patients/${p.id}`}
                      title={`${p.last_name}, ${p.first_name}`}>
                      <Person className="strong"
                              name={`${p.last_name}, ${p.first_name}`} />
                    </Link>
                    <div className="muted clip">
                      {p.profile_number && <><span className="mono">{p.profile_number}</span> · </>}
                      {fmtDate(p.date_of_birth)}
                    </div>
                  </td>
                  {/* Named, not "none": a blank cell and the word "none" both
                      leave the reader wondering whether the software lost it
                      or nobody ever wrote it down. */}
                  {/* CORRECTED HERE, WHICH IS WHERE IT IS FOUND TO BE WRONG.
                      An ID number and a telephone number are read out loud at
                      a counter, which is the moment anybody discovers they are
                      wrong, and the list is where they are read out from. The
                      cell swallows the click that would open the patient --
                      the name beside it still does that -- and only while the
                      field really is editable, so an older server leaves these
                      cells exactly as they were. */}
                  <td className="mono"
                      onClick={correctable("id_number") ? stop : undefined}>
                    <JitValue cell change={{
                      entity: "patient", id: p.id, field: "id_number",
                      value: p.id_number, onSaved: kept(p.id, "id_number"),
                    }}>
                      {p.id_number || <span className="muted">Not on file</span>}
                    </JitValue>
                  </td>
                  <td onClick={correctable("phone") ? stop : undefined}>
                    <JitValue cell change={{
                      entity: "patient", id: p.id, field: "phone",
                      value: p.phone, onSaved: kept(p.id, "phone"),
                    }}>
                      <span className="clip" title={p.phone}>
                        {p.phone || <span className="muted">No number</span>}
                      </span>
                    </JitValue>
                    <JitValue cell change={{
                      entity: "patient", id: p.id, field: "email",
                      value: p.email, onSaved: kept(p.id, "email"),
                    }}>
                      <span className="clip muted" title={p.email}>{p.email}</span>
                    </JitValue>
                  </td>
                  <td onClick={correctable("medical_aid_number") ? stop : undefined}>
                    {p.medical_aid ? (
                      <>
                        <span className="badge clip" title={p.medical_aid.name}
                          style={{ maxWidth: "10rem" }}>{p.medical_aid.name}</span>
                        <JitValue cell change={{
                          entity: "patient", id: p.id,
                          field: "medical_aid_number",
                          value: p.medical_aid_number,
                          onSaved: kept(p.id, "medical_aid_number"),
                        }}>
                          <span className="muted mono clip">
                            {p.medical_aid_number}
                          </span>
                        </JitValue>
                      </>
                    ) : <span className="badge muted">Private</span>}
                  </td>
                  {/* Free text in a badge: "penicillin, sulfa, aspirin, latex,
                      iodine…" grew the row past its neighbours. Clipped, with the
                      full list on hover, and the badge keeps its shape. */}
                  <td>
                    {p.allergies
                      ? <span className="badge danger clip" title={p.allergies}
                          style={{ maxWidth: "12rem" }}>{p.allergies}</span>
                      : <span className="muted">None recorded</span>}
                  </td>
                  <td className="num">{p.loyalty_points} pts</td>
                  <RowActions>
                    <IconButton action="edit" onClick={() => openEdit(p)} />
                  </RowActions>
                </RowLink>
              ))}
            </tbody>
          </table>
        </div>
          {meta && (
            <Pagination
              meta={meta}
              noun="patients"
              onPage={setPage}
              onPerPage={(n) => { setPerPage(n); setPage(1); }}
            />
          )}
        </Refreshable>
      </div>

      {/* WHAT A PHARMACY DOES WITH A HANDFUL OF PATIENTS IT HAS PICKED OUT.
          Tells them something. A recall that is not a batch recall, a scheme
          changing its rules, the shop shutting on Monday for a stock take.
          Every one of those is a list somebody reads down and recognises, and
          until now it was a list they wrote on paper and rang one at a time. */}
      <BulkBar count={picked.count} noun="patient" onClear={picked.clear}>
        <button className="btn primary sm" onClick={() => setMessaging(true)}>
          <ChatCircleText size={13} /> Message them
        </button>
        {/* Said before the message is written, not after it is sent: a number
            that cannot be reached is a person somebody still has to telephone,
            and that is worth knowing while the list is still on screen. */}
        {picked.rows.some((row) => !row.phone?.trim()) && (
          <span className="bulk-count">
            <b>{picked.rows.filter((row) => !row.phone?.trim()).length}</b>{" "}
            with no number
          </span>
        )}
      </BulkBar>

      {messaging && (
        <MessageThese
          people={picked.rows.map((row) => ({
            id: row.id,
            name: `${row.first_name} ${row.last_name}`.trim(),
            phone: row.phone ?? "",
          }))}
          onClose={() => setMessaging(false)}
          onSent={() => picked.clear()}
        />
      )}

      {importing && (
        <ImportPatients onClose={() => setImporting(false)} onDone={load} />
      )}
      {showForm && (
        <PatientForm
          open={showForm}
          editing={editing}
          initial={editing ? (form as any) : { ...form }}
          onClose={() => setShowForm(false)}
          onSaved={() => load()}
        />
      )}
    </>
  );
}
