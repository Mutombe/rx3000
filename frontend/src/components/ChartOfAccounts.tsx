/** The chart of accounts: the shape of the business before any figures.
 *
 *  A trial balance says whether the books balance. This says where things go,
 *  which is the question actually asked, and asked far more often: by the
 *  bookkeeper with an electricity bill in hand, by the owner wondering what the
 *  shop is worth, by the accountant at year end.
 *
 *  Grouped by section rather than by type, deliberately. Stock and a delivery
 *  van are both assets; putting them in one heap is how a pharmacy comes to
 *  believe it has forty thousand dollars of working capital when half of that
 *  is a vehicle it cannot pay a supplier with. The sections are the headings a
 *  balance sheet uses, so what is read here is what will be read there.
 *
 *  Adding an account is the point of the screen. A chart you cannot extend is a
 *  chart that gets worked around — every unclassifiable cost posted to "sundry"
 *  until sundry is the largest expense in the business and means nothing.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { Archive, ArrowClockwise, Check, PencilSimple, Plus, Printer, X } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { printDocument } from "../document";
import { letterhead } from "../letterhead";
import BusyButton from "./BusyButton";
import Checkbox from "./Checkbox";
import { EntityLink , TableSearch, useSearch } from "./Filters";
import Select from "./Select";
import { Block, Figure, GhostRows } from "./Skeleton";
import { EmptyRow } from "./Empty";
import { useToast } from "./Toast";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import Th from "./Th";

interface Row {
  code: string; name: string; type: string; section: string;
  subledger: string; parent_code: string; is_cash: boolean; active: boolean;
  notes: string; balance: number; protected: boolean; posted_to: boolean;
  /** The same account in the pharmacy's own Pastel books. Ours is 1200; theirs
   *  may be 8400, and the export refuses to guess. */
  external_code: string;
}
interface Group {
  section: string; label: string; type: string; accounts: Row[]; total: number;
}
interface Chart {
  groups: Group[]; count: number;
  totals: {
    assets: number; current_assets: number; non_current_assets: number;
    liabilities: number; current_liabilities: number;
    non_current_liabilities: number; equity: number; revenue: number;
    expenses: number; profit: number; working_capital: number;
  };
  difference: number;
  sections: { key: string; label: string; type: string }[];
}

const TYPES = [
  { value: "asset", label: "Asset", hint: "Something the pharmacy owns or is owed" },
  { value: "liability", label: "Liability", hint: "Something the pharmacy owes" },
  { value: "equity", label: "Equity", hint: "What the owners have put in, and kept in" },
  { value: "income", label: "Income", hint: "Money earned" },
  { value: "expense", label: "Expense", hint: "Money spent to earn it" },
];

/** Money, with the sign said in words rather than left to a minus.
 *
 *  A liability of 4,000 is not "minus four thousand", and showing it that way
 *  is how somebody reads a healthy creditor balance as a hole in the bank.
 */
function Balance({ value }: { value: number }) {
  if (Math.abs(value) < 0.005) return <span className="muted">None</span>;
  return (
    <span className={value < 0 ? "neg" : undefined}>
      {money(Math.abs(value))}{value < 0 ? " cr" : ""}
    </span>
  );
}

export default function ChartOfAccounts() {
  const [chart, setChart] = useState<Chart | null>(null);
  const [inactive, setInactive] = useState(false);
  const [spinning, setSpinning] = useState(false);
  const [adding, setAdding] = useState(false);
  const [editing, setEditing] = useState<Row | null>(null);
  const toast = useToast();

  /* Every account, flat, so one of them can be provisional. The groups are
   * rebuilt from this at render time; see the note at the top of the file. */
  /* A chart of accounts only ever grows, and it is read to find ONE account:
     "which code does the medical aid control sit on". It was six tables of
     rows with nothing to search. One search across all the sections, because
     somebody looking for 'bank' does not know which section it is filed in. */
  const accounts = useOptimisticList<Row>({
    load: async () => {
      const c = await api.get<Chart>(
        `/api/ledger/chart?include_inactive=${inactive}`);
      setChart(c);
      return c.groups.flatMap((g) => g.accounts);
    },
    // An account has a code and no id. A placeholder is given a temporary id
    // and marked under it, so the key has to find both.
    key: (a) => (a as unknown as { id?: number }).id ?? a.code,
  });

  const { q, setQ, shown } = useSearch(accounts.items, (a) =>
    [a.code, a.name, a.notes, a.external_code, a.subledger]);

  const load = useCallback((quiet = false) => {
    if (!quiet) setSpinning(true);
    api.get<Chart>(`/api/ledger/chart?include_inactive=${inactive}`)
      .then(setChart)
      .catch((e) => toast.error(errorText(e, "The chart could not be loaded.")))
      .finally(() => window.setTimeout(() => setSpinning(false), 300));
  }, [inactive]);
  useEffect(() => { load(); }, [load]);

  async function print() {
    const head = await letterhead();
    printDocument(head, {
      kind: "Chart of accounts",
      meta: [
        { label: "Accounts", value: String(chart?.count ?? 0) },
        { label: "As at", value: new Date().toLocaleDateString() },
      ],
      columns: [
        { key: "code", label: "Code", width: "20mm" },
        { key: "name", label: "Account" },
        { key: "type", label: "Type", width: "24mm" },
        { key: "section", label: "Where it appears", width: "36mm" },
        // Printed with the rest because this sheet has one obvious use: it
        // goes to the accountant, who writes their own number beside ours and
        // sends it back. A blank column is the point of it.
        { key: "external_code", label: "In Pastel", width: "22mm" },
        { key: "balance", label: "Balance", numeric: true, width: "28mm" },
      ],
      // The section headings survive into the document as rows of their own:
      // a printed chart that loses its grouping is an alphabetical list, and
      // an alphabetical list is what everybody already has in a spreadsheet.
      rows: (chart?.groups ?? []).flatMap((g) => [
        { code: "", name: g.label.toUpperCase(), type: "", section: "",
          external_code: "", balance: money(g.total) },
        ...g.accounts.map((a) => ({
          code: a.code, name: a.name + (a.active ? "" : " (retired)"),
          type: a.type, section: g.label, external_code: a.external_code,
          balance: money(a.balance),
        })),
      ]),
      note: "Balances are as at the date shown and include every posted entry.",
    });
  }

  const equationOff = Math.abs(chart?.difference ?? 0) > 0.005;

  return (
    <>
      <div className="card-head">
        <div>
          <h3>Chart of accounts</h3>
          <span className="muted small">
            Where every figure in this pharmacy is filed. Grouped as a balance
            sheet groups it, not by code.
          </span>
        </div>
        <div className="row-actions">
          <Checkbox checked={inactive} onChange={setInactive}>
            Show retired
          </Checkbox>
          <button className="btn secondary" onClick={() => load()}>
            <ArrowClockwise size={15} className={spinning ? "spin" : ""} /> Refresh
          </button>
          <button className="btn secondary" onClick={print} disabled={!chart}
                  aria-label="Print the chart of accounts" title="Print the chart of accounts">
            <Printer size={15} /></button>
          <button className="btn primary" onClick={() => setAdding(true)}>
            <Plus size={15} weight="bold" /> New account
          </button>
        </div>
      </div>

      {/* SCOPED LOADING.
       *
       * The chart used to be one skeleton table, so opening it showed twelve
       * grey rows and withheld the four band labels, the search box and the five
       * column heads, every one of which is written here and true before the
       * request is sent. Now the frame is drawn at once and only the money and
       * the rows pulse.
       *
       * The section headings are the one thing genuinely fetched: which sections
       * this pharmacy's chart carries is the server's answer, not ours, so a
       * single placeholder group is held open rather than names being invented
       * for headings a reader would take as fact. */}
      <div className={`refreshable${spinning || !chart ? " is-refreshing" : ""}`}>
        <>
          <div className="wc-bands">
            <div className="wc-band">
              <span className="wc-band-label">Assets</span>
              <b><Figure ready={!!chart} w="9ch">{chart && money(chart.totals.assets)}</Figure></b>
              <span className="muted small">
                <Figure ready={!!chart} w="8ch">{chart && money(chart.totals.current_assets)}</Figure> current
              </span>
            </div>
            <div className="wc-band">
              <span className="wc-band-label">Liabilities</span>
              <b><Figure ready={!!chart} w="9ch">{chart && money(chart.totals.liabilities)}</Figure></b>
              <span className="muted small">
                <Figure ready={!!chart} w="8ch">{chart && money(chart.totals.current_liabilities)}</Figure> due inside a year
              </span>
            </div>
            <div className="wc-band">
              <span className="wc-band-label">Working capital</span>
              <b className={chart && chart.totals.working_capital < 0 ? "neg" : undefined}>
                <Figure ready={!!chart} w="9ch">{chart && money(chart.totals.working_capital)}</Figure>
              </b>
              <span className="muted small">
                current assets less current liabilities
              </span>
            </div>
            <div className="wc-band">
              <span className="wc-band-label">Profit to date</span>
              <b className={chart && chart.totals.profit < 0 ? "neg" : undefined}>
                <Figure ready={!!chart} w="9ch">{chart && money(chart.totals.profit)}</Figure>
              </b>
              <span className="muted small">
                <Figure ready={!!chart} w="8ch">{chart && money(chart.totals.revenue)}</Figure> earned,{" "}
                <Figure ready={!!chart} w="8ch">{chart && money(chart.totals.expenses)}</Figure> spent
              </span>
            </div>
          </div>

          {chart && equationOff && (
            <div className="alert warn">
              Assets are {money(Math.abs(chart.difference))}{" "}
              {chart.difference > 0 ? "more" : "less"} than liabilities, equity
              and profit together. The books do not balance, and every statement
              drawn from them carries that difference. Start at the trial
              balance.
            </div>
          )}

          <TableSearch value={q} onChange={setQ}
                       placeholder="Find an account by name, code or Pastel code…"
                       ready={!!chart}
                       shown={shown.length} total={accounts.items.length} />

          {!chart && (
            <div className="coa-group">
              <div className="coa-group-head">
                <h4><Block w="16ch" h="1em" className="sk-val" /></h4>
                <b><Block w="9ch" h="1em" className="sk-val" /></b>
              </div>
              <table className="dt">
                <thead>
                  <tr>
                    <th style={{ width: "8rem" }}>Code</th>
                    <Th>Account</Th>
                    <th style={{ width: "12rem" }}>Notes</th>
                    <th style={{ width: "8rem" }} title="The number this account carries in the pharmacy's own Pastel books">
                      In Pastel
                    </th>
                    <th className="num" style={{ width: "10rem" }}>Balance</th>
                    <th className="actions" />
                  </tr>
                </thead>
                <GhostRows cols={6} rows={8}
                           widths={["60%", "70%", "50%", "60%", "50%", "30%"]} />
              </table>
            </div>
          )}

          {/* A section with nothing matching is noise. Hidden only while a
              search is running: an empty section with no search is a real
              fact about the books. */}
          {(chart?.groups ?? [])
            .filter((g) => !q || shown.some((a) => a.section === g.section))
            .map((g) => (
            <div key={g.section} className="coa-group">
              <div className="coa-group-head">
                <h4>{g.label}</h4>
                <b><Balance value={g.total} /></b>
              </div>
              <table className="dt">
                <thead>
                  <tr>
                    <th style={{ width: "8rem" }}>Code</th>
                    <Th>Account</Th>
                    <th style={{ width: "12rem" }}>Notes</th>
                    <th style={{ width: "8rem" }} title="The number this account carries in the pharmacy's own Pastel books">
                      In Pastel
                    </th>
                    <th className="num" style={{ width: "10rem" }}>Balance</th>
                    <th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {shown.filter((a) => a.section === g.section).length === 0 && (
                    <EmptyRow cols={6} title={`No ${g.section.toLowerCase()} accounts`}>
                      This section of the chart is empty. Nothing posts to it until an
                      account exists here, so a figure you expect on the statements will
                      be missing rather than nought.
                    </EmptyRow>
                  )}
                  {shown.filter((a) => a.section === g.section).map((a) => (
                    <tr key={accounts.stateOf(a) === "settled" ? a.code : `pending-${a.code}`}
                        className={[
                          a.active ? "" : "is-muted",
                          rowClass(accounts.stateOf(a)),
                        ].filter(Boolean).join(" ") || undefined}>
                      <td className="mono">
                        <EntityLink to={`/ledger/accounts/${a.code}`}>
                          {a.code}
                        </EntityLink>
                      </td>
                      <td>
                        {a.name}
                        {a.is_cash && <span className="badge ok">Cash</span>}
                        {a.subledger && <span className="badge">{a.subledger}</span>}
                        {!a.active && <span className="badge">Retired</span>}
                      </td>
                      <td className="muted small wrap">
                        {a.notes || (a.protected
                          ? "Used by the posting rules"
                          : a.posted_to ? "" : "Never posted to")}
                      </td>
                      {/* THEIR NUMBER FOR THIS ACCOUNT.
                          Editable in place, because mapping a chart is twenty
                          small facts read off one sheet of paper, and twenty
                          dialogs is how that job gets abandoned halfway.
                          Empty is the honest state: the export names what is
                          unmapped and refuses rather than sending a line under
                          our numbering, which would import cleanly into the
                          wrong account. */}
                      <td>
                        <input
                          className="coa-pastel-box mono"
                          key={`${a.code}-ext-${a.external_code}`}
                          defaultValue={a.external_code}
                          maxLength={20}
                          placeholder="Not set"
                          aria-label={`Pastel code for ${a.code} ${a.name}`}
                          title="The number this account has in the accountant's Pastel books. Leave empty and the export will refuse rather than guess."
                          disabled={accounts.isPending(a)}
                          onBlur={(e) => {
                            const next = e.target.value.trim();
                            if (next === a.external_code) return;
                            accounts.update(
                              a.code,
                              { external_code: next } as Partial<Row>,
                              () => api.patch(`/api/ledger/accounts/${a.code}`,
                                              { external_code: next }),
                              next
                                ? `${a.code} exports as ${next}.`
                                : `${a.code} has no Pastel code again.`);
                          }}
                        />
                      </td>
                      <td className="num"><Balance value={a.balance} /></td>
                      <td className="actions">
                        <button className="btn ghost small" title="Edit this account"
                                onClick={() => setEditing(a)}>
                          <PencilSimple size={14} />
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ))}
        </>
      </div>

      {adding && chart && (
        <NewAccount sections={chart.sections}
                    onClose={() => setAdding(false)}
                    onSubmit={async (body) => {
                      // Closed here, and the account is under its heading
                      // before the request leaves. The form knows what was
                      // typed; only the chart can show it in place.
                      setAdding(false);
                      const draft = {
                        ...body, balance: 0, active: true,
                        protected: false, posted_to: false,
                      } as unknown as Row;
                      const ok = await accounts.create(
                        draft,
                        () => api.post("/api/ledger/accounts", body),
                        `${body.code} ${body.name} added.`);
                      // The group totals and the trial-balance difference are
                      // the server's arithmetic, re-read either way.
                      if (ok) load(true); else setAdding(true);
                    }} />
      )}

      {editing && chart && (
        <EditAccount account={editing} sections={chart.sections}
                     onClose={() => setEditing(null)}
                     onSaved={() => { setEditing(null); load(true); }} />
      )}
    </>
  );
}

/** Add an account.
 *
 *  The section is chosen, not derived. A type says what an account is; a
 *  section says where a reader expects to find it, and only the person adding
 *  it knows whether this new asset is stock or a shopfitting.
 */
function NewAccount({ sections, onClose, onSubmit }: {
  sections: { key: string; label: string; type: string }[];
  onClose: () => void;
  /** Hands the body to whoever owns the chart. See the note on the mount. */
  onSubmit: (body: Record<string, unknown>) => void | Promise<void>;
}) {
  const [code, setCode] = useState("");
  const [name, setName] = useState("");
  const [type, setType] = useState("expense");
  const [section, setSection] = useState("operating_expense");
  const [isCash, setIsCash] = useState(false);
  const [notes, setNotes] = useState("");
  const toast = useToast();

  // Only the sections that belong to this type. Offering "Current liabilities"
  // for an expense account is offering a mistake.
  const allowed = useMemo(
    () => sections.filter((s) => s.type === type), [sections, type]);

  useEffect(() => {
    if (!allowed.some((s) => s.key === section)) {
      setSection(allowed[0]?.key ?? "");
    }
  }, [allowed, section]);

  const ready = code.trim().length >= 3 && name.trim().length >= 2;

  async function save() {
    // The server refuses a duplicate code, a section that does not suit the
    // type, and a code with punctuation in it, and its wording says which.
    // That refusal is shown by whoever owns the list, which is also what puts
    // the provisional row back.
    await onSubmit({
      code: code.trim(), name: name.trim(), type, section,
      is_cash: isCash, notes: notes.trim(),
    });
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>New account</h2>
        <p className="muted">
          Add what this pharmacy actually spends and owns. A chart that cannot
          be extended is one where everything unclassifiable ends up in
          "sundry".
        </p>

        <div className="form-row">
          <div className="field span-4">
            <label>Code</label>
            <input value={code} autoFocus maxLength={10}
                   onChange={(e) => setCode(e.target.value)}
                   placeholder="6900" />
            <span className="hint">
              Digits, grouped like the accounts around it. 6xxx for running
              costs, 1xxx for what is owned.
            </span>
          </div>
          <div className="field span-8">
            <label>Name</label>
            <input value={name} maxLength={120}
                   onChange={(e) => setName(e.target.value)}
                   placeholder="Cleaning and consumables" />
          </div>
        </div>

        <div className="form-row">
          <div className="field span-6">
            <label>What it is</label>
            <Select value={type} onChange={setType} options={TYPES}
                    ariaLabel="Account type" />
          </div>
          <div className="field span-6">
            <label>Where it appears</label>
            <Select value={section} onChange={setSection}
                    options={allowed.map((s) => ({ value: s.key, label: s.label }))}
                    ariaLabel="Section" />
          </div>
        </div>

        {type === "asset" && (
          <Checkbox checked={isCash} onChange={setIsCash}
                    hint={"Cash, a bank account or a mobile money float. The cash "
                        + "flow statement needs to know, and no combination of "
                        + "type and section can tell it."}>
            This account is cash
          </Checkbox>
        )}

        <div className="field">
          <label>Notes <span className="muted">optional</span></label>
          <input value={notes} onChange={(e) => setNotes(e.target.value)}
                 placeholder="What belongs in here, so the next person files it the same way" />
        </div>

        <div className="modal-foot">
          <button className="btn secondary" onClick={onClose}><X size={14} weight="bold" /> Cancel</button>
          <BusyButton className="btn primary" disabled={!ready} onClick={save}
                      busyLabel="Adding…"><Plus size={14} weight="bold" /> 
            Add account
          </BusyButton>
        </div>
      </div>
    </div>
  );
}

/** Change an account.
 *
 *  What may change and what may not is the server's business, and it is strict
 *  for reasons that only show up months later: a code is what every journal
 *  line ever posted refers to, and an account's type is the sign of every
 *  figure already in it. So the code is shown and not editable, and the type is
 *  offered only where the server would accept the change, which the row itself
 *  says, because it knows whether anything has been posted to it.
 */
function EditAccount({ account, sections, onClose, onSaved }: {
  account: Row;
  sections: { key: string; label: string; type: string }[];
  onClose: () => void;
  onSaved: () => void;
}) {
  const [name, setName] = useState(account.name);
  const [section, setSection] = useState(account.section);
  const [isCash, setIsCash] = useState(account.is_cash);
  const [notes, setNotes] = useState(account.notes);
  const toast = useToast();

  const allowed = useMemo(
    () => sections.filter((sec) => sec.type === account.type),
    [sections, account.type]);

  const locked = account.protected || account.posted_to;

  async function save() {
    try {
      const r = await api.patch<{ message: string }>(
        `/api/ledger/accounts/${account.code}`,
        { name: name.trim(), section, is_cash: isCash, notes: notes.trim() });
      toast.ok(r.message);
      onSaved();
    } catch (e) {
      toast.error(errorText(e, "That account could not be changed."));
    }
  }

  async function retire() {
    try {
      const r = await api.patch<{ message: string }>(
        `/api/ledger/accounts/${account.code}`, { active: false });
      toast.ok(r.message);
      onSaved();
    } catch (e) {
      // The server refuses to retire a protected account or one with a balance
      // on it, and says which. Shown as written.
      toast.error(errorText(e, "That account could not be retired."));
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <h2>{account.code} · {account.name}</h2>
        <p className="muted">
          {account.protected
            ? "The posting rules name this account, so its type cannot change "
              + "and it cannot be retired. Its name and where it appears can."
            : account.posted_to
              ? "This account has been posted to. Its name and section can "
                + "change; its type cannot, because that would flip the sign of "
                + "every figure already in it."
              : "Nothing has been posted to this account yet."}
        </p>

        <div className="field">
          <label>Name</label>
          <input value={name} autoFocus maxLength={120}
                 onChange={(e) => setName(e.target.value)} />
        </div>

        <div className="field">
          <label>Where it appears</label>
          <Select value={section} onChange={setSection}
                  options={allowed.map((sec) => ({ value: sec.key, label: sec.label }))}
                  ariaLabel="Section" />
        </div>

        {account.type === "asset" && (
          <Checkbox checked={isCash} onChange={setIsCash}
                    hint="Counted as cash by the cash flow statement.">
            This account is cash
          </Checkbox>
        )}

        <div className="field">
          <label>Notes <span className="muted">optional</span></label>
          <input value={notes} onChange={(e) => setNotes(e.target.value)}
                 placeholder="What belongs in here" />
        </div>

        <div className="modal-foot">
          <button className="btn secondary" onClick={onClose}><X size={14} weight="bold" /> Cancel</button>
          {!locked && account.active && (
            <BusyButton className="btn secondary" onClick={retire}
                        busyLabel="Retiring…"><Archive size={14} weight="bold" /> 
              Retire
            </BusyButton>
          )}
          <BusyButton className="btn primary" onClick={save}
                      disabled={name.trim().length < 2} busyLabel="Saving…"><Check size={14} weight="bold" /> 
            Save
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
