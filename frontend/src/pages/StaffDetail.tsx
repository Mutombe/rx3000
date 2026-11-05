/** A member of staff, as a record of work rather than a permissions screen.
 *
 *  Who dispensed what, and which tills they cashed up. The account settings
 *  live in the control panel; repeating them here would mean two places to keep
 *  right, and this page answers a different question — "what has this person
 *  actually done", which is what you want when a query lands on a dispensing
 *  from three weeks ago.
 */
import { useCallback, useEffect, useState } from "react";
import { useScheduleCodes } from "../schedules";
import { api, errorText, fmtDate, fmtDateTime, money , sentence} from "../api";
import { EntityLink } from "../components/Filters";
import RecordPage, { Panel } from "../components/RecordPage";
import { Figure, GhostRows } from "../components/Skeleton";
import BusyButton from "../components/BusyButton";
import StaffPlacement from "../components/StaffPlacement";
import { useAsk, useConfirm } from "../components/Confirm";
import { useToast } from "../components/Toast";
import { useParams } from "react-router-dom";
import Person from "../components/Person";
import Th from "../components/Th";
import { PencilSimple, Prohibit } from "@phosphor-icons/react";

interface Dispensed {
  id: number; dispensed_at: string; quantity: number; schedule: number;
  product_id: number | null; product: string;
  prescription_id: number | null; rx_number: string;
  patient: { id: number | null; name: string };
}
interface ShiftRow {
  id: number; opened_at: string; closed_at: string | null;
  status: string; variance: number;
}
interface Data {
  id: number; username: string; full_name: string; role: string;
  active: boolean; is_demo: boolean;
  dispensed_count: number; shift_count: number;
  dispensings: Dispensed[]; shifts: ShiftRow[];
}

export default function StaffDetail() {
  const sched = useScheduleCodes();
  const { id } = useParams();
  const [d, setD] = useState<Data | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    api.get<Data>(`/api/users/${id}`)
      .then(setD)
      .catch((e) => setError(errorText(e, "That member of staff could not be opened.")));
  }, [id]);
  useEffect(load, [load]);

  const toast = useToast();
  const ask = useAsk();
  const confirm = useConfirm();
  /** A staff member who leaves must stop being able to sign in.
   *
   *  The endpoint was built and no screen called it, so the most ordinary
   *  security failure a small business has — the departed employee whose login
   *  still works — had no cure in the application.
   */
  async function deactivate() {
    if (!d) return;
    const ok = await confirm({
      title: `Stop ${d.full_name} signing in?`,
      body: (
        <>
          <p>
            Their name stays on the {d.dispensed_count} dispensing(s) they
            checked and the {d.shift_count} till(s) they cashed up. Those are
            the record of who did them.
          </p>
          <p data-said className="muted">
            They are retired, never deleted. Deleting the row would not remove
            the work; it would remove the ability to say who did it.
          </p>
        </>
      ),
      confirmLabel: "Stop the login",
      destructive: true,
    });
    if (!ok) return;
    try {
      const r = await api.delete<{ message: string }>(`/api/auth/users/${d.id}`);
      toast.ok(r.message);
      load();
    } catch (e) {
      // The server refuses the last administrator and the signed-in account,
      // and says which. Shown as written.
      toast.error(errorText(e));
    }
  }

  async function changeRole() {
    if (!d) return;
    // PICKED, NOT TYPED.
    //
    // This was a free text box listing the roles in a sentence, and the
    // sentence had gone stale: it offered a role that had been retired and
    // omitted one that had been added. A role typed wrong is an account with
    // no permissions at all, found out at a counter weeks later, which is
    // exactly the failure the server side list was introduced to prevent.
    //
    // The list comes from the server for the same reason. A copy kept here
    // goes stale the next time a role is added, and it goes stale silently.
    let choices: { value: string; says: string; why?: string }[] = [];
    try {
      const said = await api.get<{ roles: { role: string; says: string }[] }>(
        "/api/auth/roles");
      choices = said.roles.map((r) => ({
        value: r.role,
        says: r.role.charAt(0).toUpperCase() + r.role.slice(1),
        why: r.says,
      }));
    } catch (e) {
      toast.error(errorText(e, "The list of roles could not be read."));
      return;
    }

    const answer = await ask({
      title: `What is ${d.full_name}'s role?`,
      body: "What somebody may do is decided by their role, and every screen "
          + "is built from it. Changing this takes effect the next time they "
          + "sign in.",
      field: "Role",
      choices,
      placeholder: d.role,
      required: true,
      confirmLabel: "Change it",
    });
    if (!answer.ok || answer.value === d.role) return;
    // Optimistic: the badge moves on the click and goes back if the server
    // refuses, which it does for the last administrator and for the account
    // doing the asking.
    const was = d.role;
    setD({ ...d, role: answer.value });
    try {
      await api.put(`/api/auth/users/${d.id}`, { role: answer.value });
      toast.ok(`${d.full_name} is now a ${answer.value}.`);
      load();
    } catch (e) {
      setD((now) => (now ? { ...now, role: was } : now));
      toast.error(errorText(e));
    }
  }

  async function reactivate() {
    if (!d) return;
    try {
      await api.put(`/api/auth/users/${d.id}`, { active: true });
      toast.ok(`${d.full_name} can sign in again.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }
  return (
    <RecordPage
      trail={[{ label: "Dashboard", to: "/" },
              { label: "Control Panel", to: "/admin" },
              { label: d?.full_name ?? "This person" }]}
      eyebrow="Staff"
      title={d?.full_name ?? ""}
      subtitle={d && `${d.role}${d.active ? "" : " · no longer active"}`}
      loading={!d && !error}
      error={error}
      actions={d && !d.is_demo && (
        <div className="page-actions">
          <BusyButton className="btn secondary" onClick={changeRole} busyLabel="Saving…"><PencilSimple size={14} weight="bold" /> 
            Change role
          </BusyButton>
          {d.active ? (
            <BusyButton className="btn danger" onClick={deactivate}
                        busyLabel="Stopping…"><Prohibit size={14} weight="bold" /> 
              Stop the login
            </BusyButton>
          ) : (
            <BusyButton className="btn primary" onClick={reactivate}
                        busyLabel="Restoring…">
              Let them sign in again
            </BusyButton>
          )}
        </div>
      )}
      facts={[
        /* The same four things are asked of everybody on the payroll, so the
           words stand and only the counts and the username wait. */
        { label: "Dispensings",
          value: <Figure ready={!!d} w="5ch">{d?.dispensed_count}</Figure> },
        { label: "Till sessions",
          value: <Figure ready={!!d} w="4ch">{d?.shift_count}</Figure> },
        { label: "Username",
          value: <span className="mono">
            <Figure ready={!!d} w="12ch">{d?.username}</Figure>
          </span> },
        { label: "Role",
          value: <Figure ready={!!d} w="12ch">{d?.role}</Figure> },
      ]}
    >
      {/* Which shop they work in, before what they have done in it: an
          administrator opening this page is usually here to place or move
          somebody, and the work history is the reference underneath.

          The placement card is the one thing here that cannot be drawn early,
          since it is asked for by staff id and there is no id until the person
          arrives. */}
      {d && <StaffPlacement userId={d.id} name={d.full_name} onChanged={load} />}

      {/* Both panel headings and both sets of column heads are the same for
          every member of staff in the building. Held behind the fetch, the
          page opened as a bare header and then grew two tables in one step.
          The empty lines stay behind it, because "has not dispensed anything"
          is a finding about a person and not about a page that is still
          waiting to hear. */}
      <Panel title="Recently dispensed" count={d?.dispensings.length}
             empty={d ? "This person has not dispensed anything." : undefined}>
        <div className="dt-scroll" style={{ maxHeight: "46vh" }}>
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th><Th>Medicine</Th><Th>Patient</Th>
                <Th>Script</Th><Th className="num">Qty</Th>
              </tr>
            </thead>
            {!d ? (
              <GhostRows cols={5} rows={3} widths={["70%", "80%", "65%", "55%", "30%"]} />
            ) : (
              <tbody>
                {d.dispensings.map((r) => (
                  <tr key={r.id}>
                    <td>{fmtDateTime(r.dispensed_at)}</td>
                    <td>
                      <EntityLink kind="product" id={r.product_id}>
                        {r.product || "none"}
                      </EntityLink>
                      {r.schedule >= 5 && <span className="badge sched">{sched(r.schedule)}</span>}
                    </td>
                    <td>
                      <EntityLink kind="patient" id={r.patient.id}><Person name={r.patient.name} /></EntityLink>
                    </td>
                    <td className="mono">
                      <EntityLink kind="prescription" id={r.prescription_id}>
                        {r.rx_number || "none"}
                      </EntityLink>
                    </td>
                    <td className="num">{r.quantity}</td>
                  </tr>
                ))}
              </tbody>
            )}
          </table>
        </div>
      </Panel>

      <Panel title="Till sessions" count={d?.shifts.length}
             empty={d ? "This person has not run a till." : undefined}>
        <table className="dt">
          <thead>
            <tr><Th>Opened</Th><Th>Closed</Th><Th>Status</Th><Th className="num">Variance</Th></tr>
          </thead>
          {!d ? (
            <GhostRows cols={4} rows={3} widths={["70%", "70%", "45%", "40%"]} />
          ) : (
            <tbody>
              {d.shifts.map((s) => (
                <tr key={s.id}>
                  <td>
                    <EntityLink kind="shift" id={s.id}>{fmtDateTime(s.opened_at)}</EntityLink>
                  </td>
                  <td>{s.closed_at ? fmtDateTime(s.closed_at)
                    : <span className="muted">Still open</span>}</td>
                  <td><span className="badge">{sentence(s.status)}</span></td>
                  <td className="num">
                    {Math.abs(s.variance) < 0.005
                      ? <span className="muted">Balanced</span>
                      : money(s.variance)}
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      </Panel>
    </RecordPage>
  );
}
