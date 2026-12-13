/** Choose several patients at once, from the whole list rather than a guess.
 *
 *  The compose box used to hold a single search field: type a name, pick
 *  the one person, send. That is the right control for sending to one
 *  patient and the wrong one for the question actually being asked here -
 *  "everybody whose repeat is due", "all the chronic patients" - which is
 *  a list to be worked down, not a name to be remembered.
 *
 *  So the field is a door. Behind it is the patients list as it exists
 *  everywhere else in this product: paginated, searchable, narrowed by the
 *  same views the patients screen uses, with a tick against each row and a
 *  count of what is held. Leaving by Cancel changes nothing, which is the
 *  property a picker needs most - the compose box behind it keeps whatever
 *  it had.
 */
import { useEffect, useState } from "react";
import { api, errorText } from "../api";
import ModalClose from "./ModalClose";
import Pagination, { Paged } from "./Pagination";
import Person from "./Person";

export type PickedPatient = {
  id: number; first_name: string; last_name: string;
  phone?: string | null; email?: string | null;
};

/** The same views the patients screen offers, named the way it names them. */
const VIEWS: { value: string; label: string }[] = [
  { value: "", label: "Everyone" },
  { value: "chronic", label: "Chronic" },
  { value: "aid", label: "On a medical aid" },
  { value: "private", label: "Private" },
  { value: "recent", label: "Added recently" },
  { value: "lapsed", label: "Lapsed" },
];

export default function PickPatients({
  already, onDone, onCancel,
}: {
  /** Who is already chosen, so reopening the door shows the ticks. */
  already: PickedPatient[];
  onDone: (chosen: PickedPatient[]) => void;
  onCancel: () => void;
}) {
  const [rows, setRows] = useState<PickedPatient[] | null>(null);
  const [meta, setMeta] = useState<Paged<PickedPatient> | null>(null);
  const [page, setPage] = useState(1);
  const [q, setQ] = useState("");
  const [view, setView] = useState("");
  const [failed, setFailed] = useState("");
  /** Held by id AND by row, because a patient ticked on page one must
   *  still be nameable on page four, where the row is no longer loaded. */
  const [held, setHeld] = useState<PickedPatient[]>(already);

  useEffect(() => {
    let live = true;
    setRows(null);
    const at = window.setTimeout(() => {
      api.get<Paged<PickedPatient>>(
        `/api/patients/paged?q=${encodeURIComponent(q)}&view=${view}`
        + `&page=${page}&per_page=25`)
        .then((r: Paged<PickedPatient>) => { if (live) { setRows(r.items); setMeta(r); setFailed(""); } })
        .catch((e: unknown) => { if (live) { setRows([]); setFailed(errorText(e)); } });
    }, q ? 200 : 0);
    return () => { live = false; window.clearTimeout(at); };
  }, [q, view, page]);

  // A narrower list is a different list, so page 4 of it means nothing.
  useEffect(() => { setPage(1); }, [q, view]);

  const has = (id: number) => held.some((p) => p.id === id);
  const toggle = (p: PickedPatient) =>
    setHeld((was) => has(p.id) ? was.filter((x) => x.id !== p.id) : [...was, p]);
  const allHere = (rows ?? []).length > 0 && (rows ?? []).every((p) => has(p.id));

  return (
    <div className="modal-backdrop" onClick={onCancel}>
      <div className="modal modal-full pick-patients"
           onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onCancel} />
        <h2>Choose patients</h2>

        {/* THE SEARCH IS A DIRECT CHILD OF THE RAIL, as it is on every
            other rail in the product. It was wrapped in `.filter-dim`,
            which is for a dimension picker and caps what it holds at
            `min-width: 9rem` - and that rule sits below `.filter-search`
            in the sheet, so it overrode the 12rem floor the search sets
            for itself. Rendered and measured: the box came out at 164px
            with its own placeholder cut to "Name, phone, membe", wedged
            against four chips. Unwrapped it takes `flex: 1 1 18rem` and
            the rail's `max-width: none`, so it fills what the chips
            leave. The magnifier goes with the wrapper; no other search
            in the product carries one. */}
        <div className="toolbar pick-patients-bar">
          <input type="search" className="filter-search" value={q}
                 onChange={(e) => setQ(e.target.value)}
                 placeholder="Name, phone, membership or code" />
          <span className="view-strip pick-patients-views">
            {VIEWS.map((v) => (
              <button key={v.value} type="button"
                      className={`view-chip${view === v.value ? " on" : ""}`}
                      aria-pressed={view === v.value}
                      onClick={() => setView(v.value)}>{v.label}</button>
            ))}
          </span>
        </div>

        <div className="pick-patients-list">
          <table className="table pick-patients-table">
            <thead>
              <tr>
                <th className="pick-tick">
                  {/* Takes this PAGE, and says so: a tick that silently
                      took 3,000 patients off a list nobody has seen is
                      not a convenience. */}
                  <input type="checkbox" checked={allHere}
                         aria-label="Tick everyone on this page"
                         onChange={() => setHeld((was) => allHere
                           ? was.filter((p) => !(rows ?? []).some((r) => r.id === p.id))
                           : [...was, ...(rows ?? []).filter((r) => !has(r.id))])} />
                </th>
                <th>Patient</th>
                <th>Contact</th>
              </tr>
            </thead>
            <tbody>
              {rows === null && Array.from({ length: 8 }, (_, i) => (
                <tr key={i} className="pick-ghost" aria-hidden>
                  <td /><td><span className="sk-line" /></td><td><span className="sk-line" /></td>
                </tr>
              ))}
              {rows?.map((p) => (
                <tr key={p.id} className={has(p.id) ? "picked" : ""}
                    onClick={() => toggle(p)}>
                  <td className="pick-tick">
                    <input type="checkbox" checked={has(p.id)}
                           onChange={() => toggle(p)}
                           onClick={(e) => e.stopPropagation()}
                           aria-label={`Choose ${p.first_name} ${p.last_name}`} />
                  </td>
                  <td><Person name={`${p.first_name} ${p.last_name}`.trim()} /></td>
                  {/* A patient with no way to reach them is the one fact
                      this screen must not hide: they cannot be messaged. */}
                  <td className={p.phone || p.email ? "muted" : "warn-text"}>
                    {p.phone || p.email || "no phone or email on file"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {failed && <p data-said className="warn-text">{failed}</p>}
          {rows !== null && rows.length === 0 && !failed && (
            <p data-said className="muted">No patient matches that.</p>
          )}
        </div>

        {meta && <Pagination meta={meta} onPage={setPage} noun="patients" />}

        <div className="modal-actions pick-patients-actions">
          <span className="pick-patients-count">
            <b>{held.length.toLocaleString()}</b>{" "}
            {held.length === 1 ? "patient" : "patients"} chosen
          </span>
          <button type="button" className="btn ghost" onClick={onCancel}>
            Cancel
          </button>
          <button type="button" className="btn primary"
                  disabled={held.length === 0}
                  onClick={() => onDone(held)}>
            Use these {held.length > 0 ? held.length.toLocaleString() : ""}
          </button>
        </div>
      </div>
    </div>
  );
}
