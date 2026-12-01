/** Head office: the estate on a map, and the controls a group needs.
 *
 *  Twelve branches in a list is a list. On a map it is a business — where the
 *  takings are, which shop has gone quiet this week, and which two sit close
 *  enough to share stock rather than each order it.
 *
 *  Three things here that a single shop never thinks about and a group cannot
 *  run without:
 *
 *  **Freezing a branch.** Under investigation, mid stock-take, or a manager has
 *  walked out with the keys. Head office needs the shop to stop moving money
 *  without waiting for anybody there to agree, and reading deliberately stays
 *  open, because a branch that cannot check an allergy will work around the
 *  freeze on paper, where nobody can see it at all.
 *
 *  **Acting as somebody.** "It does not work on my screen" is unanswerable from
 *  head office, and the alternative is asking a branch for their password. The
 *  session is short and declares itself, and every row written while it lasts
 *  carries both names.
 *
 *  **Authority, bounded.** "May void a sale" is not how anybody delegates. It
 *  is "may void a sale under twenty dollars, at this branch, until the locum
 *  leaves, and anything larger needs me."
 */
import { useCallback, useEffect, useRef, useState } from "react";
import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Eye, LockOpen, Snowflake, Warning } from "@phosphor-icons/react";
import { api, errorText, getToken, money, setToken } from "../api";
import BusyButton from "../components/BusyButton";
import PageTabs, { TabDef, TabStrip, usePageTabs } from "../components/PageTabs";
import { Figure, Refreshable, TableSkeleton } from "../components/Skeleton";
import { useAsk, useConfirm } from "../components/Confirm";
import { OWN_SESSION } from "../components/ActingAs";
import { writeStored } from "../storage";
import { CANCELLED, useStepUp } from "../components/StepUp";
import { useToast } from "../components/Toast";
import { useSession } from "../session";
import HqPermissions from "../components/HqPermissions";
import RoleMatrix from "../components/RoleMatrix";
import EstateStock from "../components/EstateStock";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import InfoHint from "../components/InfoHint";

interface BranchRow {
  branch_id: number; branch: string; code: string; city: string;
  address: string; phone: string;
  latitude: number | null; longitude: number | null; pinned: boolean;
  frozen: boolean; frozen_reason: string; frozen_by: string;
  taken: number; sales: number; previous: number; change: number | null;
}
interface PinReport {
  staff: number; with_pin: number;
  without_pin: { id: number; full_name: string; username: string;
                 role: string; signs_controlled: boolean }[];
  locked_out: { id: number; full_name: string; until: string }[];
  says: string;
}
interface Directory {
  types: { user_type: string; what: string; signs_in_with: string;
           reaches: string; needs_pin: boolean }[];
  users: Record<string, { id: number; full_name: string; username: string;
                          role: string; active: boolean; has_pin: boolean }[]>;
  counts: Record<string, number>;
  patients_with_portal_access: number;
  note: string;
}
interface Estate {
  days: number; branches: BranchRow[]; total: number;
  unpinned: string[]; frozen: string[]; quiet: string[]; headline: string;
}

type Tab = "map" | "stock" | "people" | "authority" | "logins";

/** How long an acting-as session lasts, matching `hq.IMPERSONATION_MINUTES`.
 *  Stated here so the prompt and the banner agree with the server rather than
 *  each guessing. */
const ACTING_MINUTES = 30;

export default function HeadOffice() {
  const [estate, setEstate] = useState<Estate | null>(null);
  const [days, setDays] = useState(1);
  const [loading, setLoading] = useState(true);
  const [pins, setPins] = useState<PinReport | null>(null);
  const [types, setTypes] = useState<Directory | null>(null);
  const [loginsUnknown, setLoginsUnknown] = useState(false);
  const { can } = useSession();
  const toast = useToast();
  const confirm = useConfirm();
  const ask = useAsk();
  // Only so the tab can carry a count. The tab's own screen loads its own.
  const [transit, setTransit] = useState<unknown[] | null>(null);
  useEffect(() => {
    api.get<unknown[]>("/api/branches/transfers/in-transit")
      .then(setTransit).catch(() => setTransit([]));
  }, []);

  const TABS: TabDef<Tab>[] = [
    { key: "map", label: "The estate", count: estate?.branches.length ?? null,
      hint: "Where the shops are and what they have taken" },
    // Beside the estate rather than under administration: moving stock
    // between shops is a daily operational decision for a group, and the
    // question it answers, who has this and who needs it, can only be asked
    // from a screen that can see every branch at once.
    { key: "stock", label: "Stock across the estate",
      // Null until the read lands, so the chip pulses rather than claiming
      // a nought. The `|| undefined` that used to hide a genuine nought
      // went with it: nothing on the road is worth saying.
      count: transit === null ? null : (transit.length || undefined),
      hint: "Move stock between branches, and what is on the road" },
    { key: "people", label: "Branches & people",
      hint: "Who works where, and what each may do" },
    { key: "authority", label: "Authority",
      hint: "What each role may do, and what one person may do on top of it" },
    { key: "logins", label: "Who signs in", count: pins?.without_pin.length ?? null,
      hint: "The three kinds of login, and who cannot sign in their own name" },
  ];
  const [tab, setTab] = usePageTabs<Tab>(TABS, "map");

  const load = useCallback(() => {
    setLoading(true);
    // `types` being null is what draws the skeleton on the Who signs in tab, so
    // a failed read left it loading for ever.
    setLoginsUnknown(false);
    /* WHO SIGNS IN NEEDS A DIFFERENT AUTHORITY FROM THE REST OF THIS SCREEN.
     *
     * The estate is gated on `reports.money` and this tab on `staff.manage`,
     * because it names every account that has no code - which is a list of
     * whose work can be done without anybody being able to prove who did it.
     * A manager who may see the figures is not automatically somebody who may
     * read that.
     *
     * So it is not asked for rather than asked and refused. Firing the
     * request anyway would put two 403s in the console on arrival and draw a
     * panel saying the screen "could not be read", which blames the software
     * for a rule working correctly. */
    if (can("staff.manage")) {
      api.get<PinReport>("/api/hq/pins")
        .then(setPins).catch(() => setLoginsUnknown(true));
      api.get<Directory>("/api/hq/user-types")
        .then(setTypes).catch(() => setLoginsUnknown(true));
    }
    api.get<Estate>(`/api/hq/overview?days=${days}`)
      .then(setEstate)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [days, can]);
  useEffect(load, [load]);

  async function freeze(b: BranchRow) {
    const answer = await ask({
      title: `Stop ${b.branch} trading?`,
      body: (
        <>
          <p data-said>
            Nobody there will be able to take a sale, dispense, move stock or
            cash up until it is released.
          </p>
          <p data-said className="muted">
            Reading stays open. A branch that cannot check an allergy works
            around the freeze on paper, where head office cannot see it at all.
          </p>
        </>
      ),
      field: "Why",
      placeholder: "Stock take, investigation, keys not returned",
      required: true,
      confirmLabel: "Freeze it",
      destructive: true,
    });
    if (!answer.ok) return;
    try {
      const r = await api.post<{ message: string }>(
        `/api/hq/branches/${b.branch_id}/freeze`, { reason: answer.value });
      toast.ok(r.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function unfreeze(b: BranchRow) {
    const ok = await confirm({
      title: `Let ${b.branch} trade again?`,
      body: b.frozen_reason
        ? `It was stopped for: ${b.frozen_reason}`
        : undefined,
      confirmLabel: "Release it",
    });
    if (!ok) return;
    try {
      const r = await api.post<{ message: string }>(
        `/api/hq/branches/${b.branch_id}/unfreeze`, {});
      toast.ok(r.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    }
  }

  async function pin(b: BranchRow) {
    const answer = await ask({
      title: `Where is ${b.branch}?`,
      body: "Latitude and longitude, comma separated. The pair you get from "
          + "dropping a pin in any maps application. Harare's centre is about "
          + "-17.83, 31.05.",
      field: "Latitude, longitude",
      placeholder: "-17.8252, 31.0335",
      required: true,
      confirmLabel: "Pin it",
    });
    if (!answer.ok) return;
    const [lat, lng] = answer.value.split(",").map((n) => Number(n.trim()));
    try {
      const r = await api.put<{ message: string }>(
        `/api/hq/branches/${b.branch_id}/location`,
        { latitude: lat, longitude: lng });
      toast.ok(r.message);
      load();
    } catch (e) {
      // The server refuses a pair outside sane bounds and says the usual cause
      // is the two the wrong way round. Shown as written.
      toast.error(errorText(e));
    }
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* Head office freezes a group of branches for ONE reason: a stock take
     across the eastern shops, a system of theirs that cannot be trusted this
     morning, keys not returned at a set of sites. The reason is asked for once
     and written against each branch, so the estate screen afterwards says the
     same true thing beside all of them instead of whatever was typed the
     fourth time. Releasing them is the same decision in reverse and asks only
     once that it is meant. */
  const pick = useRowPicker(estate?.branches ?? [], (b) => b.branch_id, {
    noun: "branch",
    actions: (picked, picker) => {
      const trading = picked.filter((b) => !b.frozen);
      const frozen = picked.filter((b) => b.frozen);
      return (
        <>
          {trading.length > 0 && (
            <BulkAction rows={trading} label={`Freeze ${trading.length}`}
                        icon={<Snowflake size={14} weight="bold" />} tone="danger"
                        plan={{
                          ask: {
                            title: `Stop ${trading.length} branch`
                                 + `${trading.length === 1 ? "" : "es"} trading?`,
                            body: "Nobody at any of them will be able to take a "
                                + "sale, dispense, move stock or cash up until "
                                + "it is released. Reading stays open, because a "
                                + "branch that cannot check an allergy works "
                                + "around the freeze on paper where head office "
                                + "cannot see it at all.",
                            field: "Why",
                            placeholder: "Stock take, investigation, keys not returned",
                            required: true,
                            confirmLabel: "Freeze them",
                            destructive: true,
                          },
                          each: (b, why) => api.post(
                            `/api/hq/branches/${b.branch_id}/freeze`,
                            { reason: why }),
                          name: (b) => b.branch,
                          ok: (n) => `${n} branch${n === 1 ? "" : "es"} stopped.`,
                          refused: "could not be stopped and are still trading",
                          after: load, settle: picker.keepOnly,
                        }} />
          )}
          {frozen.length > 0 && (
            <BulkAction rows={frozen} label={`Release ${frozen.length}`}
                        icon={<LockOpen size={14} weight="bold" />}
                        plan={{
                          ask: {
                            title: `Let ${frozen.length} branch`
                                 + `${frozen.length === 1 ? "" : "es"} trade again?`,
                            body: "Tills, dispensing, stock moves and cash up "
                                + "come back at every one of them.",
                            confirmLabel: "Release them",
                          },
                          each: (b) => api.post(
                            `/api/hq/branches/${b.branch_id}/unfreeze`, {}),
                          name: (b) => b.branch,
                          ok: (n) => `${n} branch${n === 1 ? "" : "es"} trading again.`,
                          refused: "could not be released",
                          after: load, settle: picker.keepOnly,
                        }} />
          )}
        </>
      );
    },
  });
  return (
    <div className="page">
      <PageHead
        title="Head Office"
        sub={estate?.headline ?? "The estate, and the controls above it."}
        count={!estate && !loading ? undefined : (
          // A group has shops whether or not the estate has been read yet, so
          // the noun is drawn and only the tally of them waits.
          <>
            <Figure ready={!!estate} w="4ch">
              {estate && estate.branches.length}
            </Figure>{" "}shops
          </>
        )}
        // The estate as a sheet, which is what a group owner takes to a bank or
        // a regulator. A screen cannot be attached to either.
        take={<ExportButton dataset="branches" />}
      />

      <PageTabs tabs={TABS} tab={tab} setTab={setTab} />

      {/* One skeleton stands in for whichever tab is open, so the estate's
          column names are only given while the estate is the thing coming.
          Naming Branch and Taken over a skeleton that resolves into the
          authority matrix would be a worse lie than a grey bar. */}
      <Refreshable loading={loading} hasData={!!estate}
        skeleton={tab === "map"
          ? <TableSkeleton cols={6}
              headers={["Branch", "Taken", "Sales", "On the period before",
                        "Standing", ""]} />
          : <TableSkeleton cols={5} />}>
        {estate && tab === "map" && (
          <>
            {estate.frozen.length > 0 && (
              <div className="alert error">
                <Snowflake size={16} weight="fill" />{" "}
                <b>{estate.frozen.join(", ")}</b>{" "}
                {estate.frozen.length === 1 ? "is" : "are"} frozen and
                recording nothing.
              </div>
            )}
            {estate.quiet.length > 0 && (
              <div className="alert warn">
                <Warning size={16} weight="fill" />{" "}
                <b>{estate.quiet.join(", ")}</b> down more than a quarter on the
                period before. Measured against each branch's own normal, not
                against the biggest shop in the group.
              </div>
            )}

            <div className="wc-bands">
              <div className="wl-stat">
                <b>{money(estate.total)}</b>
                <span>Taken across the estate</span>
              </div>
              <div className="wl-stat">
                <b>{estate.branches.length}</b><span>Branches</span>
              </div>
              <div className={`wl-stat${estate.unpinned.length ? " wc-stale" : ""}`}>
                <b>{estate.unpinned.length}</b><span>Not on the map yet</span>
              </div>
            </div>

            <EstateMap branches={estate.branches} />

            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr>
              {pick.head}
                    <Th className="col-name">Branch</Th><Th className="num">Taken</Th>
                    <Th className="num">Sales</Th>
                    <Th className="num">On the period before</Th>
                    <Th>Standing</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {estate.branches.map((b) => (
                    <tr key={b.branch_id}
                        className={b.frozen ? "row-danger" : undefined}>
                {pick.cell(b)}
                      <td>
                        <b>{b.branch}</b>
                        <div className="muted small">
                          {b.city || b.code}
                          {!b.pinned && " · not pinned"}
                        </div>
                      </td>
                      <td className="num mono">{money(b.taken)}</td>
                      <td className="num">{b.sales}</td>
                      <td className="num">
                        {b.change === null ? <span className="muted">None</span> : (
                          <b className={b.change <= -25 ? "tone-danger"
                            : b.change > 0 ? "tone-ok" : undefined}>
                            {b.change > 0 ? "+" : ""}{b.change}%
                          </b>
                        )}
                      </td>
                      <td>
                        {b.frozen ? (
                          <>
                            <span className="badge bad">Frozen</span>
                            <div className="muted small wrap">
                              {b.frozen_reason}
                              {b.frozen_by && ` · ${b.frozen_by}`}
                            </div>
                          </>
                        ) : <span className="badge ok">Trading</span>}
                      </td>
                      <td className="actions">
                        {b.frozen
                          ? <BusyButton className="btn primary sm"
                              onClick={() => unfreeze(b)} busyLabel="Releasing…"><LockOpen size={14} weight="bold" /> 
                              Release
                            </BusyButton>
                          : <BusyButton className="btn ghost sm"
                              onClick={() => freeze(b)} busyLabel="Freezing…">
                              Freeze
                            </BusyButton>}
                        {!b.pinned && (
                          <button className="btn ghost sm" onClick={() => pin(b)}>
                            Pin
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
                    {pick.bar}
      </table>
            </div>
          </>
        )}

        {tab === "stock" && <EstateStock />}
        {estate && tab === "people" && <BranchPeople branches={estate.branches} />}
        {/* The floor, then the ceiling, in that reading order. What a role
            gets by default is the thing to settle first; what one named person
            gets on top of it. With a limit, a set of hours, an end date. Only
            makes sense once you can see what they already had. */}
        {tab === "authority" && <RoleMatrix />}
        {tab === "authority" && <HqPermissions />}
        {tab === "logins" && (
          <WhoSignsIn pins={pins} types={types} unknown={loginsUnknown} />
        )}
      </Refreshable>
    </div>
  );
}

/** The estate, drawn.
 *
 *  A branch with no coordinates is left OFF rather than placed at nought
 *  degrees, which is a spot in the Gulf of Guinea — a map that quietly invents
 *  a location is worse than one that admits it does not know.
 */
function EstateMap({ branches }: { branches: BranchRow[] }) {
  const holder = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const layer = useRef<L.LayerGroup | null>(null);

  useEffect(() => {
    if (!holder.current || map.current) return;
    const m = L.map(holder.current, { zoomControl: true });
    /* OPENSTREETMAP'S OWN TILES, WHICH NEED NO KEY.
     *
     * This drew from `basemaps.cartocdn.com`, and CARTO now want an API key
     * for that: every tile came back stamped "API KEY REQUIRED" across it, so
     * the estate map was a grey grid with a watermark on it and the branches
     * floating over nothing. Leaflet was never the problem. Leaflet is a
     * renderer and asks for no key from anybody; the pictures it renders come
     * from whoever you point it at, and this was pointed at a paid service.
     *
     * No `{s}` and no `{r}`: OpenStreetMap serves from one host now, and a
     * subdomain placeholder against it asks for a machine that is not there.
     * The retina suffix is a CARTO extension and comes back 404 here.
     *
     * Their tile policy is a fair use one and this sits well inside it: a back
     * office map of a pharmacy group's branches, looked at occasionally, by
     * staff. If this ever became something customers load, or wanted the
     * pharmacy's own styling, a keyed provider is the honest answer and the
     * key belongs in configuration rather than in this line.
     */
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">'
                   + "OpenStreetMap</a> contributors",
    }).addTo(m);
    layer.current = L.layerGroup().addTo(m);
    map.current = m;
    // Harare, until there is something to fit to.
    m.setView([-17.8252, 31.0335], 11);
    return () => { m.remove(); map.current = null; layer.current = null; };
  }, []);

  useEffect(() => {
    const group = layer.current;
    const m = map.current;
    if (!group || !m) return;
    group.clearLayers();

    const pinned = branches.filter((b) => b.pinned);
    if (!pinned.length) return;

    const most = Math.max(...pinned.map((b) => b.taken), 1);
    for (const b of pinned) {
      // Sized by what it took, so the map reads as a business rather than as a
      // set of addresses. Square-rooted, or one big shop makes every other
      // branch invisible.
      const radius = 8 + 22 * Math.sqrt(Math.max(b.taken, 0) / most);
      L.circleMarker([b.latitude!, b.longitude!], {
        radius,
        color: b.frozen ? "#a8341f" : b.change !== null && b.change <= -25
          ? "#8a5a12" : "#2f6f3c",
        fillColor: b.frozen ? "#a8341f" : b.change !== null && b.change <= -25
          ? "#8a5a12" : "#2f6f3c",
        fillOpacity: 0.35, weight: 2,
      })
        .bindTooltip(
          `<b>${b.branch}</b><br>${b.taken.toLocaleString(undefined,
            { style: "currency", currency: "USD" })} · ${b.sales} sale(s)`
          + (b.frozen ? `<br><b>frozen</b>. ${b.frozen_reason}` : ""),
          { direction: "top" })
        .addTo(group);
    }
    m.fitBounds(L.latLngBounds(pinned.map(
      (b) => [b.latitude!, b.longitude!] as [number, number])).pad(0.25));
  }, [branches]);

  const unpinned = branches.filter((b) => !b.pinned);
  return (
    <div className="card">
      <div ref={holder} className="hq-map" />
      {unpinned.length > 0 && (
        <p className="muted small">
          {/* Named rather than silently absent. A branch missing from a map is
              indistinguishable from a branch that has closed. */}
          Not on the map: {unpinned.map((b) => b.branch).join(", ")}. Pin them
          from the table below and they appear here.
        </p>
      )}
    </div>
  );
}

/** Who works where, and what each of them may do. */
function BranchPeople({ branches }: { branches: BranchRow[] }) {
  const [open, setOpen] = useState<number | null>(
    branches[0]?.branch_id ?? null);
  const [people, setPeople] = useState<any | null>(null);
  const toast = useToast();
  const confirm = useConfirm();
  const ask = useAsk();
  // Who is looking, so the list never offers to sign in as the person already
  // signed in, and never offers at all to somebody who may not.
  const { me, can } = useSession();
  const { guarded, prompt: stepUpPrompt } = useStepUp();

  const load = useCallback(() => {
    if (!open) return;
    api.get<any>(`/api/hq/branches/${open}/people`)
      .then(setPeople)
      .catch((e) => toast.error(errorText(e)));
  }, [open]);

  useEffect(() => { setPeople(null); load(); }, [open, load]);

  /** Take somebody's till code away so they can set a new one.
   *
   *  The recovery path for a forgotten code, and the reason asking for the
   *  current code before changing one does not strand anybody. Clearing is all
   *  a manager can do: choosing somebody's code would mean an action carrying
   *  their name proved nothing, which is the whole point of having one.
   */
  /** Sign in as somebody, to see what they see.
   *
   *  THE FEATURE THIS FILE'S DOCSTRING LEADS WITH.
   *
   *  "It does not work on my screen" is unanswerable from head office, and the
   *  alternative — asking a branch for their password — is how a pharmacy ends
   *  up with four people sharing one login. The endpoint has been in the server
   *  since head office was written and had no caller anywhere, so the only
   *  trace of the feature in the interface was an audit filter for rows it
   *  could never produce.
   *
   *  THE REASON IS NOT A FORMALITY.
   *
   *  The server refuses without one, and says why: acting as somebody else is
   *  the one thing in this system that can make the audit trail lie. It is
   *  asked for here in the same words, so the prompt and the refusal agree.
   *
   *  THE WAY BACK IS ARRANGED BEFORE THE WAY IN.
   *
   *  Head office's own session is put aside first, under its own key, and the
   *  banner across the top of every screen puts it back. Swapping the token
   *  without keeping the old one would strand somebody as a cashier in
   *  Bulawayo until they signed in again, which on a shared machine means
   *  finding an administrator.
   */
  async function actAs(person: any) {
    const answer = await ask({
      title: `Sign in as ${person.full_name}?`,
      body: (
        <>
          <p>
            You see exactly what they see, for {ACTING_MINUTES} minutes. Every
            row written while it lasts records both names, so the trail says
            you did it as them rather than saying they did it.
          </p>
          <p data-said className="muted">
            Their password is not needed and is never shown. Come back with the
            button in the bar at the top, which stays there for as long as this
            lasts.
          </p>
        </>
      ),
      field: "Why",
      placeholder: "the till will not print a label for her",
      required: true,
      maxLength: 200,
      confirmLabel: `Act as ${person.full_name.split(" ")[0]}`,
    });
    if (!answer.ok) return;

    try {
      const said = await api.post<{ access_token: string; message: string }>(
        `/api/hq/impersonate/${person.id}`, { reason: answer.value });
      // Kept BEFORE the swap. If this failed afterwards there would be no way
      // back at all.
      writeStored(OWN_SESSION, getToken());
      setToken(said.access_token);
      toast.ok(said.message);
      // A whole reload rather than a route change: every cached list, every
      // capability and the sidebar itself belong to the old session, and a
      // half-swapped screen is worse than a slow one.
      window.location.href = "/";
    } catch (e) {
      toast.error(errorText(e, "That session could not be started."));
    }
  }

  async function clearCode(person: any) {
    const ok = await confirm({
      title: `Clear ${person.full_name}'s till code?`,
      body: "They set a new one themselves, with their password. Until they do, "
          + "their till will not lock and the authorisation prompts ask for "
          + "their password instead. You cannot choose a code for them.",
      confirmLabel: "Clear the code",
      destructive: true,
    });
    if (!ok) return;
    const done = await guarded(
      "user.manage",
      (token) => api.delete(`/api/auth/pin/${person.id}`, token),
      `Clear the till code for ${person.full_name}`,
    );
    if (done === CANCELLED) return;
    toast.ok(`${person.full_name} can set a new code now.`);
    load();
  }

  return (
    <>
      <TabStrip>
        {branches.map((b) => (
          <button key={b.branch_id}
            className={open === b.branch_id ? "active" : ""}
            onClick={() => setOpen(b.branch_id)}>
            {b.branch}{b.frozen ? " · frozen" : ""}
          </button>
        ))}
      </TabStrip>
      {!people ? (
        <TableSkeleton cols={6}
          headers={["Person", "Role", "Till code", "Also allowed",
                    "Prevented from", ""]} />
      ) : !people.people.length ? (
        /* A branch with nobody in it drew a header and then nothing, which
           reads as a table that failed to load rather than a branch with no
           staff on it. */
        <div className="empty">
          <b>Nobody is assigned to {people.branch} yet.</b>
          <p>
            Staff are placed on a branch from their own record. Until somebody
            is, this branch has no one who can sign in at its till.
          </p>
        </div>
      ) : (
        <div className="dt-scroll">
          <table className="dt">
            <thead>
              <tr><Th>Person</Th><Th>Role</Th><Th>Till code</Th>
                <Th>Also allowed</Th><Th>Prevented from</Th>
                <th className="actions" /></tr>
            </thead>
            <tbody>
              {people.people.map((p: any) => (
                <tr key={p.id} className={p.active ? undefined : "row-muted"}>
                  <td>
                    <b className="tone-person">{p.full_name}</b>
                    <div className="muted small mono">{p.username}</div>
                    {!p.active && (
                      <span className="badge muted">Login stopped</span>
                    )}
                  </td>
                  <td>{p.role}</td>
                  {/* Set or not, locked or not, and the one thing a manager
                      can do about it. Never the code itself: the whole feature
                      rests on nobody but the owner having known it. */}
                  <td className="hq-code">
                    {p.has_pin ? (
                      <>
                        <span className={`badge ${p.pin_locked_for ? "warn" : "ok"}`}>
                          {p.pin_locked_for
                            ? `locked ${Math.max(1, Math.round(p.pin_locked_for / 60))}m`
                            : "set"}
                        </span>
                        <button type="button" className="ghost small"
                                onClick={() => clearCode(p)}>
                          Clear
                        </button>
                      </>
                    ) : (
                      <span className="muted small">
                        none yet, they set their own
                      </span>
                    )}
                  </td>
                  <td className="muted small wrap">
                    {p.extra.length ? p.extra.join(", ") : "none"}
                  </td>
                  <td className="wrap">
                    {p.denied.length
                      ? <span className="badge bad">{p.denied.join(", ")}</span>
                      : <span className="muted">None</span>}
                  </td>
                  <td className="actions">
                    {/* Never offered against a stopped login or against
                        yourself: the server refuses both and explains why, and
                        a button that exists to be refused is a button that
                        teaches people to ignore refusals. */}
                    {p.active && p.id !== me?.id && can("hq.impersonate") && (
                      <button type="button" className="btn sm ghost"
                              onClick={() => actAs(p)}
                              title={`See what ${p.full_name} sees`}>
                        <Eye size={13} /> Act as them
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {stepUpPrompt}
    </>
  );
}


/** The three doors into this pharmacy, and who cannot sign for their own work.
 *
 *  Staff were listable and the other two were not, so "who can reach this
 *  pharmacy's data" had no answer that included the patient holding a live
 *  portal link.
 *
 *  The PIN list underneath is the finding. A member of staff without one is not
 *  somebody who declined a convenience — every dispensing they check is
 *  recorded against whoever opened the till that morning, so the controlled
 *  register names the wrong person on every line they touched.
 */
function WhoSignsIn({ pins, types, unknown }: {
  pins: PinReport | null; types: Directory | null; unknown: boolean;
}) {
  const { can } = useSession();
  /* Not refused and not broken: simply not theirs. Said before the `unknown`
     branch below, because that one is about a read that failed and this is
     about one that was never made. Telling somebody to reload would send them
     round a loop that cannot end. */
  if (!can("staff.manage")) {
    return (
      <div className="empty">
        Who signs in is part of managing staff, so it needs <em>Add staff,
        change roles, stop a login</em>. The rest of this screen does not.
        An administrator can grant it against your name.
      </div>
    );
  }
  if (!types && unknown) {
    return (
      <div className="empty">
        Who can sign in could not be read. This screen is the one place that
        says which staff have no PIN, so it is worth reloading rather than
        reading as "everybody has one".
      </div>
    );
  }
  if (!types) {
    return <TableSkeleton cols={4}
      headers={["Kind", "How many", "How they prove it", "What they reach"]} />;
  }
  return (
    <>
      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr><Th>Kind</Th><Th className="num">How many</Th>
              <Th>How they prove it</Th><Th>What they reach</Th></tr>
          </thead>
          <tbody>
            {types.types.map((t) => (
              <tr key={t.user_type}>
                <td>
                  <b>{t.what}</b>
                  <div className="muted small mono">{t.user_type}</div>
                  {t.needs_pin && (
                    <span className="badge warn">Needs a till PIN</span>
                  )}
                </td>
                <td className="num">
                  {t.user_type === "patient"
                    ? types.patients_with_portal_access.toLocaleString()
                    : (types.counts[t.user_type] ?? 0)}
                </td>
                <td className="wrap muted small">{t.signs_in_with}</td>
                <td className="wrap muted small">{t.reaches}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">{types.note}</p>

      {!pins && unknown && (
        <>
          <h4 className="cu-section">Signing in their own name</h4>
          <div className="alert warn">
            <Warning size={16} weight="fill" />
            <span>
              Who has no PIN could not be read. Its absence here is not the
              answer that everybody has one.
            </span>
          </div>
        </>
      )}

      {pins && (
        <>
          <h4 className="cu-section">Signing in their own name
            <InfoHint>
              A PIN is set by the person themselves, in their own profile.
              Head office cannot set it for them, because a PIN somebody else
              chose is a PIN two people know, and the whole point is that it
              identifies one.
            </InfoHint>
          </h4>
          <div className={`alert ${pins.without_pin.length ? "warn" : ""}`}>
            <Warning size={16} weight="fill" /> <span>{pins.says}</span>
          </div>
          {pins.without_pin.length > 0 && (
            <div className="dt-scroll">
              <table className="dt">
                <thead>
                  <tr><Th>Nobody can tell it was them</Th><Th>Role</Th>
                    <Th>Why it matters</Th></tr>
                </thead>
                <tbody>
                  {pins.without_pin.map((u) => (
                    <tr key={u.id}
                        className={u.signs_controlled ? "row-flag" : undefined}>
                      <td>
                        <b className="tone-person">{u.full_name}</b>
                        <div className="muted small mono">{u.username}</div>
                      </td>
                      <td>{u.role}</td>
                      <td className="wrap muted small">
                        {u.signs_controlled
                          ? "They sign for controlled medicines. Without a PIN "
                            + "the register names whoever opened the till."
                          : "Their work is recorded against whoever opened the "
                            + "till that morning."}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}
    </>
  );
}
