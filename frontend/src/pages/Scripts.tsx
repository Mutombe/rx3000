/** Every script the pharmacy holds, looked up by the number on it.
 *
 *  There was no such screen. A script could be reached through a patient —
 *  which needs the patient's name, or through the dispensing history, which
 *  lists the individual dispensings, so a script supplied over four visits
 *  appears four times and one never dispensed does not appear at all. The
 *  question a dispensary asks constantly, "bring me RX-0412", had no answer
 *  except the alter dialogue, which finds the script and then only lets you
 *  change a quantity.
 *
 *  THE NUMBER IS THE POINT
 *
 *  So it leads the row, in a monospace face, because it is read off a piece of
 *  paper and typed, or read down a telephone. A script that has been altered
 *  says so on the row: that is the one somebody is usually looking for, and
 *  before this the only way to find it was a report.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowClockwise, PencilSimpleLine, Plus } from "@phosphor-icons/react";
import RefreshButton from "../components/RefreshButton";
import { api, errorText, fmtDate, prefetchRoute } from "../api";
import AlterScript from "../components/AlterScript";
import ClaimFormButton, { ClaimFormDownload }
  from "../components/ClaimFormButton";
import { EntityLink } from "../components/Filters";
import CopyNumber from "../components/CopyNumber";
import RowLink from "../components/RowLink";
import Pagination, { Paged } from "../components/Pagination";
import Select from "../components/Select";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import { DRAFT_SCRIPT, DRAFT_SCRIPT_PLURAL } from "../terms";
import Person from "../components/Person";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { Link } from "react-router-dom";
import { useRowPicker } from "../hooks/useRowPicker";
import Proportions from "../components/Proportions";

/** The columns, and how much each of them holds.
 *
 *  Script carries a copy button in front of an eleven-character number, so it is wider than the number is.
 *
 *  ONE LIST, READ BY BOTH THE GHOST AND THE TABLE. These figures were here
 *  already and only the placeholder could see them, so it was drawn in this
 *  shape and the table beside it divided itself into equal columns — the
 *  shape change a reader sees as the screen settling. The leading figure is
 *  the column of ticks, which is a column whether or not it has a heading,
 *  and which nothing was counting.
 */
const COLUMNS = ["4rem", "17ch", "10ch", "20ch", "18ch", "5ch", "8ch",
                 "10ch", "13ch"];

interface Row {
  id: number;
  script_id: string;
  rx_number: string;
  draft_ref: string;
  status: string;
  /** COLLECTED, WAITING or ONHOLD: where the medicine has got to. */
  state?: string;
  date_prescribed: string | null;
  created_at: string;
  patient_id: number | null;
  patient: string;
  doctor_id: number | null;
  doctor: string;
  items: number;
  repeats_left: number;
  dispensed_count: number;
  alterations: number;
  /** What the scheme left the patient to pay, or nothing where no claim was
   *  raised. The reason this column exists: a shortfall is what somebody is
   *  looking for when they come to this list with a claim form to fill in. */
  shortfall?: number;
}

const WINDOWS: [string, string][] = [
  ["0", "All time"], ["7", "Last 7 days"], ["30", "Last 30 days"],
  ["90", "Last 90 days"], ["365", "Last year"],
];

/** The states a script can be in, in the words the dispensary uses. */
/* Where the medicine is, which is what a counter asks.
 *
 * "Active", "Draft" and "Cancelled" describe the RECORD, and nobody behind a
 * counter thinks in those terms. They ask whether the bag is still on the
 * shelf, whether somebody has taken it home, or whether something is stopping
 * it. Draft and cancelled stay on the list because they exist, but they are not
 * what the filter leads with.
 */
const STATES: [string, string][] = [
  ["", "Any state"],
  ["WAITING", "Waiting"],
  ["COLLECTED", "Collected"],
  ["ONHOLD", "On hold"],
  ["draft", DRAFT_SCRIPT_PLURAL],
  ["cancelled", "Cancelled"],
];

/** How long a script has been waiting, said rather than left to arithmetic.
 *
 *  A prescription written yesterday and one written eight months ago both read
 *  "Waiting", and the reader had to subtract a date in another column to tell
 *  them apart. The one that has been waiting since February is the one worth
 *  acting on, and it looked exactly like the one from this morning.
 *
 *  Deliberately a FACT and not a verdict. This system has no prescription
 *  validity window: there is no column for one and no setting behind it, and
 *  `services/script_scan.py` says so where it refuses to invent one. A badge
 *  here reading "out of date" would be this screen enforcing a rule no other
 *  screen agrees with. How long it has waited is true either way, and it is
 *  the part somebody needs to see.
 */
function waitingFor(written: string | null): string {
  if (!written) return "";
  const days = Math.floor((Date.now() - new Date(written).getTime()) / 86400000);
  if (days < 31) return "";
  const months = Math.round(days / 30);
  return months < 12
    ? `${months} month${months === 1 ? "" : "s"}`
    : `over a year`;
}

export default function Scripts() {
  const [data, setData] = useState<Paged<Row> | null>(null);
  const [q, setQ] = useState("");
  const [status, setStatus] = useState("");
  const [days, setDays] = useState("0");
  const [altered, setAltered] = useState(false);
  /** Which script the Alter dialog is open on, by id. */
  const [altering, setAltering] = useState<number | null>(null);
  const [page, setPage] = useState(1);
  const [loading, setLoading] = useState(true);
  const [spinning, setSpinning] = useState(false);
  const [failed, setFailed] = useState("");

  const load = useCallback(() => {
    setSpinning(true);
    const params = new URLSearchParams({
      q, status, days, page: String(page),
      ...(altered ? { altered_only: "true" } : {}),
    });
    api.get<Paged<Row>>(`/api/prescriptions/table?${params}`)
      .then((d) => { setData(d); setFailed(""); })
      .catch((e) => setFailed(errorText(e, "Scripts could not be listed.")))
      .finally(() => { setLoading(false); setSpinning(false); });
  }, [q, status, days, altered, page]);

  // Typing narrows the list; it should not fire a request per keystroke on a
  // table this size.
  useEffect(() => {
    const t = setTimeout(load, q ? 250 : 0);
    return () => clearTimeout(t);
  }, [load, q]);

  // A new filter is a new result set, so it starts at its first page rather
  // than page four of something else.
  useEffect(() => { setPage(1); }, [q, status, days, altered]);

  // The script detail already exists at /prescriptions/:id — it is the
  // page every Rx number in the product links to, and a second one for the
  // same record would drift from it inside a fortnight. This list is the
  // part that was missing.
  useEffect(() => { prefetchRoute("/prescriptions/1"); }, []);

  const rows = data?.items ?? [];

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(rows ?? [], (r) => r.id, { noun: "script" });
  return (
    <div className="page">
      <PageHead
        title="Scripts"
        hint="Every script on file, by its number. What is on it, what has gone out, and what has been altered since capture"
        count={<><Figure ready={!!data} w="6ch">{data && data.total.toLocaleString()}</Figure>{" "}on file</>}
        /* WHAT A SCHEME OR AN INSPECTOR ASKS FOR.
           Never "show me your screen": a list of scripts over a period, with
           the prescriber and what was on each one. */
        take={<ExportButton dataset="scripts" />}
        // Refresh was the ONLY thing in this header, in the loudest position
        // on the page. A refresh button says the screen might be stale and you
        // should not trust it, which is not what somebody should be told first
        // — and this list reloads itself whenever a filter changes anyway. It
        // keeps its place as the quieter of the two.
        also={
          <RefreshButton onRefresh={load}
                         what="the submitted scripts" />
        }
        // WHAT SOMEBODY ARRIVING HERE IN A HURRY IS ACTUALLY DOING.
        //
        // They are holding a piece of paper. This screen finds a script by its
        // number, and the other half of that job — putting a new one on file —
        // lived on a different screen with no way to reach it from this one.
        primary={
          <Link className="btn primary" to="/dispense"><Plus size={14} weight="bold" /> Capture a script</Link>
        }
      />

      <div className="card">
        <div className="filter-bar">
          <input
            type="search" className="filter-search" autoFocus
            data-hk="search"
                       placeholder="Script number, patient, ID number or prescriber…"
            value={q} onChange={(e) => setQ(e.target.value)}
          />
          <span className="filter-dim">
            <Select value={status} onChange={setStatus} ariaLabel="State"
                    options={STATES.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          <span className="filter-dim">
            <Select value={days} onChange={setDays} ariaLabel="Period"
                    options={WINDOWS.map(([v, l]) => ({ value: v, label: l }))} />
          </span>
          {/* The reason this screen exists in the form it does. */}
          <button className={`btn small ${altered ? "" : "ghost"}`}
                  onClick={() => setAltered(!altered)}>
            <PencilSimpleLine size={13} /> Altered
          </button>
        </div>

        {failed && <div className="alert error">{failed}</div>}

        {!failed && !loading && rows.length === 0 && (
          <div className="empty">
            <b>No script matches that.</b>
            <p>
              Search by the number on the script. An Rx number for one that has
              been finished, or the reference on {"an " + DRAFT_SCRIPT} for one
              still being captured. A patient's name, ID number or the
              prescriber will find it too.
            </p>
          </div>
        )}

        {/* The skeleton was inside `rows.length > 0`, where it could never run:
            by the time there were rows there was nothing to stand in for. So
            the first paint of this screen was an empty card with a filter bar
            above it, and then a table. */}
        {(loading || rows.length > 0) && (
          <Refreshable
            loading={loading}
            hasData={!!data?.items?.length}
            skeleton={<TableSkeleton pageSize={50} cols={COLUMNS.length}
              // The same headings the table declares below: waiting on the
              // answer should not mean waiting to learn the question. The
              // leading blank is the column of ticks, which the ghost used
              // not to count, so every heading in it stood one column to the
              // left of the data coming to meet it.
              headers={["", "Script", "State", "Patient", "Prescriber",
                        "Items", "Dispensed", "Written"]}
              widths={COLUMNS}
              // The script number carries a badge under it, and Dispensed a
              // second line.
              secondLine={[1, 6]} />}
          >
            <table className="dt">
              <Proportions widths={COLUMNS} />
              <thead>
                <tr>
              {pick.head}
                  {/* Declared, because the table is laid out fixed and this
                      column now carries a button in front of an eleven
                      character number. Left to share the width equally it
                      clipped the last two digits — on the one column whose
                      whole job is to be read digit by digit. */}
                  {/* In rem, not ch. `ch` is measured in the heading's own
                      font — 10.5px uppercase — so 17ch here was 100px, which
                      is narrower than the column was before anything was
                      asked of it. */}
                  <Th style={{ width: "9.5rem" }}>Script</Th>
                  <Th>State</Th>
                  <Th>Patient</Th>
                  <Th>Prescriber</Th>
                  <Th className="num">Items</Th>
                  <Th className="num">Dispensed</Th>
                  <Th>Written</Th>
                  {/* WHAT CAN BE DONE WITH THE ROW, which is what this
                      column now holds. It carried the shortfall and a claim
                      form beside it; the figure was asked for and taken out,
                      and the heading went with it rather than standing over
                      a cell that no longer answers it. The money is still on
                      the script's own page. */}
                  {/* `.actions`, WHICH IS WHAT THIS COLUMN ALWAYS WAS AND
                      NEVER SAID. The stylesheet governs action columns
                      already: `table:has(td.actions button + button)` reaches
                      down into the body, counts the buttons in the most
                      crowded cell, and puts the width on the HEADER, because
                      `table-layout: fixed` sizes a column from the first row
                      alone and ignores a width on the body cell.

                      This table opted out of all of it by wrapping its two
                      buttons in a div of its own, so it got the equal share a
                      column that says nothing gets - 147px for a pair needing
                      213 - and `text-overflow: ellipsis` from the generic
                      cell rule. `td.actions` clips instead of ellipsing for
                      exactly this reason, and the stylesheet says so: "an
                      ellipsis in a column of buttons renders as three dots at
                      the end of the row that look like a 'more actions' menu
                      and do nothing when clicked, which is exactly how it was
                      read". It was read that way again here. */}
                  <Th className="actions">Actions</Th>
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <RowLink key={r.id} to={`/prescriptions/${r.id}`}>
                {pick.cell(r)}
                    <td>
                      {/* In front of the number, so the buttons down this
                          column are one vertical line and the numbers beside
                          them stay a column too. This is the screen somebody
                          opens holding a piece of paper, and the next thing
                          they do with the number is paste it somewhere. */}
                      <CopyNumber value={r.script_id} what="script number" />
                      <b className="script-id">{r.script_id}</b>
                      {/* An alteration is the fact somebody came here to
                          find. It belongs on the row, not one click in.

                          UNDER THE NUMBER, not beside it. Beside it, the two
                          of them were longer than the column and the cell
                          clipped — which cost the number its last digits AND
                          the badge entirely, so the fact this screen exists
                          to surface was the first thing to disappear. The
                          skeleton has always drawn this column with a second
                          line; now there is one. */}
                      {r.alterations > 0 && (
                        <div>
                          <span className="badge warn">
                            <PencilSimpleLine size={10} weight="fill" />{" "}
                            {r.alterations} altered
                          </span>
                        </div>
                      )}
                    </td>
                    <td>
                      {/* A cancelled or draft record says so; everything else
                          says where the medicine is. */}
                      {r.status === "draft" ? (
                        <span className="badge warn">{DRAFT_SCRIPT}</span>
                      ) : r.status === "cancelled" ? (
                        <span className="badge muted">Cancelled</span>
                      ) : r.state === "ONHOLD" ? (
                        <span className="badge danger">On hold</span>
                      ) : r.state === "COLLECTED" ? (
                        <span className="badge ok">Collected</span>
                      ) : (
                        <>
                          <span className="badge warn">Waiting</span>
                          {waitingFor(r.date_prescribed) && (
                            <div className="muted small">
                              {waitingFor(r.date_prescribed)} old
                            </div>
                          )}
                        </>
                      )}
                    </td>
                    <td>
                      <EntityLink kind="patient" id={r.patient_id}>
                        <Person name={r.patient} absent="No patient on this script" />
                      </EntityLink>
                    </td>
                    <td className="muted">
                      <Person kind="prescriber" name={r.doctor} absent="No prescriber recorded" />
                    </td>
                    <td className="num">{r.items}</td>
                    <td className="num">
                      {r.dispensed_count}
                      {r.repeats_left > 0 && (
                        <div className="muted small">
                          {r.repeats_left} repeat{r.repeats_left === 1 ? "" : "s"} left
                        </div>
                      )}
                    </td>
                    <td className="muted">
                      {r.date_prescribed ? fmtDate(r.date_prescribed) : "No date"}
                    </td>
                    <td className="actions" onClick={(e) => e.stopPropagation()}>
                      {/* THE WHOLE ROW IS A LINK, so a button inside it has
                          to stop the click travelling or every press opens
                          the script underneath it. */}
                      {/* THE BUTTONS ARE DIRECT CHILDREN, with no wrapper of
                          this page's own. `td.actions > * + *` spaces them and
                          `table:has(td.actions button + button)` sizes the
                          column off them - and `:has` looks for a button
                          FOLLOWING a button, which a div in between hides. The
                          wrapper was also a plain div in a cell, so
                          `.dt td > :is(div, p)` flattened it to
                          `display: inline` and took its `flex-wrap` with it:
                          the pair could neither fit nor wrap. */}
                      <button type="button" className="btn small ghost"
                              onClick={() => setAltering(r.id)}>
                        <PencilSimpleLine size={13} weight="bold" /> Alter
                      </button>
                      {/* Only where a funder left something: a claim form
                          for a script with no shortfall is a sheet nobody
                          has a reason to print. */}
                      {!!r.shortfall && (
                        <ClaimFormButton rxId={r.id}
                                         className="btn small secondary"
                                         said={r.script_id} />
                      )}
                      {!!r.shortfall && (
                        <ClaimFormDownload rxId={r.id} said={r.script_id} />
                      )}
                    </td>
                  </RowLink>
                ))}
              </tbody>
                  {pick.bar}
      </table>
          </Refreshable>
        )}

        {data && <Pagination meta={data} onPage={setPage} noun="scripts" />}

        {/* Opened straight onto the row's own script, so the picker inside it
            is skipped: somebody who pressed Alter on a line has already said
            which script they mean, and asking again is the question answered
            twice. */}
        {altering !== null && (
          <AlterScript rxId={altering}
                       onClose={() => setAltering(null)}
                       onAltered={() => { setAltering(null); void load(); }} />
        )}
      </div>
    </div>
  );
}
