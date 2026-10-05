/** A prescriber, and the scripts they have sent in.
 *
 *  Doctors' names appear on every script and none of them opened. What a
 *  pharmacy wants to know about a prescriber it deals with often is what they
 *  write, so their habits are here alongside the list — a surgery that sends
 *  the same three medicines every week is a stock decision, not just a name.
 */
import { useCallback, useEffect, useState } from "react";
import { api, errorText, fmtDate , sentence} from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import { useAsk, useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import { useParams } from "react-router-dom";
import Person from "../components/Person";
import Th from "../components/Th";
import { Archive } from "@phosphor-icons/react";

interface Script {
  id: number; rx_number: string | null; status: string;
  date_prescribed: string; created_at: string;
  patient: { id: number | null; name: string };
}
interface Data {
  id: number; name: string; practice_number: string; ahfoz_number: string;
  hpa_number: string; phone: string;
  email: string; speciality: string; script_count: number;
  prescriptions: Script[];
  most_prescribed: { product_id: number; product: string; times: number }[];
}

export default function PrescriberDetail() {
  const { id } = useParams();
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.get<Data>(`/api/doctors/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That prescriber could not be opened.")));
  }, [id]);
  useEffect(load, [load]);

  const toast = useToast();
  const ask = useAsk();
  const confirm = useConfirm();
  /** Correct the practice number, which is what a funder adjudicates on.
   *
   *  Typed wrong it was permanent, and every claim carrying this prescriber
   *  was rejected for as long as the record stood — the only escape being a
   *  second prescriber with the same name.
   */
  async function editField(field: "practice_number" | "ahfoz_number" | "phone" | "speciality",
                           label: string, current: string) {
    if (!d) return;
    const answer = await ask({
      title: `${label} for ${d.name}`,
      body: field === "practice_number"
        ? "This is what a funder adjudicates on. A claim carrying the wrong "
          + "one is rejected every time."
        : field === "ahfoz_number"
          ? "The prescriber's AHFoZ provider number. A funder that cannot "
            + "identify who wrote the script will not pay the claim."
          : undefined,
      field: label,
      placeholder: current || undefined,
      required: field === "practice_number",
      confirmLabel: "Save",
    });
    if (!answer.ok) return;
    try {
      await api.put(`/api/doctors/${d.id}`, { [field]: answer.value });
      toast.ok(`${label} saved.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function retire() {
    if (!d) return;
    const ok = await confirm({
      title: `Retire ${d.name}?`,
      body: `They stop appearing when a script is captured. The `
          + `${d.script_count} script(s) they wrote still say who wrote them.`,
      confirmLabel: "Retire them",
      destructive: true,
    });
    if (!ok) return;
    try {
      const r = await api.delete<{ message: string }>(`/api/doctors/${d.id}`);
      toast.ok(r.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }
  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Control Panel", to: "/admin" },
              { label: d?.name ?? "This prescriber" }]}
      eyebrow="Prescriber"
      title={d?.name ?? ""}
      subtitle={d && [d.speciality, d.practice_number, d.phone]
        .filter(Boolean).join(" · ")}
      loading={!d && !error}
      error={error}
      actions={d && (
        <div className="page-actions">
          <BusyButton className="btn secondary"
            onClick={() => editField("practice_number", "Practice number",
                                     d.practice_number)}
            busyLabel="Saving…">
            {d.practice_number ? "Practice number" : "Add a practice number"}
          </BusyButton>
          <BusyButton className="btn secondary" busyLabel="Saving…"
            onClick={() => editField("ahfoz_number", "AHFoZ number", d.ahfoz_number)}>
            {d.ahfoz_number ? "AHFoZ number" : "Add an AHFoZ number"}
          </BusyButton>
          <BusyButton className="btn secondary" busyLabel="Saving…"
            onClick={() => editField("phone", "Phone", d.phone)}>
            Phone
          </BusyButton>
          <BusyButton className="btn ghost" onClick={retire} busyLabel="Retiring…"><Archive size={14} weight="bold" /> 
            Retire
          </BusyButton>
        </div>
      )}
      facts={[
        /* The same five things are asked of every prescriber, and asking them
           costs nothing, so the words are up before the doctor is. Only the
           count and the numbers beside them wait. */
        { label: "Scripts sent in",
          value: <Figure ready={!!d} w="4ch">{d?.script_count}</Figure> },
        { label: "Practice number",
          value: <span className="mono">
            <Figure ready={!!d} w="12ch">{d && (d.practice_number || "none")}</Figure>
          </span> },
        { label: "AHFoZ number",
          value: <span className="mono">
            <Figure ready={!!d} w="12ch">{d && (d.ahfoz_number || "none")}</Figure>
          </span> },
        { label: "Telephone",
          value: <Figure ready={!!d} w="13ch">{d && (d.phone || "none")}</Figure> },
        { label: "Email",
          value: <Figure ready={!!d} w="16ch">{d && (d.email || "none")}</Figure> },
      ]}
    >
      {/* A prescriber page always has these two panels and always has these
          column heads: what changes between one doctor and the next is the
          rows. Holding the headings back until the fetch returned meant the
          reader could not even see what they were waiting for. Now the words
          "What they prescribe most" and "Scripts" are on the screen from the
          first frame, and only the rows beneath them pulse.

          Both empty lines sit after the ghost arm on purpose: nothing has come
          in from this prescriber is a finding, and a page that has not been
          told anything is in no position to report it. */}
      <Panel title="What they prescribe most" count={d?.most_prescribed.length}
             empty={d ? "No script from this prescriber has been captured." : undefined}>
        <table className="dt">
          <thead><tr><Th>Medicine</Th><Th className="num">Times</Th></tr></thead>
          {!d ? (
            <GhostRows cols={2} rows={3} widths={["80%", "30%"]} />
          ) : (
            <tbody>
              {d.most_prescribed.map((m) => (
                <tr key={m.product_id}>
                  <td>
                    <EntityLink kind="product" id={m.product_id}>{m.product}</EntityLink>
                  </td>
                  <td className="num">{m.times}</td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>

      <Panel title="Scripts" count={d?.prescriptions.length}
             empty={d ? "Nothing has come in from this prescriber." : undefined}
             aside={d && d.script_count > d.prescriptions.length
               ? <span className="muted small">
                   showing the most recent {d.prescriptions.length} of {d.script_count}
                 </span>
               : undefined}>
        <div className="dt-scroll" style={{ maxHeight: "50vh" }}>
          <table className="dt">
            <thead>
              <tr><Th>Script</Th><Th>Patient</Th><Th>Written</Th><Th>Status</Th></tr>
            </thead>
            {!d ? (
              <GhostRows cols={4} rows={3} widths={["60%", "70%", "50%", "40%"]} />
            ) : (
              <tbody>
                {d.prescriptions.map((p) => (
                  <tr key={p.id}>
                    <td className="mono">
                      <EntityLink kind="prescription" id={p.id}>
                        {p.rx_number || `#${p.id}`}
                      </EntityLink>
                    </td>
                    <td>
                      <EntityLink kind="patient" id={p.patient.id}><Person name={p.patient.name} /></EntityLink>
                    </td>
                    <td>{fmtDate(p.date_prescribed)}</td>
                    <td><span className="badge">{sentence(p.status)}</span></td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      </Panel>
    </RecordPage>
  );
}
