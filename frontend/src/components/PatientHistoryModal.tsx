/** What this patient has been prescribed and what they have been given.
 *
 *  Opened from the patient box on the dispensary, so the question "have they
 *  had this before, and when" is answered without leaving the script being
 *  built. Two tables, because they are two different records:
 *
 *    Dispensed  what actually went over the counter — medicine, quantity,
 *               directions, new or repeat, the script, who handed it over
 *    Scripts    what was written — date, Rx, prescriber, medicines, how many
 *               repeats are used, and where the script stands
 *
 *  Dispensed opens first: at the counter, what somebody took home matters more
 *  than what they were once prescribed. Rows are read here, not followed — a
 *  link out of the dispensary would drop the script on the screen behind it.
 */
import { useEffect, useState } from "react";
import { api, fmtDate } from "../api";
import ModalClose from "./ModalClose";
import type { Patient, Prescription } from "../types";
import Th from "./Th";
import RowLink from "./RowLink";
import { EntityLink } from "./Filters";
import { ArrowSquareOut, Check } from "@phosphor-icons/react";

interface HistoryLine {
  id: number;
  date: string;
  collected_at: string | null;
  product: string;
  strength: string;
  quantity: number;
  dosage: string;
  is_repeat: boolean;
  rx_number: string;
  dispensed_by: string;
  /** THE WAYS OUT OF THIS ROW.
   *
   *  The endpoint has sent both of these all along; this interface simply did
   *  not declare them, so the table could show a medicine and a script number
   *  and offer no way to reach either. A row that names three records and
   *  links to none of them is a dead end on the screen a pharmacist opens to
   *  answer "what has this person had before". */
  product_id: number | null;
  prescription_id: number | null;
}

type Tab = "dispensed" | "scripts";

/** Placeholder rows in the table's own columns, so the table is the table's
 *  size before a single row has arrived. Widths follow what each column holds. */
const SKELETON: Record<Tab, { head: string[]; num: number[]; widths: string[] }> = {
  dispensed: {
    // The last column is the way out of the row. It is in the skeleton too:
    // a table that grows a column when the rows land is a table that moves
    // under the hand already reaching for it.
    head: ["When", "Medicine", "Qty", "Directions", "Type", "Rx", "By", ""],
    num: [2],
    widths: ["70%", "85%", "35%", "90%", "55%", "80%", "60%", "40%"],
  },
  scripts: {
    head: ["Date", "Rx", "Prescriber", "Medicines", "Repeats", "Status", ""],
    num: [4],
    widths: ["70%", "80%", "75%", "90%", "40%", "50%", "40%"],
  },
};

function SkeletonTable({ tab }: { tab: Tab }) {
  const shape = SKELETON[tab];
  return (
    <table className="pt-table" aria-busy="true" aria-label="Loading">
      <thead>
        <tr>{shape.head.map((h, i) => (
          <th key={h} className={shape.num.includes(i) ? "num" : undefined}>{h}</th>
        ))}</tr>
      </thead>
      <tbody>
        {Array.from({ length: 8 }).map((_, r) => (
          <tr key={r}>
            {shape.widths.map((w, i) => (
              <td key={i} className={shape.num.includes(i) ? "num" : undefined}>
                <span className="skel" style={{ width: w }} />
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export default function PatientHistoryModal({ patient, onClose }: {
  patient: Patient;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("dispensed");
  const [lines, setLines] = useState<HistoryLine[] | null>(null);
  const [scripts, setScripts] = useState<Prescription[] | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api.get<HistoryLine[]>(`/api/reports/patient/${patient.id}/history`)
      .then((r) => { if (live) setLines(r); })
      .catch((e) => { if (live) { setLines([]); setError(e.message); } });
    api.get<Prescription[]>(`/api/prescriptions?patient_id=${patient.id}&limit=50`)
      .then((r) => { if (live) setScripts(r); })
      .catch((e) => { if (live) { setScripts([]); setError(e.message); } });
    return () => { live = false; };
  }, [patient.id]);

  const last = lines && lines.length ? lines[0].date : null;
  const name = `${patient.first_name} ${patient.last_name}`;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-label={`History: ${name}`}
         onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <div className="modal pt-modal pt-history">
        <ModalClose onClose={onClose} />
        <h2>
          Prescription history
          <span className="disp-entry-of">{name} · ID {patient.id_number || "not on file"}</span>
        </h2>

        {error && <div className="alert error">{error}</div>}

        <div className="fin-stats">
          <div className="fin-stat"><b>{lines ? lines.length : <span className="skel skel-num" />}</b><span>Dispensed</span></div>
          <div className="fin-stat"><b>{scripts ? scripts.length : <span className="skel skel-num" />}</b><span>Scripts</span></div>
          <div className="fin-stat"><b>{lines === null ? <span className="skel skel-num is-wide" /> : last ? fmtDate(last) : "no date"}</b><span>Last dispensed</span></div>
        </div>

        <div className="seg pt-tabs" role="tablist" aria-label="Which record">
          <button type="button" role="tab" aria-selected={tab === "dispensed"}
                  className={tab === "dispensed" ? "on" : ""} onClick={() => setTab("dispensed")}>
            Dispensed
          </button>
          <button type="button" role="tab" aria-selected={tab === "scripts"}
                  className={tab === "scripts" ? "on" : ""} onClick={() => setTab("scripts")}>
            Scripts
          </button>
        </div>

        <div className="pt-scroll">
          {tab === "dispensed" ? (
            lines === null ? <SkeletonTable tab="dispensed" />
              : lines.length === 0 ? <p className="pt-empty">Nothing has been dispensed to {patient.first_name} yet.</p>
              : (
                <table className="pt-table">
                  <thead>
                    <tr>
                      <Th>When</Th><Th>Medicine</Th><Th className="num">Qty</Th>
                      <Th>Directions</Th><Th>Type</Th><Th>Rx</Th><Th>By</Th>
                      <Th className="pt-go-col"><span className="sr-only">Open</span></Th>
                    </tr>
                  </thead>
                  <tbody>
                    {lines.map((l) => {
                      const med = `${l.product} ${l.strength || ""}`.trim();
                      return (
                        <RowLink key={l.id} to={`/dispensings/${l.id}`}>
                          <td className="nowrap">{fmtDate(l.date)}</td>
                          {/* The medicine is a door, in the colour a medicine
                              always wears. Somebody reading this table is as
                              often asking "what IS that" as "when did they
                              have it", and the answer was one click away the
                              whole time with nothing to click. */}
                          <td className="pt-clip" title={med}>
                            <EntityLink kind="product" id={l.product_id}>
                              <b>{med}</b>
                            </EntityLink>
                          </td>
                          <td className="num">{l.quantity}</td>
                          <td className="pt-clip" title={l.dosage}>{l.dosage || <span className="muted">None</span>}</td>
                          <td>
                            <span className={`badge ${l.is_repeat ? "muted" : "ok"}`}>
                              {l.is_repeat ? "Repeat" : "New"}
                            </span>
                          </td>
                          <td className="mono nowrap">
                            {l.rx_number
                              ? <EntityLink kind="prescription" id={l.prescription_id}>
                                  {l.rx_number}
                                </EntityLink>
                              : <span className="muted">none</span>}
                          </td>
                          <td className="pt-clip" title={l.dispensed_by}>
                            {l.dispensed_by
                              ? <span className="tone-person">{l.dispensed_by}</span>
                              : <span className="muted">Not recorded</span>}
                          </td>
                          <td className="pt-go-col">
                            <EntityLink kind="dispensing" id={l.id}>
                              <ArrowSquareOut size={14} weight="bold" />
                              <span className="sr-only">Open this dispensing</span>
                            </EntityLink>
                          </td>
                        </RowLink>
                      );
                    })}
                  </tbody>
                </table>
              )
          ) : (
            scripts === null ? <SkeletonTable tab="scripts" />
              : scripts.length === 0 ? <p className="pt-empty">No scripts on file for {patient.first_name}.</p>
              : (
                <table className="pt-table">
                  <thead>
                    <tr>
                      <Th>Date</Th><Th>Rx</Th><Th>Prescriber</Th>
                      <Th>Medicines</Th><Th className="num">Repeats</Th><Th>Status</Th>
                      <Th className="pt-go-col"><span className="sr-only">Open</span></Th>
                    </tr>
                  </thead>
                  <tbody>
                    {scripts.map((rx) => {
                      const meds = (rx.items ?? [])
                        .map((i: any) => `${i.product?.name ?? ""} ${i.product?.strength ?? ""}`.trim())
                        .filter(Boolean).join(", ");
                      const used = (rx.items ?? []).reduce((n: number, i: any) => n + (i.repeats_used || 0), 0);
                      const allowed = (rx.items ?? []).reduce((n: number, i: any) => n + (i.repeats_allowed || 0), 0);
                      return (
                        <RowLink key={rx.id} to={`/prescriptions/${rx.id}`}>
                          <td className="nowrap">{fmtDate((rx as any).date_prescribed)}</td>
                          <td className="mono nowrap">
                            <EntityLink kind="prescription" id={rx.id}>
                              {rx.rx_number || (rx as any).draft_ref || `#${rx.id}`}
                            </EntityLink>
                          </td>
                          {/* The prescriber is a record too, and the question
                              after "who wrote this" is almost always "what
                              else have they written". */}
                          <td className="pt-clip" title={(rx as any).doctor?.name ?? ""}>
                            {(rx as any).doctor
                              ? <EntityLink kind="prescriber" id={(rx as any).doctor.id}>
                                  {(rx as any).doctor.name}
                                </EntityLink>
                              : <span className="muted">None</span>}
                          </td>
                          <td className="pt-clip" title={meds}>{meds || <span className="muted">None</span>}</td>
                          <td className="num">{allowed ? `${used}/${allowed}` : "none"}</td>
                          <td>
                            <span className={`badge ${(rx as any).status === "draft" ? "warn" : "muted"}`}>
                              {(rx as any).status}
                            </span>
                          </td>
                          <td className="pt-go-col">
                            <EntityLink kind="prescription" id={rx.id}>
                              <ArrowSquareOut size={14} weight="bold" />
                              <span className="sr-only">Open this script</span>
                            </EntityLink>
                          </td>
                        </RowLink>
                      );
                    })}
                  </tbody>
                </table>
              )
          )}
        </div>

        <div className="disp-edit-actions">
          <span className="finish-spacer" />
        </div>
      </div>
    </div>
  );
}
