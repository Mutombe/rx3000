/* Who works here, and what they may do.
 *
 * WHY THIS SCREEN DID NOT EXIST UNTIL NOW, AND WHAT THAT COST.
 *
 * `POST /api/auth/users` has been in the API since the beginning and had no
 * caller anywhere in the product. So every staff change - a new pharmacist,
 * a promotion, somebody leaving - went through a terminal and a developer.
 * Two consequences, and the second is a control failure rather than an
 * inconvenience:
 *
 * A pharmacist who started on Monday could not sign in on Monday.
 *
 * AND A LEAVER COULD NOT BE SWITCHED OFF. Their login stayed live for as
 * long as somebody remembered to ask for it to be dealt with, which is the
 * single most ordinary security failure in a small business.
 *
 * THE PASSWORD IS NEVER TYPED BY THE MANAGER. The server issues a strong
 * temporary one and shows it once; see `auth.temporary_password` for why
 * that is better than the alternative rather than merely easier. The
 * password is shown in a panel that has to be dismissed deliberately,
 * because it cannot be retrieved afterwards - only reissued.
 */
import { useEffect, useMemo, useState } from "react";
import {
  ArrowsLeftRight, Key, PencilSimple, Plus, Prohibit, X,
} from "@phosphor-icons/react";

import { api, errorText } from "../api";
import BusyButton from "../components/BusyButton";
import { useConfirm } from "../components/Confirm";
import { EmptyRow } from "../components/Empty";
import { GhostTableRows } from "../components/Skeleton";
import ModalClose from "../components/ModalClose";
import PageHead from "../components/PageHead";
import Person from "../components/Person";
import Select from "../components/Select";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import { useCan } from "../session";

interface Staff {
  id: number;
  username: string;
  full_name: string;
  role: string;
  branch_id: number | null;
  branch_name: string;
  active: boolean;
  avatar_seed?: string;
  temporary_password?: string;
}

interface Branch { id: number; name: string; code?: string }

interface Role { role: string; says: string; grants: number }

export default function StaffPage() {
  const toast = useToast();
  const confirm = useConfirm();
  const mayManage = useCan("staff.manage");

  const [people, setPeople] = useState<Staff[] | null>(null);
  const [branches, setBranches] = useState<Branch[]>([]);
  const [roles, setRoles] = useState<Role[]>([]);
  const [failed, setFailed] = useState("");
  const [editing, setEditing] = useState<Staff | "new" | null>(null);
  //: Shown once and never again. See the note at the top of the file.
  const [issued, setIssued] = useState<{ who: string; password: string } | null>(null);
  const [showGone, setShowGone] = useState(false);

  async function load() {
    setFailed("");
    try {
      const [staff, branchList] = await Promise.all([
        api.get<Staff[]>("/api/auth/users"),
        api.get<Branch[]>("/api/branches").catch(() => [] as Branch[]),
      ]);
      setPeople(staff);
      setBranches(branchList);
    } catch (e) {
      setFailed(errorText(e, "The staff list could not be loaded."));
      setPeople([]);
    }
  }

  useEffect(() => { void load(); }, []);
  /* THE ROLES COME FROM THE SERVER, WITH THEIR OWN DESCRIPTIONS.
     `/api/auth/roles` already serves what each role is for, and its own note
     says why: "a role list typed into the browser goes stale the moment one
     is added here, and the way it fails is somebody being offered a role
     that no longer exists. That has already happened once." This screen had
     such a list in it for about an hour. */
  useEffect(() => {
    api.get<Role[]>("/api/auth/roles")
      .then((r) => setRoles(Array.isArray(r) ? r : []))
      .catch(() => setRoles([]));
  }, []);
  const saysOf = useMemo(() => {
    const out: Record<string, string> = {};
    roles.forEach((r) => { out[r.role] = r.says; });
    return out;
  }, [roles]);

  const shown = useMemo(
    () => (people || []).filter((p) => showGone || p.active),
    [people, showGone]);
  const gone = useMemo(
    () => (people || []).filter((p) => !p.active).length, [people]);

  async function retire(person: Staff) {
    const ok = await confirm({
      title: `${person.full_name} can no longer sign in?`,
      body: "Their name stays on every dispensing they checked, every "
          + "register entry they signed and every till they cashed up. "
          + "Nothing they did is removed — only the ability to sign in.",
      confirmLabel: "Stop their access",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.delete(`/api/auth/users/${person.id}`);
      toast.ok(`${person.full_name} can no longer sign in.`);
      await load();
    } catch (e) {
      toast.error(errorText(e, "That could not be done."));
    }
  }

  async function reissue(person: Staff) {
    const ok = await confirm({
      title: `A new password for ${person.full_name}?`,
      body: "Their current password and till PIN both stop working "
          + "immediately. The new password is shown once, here, for you to "
          + "pass on — it cannot be looked up afterwards.",
      confirmLabel: "Issue one",
    });
    if (!ok) return;
    try {
      const back = await api.post<Staff>(
        `/api/auth/users/${person.id}/temporary-password`);
      setIssued({ who: person.full_name,
                  password: back.temporary_password || "" });
      await load();
    } catch (e) {
      toast.error(errorText(e, "A new password could not be issued."));
    }
  }

  async function place(person: Staff, branchId: string) {
    try {
      await api.post(`/api/auth/users/${person.id}/placement`,
                     { branch_id: branchId ? Number(branchId) : null });
      toast.ok(`${person.full_name} now works at `
               + `${branches.find((b) => String(b.id) === branchId)?.name
                   || "no branch"}.`);
      await load();
    } catch (e) {
      toast.error(errorText(e, "That move could not be recorded."));
    }
  }

  return (
    <div className="page">
      <PageHead
        title="Staff Logins"
        sub="Who works here, and what they may do"
        hint="A password is never typed here. The system issues one and shows it once."
        count={shown.length}
      />

      <div className="qt-actions">
        {mayManage && (
          <button className="btn primary" onClick={() => setEditing("new")}>
            <Plus size={15} /> Add somebody
          </button>
        )}
        {gone > 0 && (
          <button
            className={`btn ghost${showGone ? " is-on" : ""}`}
            onClick={() => setShowGone((v) => !v)}
          >
            {showGone ? "Hide" : "Show"} {gone} who {gone === 1 ? "has" : "have"} left
          </button>
        )}
      </div>

      {issued && (
        /* A PANEL, NOT A TOAST. A toast disappears on its own, and this is
           the only moment the password exists anywhere it can be read. */
        <div className="staff-issued">
          <div className="staff-issued-head">
            <strong>{issued.who}</strong>
            <button className="icon-btn" title="Done — I have sent it"
                    onClick={() => setIssued(null)}>
              <X size={15} />
            </button>
          </div>
          <code className="staff-password">{issued.password}</code>
          <p className="muted small">
            Send this and have them change it the moment they are in. It is
            not stored anywhere readable, so it cannot be looked up again —
            only replaced. Until they change it, anybody who has seen this can
            sign in as them.
          </p>
        </div>
      )}

        <table className="dt">
          <thead>
            <tr>
              <Th className="col-name">Who</Th>
              <Th className="col-code">Signs in as</Th>
              <Th className="col-who-two">Role</Th>
              <Th className="col-city">Branch</Th>
              <Th className="col-row" />
            </tr>
          </thead>
          <tbody>
            {/* ROWS, NOT A SECOND TABLE. `TableSkeleton` renders a whole
                <table> with its own head; inside this <tbody> the browser
                wrapped it in anonymous table boxes and the page loaded as
                a grid of lines. The headings above are real and drawn at
                once, which is the rule - only the cells wait. */}
            {people === null && <GhostTableRows rows={6} cols={5}
              widths={["58%", "44%", "38%", "46%", "20%"]} />}
            {people !== null && shown.length === 0 && (
              <EmptyRow cols={5} title={failed || "Nobody works here yet"}>
                {failed
                  ? "Try again in a moment."
                  : "Add the people who will be signing in at the counter."}
              </EmptyRow>
            )}
            {shown.map((person) => (
              <tr key={person.id} className={person.active ? "" : "is-muted"}>
                <td className="col-name">
                  <Person name={person.full_name} />
                  {!person.active && (
                    <span className="badge warn">no longer signs in</span>
                  )}
                </td>
                <td className="col-code mono">{person.username}</td>
                <td className="col-who-two">
                  <span className="cap">{person.role}</span>
                  <div className="muted small">
                    {saysOf[person.role] || "What this role may do is not "
                      + "recorded. Open the control panel to see it."}
                  </div>
                </td>
                <td className="col-city">
                  {mayManage && person.active ? (
                    <Select
                      value={person.branch_id ? String(person.branch_id) : ""}
                      onChange={(v) => void place(person, v)}
                      options={branches.map((b) => ({
                        value: String(b.id), label: b.name }))}
                      placeholder="not placed at a branch"
                    />
                  ) : (
                    person.branch_name || "not placed at a branch"
                  )}
                </td>
                <td className="col-row">
                  {mayManage && (
                    <div className="qt-row-tools">
                      <button className="icon-btn" title="Change their details"
                              onClick={() => setEditing(person)}>
                        <PencilSimple size={14} />
                      </button>
                      {person.active && (
                        <button className="icon-btn" title="Issue a new password"
                                onClick={() => void reissue(person)}>
                          <Key size={14} />
                        </button>
                      )}
                      {person.active && (
                        <button className="icon-btn is-danger"
                                title="Stop their access"
                                onClick={() => void retire(person)}>
                          <Prohibit size={14} />
                        </button>
                      )}
                    </div>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>

      {editing && (
        <StaffForm
          person={editing === "new" ? null : editing}
          roles={roles}
          branches={branches}
          onClose={() => setEditing(null)}
          onDone={async (made) => {
            setEditing(null);
            if (made?.temporary_password) {
              setIssued({ who: made.full_name,
                          password: made.temporary_password });
            }
            await load();
          }}
        />
      )}
    </div>
  );
}

function StaffForm({ person, roles, branches, onClose, onDone }: {
  person: Staff | null;
  roles: Role[];
  branches: Branch[];
  onClose: () => void;
  onDone: (made: Staff | null) => void | Promise<void>;
}) {
  const toast = useToast();
  const [fullName, setFullName] = useState(person?.full_name || "");
  const [username, setUsername] = useState(person?.username || "");
  const [role, setRole] = useState(person?.role || "cashier");
  const [branchId, setBranchId] = useState(
    person?.branch_id ? String(person.branch_id) : "");

  /* SUGGESTED, NOT IMPOSED. First initial and surname is what this pharmacy
     already uses - kdeshe, achikono - and a manager who wants something else
     simply types it. Only while adding: changing somebody's username later
     would orphan nothing, but it would mean the name they have been signing
     in with for a year silently stopped working. */
  useEffect(() => {
    if (person) return;
    const bits = fullName.trim().split(/\s+/).filter(Boolean);
    if (bits.length < 2) return;
    const guess = (bits[0][0] + bits[bits.length - 1])
      .toLowerCase().replace(/[^a-z]/g, "");
    setUsername((was) => (was && was !== guess.slice(0, was.length)
      ? was : guess));
  }, [fullName, person]);

  async function save() {
    if (!fullName.trim()) {
      toast.error("A name is needed. It goes on everything they do.");
      return;
    }
    try {
      if (person) {
        await api.put(`/api/auth/users/${person.id}`,
                      { full_name: fullName.trim(), role });
        if (String(person.branch_id || "") !== branchId) {
          await api.post(`/api/auth/users/${person.id}/placement`,
                         { branch_id: branchId ? Number(branchId) : null });
        }
        toast.ok(`${fullName.trim()} updated.`);
        await onDone(null);
        return;
      }
      if (!username.trim()) {
        toast.error("They need something to sign in with.");
        return;
      }
      //: NO PASSWORD IS SENT. The server issues one and hands it back on
      //: this response alone.
      const made = await api.post<Staff>("/api/auth/users", {
        username: username.trim().toLowerCase(),
        full_name: fullName.trim(),
        role,
      });
      if (branchId) {
        await api.post(`/api/auth/users/${made.id}/placement`,
                       { branch_id: Number(branchId) });
      }
      await onDone(made);
    } catch (e) {
      toast.error(errorText(e, "That could not be saved."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        <h2>{person ? person.full_name : "Add somebody"}</h2>
        <p className="muted">
          {person
            ? "Their name and what they may do. A username cannot be changed — "
              + "it is what they have been signing in with."
            : "They can sign in as soon as you have sent them the password "
              + "this produces."}
        </p>

        <div className="form-row">
          <div className="field span-7">
            <label htmlFor="st-name">Full name</label>
            <input data-caps id="st-name" value={fullName} autoFocus
                   maxLength={120}
                   onChange={(e) => setFullName(e.target.value)}
                   placeholder="e.g. NICOLE CHIURIRI" />
          </div>
          <div className="field span-5">
            <label htmlFor="st-user">Signs in as</label>
            <input id="st-user" value={username} maxLength={60}
                   disabled={!!person}
                   onChange={(e) => setUsername(e.target.value)}
                   placeholder="nchiuriri" />
          </div>
        </div>

        <div className="form-row">
          <div className="field span-6">
            <label htmlFor="st-role">Role</label>
            <Select
              value={role}
              onChange={setRole}
              options={roles.map((r) => ({
                value: r.role,
                label: `${r.role} — ${r.grants} thing${r.grants === 1 ? "" : "s"} they may do`,
              }))}
            />
            <div className="hint">
              {roles.find((r) => r.role === role)?.says
                || "Choose what they will be doing here."}
            </div>
          </div>
          <div className="field span-6">
            <label htmlFor="st-branch">Branch</label>
            <Select
              value={branchId}
              onChange={setBranchId}
              options={branches.map((b) => ({
                value: String(b.id), label: b.name }))}
              placeholder="not placed yet"
            />
            <div className="hint">
              Where they work. It decides which stock and takings they see.
            </div>
          </div>
        </div>

        <div className="modal-actions">
          <button className="btn ghost" onClick={onClose}>Cancel</button>
          <BusyButton className="btn primary" onClick={save}>
            {person ? <PencilSimple size={15} /> : <ArrowsLeftRight size={15} />}
            {person ? " Save" : " Add and issue a password"}
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
