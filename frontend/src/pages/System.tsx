/** Settings: what this till is, what protects it, and what it is connected to.
 *
 *  WHY IT IS LAID OUT LIKE THIS
 *
 *  It was eight full-width cards in one column, each opening with a paragraph
 *  explaining itself, so the one question somebody actually arrives with -
 *  "is anything wrong here" - took a scroll and a read to answer. Now the
 *  first thing on the screen is four states in four words, colour-coded, and
 *  everything below is the detail behind one of them.
 *
 *  Three rules it keeps, and they are the reason it is worth reading:
 *
 *    - PAIRS, NOT A COLUMN. Things that answer the same kind of question sit
 *      side by side at the same width: the licence beside the updates, the
 *      printers beside the reader, what is connected beside what this machine
 *      is. Full width is spent only where a table needs it.
 *    - THE EXPLANATION LIVES BEHIND THE ICON. A paragraph telling a manager
 *      what a backup is becomes furniture by the third visit; the verdict does
 *      not. So the prose is in `InfoHint` and what is left on the screen is
 *      the answer.
 *    - A STATE IS A COLOUR AND A WORD. `.state` draws a green dot, an amber
 *      triangle, a red square or a hollow ring for "nothing has happened
 *      yet", which is a state and not an absence.
 *
 *  AND IT NO LONGER PRINTS THE DATABASE. The station block carried a
 *  monospace row built by splitting `DATABASE_URL`, which on Postgres splits
 *  nothing: the whole connection string, password and all, was on screen for
 *  anybody to photograph. The server no longer sends it (see
 *  `station._which_database`) and this page no longer asks. Which box a till
 *  talks to is a support question, and the station id answers it without
 *  handing anybody an address to try.
 */
import { useEffect, useState } from "react";
import { HardDrives, Warning } from "@phosphor-icons/react";
import { api, errorText, fmtDateTime, isDesktop } from "../api";
import { useToast } from "../components/Toast";
import { Figure, GhostRows, Refreshable, TableSkeleton } from "../components/Skeleton";
import { useAppUpdate } from "../hooks/useAppUpdate";
import PrinterRoutes from "../components/PrinterRoutes";
import TerminalsPanel from "../components/TerminalsPanel";
import ReaderCheck from "../components/ReaderCheck";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import InfoHint from "../components/InfoHint";

interface Licence {
  state: string; licensed_to: string; expires_on: string | null;
  days_remaining: number | null; tills_licensed: number | null;
  blocking: boolean; message: string; key_fingerprint?: string;
}
interface Info {
  product: string; version: string; build: string; station_id: string;
  computer_name: string; platform: string; python: string;
  environment: string; is_production: boolean; jurisdiction: string;
  pharmacy: string; registration_no: string; database: string;
  trading_period: string | null; next_rx_number: number | null;
  next_sale_number: number | null; server_time: string; licence: Licence;
}
interface BackupFile { name: string; size_mb: number; taken_at: string; note: string }
interface BackupStatus {
  directory: string; count: number; keep: number; age_hours: number | null;
  protected: boolean; message: string; latest: BackupFile | null;
  /** Whether a copy leaves this machine at all, which is a different claim
   *  from whether a backup was taken. */
  off_machine?: { configured: boolean; reachable: boolean; message: string;
                  bucket?: string };
  /** Whether the database is somebody else's to back up. */
  on_a_server?: boolean;
  /** Who that somebody is, by name - "Neon", "Render". Empty on a till
   *  keeping its own file. A name is what makes the sentence actionable:
   *  you can ring Neon's status page, you cannot ring "a server". */
  held_by?: string;
}

const LICENCE_TONE: Record<string, string> = {
  active: "ok", perpetual: "ok", expiring: "warn",
  grace: "warn", expired: "error", unlicensed: "warn",
};

/** The same words in the same colours as the alert below them.
 *
 *  `.alert` and `.state` have different names for the same four meanings -
 *  "error" against "danger" - and a tile that took the alert's word drew no
 *  dot at all, so the one state that matters most was the one with no colour
 *  on it. */
const AS_STATE: Record<string, string> = {
  ok: "ok", warn: "warn", error: "danger", "": "idle",
};

/** One fact, one colour, one word, and the explanation behind the icon.
 *
 *  `ready` is false while the answer is still being fetched, which is not the
 *  same as a bad answer: the tile holds its label and its width and says
 *  nothing rather than drawing an idle state somebody would read as a
 *  verdict. */
function Fact({ label, tone, says, ready = true, children }: {
  label: string; tone: string; says: string; ready?: boolean;
  children: React.ReactNode;
}) {
  return (
    <div className="card stat stat-fact">
      <div className="label">
        {label}
        <InfoHint>{children}</InfoHint>
      </div>
      <div className="value">
        {ready
          ? <span className={`state ${AS_STATE[tone] ?? tone}`}>{says}</span>
          : <Figure ready={false} w="12ch">{""}</Figure>}
      </div>
    </div>
  );
}

export default function System() {
  // Safe to call in a browser too: the hook returns "never" and does nothing
  // when it is not in the desktop shell, and the card that reads it is behind
  // `isDesktop()` anyway.
  const update = useAppUpdate();
  const [info, setInfo] = useState<Info | null>(null);
  const [integrations, setIntegrations] = useState<any>(null);
  const [integrationsUnknown, setIntegrationsUnknown] = useState(false);
  const [backups, setBackups] = useState<{ status: BackupStatus; files: BackupFile[] } | null>(null);
  /* Read once, used in five places. Who is holding the backups changes what
     half this screen should say, and five copies of
     `backups?.status.held_by` is five chances to get one of them wrong. */
  const heldBy = backups?.status.held_by ?? "";
  const onServer = !!backups?.status.on_a_server;
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  const toast = useToast();

  function load() {
    setLoading(true);
    api.get<Info>("/api/system/info").then(setInfo).catch((e) => toast.error(errorText(e)));
    api.get<any>("/api/integrations")
      .then((r) => { setIntegrations(r); setIntegrationsUnknown(false); })
      // The whole block vanished, badge and all, so "ready for production" and
      // "could not be asked" looked the same: like nothing was there to say.
      .catch(() => { setIntegrations(null); setIntegrationsUnknown(true); });
    api
      .get<{ status: BackupStatus; files: BackupFile[] }>("/api/system/backups")
      .then(setBackups)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }
  useEffect(load, []);

  async function takeBackup() {
    setBusy(true);
    try {
      const res = await api.post<{ name: string; size_mb: number; tables: number }>(
        "/api/system/backups", { note });
      toast.ok(`${res.name} verified, ${res.size_mb} MB`);
      setNote("");
      load();
    } catch (e: any) {
      // A failed backup deletes itself rather than leaving something to rely
      // on, so the message is the whole story and is shown as written.
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const lic = info?.licence;

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  const pick = useRowPicker(backups?.files ?? [], (f) => f.name, { noun: "backup" });

  // The four states the strip reports, each worked out once here rather than
  // inline where a tile would say one thing and the card below it another.
  const updateState =
    update.result === "failed" ? "danger"
    : update.result === "offered" ? "warn"
    : update.result === "current" ? "ok" : "idle";
  const updateWord =
    update.result === "failed" ? "Cannot check"
    : update.result === "offered" ? `${update.version} ready`
    : update.result === "current" ? "Up to date" : "Checking";

  return (
    <div className="page">
      <header className="page-head">
        <div>
          <h1>Settings</h1>
          {/* Two versions, because they are two different things and the page
              was reporting neither: the server is shared by every till and by
              anybody in a browser, and this till is what an update changes. */}
          <div className="sub">
            {update.installed && <>This till <b>{update.installed}</b> &middot; </>}
            {info ? `server ${info.version} (build ${info.build}) · ${info.station_id}` : ""}
          </div>
        </div>
      </header>

      {/* WHAT SOMEBODY CAME HERE TO FIND OUT, in four words and four
          colours. Each tile is the verdict of one card below it, so the
          screen answers "is anything wrong" before anybody scrolls. */}
      <div className="grid cols-4">
        {/* WHERE THE DATA IS SAFE, named. On a hosted pharmacy this tile
            said "Not protected" on every visit for ever, because no local
            file had been written and none ever would be - a red tile that
            could never go green, which is the fastest way to teach somebody
            to stop reading tiles. */}
        <Fact label="Backups"
              ready={!!backups}
              tone={backups?.status.protected ? "ok" : "error"}
              says={!backups ? ""
                    : backups.status.held_by
                      ? `In the cloud · ${backups.status.held_by}`
                      : backups.status.protected
                        ? "Protected" : "Not protected"}>
          {backups?.status.held_by
            ? <>This pharmacy&rsquo;s database is hosted, so {backups.status.held_by}{" "}
              keeps the backups and can restore to a point in time. Nothing on
              this screen replaces asking them how far back that reaches.</>
            : <>Every backup is opened, integrity-checked and its row counts
              compared against the live database before it is kept. One that
              fails is deleted rather than left to be relied on. This is the
              only thing on this screen that ends a business if it is
              neglected.</>}
        </Fact>

        <Fact label="Off this machine"
              ready={!!backups}
              tone={!backups?.status.off_machine?.configured ? "warn"
                    : backups.status.off_machine.reachable ? "ok" : "error"}
              says={!backups?.status.off_machine?.configured ? "Nowhere"
                    : backups.status.off_machine.reachable
                      ? "Leaving" : "Unreachable"}>
          A separate promise from the one above. A shelf of verified backups on
          the disk that dies is not protection, so whether a copy actually
          leaves this machine is reported on its own.
        </Fact>

        <Fact label="Licence"
              ready={!!lic}
              tone={LICENCE_TONE[lic?.state ?? ""] ?? "idle"}
              says={lic ? lic.state : ""}>
          A licence matter never stops this till dispensing. Refusing to open a
          till over an invoice puts patients between a vendor and its billing,
          which is not where they belong.
        </Fact>

        <Fact label="Ready to trade"
              ready={integrationsUnknown || !!integrations}
              tone={integrationsUnknown ? "warn"
                    : integrations?.production_ready ? "ok" : "warn"}
              says={integrationsUnknown ? "Could not be read"
                    : integrations?.production_ready ? "Ready" : "Not ready"}>
          Whether what is connected is real or pretended, on this installation,
          right now. &ldquo;The demo worked&rdquo; is not evidence that
          anything was filed with a funder or a revenue authority, and this is
          the answer that decides whether a pharmacy can go live.
        </Fact>
      </div>

      {/* THE LICENCE BESIDE THE UPDATES: both are facts about this
          installation's standing, both are three lines long, and neither
          earns the width of the screen on its own. */}
      <div className="grid cols-2">
        <section className="card">
          <h3>Licence</h3>
          {lic ? (
            <>
              <p className={`alert ${LICENCE_TONE[lic.state] ?? ""}`}>
                <strong>{lic.state}</strong>
                {lic.message ? `. ${lic.message}` : ", nothing to do."}
              </p>
              <dl className="kv">
                <dt>Licensed to</dt><dd>{lic.licensed_to}</dd>
                {lic.key_fingerprint && (<><dt>Key</dt><dd className="mono">{lic.key_fingerprint}</dd></>)}
                {lic.expires_on && (<><dt>Expires</dt><dd>{lic.expires_on}</dd></>)}
                {lic.tills_licensed && (<><dt>Tills</dt><dd className="num">{lic.tills_licensed}</dd></>)}
              </dl>
            </>
          ) : (
            <GhostRows cols={2} rows={3} widths={["14ch", "20ch"]} />
          )}
        </section>

        {/* Whether this till can update itself.

            On this page rather than only in the top-bar chip, because the chip
            only appears when there IS an update. So an updater that could never
            find one had nowhere at all to report that, and did not, for five
            releases. "Checked, nothing newer" and "cannot check" are different
            facts and this is where somebody comes to tell them apart. */}
        {isDesktop ? (
          <section className="card">
            <h3>Updates
              <InfoHint>
                This till checks on start and every four hours. The line below
                is how you know the check ran rather than failed quietly
                &mdash; &ldquo;checked, nothing newer&rdquo; and &ldquo;cannot
                check&rdquo; are different facts and this is where they are
                told apart.
              </InfoHint>
            </h3>
            <p className={update.result === "failed" ? "alert error"
                          : update.result === "offered" ? "alert ok" : "muted"}>
              {update.result === "failed"
                ? "This till cannot check for updates, so it will not receive them."
                : update.result === "offered"
                  ? `Version ${update.version} is ready to install. Use the update button in the top bar.`
                  : update.result === "current"
                    ? `Up to date${update.installed ? ` on ${update.installed}` : ""}.`
                    : "Checking…"}
            </p>
            {update.result === "failed" && (
              <p className="muted small" style={{ fontFamily: "var(--font-mono)" }}>
                {update.error}
              </p>
            )}
            <p className="muted small">
              {update.checkedAt
                ? `Last checked ${fmtDateTime(update.checkedAt.toISOString())}.`
                : "Not checked yet."}
              {" "}
              <button type="button" className="linkish" onClick={() => update.check()}>
                Check now
              </button>
            </p>
          </section>
        ) : (
          /* A browser tab is served by whatever updated the server, so there
             is nothing here to update - said rather than left as a gap beside
             the licence, which would read as a panel that failed to load. */
          <section className="card">
            <h3>Updates</h3>
            <p className="muted">
              This is a browser, so there is nothing on this machine to update.
              A till running the installed application updates itself and
              reports it here.
            </p>
          </section>
        )}
      </div>

      {/* THE PRINTERS BESIDE THE READER: the same two questions about the
          same machine - is it connected, and does it work. Each draws its own
          card, so they only need to be put side by side. */}
      {/* ONE UNDER THE OTHER, NOT SIDE BY SIDE.
          They were paired because both are about hardware plugged into this
          till. But a pharmacy with six document kinds and a label language
          to set has a tall printers card, and the reader card is four lines
          - so the pair drew a column of settings beside a column of white
          space, and the shorter card's own box stretched to a height its
          content never filled. Two things being the same KIND of thing is
          not a reason to make them the same SIZE. */}
      <PrinterRoutes />
      <ReaderCheck />

      {/* WHAT THIS SECTION LOOKED LIKE, AND WHY IT WAS CHANGED.
          A heading, then a paragraph of status, then a bare input and a
          button in a filter bar, then a paragraph saying how many are kept
          and where, then another paragraph about off-site, then a table.
          Six blocks of different shapes stacked down the page, each one a
          loose sentence, none of them lining up with any other. It read as
          a page somebody had added to five times, because it is.

          The facts are facts, so they are laid out as facts: a row of
          labelled values that can be read across in one pass. The action is
          an action, so it sits by itself. The list is a list. */}
      <section className="card">
        <div className="card-head">
          <h3>Backups
            <InfoHint>
              {onServer
                ? "A hosted database is backed up where it is hosted. What "
                  + "this screen can still do is say who that is, and keep "
                  + "any local copies somebody has taken by hand."
                : "Every backup is opened, integrity-checked and its row "
                  + "counts compared against the live database before it is "
                  + "kept. One that fails is deleted rather than left to be "
                  + "relied on."}
            </InfoHint>
          </h3>
          {backups && (
            <span className={`badge ${backups.status.protected ? "ok" : "danger"}`}>
              {heldBy ? `Held by ${heldBy}`
                      : backups.status.protected ? "Protected" : "Not protected"}
            </span>
          )}
        </div>

        {/* THE STATUS SENTENCE, not an alert box unless it is one. A red
            panel on every visit is a red panel nobody reads, and on a
            hosted pharmacy this one could never turn green. */}
        <p className={!backups ? "muted"
                      : backups.status.protected ? "muted" : "alert error"}>
          <Figure ready={!!backups} w="42ch">{backups?.status.message}</Figure>
        </p>

        {/* READ ACROSS IN ONE PASS. Three paragraphs became three labelled
            values, which is what they always were. */}
        <dl className="kv kv-across">
          <dt>Where</dt>
          <dd>
            {heldBy
              ? <>{heldBy}, in the cloud</>
              : <Figure ready={!!backups} w="24ch">
                  {backups?.status.directory}
                </Figure>}
          </dd>
          <dt>Copies kept here</dt>
          <dd>
            <Figure ready={!!backups} w="6ch">
              {backups ? (backups.status.count
                ? `${backups.status.count} of ${backups.status.keep}`
                : "none") : undefined}
            </Figure>
          </dd>
          <dt>Last taken</dt>
          <dd>
            <Figure ready={!!backups} w="12ch">
              {backups ? (backups.status.age_hours == null
                ? "never on this machine"
                : `${backups.status.age_hours} hours ago`) : undefined}
            </Figure>
          </dd>
          <dt>Leaves this machine</dt>
          <dd>
            {/* A SEPARATE PROMISE, kept as its own row rather than a
                paragraph underneath. A shelf of verified backups on the
                disk that dies is not protection, and a screen reporting
                only "protected" lets somebody believe it is. */}
            {!backups ? <Figure ready={false} w="14ch">{null}</Figure>
              : !backups.status.off_machine?.configured
                ? <span className="state warn">nowhere</span>
                : backups.status.off_machine.reachable
                  ? <span className="state ok">
                      <HardDrives size={12} weight="fill" />{" "}
                      {backups.status.off_machine.bucket || "yes"}
                    </span>
                  : <span className="state danger">
                      <Warning size={12} weight="fill" /> unreachable
                    </span>}
          </dd>
        </dl>

        {backups?.status.off_machine
         && backups.status.off_machine.configured
         && !backups.status.off_machine.reachable && (
          <p className="alert warn">
            {backups.status.off_machine.message} A backup kept only on this
            machine does not survive the machine.
          </p>
        )}

        {/* THE ACTION, ON ITS OWN LINE. It was inside a `dt-filters` bar,
            which is the control strip that sits above a table and narrows
            it - so the one control on this screen that WRITES something was
            dressed as a filter. */}
        <div className="backup-take">
          <label className="field">
            <span>Note</span>
            <input value={note} onChange={(e) => setNote(e.target.value)}
                   placeholder="Before the month-end close" />
          </label>
          <button className="btn primary" disabled={busy} onClick={takeBackup}>
            {busy ? "Taking and verifying…" : "Back up now"}
          </button>
        </div>
        {onServer && (
          <p className="muted small">
            A copy taken here is a snapshot you hold, not the protection
            itself{heldBy ? <> — that is {heldBy}&rsquo;s</> : null}.
          </p>
        )}

        <Refreshable
          loading={loading}
          hasData={!!backups?.files.length}
          skeleton={<TableSkeleton cols={3}
                                   headers={["File", "Size", "Taken"]}
                                   widths={["26ch", "10ch", "22ch"]} />}
        >
          <div className="dt-scroll">
            <table className="dt">
              <thead>
                <tr>
              {pick.head}<Th>File</Th><Th className="num">Size</Th><Th>Taken</Th></tr>
              </thead>
              <tbody>
                {backups?.files.map((f) => (
                  <tr key={f.name}>
                {pick.cell(f)}
                    <td className="mono">
                      {f.name}
                      {f.note && <div className="muted small">{f.note}</div>}
                    </td>
                    <td className="num">{f.size_mb} MB</td>
                    <td>{fmtDateTime(f.taken_at)}</td>
                  </tr>
                ))}
                {!backups?.files.length && !loading && (
                  <tr><td colSpan={3} className="muted pad">
                    No backup has ever been taken.
                  </td></tr>
                )}
              </tbody>
                  {pick.bar}
      </table>
          </div>
        </Refreshable>
      </section>

      {/* ALSO ONE UNDER THE OTHER. One answers "can this pharmacy trade" and
          holds a table that grows a row per integration; the other answers
          "which machine am I looking at" and is a fixed list of nine. They
          are what a support call needs, which is a reason to put them near
          each other and no reason at all to force them to the same height.
          Half a screen is not enough width for a three-column table whose
          last column is a sentence. */}
      <>
        {/* One card, drawn from the first frame.
            There were two of these, each behind its own answer, so the heading
            that names the question, the verdict badge and the three column
            heads were all withheld until the request came back and then
            arrived as though they had been fetched. They had not: only the
            integrations and the verdict are. The badge waits, because "ready
            to trade" is a claim about an answer nobody has read yet. */}
        <section className="card">
          <div className="card-head">
            <h3>What is connected
              <InfoHint>
                What is real and what is pretended, on this installation,
                right now. A row with a flag on it is waiting on something
                before this pharmacy can use it for real work.
              </InfoHint>
            </h3>
            {integrationsUnknown ? (
              <span className="badge warn">Could not be read</span>
            ) : integrations ? (
              <span className={`badge ${integrations.production_ready ? "ok" : "warn"}`}>
                {integrations.production_ready
                  ? "ready to trade" : "Not ready to trade"}
              </span>
            ) : null}
          </div>
          {integrationsUnknown ? (
            <p data-said className="muted">
              Whether this pharmacy is ready to trade could not be read, which
              is not the same answer as no. Reload the page.
            </p>
          ) : (
            <table className="dt">
              <thead>
                <tr><Th>Integration</Th><Th>State</Th><Th>What it needs</Th></tr>
              </thead>
              {!integrations ? (
                <GhostRows cols={3} rows={4} widths={["18ch", "8ch", "24ch"]}
                           secondLine={[0]} />
              ) : (
                <tbody>
                  {integrations.integrations.map((i: any) => (
                    <tr key={i.key} className={i.production_safe ? "" : "row-flag"}>
                      <td>
                        <b>{i.name}</b>
                        <div className="muted small">{i.category}</div>
                      </td>
                      <td>
                        <span className={`badge ${i.production_safe ? "ok" : "warn"}`}>
                          {i.state}
                        </span>
                      </td>
                      <td className="wrap muted small">
                        {i.blocked_on?.length
                          ? `Waiting on ${i.blocked_on.join(", ")}`
                          : i.notes || (i.production_safe ? "Nothing." : "")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              )}
            </table>
          )}
        </section>

        <section className="card">
          <h3>This machine
            <InfoHint>
              &ldquo;It does not work&rdquo; is unanswerable without knowing
              which of four tills, on what version, in which pharmacy. A
              screenshot of this block answers all of it.
            </InfoHint>
          </h3>
          <dl className="kv">
            <dt>Station</dt><dd className="mono">{info?.station_id}</dd>
            <dt>Computer</dt><dd>{info?.computer_name}</dd>
            <dt>Platform</dt><dd>{info?.platform} · Python {info?.python}</dd>
            <dt>Environment</dt>
            <dd>
              {info?.environment}
              {info && !info.is_production && (
                <span className="badge warn">Simulators permitted</span>
              )}
            </dd>
            <dt>Jurisdiction</dt><dd>{info?.jurisdiction}</dd>
            <dt>Pharmacy</dt><dd>{info?.pharmacy} · {info?.registration_no}</dd>
            <dt>Trading period</dt><dd className="mono">{info?.trading_period}</dd>
            <dt>Next Rx / sale</dt>
            <dd className="num">{info?.next_rx_number} / {info?.next_sale_number}</dd>
            <dt>Server time</dt><dd>{fmtDateTime(info?.server_time)}</dd>
          </dl>
          {/* NEITHER THE DATABASE NOR THE SERVER'S ADDRESS IS HERE ANY MORE.
              They were two monospace rows, and one of them was a live
              Postgres connection string with the password in it. Which box a
              till is on is a support question that the station id above
              answers, without putting an address and a credential on a screen
              in a shop. */}
        </section>
      </>

      {/* WHICH MACHINES A FOUR-DIGIT CODE WORKS ON.
          Last and full width: it holds a table, and it is the one block here
          that is about the other machines rather than this one. Fails closed
          for anybody without `staff.manage`: the panel asks and the server
          refuses, so it shows why rather than disappearing. */}
      <TerminalsPanel />
    </div>
  );
}
