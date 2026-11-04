/** The pharmacies on this deployment, and who belongs to which.
 *
 *  The only screen in the system that looks across tenants, and the only one a
 *  customer's own administrator cannot open. That distinction is the whole
 *  point: `admin` means "runs this pharmacy" and is held by a customer, so an
 *  administrator who could assign users to tenants could read another
 *  pharmacy's patients by moving themselves into it. The server refuses them
 *  with a 403; this page simply says so rather than rendering an empty table
 *  that looks broken.
 *
 *  Creating a pharmacy creates its first branch and first administrator at the
 *  same time, because a tenant with neither cannot hold stock or be signed
 *  into, and a half-made pharmacy looks finished from a list.
 */
import { useCallback, useEffect, useState } from "react";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import ModalClose from "../components/ModalClose";
import { ArrowClockwise, Buildings, Warning, X } from "@phosphor-icons/react";
import { api, errorText, fmtDate } from "../api";
import BusyButton from "../components/BusyButton";
import Select from "../components/Select";
import { useToast } from "../components/Toast";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import { useSession } from "../session";

interface Pharmacy {
  id: number; name: string; trading_name: string; registration_no: string;
  phone: string; email: string; city: string; address: string;
  active: boolean; created_at: string; users: number; branches: number;
}
interface Person {
  id: number; username: string; full_name: string; role: string;
  active: boolean; is_platform_admin?: boolean;
}

const BLANK = {
  name: "", city: "", phone: "", registration_no: "",
  branch_name: "Main branch",
  admin_name: "", admin_username: "", admin_password: "",
};

export default function Pharmacies() {
  const [forbidden, setForbidden] = useState(false);
  const [spinning, setSpinning] = useState(false);
  const [adding, setAdding] = useState(false);

  /* The list, with the row you just added already in it.
   *
   * The dialog used to close and then nothing happened until the server
   * answered — on a branch line that is a second or two of a table that looks
   * exactly as it did before you pressed the button, which is the moment
   * somebody presses it again. The placeholder goes in at once, drawn in a
   * quieter state, and is replaced by the real row when the server confirms or
   * taken away again if it refuses. */
  const list = useOptimisticList<Pharmacy>({
    load: async () => {
      setSpinning(true);
      try {
        const d = await api.get<{ items: Pharmacy[] }>("/api/pharmacies");
        setForbidden(false);
        return d.items ?? [];
      } catch (e: any) {
        // A 403 here is not a broken list, it is a person who may not see the
        // estate. Said in its own words rather than as a load failure.
        if (e?.status === 403) { setForbidden(true); return []; }
        throw e;
      } finally {
        window.setTimeout(() => setSpinning(false), 350);
      }
    },
    key: (p) => p.id,
  });
  const rows = list.items;
  const [form, setForm] = useState({ ...BLANK });
  const [open, setOpen] = useState<Pharmacy | null>(null);
  const [people, setPeople] = useState<Person[]>([]);
  const [peopleUnknown, setPeopleUnknown] = useState(false);
  const [loose, setLoose] = useState<Person[]>([]);
  const [moving, setMoving] = useState("");
  const toast = useToast();
  const session = useSession();

  /* The people belonging to no pharmacy, which is a second list on the same
   * screen and not part of the optimistic one.
   *
   * NOT ASKED FOR AT ALL BY SOMEBODY WHO MAY NOT HAVE IT. This screen is
   * reached by its URL as well as from the menu, and a pharmacy's own
   * administrator arriving here used to fire two requests, both refused. The
   * estate list handles its 403 and says what the screen is; this one caught
   * its own silently, so the only trace was a red 403 in the console that
   * anybody looking at it would read as a fault in the software.
   *
   * The session already carries the same flag the server guards on, so the
   * question is not asked rather than asked and swallowed.
   *
   * WAITED FOR, NOT GUESSED AT. `me` is null on the first render and the flag
   * then reads as absent, which is the same shape as an api too old to send
   * it — so asking on the strength of "not false" fired the request before the
   * session had arrived and the 403 was back in the console. `known` is the
   * distinction the session exists to draw: still fetching is not the same
   * answer as no.
   *
   * Explicitly false once it is known, because an api deployed before this
   * field existed sends neither true nor false, and treating that as no would
   * empty the screen for the one person who runs it. */
  const maySeeEstate = session.known && session.me?.is_platform_admin !== false;
  const loadLoose = useCallback(() => {
    if (!maySeeEstate) { setLoose([]); return; }
    api.get<{ items: Person[] }>("/api/pharmacies/unassigned/users")
      .then((d) => setLoose(d.items ?? []))
      .catch(() => setLoose([]));
  }, [maySeeEstate]);
  useEffect(() => { loadLoose(); }, [loadLoose]);

  const load = useCallback(() => {
    list.reload();
    loadLoose();
  }, [list, loadLoose]);

  function openPharmacy(p: Pharmacy) {
    setOpen(p);
    setMoving("");
    api.get<{ items: Person[] }>(`/api/pharmacies/${p.id}/users`)
      .then((d) => { setPeople(d.items ?? []); setPeopleUnknown(false); })
      .catch(() => { setPeople([]); setPeopleUnknown(true); });
  }

  async function create() {
    // Closed before the write, and the row is in the table before the request
    // has left. `create` puts the draft in, swaps it for whatever the server
    // returns, and removes it again with a message if the server refuses.
    // Taken once, so the request and the placeholder are the same thing even
    // if the form is edited or cleared underneath them.
    const draft = { ...form } as unknown as Pharmacy;
    setAdding(false);
    const ok = await list.create(
      draft,
      () => api.post<Pharmacy>("/api/pharmacies", draft),
      `${draft.name} created, with its first branch and administrator.`,
    );
    if (ok) {
      setForm({ ...BLANK });
      loadLoose();
    } else {
      // The form is reopened still holding what they typed. A refusal here is
      // usually a name already taken, and retyping six fields to change one
      // word is a punishment for the server's answer. The hook has already
      // taken the row back out and said why.
      setAdding(true);
    }
  }

  async function suspend(p: Pharmacy) {
    try {
      await api.put(`/api/pharmacies/${p.id}`, { active: !p.active });
      toast.ok(p.active
        ? `${p.name} is suspended. Their records are kept.`
        : `${p.name} is active again.`);
      load();
    } catch (e) {
      toast.error(errorText(e, "That could not be changed. Nothing was saved."));
    }
  }

  async function assign() {
    if (!open || !moving) return;
    try {
      const done = await api.post<{ username: string; pharmacy: string }>(
        `/api/pharmacies/${open.id}/users/${moving}`, {});
      toast.ok(`${done.username} now belongs to ${done.pharmacy}.`);
      setMoving("");
      openPharmacy(open);
      load();
    } catch (e) {
      toast.error(errorText(e, "That person could not be moved. Nothing was saved."));
    }
  }

  /* ABOVE THE REFUSAL, AND IT HAS TO BE.
   *
   * This sat below the `forbidden` return. React counts the hooks a component
   * calls and requires the same number every render, so the moment the server
   * answered 403 and `forbidden` flipped, this render called one hook fewer
   * than the last one and React threw error #300 — the whole screen went
   * blank, with the 403 in the console beside it. A page written to explain a
   * refusal politely could not survive being refused.
   *
   * Nothing below an early return may be a hook. This one takes `rows`, which
   * is an empty list in exactly the case that used to crash. */
  const pick = useRowPicker(rows ?? [], (p) => p.id, { noun: "pharmacy" });

  if (forbidden) {
    return (
      <>
        <div className="page-head"><h1>Pharmacies</h1></div>
        <div className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            This screen is for whoever operates RX5000, not for a pharmacy&rsquo;s
            own administrator. Being an administrator of this pharmacy does not
            include creating others or moving people between them. An account
            that could do that could read another pharmacy&rsquo;s patients.
          </span>
        </div>
      </>
    );
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  return (
    <>
      <PageHead
        title="Pharmacies"
        hint="Every business on this deployment, and who belongs to which"
        count={<><Figure ready={!list.loading} w="3ch">{!list.loading && rows.length}</Figure>{" "}on this deployment</>}
        also={
          <button className="btn secondary" onClick={load}>
            <ArrowClockwise size={15} className={spinning ? "spin" : ""} /> Refresh
          </button>
        }
        primary={
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Buildings size={15} /> New pharmacy
          </button>
        }
      />

      {list.error && <div className="alert error">{list.error}</div>}

      {/* People who belong to no pharmacy can sign in and then see nothing,
          because the scoping fails closed. Safe, but baffling for whoever it
          happens to, so it is surfaced here rather than reported as "the
          system is empty". */}
      {loose.length > 0 && (
        <div className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            <b>{loose.length} {loose.length === 1 ? "person belongs" : "people belong"} to
            no pharmacy</b> ({loose.map((p) => p.username).join(", ")}). They can sign
            in and will see nothing at all, because data is only visible to the
            pharmacy it belongs to. Open a pharmacy below to move them.
          </span>
        </div>
      )}

      <div className="card">
        <Refreshable
          loading={list.loading}
          hasData={rows.length > 0}
          skeleton={<TableSkeleton cols={7} rowHeight={66}
                                   headers={["Pharmacy", "City", "Branches", "People",
                                             "Since", "State", ""]}
                                   widths={["22ch", "14ch", "8ch", "10ch", "10ch", "10ch", "6ch"]} />}
        >
        <table className="dt dt-wide">
          <thead>
            <tr>
              {pick.head}
              <Th className="col-who-two">Pharmacy</Th><Th>City</Th><Th className="num">Branches</Th>
              <Th className="num">People</Th><Th>Since</Th><Th>State</Th>
              <th className="actions" />
            </tr>
          </thead>
          <tbody>
            {rows.map((p) => (
              <tr key={p.id}
                  className={`${p.active ? "" : "row-flag"} ${rowClass(list.stateOf(p))}`.trim()}>
                {pick.cell(p)}
                <td>
                  <b>{p.name}</b>
                  <div className="muted small">
                    {p.registration_no || "No registration number"}
                    {p.phone ? ` · ${p.phone}` : ""}
                  </div>
                </td>
                <td>{p.city || <span className="muted">None</span>}</td>
                <td className="num">{p.branches}</td>
                <td className="num">{p.users}</td>
                <td className="muted">{fmtDate(p.created_at)}</td>
                <td>
                  {p.active
                    ? <span className="badge ok">Active</span>
                    : <span className="badge bad">Suspended</span>}
                </td>
                <td className="actions">
                  <button className="btn small secondary" onClick={() => openPharmacy(p)}>
                    People
                  </button>
                  <BusyButton className="btn small ghost" onClick={() => suspend(p)}>
                    {p.active ? "Suspend" : "Restore"}
                  </BusyButton>
                </td>
              </tr>
            ))}
          </tbody>
              {pick.bar}
      </table>
        {rows.length === 0 && !list.loading && (
          <div className="empty">
            <b>No pharmacies yet</b>
            <p>
              Every branch, user and figure in this system belongs to one. Add
              the first to give them somewhere to live.
            </p>
          </div>
        )}
        </Refreshable>
      </div>

      {adding && (
        <div className="modal-backdrop" onClick={() => setAdding(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setAdding(false)} />
            <h2>New pharmacy</h2>
            <p className="muted">
              This creates the business, its first branch and its first
              administrator together. A pharmacy with no branch cannot hold
              stock and one with no user cannot be signed into.
            </p>
            <label className="field">
              Pharmacy name
              <input value={form.name} autoFocus
                     onChange={(e) => setForm({ ...form, name: e.target.value })}
                     placeholder="e.g. Chitungwiza Chemists" />
            </label>
            <div className="form-row">
              <div className="field">
                <label>City</label>
                <input value={form.city}
                       onChange={(e) => setForm({ ...form, city: e.target.value })} />
              </div>
              <div className="field">
                <label>Phone</label>
                <input value={form.phone}
                       onChange={(e) => setForm({ ...form, phone: e.target.value })} />
              </div>
            </div>
            <div className="form-row">
              <div className="field">
                <label>Registration number</label>
                <input value={form.registration_no}
                       onChange={(e) => setForm({ ...form, registration_no: e.target.value })} />
              </div>
              <div className="field">
                <label>First branch</label>
                <input value={form.branch_name}
                       onChange={(e) => setForm({ ...form, branch_name: e.target.value })} />
              </div>
            </div>

            <h3>Their first administrator</h3>
            <p className="muted small">
              Sign-in names are shared across every pharmacy on this system, so
              this one has to be unique here. Not only within their pharmacy.
            </p>
            <div className="form-row">
              <div className="field">
                <label>Full name</label>
                <input value={form.admin_name}
                       onChange={(e) => setForm({ ...form, admin_name: e.target.value })} />
              </div>
              <div className="field">
                <label>Username</label>
                <input value={form.admin_username}
                       onChange={(e) => setForm({ ...form, admin_username: e.target.value })} />
              </div>
            </div>
            <label className="field">
              Password
              <input type="password" value={form.admin_password}
                     onChange={(e) => setForm({ ...form, admin_password: e.target.value })}
                     placeholder="at least eight characters" />
            </label>

            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setAdding(false)}><X size={14} weight="bold" /> Cancel</button>
              <BusyButton
                disabled={form.name.trim().length < 2
                          || form.admin_username.trim().length < 3
                          || form.admin_password.length < 8}
                onClick={create}
              >
                Create the pharmacy
              </BusyButton>
            </div>
          </div>
        </div>
      )}

      {open && (
        <div className="modal-backdrop" onClick={() => setOpen(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setOpen(null)} />
            <h2>{open.name}</h2>
            <p className="muted">
              {people.length} {people.length === 1 ? "person" : "people"} belong here.
            </p>
            <table className="dt dt-wide">
              <thead>
                <tr><Th>Name</Th><Th>Username</Th><Th>Role</Th><Th>State</Th></tr>
              </thead>
              <tbody>
                {people.map((u) => (
                  <tr key={u.id}>
                    <td>
                      {u.full_name || u.username}
                      {u.is_platform_admin && (
                        <div className="muted small">operates RX5000</div>
                      )}
                    </td>
                    <td className="mono">{u.username}</td>
                    <td>{u.role}</td>
                    <td>{u.active
                      ? <span className="badge ok">Active</span>
                      : <span className="badge">Inactive</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {peopleUnknown && (
              <div className="empty">
                Who belongs here could not be read. That is not the same as
                nobody belonging here.
              </div>
            )}
            {!peopleUnknown && people.length === 0 && (
              <div className="empty">Nobody belongs to this pharmacy yet.</div>
            )}

            {loose.length > 0 && (
              <>
                <h3>Move somebody here</h3>
                <p className="muted small">
                  Their existing work stays where it happened. The sales they
                  rang up belong to the pharmacy they were rung up in, and
                  moving those too would take one pharmacy&rsquo;s records into
                  another&rsquo;s books.
                </p>
                <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                  <Select
                    value={moving}
                    onChange={setMoving}
                    options={[{ value: "", label: "Choose a person…" },
                              ...loose.map((u) => ({
                                value: String(u.id),
                                label: `${u.full_name || u.username} (${u.username})`,
                              }))]}
                  />
                  <BusyButton disabled={!moving} onClick={assign}>Move them here</BusyButton>
                </div>
              </>
            )}

            <div className="modal-actions">
              <button className="btn ghost" onClick={() => setOpen(null)}><X size={14} weight="bold" /> Close</button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
