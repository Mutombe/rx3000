/** The machines this pharmacy has vouched for, and setting another one up.
 *
 *  On This Till rather than in Settings because this is a fact about hardware
 *  in a building, and This Till is where somebody goes to answer "which of
 *  these four machines is which". It is also where support sends people.
 *
 *  THE CODE ROTATES WHILE THIS IS OPEN, which is not a nicety. A panel left
 *  open for an hour would otherwise show a code that died fifty-five minutes
 *  ago, and the person typing it would be told it had expired at the first
 *  thing they were ever asked to do. Rotation also means a code photographed
 *  off a counter screen is worth nothing by the time anybody walks away with
 *  it. Same mechanism, and the same reasoning, as pairing a phone.
 */
import { useEffect, useRef, useState } from "react";
import { Desktop, Prohibit } from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { useToast } from "./Toast";
import { Figure, GhostRows } from "./Skeleton";
import InfoHint from "./InfoHint";
import Select from "./Select";

interface Row {
  id: number;
  name: string;
  machine: string;
  status: string;
  branch: string;
  till_no: string;
  claimed_at: string;
  last_seen_at: string;
  paused: string;
}
interface Branch { id: number; name: string }
interface Offer { id: number; code: string; message: string; seconds: number }

/** How often the code on screen is replaced. The server's own interval. */
const ROLL_MS = 30_000;

export default function TerminalsPanel() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [says, setSays] = useState("");
  const [branches, setBranches] = useState<Branch[]>([]);
  const [name, setName] = useState("");
  const [branchId, setBranchId] = useState("");
  const [tillNo, setTillNo] = useState("");
  const [offer, setOffer] = useState<Offer | null>(null);
  const [busy, setBusy] = useState(false);
  /** Set when the list could not be read at all, which is a different fact
   *  from this pharmacy having no machines. Never shown as an empty list. */
  const [unknown, setUnknown] = useState("");
  const toast = useToast();
  const rolling = useRef<number | null>(null);

  function load() {
    api.get<{ terminals: Row[]; says: string }>("/api/terminals")
      .then((r) => { setRows(r.terminals); setSays(r.says); setUnknown(""); })
      .catch((e) => { setRows([]); setUnknown(errorText(e)); });
  }
  useEffect(() => {
    load();
    api.get<Branch[]>("/api/branches").then(setBranches).catch(() => setBranches([]));
  }, []);

  /* Keep what is on the screen current for as long as it is on the screen,
     and stop the moment it is not: a timer left running would go on asking
     for codes after somebody navigated away. */
  useEffect(() => {
    if (!offer) return;
    rolling.current = window.setInterval(async () => {
      try {
        const got = await api.post<Offer>(`/api/terminals/roll/${offer.id}`);
        setOffer((was) => (was ? { ...was, code: got.code } : was));
      } catch {
        // The enrolment was claimed while this was open, which is the happy
        // ending rather than a failure: stop rotating and show the list.
        setOffer(null);
        load();
      }
    }, ROLL_MS);
    return () => { if (rolling.current) window.clearInterval(rolling.current); };
  }, [offer?.id]);

  async function askForCode() {
    setBusy(true);
    try {
      const got = await api.post<Offer>("/api/terminals/offer", {
        name: name.trim(),
        branch_id: branchId ? Number(branchId) : 0,
        till_no: tillNo.trim(),
      });
      setOffer(got);
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  async function withdraw(row: Row) {
    try {
      const got = await api.post<{ message: string }>(`/api/terminals/${row.id}/close`);
      toast.ok(got.message);
      load();
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  /* Till numbers already in use, offered as suggestions rather than invented.
     A machine enrolled as the string people were already typing CONTINUES
     that till's run numbering instead of starting a second sequence at 1 —
     see shifts_router._next_run_number, which keys on the string. */
  const spellings = Array.from(
    new Set((rows ?? []).map((r) => r.till_no).filter(Boolean)));

  return (
    <section className="card">
      <div className="card-head">
      <h3><Desktop size={18} /> Machines that accept codes
        <InfoHint>
          A four-digit code is only worth anything at the counter it belongs
          to. Vouch for each till once and the same code typed on a laptop, a
          phone or a browser is refused. Enrolling the first machine is what
          switches that on &mdash; every other machine here then asks for a
          password until it is enrolled too.
        </InfoHint>
      </h3>
      {/* THE VERDICT, LIKE EVERY OTHER CARD ON THIS PAGE. And the honest
          one: NO machine enrolled means codes work everywhere, which is the
          state a pharmacy is in before anybody has thought about it and is
          the opposite of safe. A count alone would have drawn a calm grey
          nought over exactly that. */}
      {!unknown && rows !== null && (
        <span className={`badge ${rows.length ? "ok" : "warn"}`}>
          {rows.length
            ? `${rows.length} vouched for`
            : "None — codes work anywhere"}
        </span>
      )}
      </div>

      {/* THE SENTENCE AND THE TABLE ARE DRAWN AT ONCE; only the cells that
          are waiting on the server are skeletons. A heading that appears a
          moment after the panel does moves everything under it. */}
      {unknown ? (
        <p className="error-banner">
          The list of machines could not be read, so this is not a statement
          that there are none. {unknown}
        </p>
      ) : (
        <p><Figure ready={rows !== null} w="26ch">{says}</Figure></p>
      )}

      {!unknown && (rows === null || rows.length > 0) && (
        <table className="dt">
          <thead>
            <tr>
              <th>Machine</th><th>Shop</th><th>Till</th>
              <th>State</th><th />
            </tr>
          </thead>
          {rows === null ? (
            <GhostRows cols={5} rows={3} secondLine={[0]} />
          ) : (
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>
                    {r.name || "not named"}
                    {r.machine && <div className="muted">{r.machine}</div>}
                  </td>
                  <td>{r.branch}</td>
                  <td>{r.till_no || "not a till"}</td>
                  <td>
                    {r.status === "live" ? "accepting codes"
                      : "waiting for the code to be typed in"}
                    {r.paused && <div className="warn">{r.paused}</div>}
                  </td>
                  <td>
                    <button className="btn ghost" onClick={() => withdraw(r)}>
                      <Prohibit size={14} /> Withdraw
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          )}
        </table>
      )}

      {offer ? (
        <div className="enrol-offer">
          <div className="muted">{offer.message}</div>
          <div className="enrol-shown">{offer.code}</div>
          <p className="muted">
            On the machine being set up, open it and go to
            <b> /enrol</b>. This code changes every {ROLL_MS / 1000} seconds,
            so read it as you type.
          </p>
          <button className="btn ghost" onClick={() => { setOffer(null); load(); }}>
            Done
          </button>
        </div>
      ) : (
        <div className="field-row on-one-line">
          {/* `on-one-line`, because the last thing in this row is a button
              with no label over it. See the rule in the stylesheet: it is
              what puts the three inputs and the button on one line instead
              of two. */}
          <label className="field">
            <span>What this machine is called</span>
            <input value={name} onChange={(e) => setName(e.target.value)}
                   placeholder="Front counter 1" maxLength={60} />
          </label>
          <label className="field">
            <span>Which shop</span>
            <Select value={branchId} onChange={setBranchId}
                    ariaLabel="Which shop this machine stands in"
                    options={[
                      { value: "", label: "the shop I am standing in" },
                      ...branches.map((b) => ({
                        value: String(b.id), label: b.name })),
                    ]} />
          </label>
          <label className="field">
            <span>Till, if it is one</span>
            <input value={tillNo} onChange={(e) => setTillNo(e.target.value)}
                   placeholder="leave empty if not a till"
                   list="till-spellings" maxLength={20} />
            {/* The spellings already in use, so a machine joins an existing
                till's run numbering instead of starting a second one. */}
            <datalist id="till-spellings">
              {spellings.map((t) => <option key={t} value={t} />)}
            </datalist>
          </label>
          <button className="btn primary" disabled={busy || !name.trim()}
                  onClick={askForCode}>
            {busy ? "Asking…" : "Set up another machine"}
          </button>
        </div>
      )}
    </section>
  );
}
