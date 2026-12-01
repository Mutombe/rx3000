import { useDownloads } from "../downloads";
import { ChangeEvent, Fragment, useEffect, useMemo, useState } from "react";
import { Archive, ArrowSquareOut, Check, Pause, Plus, Trash } from "@phosphor-icons/react";
import { useToast } from "../components/Toast";
import FileDrop from "../components/FileDrop";
import CurrencyRates from "../components/CurrencyRates";
import LabelReprints from "../components/LabelReprints";
import WholesalerFormats from "../components/WholesalerFormats";
import GlobalSettings from "../components/GlobalSettings";
import { Link, useSearchParams } from "react-router-dom";
import { api, apiBase, fmtDate, fmtDateTime, getToken, money, errorText  } from "../api";
import { AuditEntry, AutomationRule, Backup, EmailTemplate, PriceImportResult, User } from "../types";
import Pagination, { Paged } from "../components/Pagination";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import IconButton from "../components/IconButton";
import BusyButton from "../components/BusyButton";
import { TableSkeleton } from "../components/Skeleton";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import PaymentInstruments from "../components/PaymentInstruments";
import { useConfirm } from "../components/Confirm";
import { TabStrip } from "../components/PageTabs";
import { EntityLink, FilterToggle } from "../components/Filters";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";
import { badgeOf } from "../verdict";

const RULE_TYPES = [
  ["lead_assignment", "Lead assignment"],
  ["lead_scoring", "Lead scoring"],
  ["ticket_assignment", "Ticket assignment"],
  ["ticket_escalation", "Ticket escalation"],
  ["deal_task", "Deal task creation"],
];

type Tab = "prices" | "wholesalers" | "currency" | "tenders" | "settings" | "scripts" | "audit" | "approvals" | "switch" | "reprints" | "notices" | "backups" | "automation" | "templates";

const TABS: [Tab, string][] = [
  ["prices", "Price file import"],
  // How each wholesaler wants an order written. Beside the price file import
  // because they are the two halves of talking to a wholesaler: their file
  // read in, and ours written out.
  ["wholesalers", "Wholesaler files"],
  ["currency", "Currency & rates"],
  ["tenders", "Ways money arrives"],
  ["settings", "Global settings"],
  ["scripts", "Prescriber scripts"],
  ["audit", "Audit log"],
  ["approvals", "Approvals & refusals"],
  ["switch", "Switch log"],
  // MOVED OFF THE CONTROLLED REGISTER, where it was a second table under a
  // statutory record and read as part of it. It is a log, and the logs are
  // here.
  ["reprints", "Label reprints"],
  ["notices", "Counter notices"],
  ["backups", "Backups"], ["automation", "CRM automation"],
  ["templates", "Templates"],
];

/** One request for authority to do something the role alone does not allow. */
interface Grant {
  id: number; action: string; action_name: string;
  requested_by: string; approved_by: string;
  granted: boolean; reason: string; context: string;
  created_at: string; used_at: string | null;
  supervisor_override: boolean;
}

interface Submitted {
  id: number; rx_number: string; date: string; doctor: string;
  practice_number: string; patient: string; patient_id: number;
  items: { product: string; instructions: string; quantity: number }[];
}

interface Txn {
  transaction_id: string; kind: string; funder_id: number | null;
  switch_id: string | null; status: string; error_code: string | null;
  http_status: number | null; amount_claimed: number | null;
  amount_approved: number | null; switch_reference: string | null;
  duration_ms: number | null; created_at: string;
}

/** One call's two bodies, from `/api/gateway/transactions/{id}`. */
interface TxnCall {
  transaction_id: string;
  request: unknown;
  response: unknown;
}
interface Notice {
  id: number; scope: string; target_id: number | null; severity: string;
  category: string | null; body: string; active: boolean;
  expires_on: string | null; created_at: string; created_by: string;
}

/** A switch result is either fine, refused, or broken, and the three want
 *  different reactions. Anything the switch *declined* is amber rather than red:
 *  a rejected claim is a normal outcome that needs a person, not a fault. Red is
 *  reserved for the switch failing to answer, which is the pharmacy's problem
 *  rather than the patient's.
 *
 *  Keyed on the lower-cased status because the switch sends them upper-case
 *  (APPROVED, REJECTED) — matching on the raw value dropped every badge to grey. */
// THE MAP THAT WAS HERE IS GONE, and it is the one that was actually wrong:
// it painted `rejected`, `declined` and `refused` AMBER, while every other
// screen in the product painted the same refusal red. A colour that means two
// things on two screens is not information. `badgeOf` decides now.

export default function Admin() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find(([t]) => t === params.get("tab"))?.[0] ?? "prices") as Tab;
  const setTab = (t: Tab) => setParams(t === "prices" ? {} : { tab: t }, { replace: true });
  const [csv, setCsv] = useState("");
  const [result, setResult] = useState<PriceImportResult | null>(null);
  /** Items that arrived with no price, and what they last sold for. */
  const [fromHistory, setFromHistory] = useState<null | {
    applied: boolean; priced: number; would_price: number; oldest_days: number;
    lines: { product_id: number; name: string; times_sold: number; last_sold: string | null;
             last_price: number; new_price: number; sold_by: string; stale_days: number | null }[];
  }>(null);
  const [historyBusy, setHistoryBusy] = useState(false);
  // Whether the imported file actually carried published prices. Derived from the
  // result rather than from parsing the CSV here, so the columns shown always
  // match what the server understood — the UI guessing at the header aliases is
  // how the two drift apart.
  const showsSep = !!result?.lines.some((l) => l.old_sep != null || l.new_sep != null);
  const showsMmap = !!result?.lines.some((l) => l.old_mmap != null || l.new_mmap != null);
  const [updateCost, setUpdateCost] = useState(true);
  const [updateSelling, setUpdateSelling] = useState(true);
  const [grants, setGrants] = useState<Grant[]>([]);
  const [grantFilter, setGrantFilter] = useState("");
  const [audit, setAudit] = useState<AuditEntry[]>([]);
  const [auditMeta, setAuditMeta] = useState<Paged<AuditEntry> | null>(null);
  const [auditPage, setAuditPage] = useState(1);
  const [auditSize, setAuditSize] = useState(50);
  const [txns, setTxns] = useState<Txn[]>([]);
  const [txnMeta, setTxnMeta] = useState<Paged<Txn> | null>(null);
  const [txnPage, setTxnPage] = useState(1);
  const [txnKind, setTxnKind] = useState("");
  /** The call whose two bodies are open, and the bodies themselves. One at a
   *  time: eight thousand characters of JSON twice over is not something to
   *  have four of on one screen. */
  const [openTxn, setOpenTxn] = useState("");
  const [call, setCall] = useState<TxnCall | null>(null);
  const [noticeMeta, setNoticeMeta] = useState<Paged<Notice> | null>(null);
  const [noticePage, setNoticePage] = useState(1);
  const [noticeActive, setNoticeActive] = useState(true);
  const [raising, setRaising] = useState(false);
  const [notice, setNotice] = useState({
    scope: "patient", target_id: "", severity: "warn", category: "",
    body: "", expires_on: "",
  });
  const [submitted, setSubmitted] = useState<Submitted[]>([]);
  const [auditUser, setAuditUser] = useState("");
  const [auditPath, setAuditPath] = useState("");
  const [auditFrom, setAuditFrom] = useState("");
  const [auditTo, setAuditTo] = useState("");
  const [auditFailed, setAuditFailed] = useState(false);
  const [auditActedAs, setAuditActedAs] = useState(false);
  /** Every audit filter as a query string, so they narrow the whole log on
   *  the server rather than the page already fetched. */
  const auditQuery = useMemo(() => {
    const q = new URLSearchParams();
    if (auditUser.trim()) q.set("username", auditUser.trim());
    if (auditPath.trim()) q.set("path", auditPath.trim());
    if (auditFrom) q.set("date_from", auditFrom);
    if (auditTo) q.set("date_to", auditTo);
    if (auditFailed) q.set("failed_only", "true");
    if (auditActedAs) q.set("impersonated_only", "true");
    const out = q.toString();
    return out ? `&${out}` : "";
  }, [auditUser, auditPath, auditFrom, auditTo, auditFailed, auditActedAs]);
  const [backups, setBackups] = useState<Backup[]>([]);
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [users, setUsers] = useState<User[]>([]);
  const [templates, setTemplates] = useState<EmailTemplate[]>([]);
  const [newRule, setNewRule] = useState<any>({
    name: "", rule_type: "lead_assignment", trigger_field: "source",
    trigger_value: "", action: "assign", action_value: "", active: true, sort_order: 100,
  });
  const [newTemplate, setNewTemplate] = useState<any>({
    name: "", category: "campaign", channel: "sms", subject: "", body: "",
  });
  const toast = useToast();
  const { saveBlob } = useDownloads();
  const confirm = useConfirm();
  const [busy, setBusy] = useState(false);
  /** Whether the open tab's own request is still in the air. `busy` above is a
   *  mutation flag and answers a different question. */
  const [tabLoading, setTabLoading] = useState(true);

  useEffect(() => {
    // Every tab here owns one request and none of them had an answer to "has
    // it come back yet", so each list rendered its own "nothing here" on the
    // way in. One flag, tied to the tab's own request, is the whole fix: it
    // goes up when the tab is opened and down when that tab's data lands.
    let job: Promise<unknown> | null = null;
    if (tab === "audit") job = loadAudit();
    if (tab === "approvals") {
      const q = grantFilter === "refused" ? "?granted=false"
        : grantFilter === "granted" ? "?granted=true" : "";
      job = api.get<Grant[]>(`/api/step-up/log${q}`)
        .then(setGrants).catch((e) => toast.error(errorText(e)));
    }
    if (tab === "scripts")
      job = api.get<Submitted[]>("/api/portal-admin/submitted")
        .then(setSubmitted).catch((e) => toast.error(errorText(e)));
    if (tab === "switch")
      job = api
        .get<Paged<Txn>>(
          `/api/gateway/transactions/paged?kind=${encodeURIComponent(txnKind)}&page=${txnPage}&per_page=50`,
        )
        .then((r) => { setTxns(r.items); setTxnMeta(r); if (r.page !== txnPage) setTxnPage(r.page); })
        .catch((e) => toast.error(errorText(e)));
    // The notices load through their own hook, on the same three
    // dependencies. Calling it here as well fetched the list twice.
    if (tab === "backups") job = loadBackups();
    if (tab === "automation") {
      job = Promise.all([
        loadRules(),
        // This one IS the administration screen, so the admin list is the
        // right call here. Its failure still has to be said: the automation
        // rules below assign work to these people.
        api.get<User[]>("/api/auth/users").then(setUsers)
          .catch((e) => toast.error(errorText(e,
            "The staff list could not be loaded."))),
      ]);
    }
    if (tab === "templates") job = loadTemplates();

    // A tab with nothing to fetch is not loading; saying otherwise would leave
    // a skeleton pulsing over a settings form forever.
    setTabLoading(!!job);
    let live = true;
    job?.finally(() => { if (live) setTabLoading(false); });
    return () => { live = false; };
  }, [tab, auditQuery, auditPage, auditSize, txnPage, txnKind, noticePage, noticeActive,
      grantFilter]);
  async function acceptScript(id: number) {
    try {
      const r = await api.post<{ rx_number: string; message: string }>(
        `/api/portal-admin/submitted/${id}/accept`);
      toast.ok(`${r.rx_number}. ${r.message}`);
      // Drop it from the queue immediately; the server has already moved it on.
      setSubmitted((all) => all.filter((s) => s.id !== id));
    } catch (e: any) {
      toast.error(errorText(e));
    }
  }

  useEffect(() => setTxnPage(1), [txnKind]);

  /** Open one call, or shut the one that is open.
   *
   *  Fetched on the press rather than with the list: the list is fifty rows
   *  and almost nobody opens one, so carrying both bodies for all of them is
   *  half a megabyte nobody reads.
   */
  function openCall(id: string) {
    if (openTxn === id) { setOpenTxn(""); setCall(null); return; }
    setOpenTxn(id);
    setCall(null);
    api.get<TxnCall>(`/api/gateway/transactions/${encodeURIComponent(id)}`)
      .then(setCall)
      .catch((e) => {
        setOpenTxn("");
        toast.error(errorText(e, "That call could not be read."));
      });
  }
  useEffect(() => setNoticePage(1), [noticeActive]);

  /** Stop showing a counter notice.
   *
   *  Retired, not deleted: it was shown to somebody, and why it was shown last
   *  month is a question that gets asked. The endpoint has said exactly that in
   *  its own docstring since it was written, and no screen offered it, so a
   *  notice raised against a patient who has since been cleared went on warning
   *  every dispenser forever, and the only way to stop it was the database.
   */
  async function retireNotice(n: Notice) {
    const ok = await confirm({
      title: "Stop showing this notice?",
      body: <>
        <b>{n.body}</b>
        <p data-said className="muted">
          It stays on the record, retired rather than deleted, so it can still
          be read if anyone asks why it was shown. Dispensers will not see it
          again.
        </p>
      </>,
      confirmLabel: "Retire it",
    });
    if (!ok) return;
    try {
      await api.post(`/api/counter-messages/${n.id}/retire`, {});
      toast.ok("Retired. It will not be shown again.");
      loadNotices();
    } catch (e) {
      toast.error(errorText(e, "That notice could not be retired. Nothing was saved."));
    }
  }

  async function deleteTemplate(t: EmailTemplate) {
    const ok = await confirm({
      title: `Delete "${t.name}"?`,
      body: <>
        Any automation rule that sends this template will stop sending anything.
        Nothing already sent is affected.
      </>,
      confirmLabel: "Delete it",
      destructive: true,
    });
    if (!ok) return;
    try {
      await api.delete(`/api/crm/templates/${t.id}`);
      toast.ok(`"${t.name}" deleted.`);
      loadTemplates();
    } catch (e) {
      toast.error(errorText(e, "That template could not be deleted. Nothing was saved."));
    }
  }

  // A narrowed username filter can leave you past the end of a smaller set.
  useEffect(() => setAuditPage(1), [auditQuery]);

  /** Named rather than inline in the effect, so retiring a notice can reload
   *  the list it just changed. */
  /** Raise a notice a dispenser will see at the counter.
   *
   *  The endpoint has been there since counter messages were written and no
   *  screen offered it, so the only notices in the system were the ones the
   *  software raised itself. A pharmacist who learns something at the counter —
   *  this patient is not to be given codeine, this batch is being recalled, this
   *  scheme is refusing everything this month — had nowhere to put it except a
   *  sticky note on the till.
   */
  async function raiseNotice() {
    if (!notice.body.trim()) return;
    {
      const body = {
        scope: notice.scope,
        target_id: notice.target_id ? Number(notice.target_id) : null,
        severity: notice.severity,
        category: notice.category.trim(),
        body: notice.body.trim(),
        expires_on: notice.expires_on || null,
      };
      // The row reads as the notice will read. The server adds who raised it
      // and when; everything a dispenser would recognise is already here.
      const draft = { ...body, active: true } as unknown as Notice;

      setRaising(false);
      const ok = await noticeList.create(draft,
        () => api.post<Notice>("/api/counter-messages", body),
        notice.severity === "block"
          ? "Raised. Dispensing will stop on this until somebody signs for it."
          : "Raised. Dispensers will see it at the counter.");
      if (ok) {
        setNotice({ scope: "patient", target_id: "", severity: "warn",
                    category: "", body: "", expires_on: "" });
      } else {
        // Reopened with the wording still in it. The server checks the scope
        // and the severity against its own lists and names the valid ones, and
        // the hook has already shown that sentence — but the paragraph
        // somebody wrote is not worth retyping to fix one dropdown.
        setRaising(true);
      }
    }
  }

  /* The notices, with the one just raised already among them.
   *
   * `enabled` on the tab: this is one of twelve panels on this screen and
   * there is no reason to fetch counter notices for somebody looking at the
   * price list. */
  const noticeList = useOptimisticList<Notice>({
    enabled: tab === "notices",
    load: async () => {
      const r = await api.get<Paged<Notice>>(
        `/api/counter-messages/paged?active_only=${noticeActive}&page=${noticePage}&per_page=50`);
      setNoticeMeta(r);
      if (r.page !== noticePage) setNoticePage(r.page);
      return r.items;
    },
    key: (n) => n.id,
  });
  const notices = noticeList.items;
  const loadNotices = noticeList.reload;

  useEffect(() => {
    if (tab === "notices") noticeList.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab, noticeActive, noticePage]);

  function loadRules() {
    return api.get<AutomationRule[]>("/api/crm/automation").then(setRules).catch((e) => toast.error(errorText(e)));
  }
  function loadTemplates() {
    return api.get<EmailTemplate[]>("/api/crm/templates").then(setTemplates).catch((e) => toast.error(errorText(e)));
  }

  async function saveRule() {
    try {
      await api.post("/api/crm/automation", { ...newRule, sort_order: Number(newRule.sort_order) || 100 });
      setNewRule({ ...newRule, name: "", trigger_value: "", action_value: "" });
      loadRules();
    } catch (e: any) { toast.error(errorText(e)); }
  }
  async function toggleRule(rule: AutomationRule) {
    await api.put(`/api/crm/automation/${rule.id}`, { ...rule, active: !rule.active });
    loadRules();
  }
  async function deleteRule(rule: AutomationRule) {
    await api.delete(`/api/crm/automation/${rule.id}`);
    loadRules();
  }
  async function saveTemplate() {
    try {
      await api.post("/api/crm/templates", newTemplate);
      setNewTemplate({ ...newTemplate, name: "", subject: "", body: "" });
      loadTemplates();
    } catch (e: any) { toast.error(errorText(e)); }
  }
  async function runEscalations() {
    const res = await api.post<{ escalated: number }>("/api/crm/automation/run-escalations");
    toast.ok(`Escalation pass complete. ${res.escalated} ticket(s) escalated.`);
  }

  function loadAudit() {
    return api
      .get<Paged<AuditEntry>>(
        `/api/admin/audit/paged?page=${auditPage}&per_page=${auditSize}`
        + auditQuery,
      )
      .then((r) => {
        setAudit(r.items);
        setAuditMeta(r);
        if (r.page !== auditPage) setAuditPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)));
  }
  function loadBackups() {
    return api.get<Backup[]>("/api/admin/backups").then(setBackups).catch((e) => toast.error(errorText(e)));
  }

  function onFile(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    file.text()
      .then((t) => { setCsv(t); setResult(null); })
      .catch(() => toast.error(
        "That file could not be read, so nothing was loaded. Paste its "
        + "contents into the box instead."));
  }

  async function runImport(apply: boolean) {
    setBusy(true);
    try {
      const res = await api.post<PriceImportResult>("/api/admin/price-import", {
        csv_text: csv, apply, update_cost: updateCost, update_selling: updateSelling,
      });
      setResult(res);
      if (apply) toast.ok(`${res.updated} price(s) changed of ${res.matched} matched`);
    } catch (e: any) { toast.error(errorText(e)); } finally { setBusy(false); }
  }

  /** Re-open a backup and see whether it still reads.
   *
   *  A file that verified when it was written can still rot on a failing disk,
   *  and the point of asking is to find that out before the restore rather than
   *  during it.
   */
  async function recheck(filename: string) {
    try {
      const b = await api.post<Backup>(`/api/admin/backups/${filename}/verify`);
      setBackups((rows) => rows.map((r) => (r.filename === filename ? b : r)));
      if (b.verified) toast.ok(`${filename} opened cleanly and can be restored.`);
      else toast.error(b.problem || `${filename} could not be verified.`);
    } catch (e: any) {
      // Checking a backup reads it. The reassurance that belongs here is
      // about the backup, not about a write that never happened.
      toast.error(errorText(e, "That backup could not be checked. It is still on file."));
    }
  }

  async function makeBackup() {
    setBusy(true);
    try {
      const b = await api.post<Backup>("/api/admin/backup");
      toast.ok(`Backup created. ${b.filename}`);
      loadBackups();
    } catch (e: any) { toast.error(errorText(e)); } finally { setBusy(false); }
  }

  async function download(filename: string) {
    const res = await fetch(`${apiBase}/api/admin/backups/${filename}/download`, {
      headers: { Authorization: `Bearer ${getToken()}` },
    });
    if (!res.ok) {
      /* Two words, and the server had a sentence. `admin_router` tells a
         filename it will not serve apart from a backup that is not there, and
         those are different problems: one is a link somebody has tampered
         with, the other is a file that has been swept up. */
      let said = "That backup could not be downloaded.";
      try { said = (await res.json())?.detail || said; } catch { /* not JSON */ }
      toast.error(said);
      return;
    }
    const blob = await res.blob();
    /* THROUGH THE SHELL. An anchor click saves nothing in the desktop app,
       and a backup somebody believes they have downloaded and have not is
       the single worst file in this product to lose silently. The job also
       goes on the download list, which names where it landed. */
    await saveBlob(blob, filename, `Backup ${filename}`);
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* Rules are the one thing on this page somebody changes a dozen of at once,
     and always in the same two situations: a campaign ends and its rules go
     quiet together, or a set that was paused for a month comes back. Both were
     a row at a time through a toggle. Switching off is offered without a
     question because it is reversible by the button beside it and stops
     nothing that has already happened; deleting asks, because a rule carries
     how many times it has fired and that count does not come back. */
  const pick = useRowPicker(rules ?? [], (r) => r.id, {
    noun: "automation rule",
    actions: (picked, picker) => {
      const live = picked.filter((r) => r.active);
      const paused = picked.filter((r) => !r.active);
      const set = (active: boolean) => (r: AutomationRule) =>
        api.put(`/api/crm/automation/${r.id}`, { ...r, active });
      return (
        <>
          {live.length > 0 && (
            <BulkAction rows={live} label={`Switch off ${live.length}`}
                        icon={<Pause size={14} weight="bold" />}
                        plan={{
                          each: set(false), name: (r) => r.name,
                          ok: (n) => `${n} rule${n === 1 ? "" : "s"} switched off.`,
                          refused: "could not be switched off",
                          after: loadRules, settle: picker.keepOnly,
                        }} />
          )}
          {paused.length > 0 && (
            <BulkAction rows={paused} label={`Switch on ${paused.length}`}
                        icon={<Check size={14} weight="bold" />}
                        plan={{
                          each: set(true), name: (r) => r.name,
                          ok: (n) => `${n} rule${n === 1 ? "" : "s"} switched on.`,
                          refused: "could not be switched on",
                          after: loadRules, settle: picker.keepOnly,
                        }} />
          )}
          <BulkAction rows={picked} label="Delete" tone="danger"
                      icon={<Trash size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Delete ${picked.length} rule`
                               + `${picked.length === 1 ? "" : "s"}?`,
                          body: "What they have already done stays done. The "
                              + "rules themselves go, and so does the count of "
                              + "how many times each one fired. Switching them "
                              + "off instead keeps both.",
                          confirmLabel: "Delete them",
                          destructive: true,
                        },
                        each: (r) => api.delete(`/api/crm/automation/${r.id}`),
                        name: (r) => r.name,
                        ok: (n) => `${n} rule${n === 1 ? "" : "s"} deleted.`,
                        refused: "could not be deleted",
                        after: loadRules, settle: picker.keepOnly,
                      }} />
        </>
      );
    },
  });
  return (
    <>
      <PageHead title="Control Panel" sub="Global settings, supplier price files, user activity audit, database backups, CRM automation rules and message templates" />

      <TabStrip>
        {TABS.map(([t, label]) => (
          <button key={t} className={tab === t ? "active" : ""} onClick={() => setTab(t)}>{label}</button>
        ))}
      </TabStrip>

      {tab === "automation" && (
        <>
          <div className="card">
            <h3>Automation rules
              <InfoHint>
                Rules run automatically when a lead or ticket is created, or
                when a deal changes stage. They are evaluated in order. The
                first match wins for assignment; scoring rules all apply.
              </InfoHint>
            </h3>
            <div className="toolbar set-below">
              <button className="secondary" onClick={runEscalations}>Run SLA escalation pass now</button>
              <span className="muted">Also runs automatically with the reminder jobs</span>
            </div>
            <table>
              <thead><tr>
              {pick.head}<Th>Rule</Th><Th>Type</Th><Th>When</Th><Th>Then</Th><Th className="num">Fired</Th><Th>Active</Th><th className="actions" /></tr></thead>
              <tbody>
                {rules.map((r) => (
                  <tr key={r.id}>
                {pick.cell(r)}
                    <td><b>{r.name}</b><div className="muted">order {r.sort_order}</div></td>
                    <td><span className="badge muted">{r.rule_type.replace(/_/g, " ")}</span></td>
                    <td className="muted">
                      {r.trigger_field ? `${r.trigger_field} = ${r.trigger_value || "any"}` : "any record"}
                    </td>
                    <td className="muted">
                      {r.action} → {(() => {
                        // The rule's target. Navy when it resolves to a
                        // person, because that is what it is; the raw value
                        // when it does not, because that is a setting.
                        const who = users.find(
                          (u) => String(u.id) === r.action_value)?.full_name;
                        return who
                          ? <span className="tone-person">{who}</span>
                          : r.action_value;
                      })()}
                    </td>
                    <td className="num">{r.times_fired}</td>
                    <td>
                      <BusyButton className={`small ${r.active ? "" : "secondary"}`} onClick={() => toggleRule(r)}>
                        {r.active ? "on" : "off"}
                      </BusyButton>
                    </td>
                    <td className="actions"><IconButton action="delete" danger title="Delete this rule" onClick={() => deleteRule(r)} /></td>
                  </tr>
                ))}
              </tbody>
                  {pick.bar}
      </table>
            {tabLoading && rules.length === 0
              ? <TableSkeleton cols={7}
                  widths={["18ch", "12ch", "16ch", "16ch", "5ch", "6ch", "6ch"]} />
              : rules.length === 0 && <div className="empty">No automation rules yet</div>}
          </div>

          <div className="card">
            <h3>New rule
              <InfoHint>
                <p>
                  A rule watches for one thing happening - a lead arriving, a
                  deal reaching a stage, a ticket going unanswered - and does
                  one thing about it. Nothing runs until it is switched on.
                </p>
                <p>
                  Rules are tried in the order they are listed. For assigning
                  work the first match wins, so a catch-all belongs last;
                  scoring rules all apply, and their points add up.
                </p>
              </InfoHint>
            </h3>
            <div className="form-row">
              <div className="field"><label>Name</label>
                <input value={newRule.name} onChange={(e) => setNewRule({ ...newRule, name: e.target.value })} /></div>
              <div className="field">
                <label>Type</label>
                <Select
                  value={String(newRule.rule_type ?? "")}
                  onChange={(__value) => setNewRule({ ...newRule, rule_type: __value })}
                  options={[...RULE_TYPES.map(([v, l]) => ({ value: String(v), label: l }))]}
                />
              </div>
            </div>
            <div className="form-row">
              <div className="field"><label>When field</label>
                <input value={newRule.trigger_field} placeholder="source, category, priority, stage"
                  onChange={(e) => setNewRule({ ...newRule, trigger_field: e.target.value })} /></div>
              <div className="field"><label>Equals (blank = any)</label>
                <input value={newRule.trigger_value}
                  onChange={(e) => setNewRule({ ...newRule, trigger_value: e.target.value })} /></div>
              <div className="field"><label>Then value</label>
                {newRule.rule_type.includes("assignment") ? (
                  <Select
                    value={String(newRule.action_value ?? "")}
                    onChange={(__value) => setNewRule({ ...newRule, action_value: __value })}
                    options={[{ value: "", label: "Choose user…" }, ...users.map((u) => ({ value: String(u.id), label: u.full_name }))]}
                  />
                ) : (
                  <input value={newRule.action_value} placeholder="score delta / priority / task subject"
                    onChange={(e) => setNewRule({ ...newRule, action_value: e.target.value })} />
                )}
              </div>
              <div className="field" style={{ maxWidth: 110 }}><label>Order</label>
                <input type="number" value={newRule.sort_order}
                  onChange={(e) => setNewRule({ ...newRule, sort_order: e.target.value })} /></div>
            </div>
            <button onClick={saveRule} disabled={!newRule.name || !newRule.action_value}>Create rule</button>
          </div>
        </>
      )}

      {tab === "templates" && (
        <>
          <div className="card">
            <h3>Message templates
              <InfoHint>
                What the pharmacy sends when it sends the same thing often: a
                collection reminder, a statement, a reply to an enquiry. The
                category decides where a template is offered, and the channel
                decides whether it goes by message or by email.
              </InfoHint>
            </h3>
            <table>
              <thead><tr><Th>Name</Th><Th>Category</Th><Th>Channel</Th><Th>Content</Th><th className="actions" /></tr></thead>
              <tbody>
                {templates.map((t) => (
                  <tr key={t.id}>
                    <td><b>{t.name}</b></td>
                    <td><span className="badge muted">{t.category}</span></td>
                    <td>{t.channel.toUpperCase()}</td>
                    <td style={{ maxWidth: 480 }}>
                      {t.subject && <b>{t.subject}<br /></b>}
                      <span className="muted">{t.body}</span>
                    </td>
                    <td className="actions">
                      <button className="btn small ghost" onClick={() => deleteTemplate(t)}>
                        <Trash size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {tabLoading && templates.length === 0
              ? <TableSkeleton cols={5}
                  widths={["20ch", "12ch", "9ch", "30ch", "6ch"]} />
              : templates.length === 0 && <div className="empty">No templates yet</div>}
          </div>

          <div className="card">
            <h3>New template
              <InfoHint>
                The subject is used by email and ignored by text. Anything in
                the body that should change per person is filled in where the
                template is used, so write it with the ordinary wording and
                leave the names out.
              </InfoHint>
            </h3>
            <div className="form-row">
              <div className="field"><label>Name</label>
                <input value={newTemplate.name} onChange={(e) => setNewTemplate({ ...newTemplate, name: e.target.value })} /></div>
              <div className="field">
                <label>Category</label>
                <Select
                  value={String(newTemplate.category ?? "")}
                  onChange={(__value) => setNewTemplate({ ...newTemplate, category: __value })}
                  options={[{ value: "campaign", label: "Campaign" }, { value: "ticket", label: "Ticket reply" }, { value: "deal", label: "Deal / proposal" }, { value: "general", label: "General" }]}
                />
              </div>
              <div className="field">
                <label>Channel</label>
                <Select
                  value={String(newTemplate.channel ?? "")}
                  onChange={(__value) => setNewTemplate({ ...newTemplate, channel: __value })}
                  options={[{ value: "sms", label: "SMS" }, { value: "email", label: "Email" }]}
                />
              </div>
            </div>
            {newTemplate.channel === "email" && (
              <div className="field"><label>Subject</label>
                <input value={newTemplate.subject} onChange={(e) => setNewTemplate({ ...newTemplate, subject: e.target.value })} /></div>
            )}
            <div className="field">
              <label>Body, merge fields <span className="mono">{"{first_name} {points} {pharmacy}"}</span></label>
              <textarea rows={4} value={newTemplate.body}
                onChange={(e) => setNewTemplate({ ...newTemplate, body: e.target.value })} />
            </div>
            <button onClick={saveTemplate} disabled={!newTemplate.name || !newTemplate.body}>Save template</button>
          </div>
        </>
      )}

      {tab === "reprints" && <LabelReprints />}
      {tab === "wholesalers" && <WholesalerFormats />}
      {tab === "currency" && <CurrencyRates />}
      {/* The one list the till and the cash-up both read. */}
      {tab === "tenders" && <PaymentInstruments />}

      {/* Fetches its own rows from the server's declaration, so nothing here
          needs to know which settings exist. */}
      {tab === "settings" && <GlobalSettings />}

      {tab === "prices" && (
        <>
          {/* Items that came across from another system with a name and no
              price. They sit in the search and ring up as free, and the
              invoices already know what each one sold for. */}
          <div className="card">
            <h3>Price items from sales history
              <InfoHint>
                For items that arrived with no price. Each is offered the
                price it last sold for, so nothing is guessed. Nothing is
                written until you apply it, and an item somebody has priced by
                hand is left alone.
              </InfoHint>
            </h3>
            <div className="set-row set-below">
              <button className="secondary" disabled={historyBusy}
                      onClick={async () => {
                        setHistoryBusy(true);
                        try {
                          setFromHistory(await api.post("/api/admin/price-from-history", { apply: false }));
                        } catch (e) { toast.error(errorText(e)); } finally { setHistoryBusy(false); }
                      }}>
                {historyBusy ? "Working…" : "Preview prices"}
              </button>
              <button disabled={historyBusy || !fromHistory || !fromHistory.would_price
                                || fromHistory.applied}
                      onClick={async () => {
                        setHistoryBusy(true);
                        try {
                          const done = await api.post<typeof fromHistory>(
                            "/api/admin/price-from-history", { apply: true });
                          setFromHistory(done);
                          toast.ok(`${done?.priced ?? 0} item(s) priced.`);
                        } catch (e) { toast.error(errorText(e)); } finally { setHistoryBusy(false); }
                      }}>
                Price {fromHistory && !fromHistory.applied ? `${fromHistory.would_price} item(s)` : ""}
              </button>
            </div>
            {fromHistory && (
              <>
                <p className="muted small set-below">
                  {fromHistory.applied
                    ? `${fromHistory.priced} item(s) priced.`
                    : `${fromHistory.would_price} item(s) would be priced.`}
                  {fromHistory.oldest_days > 365
                    && " Some last sold more than a year ago. Worth a look before they go out at that price."}
                </p>
                {fromHistory.lines.length > 0 && (
                  <table className="dt">
                    <thead>
                      <tr>
                        <Th>Item</Th><Th className="num">Times sold</Th>
                        <Th>Last sold</Th><Th className="num">Price</Th>
                      </tr>
                    </thead>
                    <tbody>
                      {fromHistory.lines.slice(0, 25).map((l) => (
                        <tr key={l.product_id}>
                          <td>{l.name}</td>
                          <td className="num">{l.times_sold}</td>
                          <td>
                            {l.last_sold ? l.last_sold.slice(0, 10) : "none"}
                            {(l.stale_days ?? 0) > 365 && (
                              <span className="badge warn set-beside">old</span>
                            )}
                          </td>
                          <td className="num">{money(l.new_price)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
                {/* SHOWING TWENTY FIVE OF MORE IS A FACT, NOT A DETAIL.
                    This cut the list at twenty five and stopped. A price list
                    that ends without saying it has ended reads as the whole
                    list, and somebody setting prices off it would believe
                    they had seen everything. */}
                {fromHistory.lines.length > 25 && (
                  <p className="muted small" data-said>
                    The 25 most-sold of {fromHistory.lines.length.toLocaleString()};{" "}
                    {fromHistory.would_price} would be priced in all.
                  </p>
                )}
              </>
            )}
          </div>

          <div className="card">
            <h3>Import supplier price file
              <InfoHint>
                <p>
                  Upload or paste a CSV. Products are matched on AHFoZ code
                  first, then barcode, then name, so a file with codes in it
                  lands on the right lines whatever it calls them.
                </p>
                <p>
                  Columns it recognises: <span className="mono">ahfoz</span>{" "}
                  (or <span className="mono">nappi</span>),{" "}
                  <span className="mono">barcode</span>,{" "}
                  <span className="mono">name/description</span>,{" "}
                  <span className="mono">cost/trade_price</span>,{" "}
                  <span className="mono">price/selling_price/sep</span>.
                </p>
              </InfoHint>
            </h3>
            <div className="toolbar set-below">
              <FileDrop
                accept=".csv,text/csv"
                label="price file"
                hint="From the supplier, or a regulated price list"
                onFile={(text) => { setCsv(text); setResult(null); }}
              />
              <Checkbox checked={updateCost} onChange={setUpdateCost}>Update cost prices</Checkbox>
              <Checkbox checked={updateSelling} onChange={setUpdateSelling}>Update selling prices</Checkbox>
            </div>
            <div className="field">
              <label>CSV content</label>
              <textarea rows={6} value={csv} onChange={(e) => { setCsv(e.target.value); setResult(null); }}
                placeholder="ahfoz,description,cost,selling_price&#10;701985,Paracetamol 500mg,15.20,26.95" />
            </div>
            <div className="set-row">
              <button className="secondary" onClick={() => runImport(false)} disabled={busy || !csv.trim()}>
                {busy ? "Working…" : "Preview changes"}
              </button>
              <button onClick={() => runImport(true)} disabled={busy || !csv.trim() || !result}>
                Apply {result ? `${result.updated} change(s)` : ""}
              </button>
            </div>
          </div>

          {result && (
            <div className="card">
              <h3>{result.applied ? "Applied" : "Preview"}: {result.matched} matched, {result.unmatched} unmatched</h3>
              {(showsSep || showsMmap) && (
                // Said explicitly, because it is the one thing about this import
                // that is not obvious: a published ceiling is not a price to
                // charge. Aliasing SEP to the selling price is exactly the
                // mistake this file used to make. It is NOT behind an icon,
                // because it only appears when the file actually carried those
                // columns - a sentence that is sometimes there is a state.
                <p className="muted small" data-said>
                  SEP and MMAP are recorded as published figures. They do not
                  change what the pharmacy charges, see the &ldquo;Prices above
                  the published maximum&rdquo; report for anything now over its
                  ceiling.
                </p>
              )}
              <table>
                <thead>
                  <tr>
                    <Th>Row</Th><Th>Key</Th><Th>Product</Th>
                    <Th className="num">Cost</Th><Th className="num">Selling</Th>
                    {/* Shown only when the file carries them, so an ordinary
                        supplier file is not padded with two empty columns. */}
                    {showsSep && <Th className="num">SEP</Th>}
                    {showsMmap && <Th className="num">MMAP</Th>}
                    <Th>Result</Th>
                  </tr>
                </thead>
                <tbody>
                  {result.lines.map((l) => (
                    <tr key={l.row}>
                      <td>{l.row}</td>
                      <td className="mono">{l.key}</td>
                      <td>
                        {l.product_name
                          ? <span className="tone-medicine">{l.product_name}</span>
                          : <span className="muted">No medicine named</span>}
                      </td>
                      <td className="num">
                        {l.new_cost !== null
                          ? <><span className="muted">{money(l.old_cost)}</span> → <b>{money(l.new_cost)}</b></>
                          : <span className="muted">{l.old_cost !== null ? money(l.old_cost) : "none"}</span>}
                      </td>
                      <td className="num">
                        {l.new_price !== null
                          ? <><span className="muted">{money(l.old_price)}</span> → <b>{money(l.new_price)}</b></>
                          : <span className="muted">{l.old_price !== null ? money(l.old_price) : "none"}</span>}
                      </td>
                      {showsSep && (
                        <td className="num">
                          {l.new_sep != null
                            ? <><span className="muted">{l.old_sep != null ? money(l.old_sep) : "none"}</span> → <b>{money(l.new_sep)}</b></>
                            : <span className="muted">{l.old_sep != null ? money(l.old_sep) : "none"}</span>}
                        </td>
                      )}
                      {showsMmap && (
                        <td className="num">
                          {l.new_mmap != null
                            ? <><span className="muted">{l.old_mmap != null ? money(l.old_mmap) : "none"}</span> → <b>{money(l.new_mmap)}</b></>
                            : <span className="muted">{l.old_mmap != null ? money(l.old_mmap) : "none"}</span>}
                        </td>
                      )}
                      <td>
                        <span className={`badge ${l.message === "Updated" ? "ok" : l.matched ? "muted" : "danger"}`}>
                          {l.message}
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </>
      )}

      {tab === "scripts" && (
        <div className="card">
          <h3>Scripts sent in from the portal
            <InfoHint>
              Prescriptions sent in by doctors through the prescriber portal.
              Nothing here can be dispensed until a pharmacist accepts it: the
              prescriber cannot see your stock, the funder rules, or the
              patient at the counter.
            </InfoHint>
          </h3>
          <table>
            <thead>
              <tr>
                <Th>Sent</Th><Th>Prescriber</Th><Th>Patient</Th>
                <Th>Medicines</Th><th className="actions" />
              </tr>
            </thead>
            <tbody>
              {submitted.map((r) => (
                <tr key={r.id}>
                  <td>
                    {fmtDate(r.date)}
                    <div className="muted small mono tone-script">{r.rx_number}</div>
                  </td>
                  <td>
                    <span className="tone-prescriber">{r.doctor}</span>
                    <div className="muted small">{r.practice_number}</div>
                  </td>
                  <td>
                    <EntityLink kind="patient" id={r.patient_id}>{r.patient}</EntityLink>
                  </td>
                  <td>
                    {r.items.map((i, n) => (
                      <div key={n}>
                        <b className="tone-medicine">{i.product}</b>: {i.instructions}{" "}
                        <span className="muted">×{i.quantity}</span>
                      </div>
                    ))}
                  </td>
                  <td className="actions">
                    <BusyButton className="btn primary small" onClick={() => acceptScript(r.id)}><Check size={14} weight="bold" /> 
                      Accept
                    </BusyButton>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {tabLoading && submitted.length === 0 ? (
            <TableSkeleton cols={5}
                           widths={["14ch", "18ch", "18ch", "26ch", "7ch"]} />
          ) : submitted.length === 0 && (
            <div className="empty">No prescriber has sent a script in</div>
          )}
        </div>
      )}

      {tab === "switch" && (
        <div className="card">
          <div className="toolbar">
            <Select
              value={String(txnKind ?? "")}
              onChange={(__value) => setTxnKind(__value)}
              options={[{ value: "", label: "All kinds" }, { value: "claim", label: "Claim" }, { value: "eligibility", label: "Eligibility" }, { value: "authorisation", label: "Authorisation" }, { value: "reversal", label: "Reversal" }, { value: "biometric", label: "Fingerprint check" }, { value: "enrolment", label: "Fingerprint enrolment" }, { value: "document", label: "Document filed" }]}
            />
          </div>
          <h3>Everything sent to a switch
            <InfoHint>
              Every request this pharmacy sent to a switch, and what came back.
              When a claim is queried weeks later this is the evidence that
              settled it.
            </InfoHint>
          </h3>
          <table>
            <thead>
              <tr>
                <Th>When</Th><Th>Transaction</Th><Th>Kind</Th><Th>Status</Th>
                <Th className="num">Claimed</Th><Th className="num">Approved</Th>
                <Th className="num">Took</Th>
                <th className="actions" />
              </tr>
            </thead>
            <tbody>
              {txns.map((t) => (
                <Fragment key={t.transaction_id}>
                <tr>
                  <td>{fmtDateTime(t.created_at)}</td>
                  <td className="mono">
                    {t.transaction_id}
                    {t.switch_reference && (
                      <div className="muted small">ref {t.switch_reference}</div>
                    )}
                  </td>
                  <td>{t.kind}</td>
                  <td>
                    <span className={`badge ${badgeOf(t.status)}`}>
                      {t.status}
                    </span>
                    {t.error_code && <div className="muted small">{t.error_code}</div>}
                  </td>
                  <td className="num">{t.amount_claimed != null ? money(t.amount_claimed) : "none"}</td>
                  <td className="num">{t.amount_approved != null ? money(t.amount_approved) : "none"}</td>
                  <td className="num">{t.duration_ms != null ? `${t.duration_ms} ms` : "none"}</td>
                  <td className="actions">
                    {/* WHAT WAS SAID, which this table has always had and
                        never shown. A rejection's reason is in the answer,
                        and the alternative to reading it here was reading it
                        in the funder's own portal. */}
                    <button type="button" className="btn ghost small"
                            onClick={() => openCall(t.transaction_id)}>
                      {openTxn === t.transaction_id ? "Hide it" : "What was said"}
                    </button>
                  </td>
                </tr>
                {openTxn === t.transaction_id && (
                  <tr className="txn-said">
                    <td colSpan={8}>
                      {!call ? <div className="muted">Reading the call…</div> : (
                        <div className="txn-bodies">
                          <div>
                            <h4>Sent</h4>
                            <pre>{JSON.stringify(call.request, null, 2)}</pre>
                          </div>
                          <div>
                            <h4>Came back</h4>
                            <pre>{JSON.stringify(call.response, null, 2)}</pre>
                          </div>
                        </div>
                      )}
                    </td>
                  </tr>
                )}
                </Fragment>
              ))}
            </tbody>
          </table>
          {tabLoading && txns.length === 0
            ? <TableSkeleton cols={8}
                widths={["14ch", "16ch", "10ch", "9ch", "8ch", "8ch", "6ch",
                         "10ch"]} />
            : txns.length === 0 && <div className="empty">Nothing has been sent to a switch yet</div>}
          {txnMeta && (
            <Pagination meta={txnMeta} noun="transactions" onPage={setTxnPage} />
          )}
        </div>
      )}

      {tab === "notices" && (
        <div className="card">
          <div className="toolbar">
            <FilterToggle checked={noticeActive} onChange={setNoticeActive}
                          hint="Hide notices that have finished">
              Active only
            </FilterToggle>
            <button className="btn primary small" style={{ marginLeft: "auto" }}
                    onClick={() => setRaising((v) => !v)}>
              {raising ? "Cancel" : "Raise a notice"}
            </button>
          </div>

          {raising && (
            <div className="card sub">
              <div className="form-row">
                <div className="field span-3">
                  <label>About</label>
                  <Select value={notice.scope}
                          onChange={(v) => setNotice((n) => ({ ...n, scope: v }))}
                          ariaLabel="Scope"
                          options={[
                            { value: "patient", label: "A patient" },
                            { value: "member", label: "A scheme member" },
                            { value: "scheme", label: "A scheme" },
                            { value: "product", label: "A product" },
                            { value: "doctor", label: "A prescriber" },
                          ]} />
                </div>
                <div className="field span-3">
                  <label>Which one</label>
                  <input value={notice.target_id} inputMode="numeric"
                         onChange={(e) => setNotice((n) => ({ ...n, target_id: e.target.value }))}
                         placeholder="record number" />
                  <span className="hint">
                    Leave blank to warn on every {notice.scope}.
                  </span>
                </div>
                <div className="field span-3">
                  <label>How loud</label>
                  <Select value={notice.severity}
                          onChange={(v) => setNotice((n) => ({ ...n, severity: v }))}
                          ariaLabel="Severity"
                          options={[
                            { value: "info", label: "Note", hint: "shown, no interruption" },
                            { value: "warn", label: "Warning", hint: "shown prominently" },
                            { value: "block", label: "Stop", hint: "dispensing halts until signed for" },
                          ]} />
                </div>
                <div className="field span-3">
                  <label>Until <span className="muted">optional</span></label>
                  <DateField value={notice.expires_on}
                         onChange={(e) => setNotice((n) => ({ ...n, expires_on: e.target.value }))} />
                </div>
              </div>
              <div className="field">
                <label>What the dispenser should know</label>
                <input value={notice.body} maxLength={400}
                       onChange={(e) => setNotice((n) => ({ ...n, body: e.target.value }))}
                       placeholder="Not to be supplied codeine. Agreed with Dr Moyo, 14 Aug" />
                <span className="hint">
                  Written for whoever is standing at the counter at nine on a
                  Saturday, who has not read anything else about this.
                </span>
              </div>
              <BusyButton className="btn primary" onClick={raiseNotice}
                          disabled={notice.body.trim().length < 4}
                          busyLabel="Raising…"><Plus size={14} weight="bold" /> 
                Raise it
              </BusyButton>
            </div>
          )}
          <h3>Notices raised at the counter
            <InfoHint>
              The warnings a dispenser sees against a patient, a product or a
              funder. Expired ones are kept, because why a warning was shown
              last month is a question that gets asked.
            </InfoHint>
          </h3>
          <table>
            <thead>
              <tr>
                <Th>Raised</Th><Th>Scope</Th><Th>Severity</Th>
                <Th>Message</Th><Th>Expires</Th><Th>By</Th>
                <th className="actions" />
              </tr>
            </thead>
            <tbody>
              {notices.map((n) => (
                <tr key={n.id} className={rowClass(noticeList.stateOf(n)) || undefined}>
                  <td>{fmtDateTime(n.created_at)}</td>
                  <td>
                    {n.scope}
                    {n.target_id ? <div className="muted small">#{n.target_id}</div> : null}
                  </td>
                  <td>
                    <span className={`badge ${n.severity === "block" ? "danger"
                      : n.severity === "warn" ? "warn" : "muted"}`}>
                      {n.severity}
                    </span>
                  </td>
                  <td>{n.body}</td>
                  <td>{n.expires_on ? fmtDate(n.expires_on) : "No date"}</td>
                  <td>
                    {n.created_by
                      ? <span className="tone-person">{n.created_by}</span>
                      : <span className="muted">Nobody recorded</span>}
                  </td>
                  <td className="actions">
                    {n.active === false ? (
                      <span className="badge muted">Retired</span>
                    ) : (
                      <button className="btn small ghost" onClick={() => retireNotice(n)}><Archive size={14} weight="bold" /> 
                        Retire
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {noticeList.loading && notices.length === 0
            ? <TableSkeleton cols={7}
                widths={["13ch", "10ch", "9ch", "28ch", "11ch", "12ch", "5ch"]} />
            : notices.length === 0 && <div className="empty">No counter notices</div>}
          {noticeMeta && (
            <Pagination meta={noticeMeta} noun="notices" onPage={setNoticePage} />
          )}
        </div>
      )}

      {/* Who asked for authority to do something their role does not allow,
          who granted it, and what was refused.

          The endpoint's own note is the reason this tab leads with refusals:
          repeated refusals on one till is what theft looks like from the
          outside. There was no screen, so nobody had ever seen one. */}
      {tab === "approvals" && (
        <div className="card">
          <div className="toolbar">
            <Select
              value={grantFilter}
              onChange={setGrantFilter}
              options={[
                { value: "", label: "Everything asked for" },
                { value: "refused", label: "Refused only" },
                { value: "granted", label: "Granted only" },
              ]}
            />
            <span className="muted small">
              {grants.filter((g) => !g.granted).length} refused,{" "}
              {grants.filter((g) => g.supervisor_override).length} approved by
              somebody other than the person asking
            </span>
          </div>
          <table className="dt">
            <thead>
              <tr>
                <Th>When</Th><Th>What</Th><Th>Asked by</Th><Th>Approved by</Th>
                <Th>Outcome</Th><Th>Context</Th>
              </tr>
            </thead>
            <tbody>
              {grants.map((g) => (
                <tr key={g.id} className={g.granted ? "" : "row-flag"}>
                  <td className="small">{fmtDateTime(g.created_at)}</td>
                  <td>
                    <b>{g.action_name}</b>
                    <div className="muted small mono">{g.action}</div>
                  </td>
                  <td>
                    {g.requested_by
                      ? <span className="tone-person">{g.requested_by}</span>
                      : <span className="muted">Nobody recorded</span>}
                  </td>
                  <td>
                    {g.approved_by
                      ? <span className="tone-person">{g.approved_by}</span>
                      : <span className="muted">Nobody</span>}
                    {g.supervisor_override && (
                      <div className="muted small">a second person</div>
                    )}
                  </td>
                  <td>
                    {g.granted
                      ? <span className="badge ok">Granted</span>
                      : <span className="badge danger">Refused</span>}
                    {/* Granted and never spent is its own signal: somebody
                        got authority and then thought better of it, or was
                        interrupted. */}
                    {g.granted && !g.used_at && (
                      <div className="muted small">never used</div>
                    )}
                  </td>
                  <td className="small wrap">
                    {g.reason || g.context || <span className="muted">None</span>}
                  </td>
                </tr>
              ))}
              {grants.length === 0 && (
                <tr><td colSpan={6} className="muted pad">
                  {grantFilter === "refused"
                    ? "Nothing has been refused."
                    : "Nobody has asked for authority to override anything."}
                </td></tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {tab === "audit" && (
        <div className="card">
          {/* FILTERS ON THE ONE SCREEN READ UNDER PRESSURE.
              A username box was the whole of it. The audit log is reached
              when something has gone wrong or a transaction is disputed, and
              the question is almost never "everything this person ever did" —
              it is "what happened on the afternoon of the twelfth", "who
              touched this record", or "what failed". None could be asked. */}
          <div className="toolbar">
            <input type="search" placeholder="Filter by username…" value={auditUser}
              onChange={(e) => setAuditUser(e.target.value)} />
            <input type="search" placeholder="Endpoint contains…" value={auditPath}
              onChange={(e) => setAuditPath(e.target.value)} />
            <label className="st-control">
              <span>From</span>
              <DateField value={auditFrom}
                     onChange={(e) => setAuditFrom(e.target.value)} />
            </label>
            <label className="st-control">
              <span>To</span>
              <DateField value={auditTo}
                     onChange={(e) => setAuditTo(e.target.value)} />
            </label>
            {/* Filters, so they are shaped like the controls beside them
                rather than like the tick boxes on a form. */}
            <FilterToggle checked={auditFailed} onChange={setAuditFailed}
                          hint="Only entries the system refused">
              Only refused
            </FilterToggle>
            <FilterToggle checked={auditActedAs} onChange={setAuditActedAs}
                          hint="Only where somebody was acting on another person's behalf">
              Only acting as somebody
            </FilterToggle>
          </div>
          {/* The audit log is the slowest thing on this screen and the one
              somebody opens with a question. An empty frame reads as "nothing
              was recorded", which is the opposite of what it means. */}
          {audit.length === 0 && <TableSkeleton cols={6} />}
          <table>
            <thead><tr><Th>When</Th><Th>User</Th><Th>Action</Th><Th>Endpoint</Th><Th>Status</Th><Th>IP</Th><th className="actions" /></tr></thead>
            <tbody>
              {audit.map((a) => (
                <tr key={a.id}>
                  <td>{fmtDateTime(a.created_at)}</td>
                  <td>
                    <b>{a.username || "none"}</b>
                    {/* Who was REALLY doing it. Without this the trail says a
                        cashier in Bulawayo voided a sale at two in the morning
                        when it was somebody at head office. */}
                    {a.acted_as && (
                      <div className="muted small">
                        acting as <b>{a.acted_as}</b>
                      </div>
                    )}
                  </td>
                  <td>{a.summary}</td>
                  <td className="mono muted">{a.action} {a.path}</td>
                  <td>
                    <span className={`badge ${a.status_code < 300 ? "ok" : a.status_code < 500 ? "warn" : "danger"}`}>
                      {a.status_code}
                    </span>
                  </td>
                  <td className="mono muted">{a.ip_address}</td>
                  <td className="actions">
                    <Link className="btn-link small" to={`/audit/${a.id}`}><ArrowSquareOut size={14} weight="bold" /> Open</Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {tabLoading && audit.length === 0
            ? <TableSkeleton cols={6}
                widths={["14ch", "12ch", "8ch", "26ch", "5ch", "11ch"]} />
            : audit.length === 0 && <div className="empty">No activity recorded</div>}
          {auditMeta && (
            <Pagination
              meta={auditMeta}
              noun="audit entries"
              onPage={setAuditPage}
              onPerPage={(n) => { setAuditSize(n); setAuditPage(1); }}
            />
          )}
        </div>
      )}

      {tab === "backups" && (
        <div className="card">
          {/* The only question anyone actually has about backups is not "is it
              configured" but "when did one last actually work". A list of files
              cannot answer that, which is precisely why the system we are
              replacing shows a failed 0.00 MByte archive indistinguishable from
              its good ones. So the answer is stated first, in a sentence. */}
          {(() => {
            const good = backups.find((b) => b.verified);
            const failing = backups.filter((b) => !b.verified).length;
            if (!backups.length) return null;
            return (
              <p className={`st-note ${good ? "is-ok" : "is-bad"}`}>
                {good
                  ? `Last backup proven restorable. ${fmtDateTime(good.created_at)}.`
                  : "No backup here has been proven restorable. Take one now and check the result."}
                {failing > 0 && ` ${failing} of ${backups.length} could not be verified.`}
              </p>
            );
          })()}

          <div className="toolbar">
            <button onClick={makeBackup} disabled={busy}>{busy ? "Backing up…" : "Back up now"}</button>
            <span className="muted">
              Runs nightly at 23:30 · 20 kept, verified ones first
            </span>
          </div>
          <table>
            <thead>
              <tr>
                <Th>File</Th><Th>Created</Th><Th className="num">Size</Th>
                <Th>Restorable</Th><th className="actions" />
              </tr>
            </thead>
            <tbody>
              {backups.map((b) => (
                <tr key={b.filename}>
                  <td className="mono">{b.filename}</td>
                  <td>{fmtDateTime(b.created_at)}</td>
                  <td className="num">{(b.size_bytes / 1024).toFixed(0)} KB</td>
                  <td>
                    {b.verified ? (
                      <span className="badge ok">Verified</span>
                    ) : (
                      // The reason travels with the verdict. "Failed" on its own
                      // tells an owner they have a problem and nothing about
                      // which problem.
                      <span className="badge danger" title={b.problem}>
                        {b.problem ? b.problem.split(".")[0] : "Not checked"}
                      </span>
                    )}
                  </td>
                  <td className="actions">
                    <BusyButton className="small ghost" onClick={() => recheck(b.filename)}>
                      Check
                    </BusyButton>
                    <IconButton action="download" onClick={() => download(b.filename)} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {tabLoading && backups.length === 0
            ? <TableSkeleton cols={5}
                widths={["26ch", "14ch", "8ch", "9ch", "6ch"]} />
            : backups.length === 0 && <div className="empty">No backups yet. Create one now or wait for tonight's run.</div>}
        </div>
      )}
    </>
  );
}
