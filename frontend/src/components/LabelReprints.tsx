/** Which labels were printed a second time, and why.
 *
 *  WHY IT IS HERE AND NOT ON THE CONTROLLED REGISTER.
 *
 *  It used to sit under the register as a second table, which made it read as
 *  part of a statutory record it is not part of. It is a log, and the logs are
 *  here: the audit log, the switch log, approvals and refusals are all in this
 *  screen already.
 *
 *  WHAT IT IS FOR. A second label for a controlled substance is the easiest way
 *  to make one dispensing look like two, so when a balance on the register does
 *  not agree with what is on the shelf, this is the first thing to read.
 *
 *  THREE ANSWERS, NOT TWO. "No label has been reprinted" and "the log could not
 *  be read" are different facts and must not render the same: the first ends an
 *  enquiry about a missing balance and the second must not be allowed to.
 */
import { useEffect, useState } from "react";
import { api, fmtDateTime } from "../api";
import { EntityLink } from "./Filters";
import { TableSkeleton } from "./Skeleton";
import Th from "./Th";

interface Reprint {
  id: number; kind: string; prescription_id: number | null;
  rx_number: string; sale_id: number | null; reason: string;
  printed_by: string; printed_at: string;
}

export default function LabelReprints() {
  const [rows, setRows] = useState<Reprint[]>([]);
  const [unknown, setUnknown] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get<Reprint[]>("/api/reprints?kind=label&limit=50")
      .then((r) => { setRows(r); setUnknown(false); })
      .catch(() => { setRows([]); setUnknown(true); })
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="card">
      <div className="card-head">
        <h3>Labels printed again</h3>
        <span className="muted small">
          Read this when a balance on the controlled register does not agree
          with the shelf
        </span>
      </div>
      {loading ? (
        <TableSkeleton cols={4}
                       headers={["When", "Script", "By", "Why"]}
                       widths={["14ch", "12ch", "12ch", "24ch"]} />
      ) : unknown ? (
        <div className="empty">
          The reprints could not be read, so this is not a statement that every
          dispensing was labelled once. Reload before settling a disagreement
          with it.
        </div>
      ) : rows.length === 0 ? (
        <div className="empty">
          No label has been reprinted. Every dispensing on the register was
          labelled once.
        </div>
      ) : (
        <table className="dt">
          <thead>
            <tr>
              <Th>When</Th><Th>Script</Th><Th>By</Th><Th>Why</Th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="small">{fmtDateTime(r.printed_at)}</td>
                <td className="mono">
                  {r.prescription_id ? (
                    <EntityLink kind="prescription" id={r.prescription_id}>
                      {r.rx_number || `#${r.prescription_id}`}
                    </EntityLink>
                  ) : "none"}
                </td>
                <td>{r.printed_by}</td>
                <td className="wrap">
                  {r.reason || <span className="muted">No reason given</span>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  );
}
