/** Everybody who works here.
 *
 *  NOT THE STAFF SCREEN, AND THE DIFFERENCE IS THE WHOLE REASON THIS EXISTS.
 *
 *  `/staff` is about logins: who may sign in, as what, at which branch. Half
 *  the people a pharmacy pays never touch a till - the cleaner, the driver,
 *  the locum who came for a fortnight, the attachment student - and none of
 *  them had a record anywhere in this product. Their contracts were in a
 *  drawer and their salaries were in somebody's spreadsheet.
 *
 *  So an employee is not a user. A user row can be attached to one, and
 *  usually is for the dispensers, but the employment record stands on its
 *  own and outlives the login.
 *
 *  WHAT IS DELIBERATELY NOT ON THIS SCREEN: a salary. The list is gated on
 *  keeping the staff file rather than on seeing the payroll, because a
 *  manager who needs to renew a certificate or approve a day off does not
 *  need to know the wage bill - and if finding somebody required the payroll
 *  permission, everybody would have the payroll permission.
 */
import { useEffect, useState } from "react";
import Pagination, { Paged } from "../components/Pagination";
import { useNavigate } from "react-router-dom";
import { Plus, Warning, WarningCircle } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { Figure, GhostRows, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { HR_TABS } from "../hrTabs";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import { EmptyRow } from "../components/Empty";
import EmployeeForm from "../components/EmployeeForm";
import { useCan } from "../session";

export interface Person {
  id: number;
  employee_number: string;
  name: string;
  legal_name: string;
  job_title: string;
  department: string;
  branch: string;
  employment_type: string;
  status: string;
  phone: string;
  engaged_on: string;
  how_long: string;
  registration_body: string;
  registration_number: string;
  certificate_says: string;
  certificate_state: "none" | "lapsed" | "expiring" | "valid";
  contract_says: string;
  username: string;
}
/** The house paging envelope, which this endpoint has always returned and
 *  this screen never read - so it showed the first fifty people and counted
 *  them as the staff. */
type Answer = Paged<Person>;

/** What each employment type is called to somebody who is not in HR.
 *
 *  The database words are short because they are keys. "locum" on a screen is
 *  fine in a pharmacy and "attachment" is not obvious to everybody, so the
 *  list says what it means.
 */
const TYPES: Record<string, string> = {
  permanent: "Permanent",
  contract: "Fixed-term contract",
  casual: "Casual",
  locum: "Locum",
  attachment: "Attachment student",
};

export default function People() {
  /** WHETHER THE WRITE CONTROLS ARE DRAWN AT ALL.
   *
   *  This screen opens on `hr.view`, which the client's
   *  accountants hold so they can read the HR numbers. They may
   *  not add somebody to the staff file, and the server refuses it whatever is on
   *  screen - so the button is not offered. A control that always
   *  says no is read as the software being broken.
   */
  const mayChange = useCan("hr.manage");
  const [data, setData] = useState<Answer | null>(null);
  const [loading, setLoading] = useState(true);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [type, setType] = useState("");
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [adding, setAdding] = useState(false);
  const toast = useToast();
  const go = useNavigate();

  function load() {
    setLoading(true);
    const p = new URLSearchParams();
    if (q.trim()) p.set("q", q.trim());
    if (status) p.set("status", status);
    // ON THE SERVER NOW. It was narrowed in the browser, which was right
    // while the screen held every employee and wrong the moment it held a
    // page of them: "Locum" would hide the permanent staff on page one
    // while the count beside it still said 250.
    if (type) p.set("employment_type", type);
    p.set("page", String(page));
    p.set("per_page", String(perPage));
    api.get<Answer>(`/api/hr/employees?${p.toString()}`)
      .then(setData)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }

  /* SEARCH IS DEBOUNCED, FILTERS ARE NOT. Typing a name should not fire a
     request per keystroke; choosing a status is one decision and should
     answer at once. */
  useEffect(() => {
    const t = setTimeout(load, q ? 300 : 0);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [q, status, type, page, perPage]);

  /* BACK TO PAGE ONE WHENEVER THE QUESTION CHANGES. Searching "Grace" while
     standing on page four asks the server for page four of the Graces, which
     is empty, and an empty screen reads as "no Grace here". */
  useEffect(() => { setPage(1); }, [q, status, type]);

  /* FILTERED IN THE BROWSER, because employment type is a handful of values
     over a list that is already this branch's staff - a round trip to narrow
     forty rows is slower than the eye. */
  const rows = data?.items ?? [];

  const lapsed = rows.filter((p) => p.certificate_state === "lapsed");

  return (
    <>
      <PageHead
        title="Staff File"
        hint={<>
          Everybody the pharmacy employs, which is not the same list as
          everybody who has a login. The cleaner, the driver and the locum are
          paid and have contracts, and none of them signs in. Salaries are not
          shown here on purpose: finding a person is something a manager does,
          and seeing the wage bill is not.
        </>}
        count={<Figure ready={!loading} w="10ch">
          {!loading && data && (data.total === rows.length
            ? `${data.total} on the staff`
            : `${rows.length} of ${data.total}`)}
        </Figure>}
        primary={mayChange ? (
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Plus size={14} weight="bold" /> Add somebody
          </button>
        ) : undefined}
      />
      <SectionNav tabs={HR_TABS} end="/people" />

      {/* THE ONE THING THAT CLOSES A PHARMACY. A pharmacist on a lapsed
          certificate may not dispense and it is the pharmacy the regulator
          acts against, not the pharmacist. Certificates here run to the
          calendar year, so they all expire on the same day - which means the
          risk is not one person forgetting, it is the whole dispensary
          lapsing at once. */}
      {lapsed.length > 0 && (
        <p className="alert danger">
          <WarningCircle size={16} weight="fill" />
          <span>
            <b>{lapsed.length}</b>
            {lapsed.length === 1 ? " person's" : " people's"} practising
            {" "}{lapsed.length === 1 ? "certificate has" : "certificates have"}
            {" "}lapsed: {lapsed.map((p) => p.name).join(", ")}. They may not
            dispense until it is renewed, and the regulator acts against the
            pharmacy rather than the individual.
          </span>
        </p>
      )}

      <div className="dt-filters">
        <input
          type="search"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Name, number, national ID or job"
          aria-label="Search the staff file"
        />
        <span className="filter-dim">
          <Select
            value={status}
            onChange={setStatus}
            ariaLabel="Who to show"
            clearable
            placeholder="Currently working"
            options={[
              { value: "", label: "Currently working" },
              { value: "active", label: "Active only" },
              { value: "on_leave", label: "On leave" },
              { value: "suspended", label: "Suspended" },
              { value: "resigned", label: "Resigned" },
              { value: "dismissed", label: "Dismissed" },
              { value: "retired", label: "Retired" },
            ]}
          />
        </span>
        <span className="filter-dim">
          <Select
            value={type}
            onChange={setType}
            ariaLabel="Employment type"
            clearable
            placeholder="Any engagement"
            options={[
              { value: "", label: "Any engagement" },
              ...Object.entries(TYPES).map(([value, label]) =>
                ({ value, label })),
            ]}
          />
        </span>
        <span className="muted dt-count">
          People, not logins
          {" "}
          <InfoHint label="Why this is separate from Staff">
            Staff is about who may sign in and as what. This is about who the
            pharmacy employs — their contract, their certificate, their next of
            kin and what they are paid. Half the people on a pharmacy's payroll
            never touch a till, so they had no record anywhere in this product
            at all: their contracts were in a drawer.
          </InfoHint>
        </span>
      </div>

      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Name</Th>
              <Th>Job</Th>
              <Th>Engagement</Th>
              <Th>Practising certificate</Th>
              <Th>Here since</Th>
              <Th>Phone</Th>
            </tr>
          </thead>
          <tbody>
            {/* `GhostRows` brings its own <tbody>, and this is already
                inside one. A tbody within a tbody is how this table came
                to load as a grid of boxes. */}
            {loading && !data && <GhostTableRows cols={6} rows={8} />}
            {!loading && rows.length === 0 && (
              <EmptyRow
                cols={6}
                title={q || status || type
                  ? "Nobody matches that"
                  : "The staff file is empty"}
              >
                {q || status || type
                  ? "The filters are above; clearing them shows everybody "
                    + "currently working."
                  : "Nobody has been added yet, which is not the same as "
                    + "nobody working here — it means the record has not been "
                    + "made. Add somebody to start."}
              </EmptyRow>
            )}
            {rows.map((p) => (
              <tr
                key={p.id}
                className="clickable"
                onClick={() => go(`/people/${p.id}`)}
              >
                <td>
                  <b>{p.name}</b>
                  <div className="muted sub">
                    {p.employee_number}
                    {/* THE LOGIN, WHERE THERE IS ONE, said rather than
                        implied. A dispenser with no login cannot be served
                        at the counter, and that is worth seeing here. */}
                    {p.username
                      ? <> · signs in as {p.username}</>
                      : <> · no login</>}
                  </div>
                </td>
                <td>
                  {p.job_title || <span className="muted">no job title recorded</span>}
                  {p.department && <div className="muted sub">{p.department}</div>}
                </td>
                <td>
                  {TYPES[p.employment_type] || p.employment_type
                    || <span className="muted">not recorded</span>}
                  {/* A fixed term that has run out while somebody keeps
                      working is a decision nobody meant to take. */}
                  {p.contract_says.startsWith("RAN OUT") && (
                    <div className="tone-danger sub">
                      <Warning size={11} weight="fill" /> {p.contract_says}
                    </div>
                  )}
                </td>
                <td>
                  {/* NEVER A DASH. "no practising certificate recorded" and
                      "expires in 40 days" are different situations, and a
                      line through the cell is both of them. */}
                  <span className={
                    p.certificate_state === "lapsed" ? "tone-danger"
                      : p.certificate_state === "expiring" ? "tone-warn"
                        : p.certificate_state === "none" ? "muted" : ""}>
                    {p.certificate_says}
                  </span>
                  {p.registration_number && (
                    <div className="muted sub">
                      {p.registration_body} {p.registration_number}
                    </div>
                  )}
                </td>
                <td>{p.how_long}</td>
                <td>
                  {p.phone || <span className="muted">no number on file</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {data && (
        <Pagination
          meta={data}
          noun="employee"
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
        />
      )}

      {adding && (
        <EmployeeForm
          onClose={() => setAdding(false)}
          onSaved={(made, says) => {
            setAdding(false);
            toast.ok(says);
            go(`/people/${made.id}`);
          }}
        />
      )}
    </>
  );
}
