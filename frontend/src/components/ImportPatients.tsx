/** Bring a pharmacy's patient list in from wherever it already is.
 *
 *  A pharmacy arriving on this system has its patients somewhere already: the
 *  system it is leaving, a spreadsheet a receptionist has kept for nine years,
 *  or a scheme's membership file. Typing four thousand of them in is not a
 *  migration plan, it is a reason to stay where they are.
 *
 *  TWO PHASES, AND THE FIRST ONE IS MOST OF THE VALUE.
 *
 *  Choosing a file reads it and says what WOULD happen, row by row, without
 *  writing anything. That is where somebody discovers that column D is a date
 *  in American order, or that half the file is already on file. A bulk write
 *  nobody can preview is a bulk write nobody dares run.
 *
 *  The second phase is one button, and it says how many it is about to make.
 */
import { useState } from "react";
import { UploadSimple, X } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "./ModalClose";
import BusyButton from "./BusyButton";
import { EmptyRow } from "./Empty";
import { useToast } from "./Toast";

interface Line {
  row: number; what: string; who: string; why: string;
  /** No identity number, so a second import would make a second copy. */
  unchecked?: boolean;
  /** The date of birth in the file could not be read, so this row arrives
   *  without one. */
  no_date?: boolean;
}
interface Plan {
  applied: boolean; rows: number; new: number; already: number;
  skipped: number; unchecked: number; no_date: number; plan: Line[];
}

export default function ImportPatients({ onClose, onDone }: {
  onClose: () => void;
  /** Called after rows are written, so the list behind can reload. */
  onDone: () => void;
}) {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [name, setName] = useState("");
  const [reading, setReading] = useState(false);
  const toast = useToast();
  const run = useOptimistic();

  async function read(file: File) {
    setName(file.name);
    setReading(true);
    setPlan(null);
    const body = new FormData();
    body.append("file", file);
    body.append("apply", "false");
    try {
      setPlan(await api.post<Plan>("/api/patients/import", body));
    } catch (e) {
      toast.error(errorText(e, "That file could not be read."));
      setName("");
    } finally {
      setReading(false);
    }
  }

  async function write() {
    const input = document.getElementById("imp-file") as HTMLInputElement | null;
    const file = input?.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.append("file", file);
    body.append("apply", "true");
    run({
      shut: onClose,
      work: async () => {

        const done = await api.post<Plan>("/api/patients/import", body);
        toast.ok(`${done.new} patient${done.new === 1 ? "" : "s"} added.`);
        onDone();
      },
      failed: "Nothing was imported.",
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal imp" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <div className="imp-head">
          <h2>Bring in a patient list</h2>
          <button className="btn ghost sm" onClick={onClose} aria-label="Close">
            <X size={14} />
          </button>
        </div>

        <p className="muted">
          An Excel file or a CSV. The columns can be named whatever the other
          system called them: surname, DOB, member number and the rest are all
          recognised. Nothing is written until you say so.
        </p>

        <label className="imp-drop">
          <UploadSimple size={20} />
          <span>{name || "Choose a file"}</span>
          <input id="imp-file" type="file" accept=".csv,.xlsx,.xlsm"
                 onChange={(e) => { const f = e.target.files?.[0]; if (f) read(f); }} />
        </label>

        {reading && <p className="muted">Reading it…</p>}

        {plan && (
          <>
            {/* The counts first, because that is the decision. The lines under
                them are for the row somebody does not believe. */}
            <div className="wc-bands imp-counts">
              <div className="wl-stat"><b>{plan.new}</b><span>to be added</span></div>
              <div className="wl-stat"><b>{plan.already}</b><span>already on file</span></div>
              <div className={`wl-stat${plan.skipped ? " wc-stale" : ""}`}>
                <b>{plan.skipped}</b><span>cannot be read</span>
              </div>
              {/* The one worth knowing before pressing, not after: a row with
                  no identity number cannot be checked against the list, so
                  importing this file twice would add that person twice. */}
              <div className={`wl-stat${plan.unchecked ? " wc-stale" : ""}`}>
                <b>{plan.unchecked}</b><span>cannot be checked for duplicates</span>
              </div>
              {/* AND THE ONE THAT USED TO HAPPEN IN SILENCE.
                  A date the reader will not guess at — 03/04 is April here and
                  March elsewhere — was dropped without a word, so a list came
                  in and a few hundred people had no date of birth and nothing
                  had said so. A preview that does not mention what it is about
                  to lose is not a preview. */}
              <div className={`wl-stat${plan.no_date ? " wc-stale" : ""}`}>
                <b>{plan.no_date}</b><span>arriving with no date of birth</span>
              </div>
            </div>

            <div className="imp-lines">
              <table className="dt">
                <thead><tr><th>Row</th><th>Who</th><th>What happens</th></tr></thead>
                <tbody>
                  {/* A FILE THAT READ AS NOTHING IS THE COMMONEST WAY THIS
                      GOES WRONG, AND IT LOOKED LIKE A BROKEN SCREEN.
                      A workbook whose first sheet is a cover page, or a CSV
                      exported with the header two rows down, produces no rows
                      and a table header above a void. The counts above all say
                      nought, which is true and answers nothing. */}
                  {plan.plan.length === 0 && (
                    <EmptyRow cols={3} title="Nothing in this file read as a patient">
                      Every row was blank, or the column names are on a
                      different row from the one that was read. A workbook is
                      read from its first sheet, and the first row of that
                      sheet has to be the column names.
                    </EmptyRow>
                  )}
                  {plan.plan.map((l) => (
                    <tr key={l.row}>
                      <td className="mono">{l.row}</td>
                      <td>{l.who || <span className="muted">No name</span>}</td>
                      <td>
                        <span className={`state ${l.what === "new patient" ? "ok"
                          : l.what === "skipped" ? "warn" : "idle"}`}>{l.what}</span>
                        {l.why && <span className="muted small"> · {l.why}</span>}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="modal-actions">
              <BusyButton className="btn primary" onClick={write}
                          disabled={!plan.new} busyLabel="Adding them…">
                Add {plan.new} patient{plan.new === 1 ? "" : "s"}
              </BusyButton>
            </div>
          </>
        )}
      </div>
    </div>
  );
}
