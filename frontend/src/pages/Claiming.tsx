/** Claim batching and the fee models that price a claim.
 *
 *  Thirteen endpoints with no screen. Claims were being priced, batched, sent and
 *  settled by code that nobody could reach, which meant the two things a pharmacy
 *  does with claims every week, send this batch, record what came back, had no
 *  home.
 *
 *  Two tabs, because they are different jobs on different days. Batching is the
 *  weekly operational round: what is unbatched, group it by pay office, submit,
 *  and record the settlement when the remittance lands. Fee models are set up
 *  once and revisited when a scheme renegotiates.
 *
 *  Fee models matter more than they look. `apply_mmap` on a model is the switch
 *  that caps what a scheme is charged at the molecule's reference price — the
 *  cap was in pricing.py all along, reading a field nothing populated, and the
 *  price file now populates it. Without this screen the switch stayed off and
 *  the fix stayed half delivered.
 */
import { useCallback, useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorText, fmtDate, money , sentence} from "../api";
import ModalClose from "../components/ModalClose";
import { useConfirm } from "../components/Confirm";
import { useStepUp, CANCELLED } from "../components/StepUp";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { useOptimisticList, rowClass } from "../hooks/useOptimisticList";
import ExportButton from "../components/ExportButton";
import SectionNav from "../components/SectionNav";
import { CLAIMING_TABS } from "../reconTabs";
import Checkbox from "../components/Checkbox";
import Select from "../components/Select";
import BusyButton from "../components/BusyButton";
import { Calculator, PencilSimple, Plus, Stack, X } from "@phosphor-icons/react";
import { EntityLink } from "../components/Filters";
import { TabStrip } from "../components/PageTabs";
import PageHead from "../components/PageHead";
import ReportsPicker from "../components/ReportsPicker";
import Th from "../components/Th";
import Proportions from "../components/Proportions";
import InfoHint from "../components/InfoHint";
import { badgeOf } from "../verdict";
import { fullName } from "../formulation";

/** How much each column of this screen's tables holds.
 *
 *  Four of the five divided themselves into equal columns while the
 *  placeholders in front of them were drawn from the figures below, so the
 *  pay office's name had the same room as its count of claims and the whole
 *  table changed shape as the rows landed. The last entry on two of them is
 *  11rem because `th.actions` is 11rem: a column of buttons measures what its
 *  buttons measure and is not a proportion of anything.
 */
const PAY_OFFICES = ["22ch", "6ch", "10ch", "8ch", "11rem"];
const FORMULARIES = ["22ch", "30ch", "6ch", "11rem"];
const LISTED = ["24ch", "12ch", "10ch", "10ch", "18ch"];
const TIERS = ["10ch", "8ch", "9ch", "8ch", "8ch"];

type Tab = "batches" | "models" | "formularies";

interface Unbatched {
  pay_office_id: number; pay_office: string; code: string;
  claims: number; value: number;
  /** When this funder's claims have to be in by. */
  next_cutoff: string | null;
  days_to_cutoff: number | null;
}
interface Batch {
  id: number; batch_number: string; pay_office_id: number; status: string;
  claim_count: number; total_gross: number; total_discount: number;
  total_levy: number; total_claimed: number; total_settled: number;
  period_from: string | null; period_to: string | null;
}
interface Tier {
  up_to: number | null; percentage: number; fixed_fee: number;
  min_fee: number; max_fee: number | null;
}
interface FeeModel {
  id: number; code: string; name: string; basis: string;
  vat_on_fee: boolean; apply_mmap: boolean; notes: string; active: boolean;
  tiers: Tier[];
}
/** A scheme's list of what it will pay for.
 *
 *  `default_rule` decides what happens to a product with no explicit entry.
 *  The model's own warning: getting this backwards is the difference between
 *  over-claiming and rejecting everything.
 */
interface Formulary {
  id: number; code: string; name: string; default_rule: string;
  active: boolean; notes: string;
}
interface FormularyEntry {
  id: number; formulary_id: number; product_id: number; status: string;
  reference_price: number; max_quantity: number;
  requires_authorisation: boolean; note: string;
  /** The server sends the whole product with each entry. */
  product?: { id: number; name: string; strength: string } | null;
}

const ENTRY_STATUS = [
  { value: "covered", label: "Paid in full",
    hint: "at the scheme's fee model" },
  { value: "reference", label: "Up to a reference price",
    hint: "the patient pays the difference" },
  { value: "authorisation", label: "Only against an authorisation",
    hint: "no number, no payment" },
  { value: "excluded", label: "Not paid at all",
    hint: "the patient carries it" },
];

interface PayOffice {
  id: number; code: string; name: string; submission: string; active: boolean;
}

/** The calendar month just gone, which is what a claiming cycle almost always
 *  means: a memorandum says "claims for August by the 25th of September". */
function lastMonth(): { from: string; to: string } {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const last = new Date(now.getFullYear(), now.getMonth(), 0);
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  return { from: iso(first), to: iso(last) };
}

function lastMonthName(): string {
  const d = new Date();
  d.setMonth(d.getMonth() - 1);
  return d.toLocaleDateString(undefined, { month: "long" });
}

/** A claim period, said the way somebody reads it out.
 *
 *  "10 Aug, 2026 to 17 Aug, 2026" repeats the month and the year to say one
 *  week, and wanted 240px of a table that did not have it. Each part is
 *  dropped from the first date only when the second one carries it anyway, so
 *  a period that really does straddle a month or a year still says so on both
 *  ends.
 */
function periodSaid(from?: string | null, to?: string | null): string {
  if (!from) return "No date";
  const start = fmtDate(from);
  if (!to) return start;
  const end = fmtDate(to);
  const sameYear = from.slice(0, 4) === to.slice(0, 4);
  const sameMonth = sameYear && from.slice(0, 7) === to.slice(0, 7);
  // "10 to 17 Aug, 2026" within a month; "10 Aug to 3 Sept, 2026" across one.
  const head = sameMonth ? start.replace(/\s+\w+,\s*\d{4}$/, "")
    : sameYear ? start.replace(/,\s*\d{4}$/, "")
      : start;
  return `${head} to ${end}`;
}

export default function Claiming() {
  const toast = useToast();
  const confirm = useConfirm();
  // Changing how claims are priced needs the same authority as changing a
  // scheme's terms, and the server decides that — this only answers the prompt.
  const { guarded, prompt } = useStepUp();
  const [params, setParams] = useSearchParams();
  // Read against the list of tabs rather than against two hard-coded names.
  // It used to be `=== "models" ? "models" : "batches"`, so adding a third tab
  // gave you a button that set ?tab=formularies in the URL and a reader that
  // mapped it straight back to Batches: the screen behind it was unreachable.
  const TABS: Tab[] = ["batches", "models", "formularies"];
  const tab = (TABS.find((t) => t === params.get("tab")) ?? "batches") as Tab;
  const setTab = (t: Tab) =>
    setParams(t === "batches" ? {} : { tab: t }, { replace: true });

  const [unbatched, setUnbatched] = useState<Unbatched[] | null>(null);
  // Null until the batch list has answered. An empty array meant the header
  // could say no batch was open before it had asked.
  const [batches, setBatches] = useState<Batch[] | null>(null);
  const [models, setModels] = useState<FeeModel[] | null>(null);
  /* Try a price against a model's bands. A table of tiers is arithmetic
     somebody has to do in their head to know what it charges, and the band a
     price falls into is exactly the thing people read off by one. */
  const [tryBase, setTryBase] = useState<Record<number, string>>({});
  const [quoted, setQuoted] = useState<Record<number, {
    base: number; fee: number; total: number; basis: string } | null>>({});
  const [offices, setOffices] = useState<PayOffice[]>([]);
  const [busy, setBusy] = useState("");
  // Recording a payment is a form, not a browser prompt: the amount needs a
  // default, the reference needs a second field, and window.prompt gives neither
  // — besides blocking the page while it is up.
  const [settling, setSettling] = useState<Batch | null>(null);
  const [paid, setPaid] = useState("");
  const [reference, setReference] = useState("");
  const [openFormulary, setOpenFormulary] = useState<Formulary | null>(null);
  const [newFormulary, setNewFormulary] = useState<
    { code: string; name: string; default_rule: string; notes: string } | null>(null);
  const [addingEntry, setAddingEntry] = useState(false);
  const [entryProductQ, setEntryProductQ] = useState("");
  const [entryHits, setEntryHits] = useState<any[]>([]);
  const [entryForm, setEntryForm] = useState({
    product_id: 0, product_name: "", status: "covered",
    reference_price: "", max_quantity: "", requires_authorisation: false, note: "",
  });

  const load = useCallback(() => {
    api.get<Unbatched[]>("/api/claiming/unbatched").then(setUnbatched)
      .catch((e) => toast.error(errorText(e, "The unbatched claims could not be listed.")));
    /* THREE OF THESE FOUR SAID NOTHING, AND THE FOURTH TOASTS.
     *
     * An empty batch list reads as "everything is sent", which is the
     * congratulatory version of the answer and the wrong one. Said once
     * rather than three times: a page whose loads all fail should not raise
     * three toasts, and which of the three it was does not change what the
     * reader does about it. */
    let quiet = false;
    const sayOnce = (e: unknown) => {
      if (quiet) return;
      quiet = true;
      toast.error(errorText(e, "Some of this screen could not be loaded, so "
            + "what is shown may be short."));
    };
    api.get<Batch[]>("/api/claiming/batches").then(setBatches).catch(sayOnce);
    api.get<FeeModel[]>("/api/claiming/fee-models").then(setModels).catch(sayOnce);
    api.get<PayOffice[]>("/api/claiming/pay-offices").then(setOffices).catch(sayOnce);
  }, [toast]);

  useEffect(load, [load]);

  const formularyList = useOptimisticList<Formulary>({
    load: () => api.get<Formulary[]>("/api/claiming/formularies"),
    key: (f) => f.id,
  });
  const formularies = formularyList.items;

  // The entries of whichever formulary is open. Fetched on demand: a scheme's
  // list runs to thousands of lines and none of it is wanted until somebody
  // asks for that scheme.
  const entryList = useOptimisticList<FormularyEntry>({
    enabled: !!openFormulary,
    load: () => openFormulary
      ? api.get<FormularyEntry[]>(`/api/claiming/formularies/${openFormulary.id}/entries`)
      : Promise.resolve([]),
    key: (e) => e.id,
  });
  const entries = entryList.items;

  useEffect(() => {
    if (openFormulary) entryList.reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [openFormulary]);

  useEffect(() => {
    if (entryProductQ.trim().length < 2) { setEntryHits([]); return; }
    api.get<any>(`/api/products?q=${encodeURIComponent(entryProductQ)}&limit=6`)
      .then((d) => setEntryHits(d.items ?? d ?? []))
      .catch(() => setEntryHits([]));
  }, [entryProductQ]);

  async function createFormulary() {
    if (!newFormulary) return;
    const draft = { ...newFormulary, active: true } as unknown as Formulary;
    setNewFormulary(null);
    const ok = await formularyList.create(
      draft,
      () => api.post<Formulary>("/api/claiming/formularies", draft),
      `${draft.name} added.`);
    // Reopened holding what they typed if the server refuses.
    if (!ok) setNewFormulary(draft as any);
  }

  async function saveEntry() {
    if (!openFormulary || !entryForm.product_id) return;
    const body = {
      product_id: entryForm.product_id,
      status: entryForm.status,
      reference_price: Number(entryForm.reference_price) || 0,
      max_quantity: Number(entryForm.max_quantity) || 0,
      // A reference-priced or excluded line does not need an authorisation;
      // the flag only means anything on a line the scheme will actually pay.
      requires_authorisation: entryForm.status === "authorisation"
        || entryForm.requires_authorisation,
      note: entryForm.note,
    };
    // The product name is already on screen in the picker, so the placeholder
    // row reads properly rather than as a blank line with a moving bar on it.
    const draft = {
      ...body, product_name: entryForm.product_name,
    } as unknown as FormularyEntry;
    const filed = `${entryForm.product_name} filed on ${openFormulary.name}.`;
    const keep = { ...entryForm };

    setAddingEntry(false);
    const ok = await entryList.create(
      draft,
      () => api.post<FormularyEntry>(
        `/api/claiming/formularies/${openFormulary.id}/entries`, body),
      filed);
    if (ok) {
      setEntryForm({ product_id: 0, product_name: "", status: "covered",
                     reference_price: "", max_quantity: "",
                     requires_authorisation: false, note: "" });
      setEntryProductQ("");
    } else {
      // A formulary line is a product, a status, a price and a cap. Losing
      // all four because the price was rejected is the reason people keep
      // the scheme's list in a spreadsheet instead.
      setEntryForm(keep);
      setAddingEntry(true);
    }
  }

  const officeName = (id: number) =>
    offices.find((o) => o.id === id)?.name ?? `#${id}`;

  /** Batch a funder's claims, optionally only those in a period.
   *
   *  The endpoint has always taken a date range and the screen never offered
   *  one, so every batch swept up every unbatched claim regardless of when it
   *  was raised. That is wrong in the one case claiming is actually about: a
   *  funder whose memorandum says "claims for August, in by the 25th" wants
   *  August, and a batch carrying three days of September in it is one they
   *  can reject whole.
   */
  async function makeBatch(row: Unbatched, period?: { from: string; to: string }) {
    const ok = await confirm({
      title: `Batch ${row.claims} claim(s) for ${row.pay_office}?`,
      body: period
        ? `Claims raised between ${period.from} and ${period.to} will be grouped `
          + `into one batch ready to send. Anything outside those dates is left `
          + `for the next batch.`
        : `${money(row.value)} of claims will be grouped into one batch ready to `
          + `send. Claims already in a batch are not touched.`,
      confirmLabel: "Create the batch",
    });
    if (!ok) return;
    setBusy(`batch-${row.pay_office_id}`);
    try {
      const made = await api.post<Batch>("/api/claiming/batches",
        { pay_office_id: row.pay_office_id,
          ...(period ? { date_from: period.from, date_to: period.to } : {}) });
      toast.ok(`Batch ${made.batch_number}, ${made.claim_count} claim(s)`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /** Batch every funder that has claims waiting, in one go.
   *
   *  THE WEEKLY ROUND, WHICH IS WHAT THIS PAGE IS FOR.
   *
   *  Batching is per funder because a batch belongs to one funder, and that is
   *  right. But a pharmacy does not batch one funder on a Monday: it batches
   *  the eleven that have claims waiting, and doing that meant eleven presses
   *  and eleven confirmations, each restating what the row already said. The
   *  one that gets skipped is the small funder at the bottom, whose claims then
   *  miss a cut-off nobody was watching.
   *
   *  One confirmation, stating the whole of it. Sent one at a time because the
   *  endpoint takes one funder, and counted, so a funder that refuses is named
   *  rather than folded into a cheerful total.
   */
  async function batchEverything() {
    const waiting = unbatched ?? [];
    if (!waiting.length) return;
    const claims = waiting.reduce((n, r) => n + r.claims, 0);
    const value = waiting.reduce((n, r) => n + r.value, 0);
    const ok = await confirm({
      title: `Batch ${claims} claim${claims === 1 ? "" : "s"} across `
           + `${waiting.length} funder${waiting.length === 1 ? "" : "s"}?`,
      body: `${money(value)} is grouped into ${waiting.length} `
          + `batch${waiting.length === 1 ? "" : "es"}, one for each funder, ready `
          + `to send. Nothing is sent yet, and claims already in a batch are not `
          + `touched.`,
      confirmLabel: `Make ${waiting.length} batch${waiting.length === 1 ? "" : "es"}`,
    });
    if (!ok) return;
    setBusy("batch-all");
    let made = 0;
    const refused: string[] = [];
    for (const row of waiting) {
      try {
        await api.post<Batch>("/api/claiming/batches",
                              { pay_office_id: row.pay_office_id });
        made += 1;
      } catch {
        refused.push(row.pay_office);
      }
    }
    setBusy("");
    if (refused.length) {
      toast.warn(`${made} batched. ${refused.length} would not: `
                 + refused.slice(0, 3).join(", ")
                 + (refused.length > 3 ? ` and ${refused.length - 3} more.` : "."));
    } else {
      toast.ok(`${made} batch${made === 1 ? "" : "es"} made, ready to send.`);
    }
    load();
  }

  async function submit(batch: Batch) {
    const ok = await confirm({
      title: `Send batch ${batch.batch_number}?`,
      body: `${batch.claim_count} claim(s) worth ${money(batch.total_claimed)} go to `
          + `${officeName(batch.pay_office_id)}. What comes back is recorded against `
          + `this batch.`,
      confirmLabel: "Send the batch",
    });
    if (!ok) return;
    setBusy(`send-${batch.id}`);
    try {
      await api.post(`/api/claiming/batches/${batch.id}/submit`, {});
      toast.ok(`Batch ${batch.batch_number} sent.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  async function settle(e: React.FormEvent) {
    e.preventDefault();
    if (!settling) return;
    // The amount is asked for rather than assumed to be the claimed total,
    // because a scheme paying exactly what was claimed is the exception. A
    // settlement recorded as the claimed figure hides every short payment.
    const amount = Number(paid);
    if (!Number.isFinite(amount) || amount < 0) {
      toast.error("Enter the amount that was paid, as a number.");
      return;
    }
    setBusy(`settle-${settling.id}`);
    try {
      await api.post(`/api/claiming/batches/${settling.id}/settle`,
        { amount, reference: reference.trim() });
      const short = settling.total_claimed - amount;
      toast.ok(short > 0.005
        ? `Settled. ${money(short)} short of what was claimed.`
        : "Settled in full.");
      setSettling(null);
      load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy("");
    }
  }

  /** What this model charges on a given base price.
   *
   *  The endpoint calls it a sanity check on the bands, which is exactly right:
   *  a five-tier table is arithmetic nobody does correctly in their head, and
   *  the band a price falls into is the thing people read off by one. It had
   *  been there since fee models were, and nothing asked it anything.
   */
  async function quoteFee(model: FeeModel) {
    const base = Number(tryBase[model.id]);
    if (!(base > 0)) return;
    try {
      const r = await api.get<{ base: number; fee: number; total: number; basis: string }>(
        `/api/claiming/fee-models/${model.id}/quote?base=${base}`);
      setQuoted((q) => ({ ...q, [model.id]: r }));
    } catch (e) {
      // A quote is arithmetic against the fee model. It writes nothing, and
      // nothing about it could ever have been saved.
      toast.error(errorText(e, "That could not be priced."));
    }
  }

  async function toggleMmap(model: FeeModel) {
    const turningOn = !model.apply_mmap;
    const ok = await confirm({
      title: turningOn
        ? `Cap ${model.name} at the reference price?`
        : `Stop capping ${model.name}?`,
      body: turningOn
        ? "Claims priced on this model will be capped at each medicine's MMAP "
          + "reference price where one is published. Products with no reference "
          + "price are unaffected."
        : "Claims priced on this model will no longer be capped, so they may be "
          + "charged above the published reference price.",
      confirmLabel: turningOn ? "Apply the cap" : "Remove the cap",
    });
    if (!ok) return;
    setBusy(`mmap-${model.id}`);
    try {
      // PATCH, not POST. POST creates and refuses a duplicate code, so sending
      // the model back to it returned 400, which is how it turned out that
      // nothing could change a fee model at all.
      const res = await guarded(
        "scheme.edit",
        (token) => api.patch(`/api/claiming/fee-models/${model.id}`,
          { apply_mmap: turningOn }, token),
        model.code,
      );
      if (res === CANCELLED) return;
      toast.ok(turningOn ? "Reference-price cap applied." : "Reference-price cap removed.");
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  const open = (batches ?? []).filter((b) => b.status !== "settled");

  return (
    <>
      {prompt}
      <PageHead
        title="Claiming"
        hint="Group claims into batches, send them, record what came back, and set how a claim is priced"
        count={<Figure ready={!!batches} w="14ch">
          {batches && (open.length
            ? `${open.length} batch${open.length === 1 ? "" : "es"} open`
            : "No batch open")}
        </Figure>}
        // A pharmacy reconciles what a funder paid against what was claimed in
        // Excel, whatever the software offers.
        take={<ExportButton dataset="claims" />}
        reports={
          <ReportsPicker module="Claims" first={[
            "claims_outstanding", "claim_rejections",
            "remittance_reconciliation", "claims_by_scheme"
          ]} />
        }
        // The whole week's batching, rather than eleven presses in which the
        // small funder at the bottom is the one that gets missed.
        primary={unbatched && unbatched.length > 0 ? (
          <BusyButton className="btn primary" onClick={batchEverything}
                      busyLabel="Batching…">
            <Stack size={14} weight="bold" /> Batch all{" "}
            {unbatched.reduce((n, r) => n + r.claims, 0)} waiting
          </BusyButton>
        ) : undefined}
      />

      {/* The family this page belongs to. It used to sit in the
          page's action slot beside a primary button, and on Authorisations
          beside a search box as well, so three different kinds of control
          shared one corner and wrapped the header to 176px against 76 on an
          ordinary page. Navigation is not an action. */}
      <SectionNav tabs={CLAIMING_TABS} end="/claiming" />

      <TabStrip>
        <button className={tab === "batches" ? "active" : ""} onClick={() => setTab("batches")}>
          Batches{open.length ? ` (${open.length} open)` : ""}
        </button>
        <button className={tab === "models" ? "active" : ""} onClick={() => setTab("models")}>
          Fee models
        </button>
        <button className={tab === "formularies" ? "active" : ""}
                onClick={() => setTab("formularies")}>
          Formularies{formularies.length ? ` (${formularies.length})` : ""}
        </button>
      </TabStrip>

      {tab === "batches" && (
        <>
          <div className="card">
            <h3>Waiting to be batched</h3>
            {!unbatched ? <TableSkeleton cols={PAY_OFFICES.length}
                                         headers={["Pay office", "Claims",
                                                   "Value", "In by", ""]}
                                         widths={PAY_OFFICES} />
              : unbatched.length === 0 ? (
                <p className="st-note is-ok">
                  Every claim is in a batch. Nothing is sitting unsent.
                </p>
              ) : (
                <table>
                  <Proportions widths={PAY_OFFICES} />
                  <thead>
                    <tr>
                      <Th className="col-name">Pay office</Th><Th className="num">Claims</Th>
                      <Th className="num">Value</Th><Th>In by</Th>
                      <th className="actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {/* Soonest deadline first. A funder with no agreed date
                        sits at the bottom rather than at the top, because an
                        unknown deadline is not an urgent one. */}
                    {[...unbatched].sort((a, b) =>
                      (a.days_to_cutoff ?? 9999) - (b.days_to_cutoff ?? 9999)
                    ).map((row) => (
                      <tr key={row.pay_office_id}>
                        <td>
                          {/* The office opens. This screen is organised by
                              them and they were the only thing on it that
                              led nowhere. */}
                          <b>
                            <EntityLink kind="pay_office" id={row.pay_office_id}>
                              {row.pay_office}
                            </EntityLink>
                          </b>
                          <div className="muted mono">{row.code}</div>
                        </td>
                        <td className="num">{row.claims}</td>
                        <td className="num">{money(row.value)}</td>
                        {/* THE DEADLINE, WHERE THE BATCHING HAPPENS.
                            The claiming calendar has always known this and
                            says a missed cut-off "waits a whole cycle"; it
                            cannot batch. This screen batches and had no idea
                            a deadline existed, so the order of work was
                            whatever order the funders came back in. */}
                        <td>
                          {row.next_cutoff ? (
                            <>
                              {fmtDate(row.next_cutoff)}
                              {/* `{" "}` AND IT HAS TO BE WRITTEN.
                                  JSX drops the whitespace between an
                                  expression and the element after it, so the
                                  date and the chip rendered as "30 Nov,
                                  2026tomorrow". CSS cannot fix this one: the
                                  chip is the only ELEMENT in the cell, so
                                  `:not(:first-child)` does not match it and
                                  there is no selector for "follows a text
                                  node". The containers that could be fixed in
                                  the stylesheet have been; this is the one
                                  that has to be said here. */}
                              {" "}
                              {row.days_to_cutoff !== null
                                && row.days_to_cutoff <= 3 && (
                                <span className="badge warn">
                                  {row.days_to_cutoff === 0 ? "today"
                                    : row.days_to_cutoff === 1 ? "tomorrow"
                                      : `${row.days_to_cutoff} days`}
                                </span>
                              )}
                            </>
                          ) : (
                            <Link to="/claiming-calendar" className="muted">
                              No agreed date
                            </Link>
                          )}
                        </td>
                        <td className="num">
                          <button
                            className="small"
                            disabled={busy === `batch-${row.pay_office_id}`}
                            onClick={() => makeBatch(row)}
                          >
                            {busy === `batch-${row.pay_office_id}` ? "Creating…" : "Everything"}
                          </button>{" "}
                          {/* A funder whose memorandum says "August, in by the
                              25th" wants August. Batching the lot sweeps in
                              whatever was raised since, which is a batch they
                              can reject whole. */}
                          <button
                            className="small secondary"
                            disabled={busy === `batch-${row.pay_office_id}`}
                            onClick={() => makeBatch(row, lastMonth())}
                          >
                            {lastMonthName()}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
          </div>

          <div className="card">
            <h3>Batches</h3>
            <div className="cu-scroll">
              <table className="dt">
                <thead>
                  <tr>
                    <Th className="mono col-code">Batch</Th><Th className="cl-office">Pay office</Th><Th className="cl-period">Period</Th><Th className="col-code">Status</Th>
                    <Th className="num col-count">Claims</Th>
                    <Th className="num col-money">Claimed</Th>
                    {/* No Short column. It is what a settled batch was paid
                        less than it claimed, so it is empty on every batch that
                        is still open or still out, which on a real screen is
                        most of them: 120px of "none" beside the figure it is
                        derived from. It rides under the settled figure, where
                        the comparison is. */}
                    <Th className="num col-money">Settled</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {(batches ?? []).map((b) => {
                    const short = round2(b.total_claimed - b.total_settled);
                    return (
                      <tr key={b.id}>
                        {/* The batch opens. A batch that came back short is a
                            figure nobody can act on until they can see which
                            claims were cut, and the endpoint behind that page
                            had been written since claiming was. */}
                        <td className="mono" title={b.batch_number}>
                          <EntityLink kind="claim_batch" id={b.id}>
                            {b.batch_number}
                          </EntityLink>
                        </td>
                        <td title={officeName(b.pay_office_id)}>
                          <span className="clip">
                            <EntityLink kind="pay_office" id={b.pay_office_id}>
                              {officeName(b.pay_office_id)}
                            </EntityLink>
                          </span>
                        </td>
                        {/* "10 Aug, 2026 to 17 Aug, 2026" says the year twice
                            and wanted 240px for it. A claim period does not
                            straddle a new year often, and when it does the
                            year comes back on both ends. */}
                        <td className="muted">{periodSaid(b.period_from, b.period_to)}</td>
                        <td><span className={`badge ${badgeOf(b.status)}`}>{sentence(b.status)}</span></td>
                        <td className="num">{b.claim_count}</td>
                        <td className="num">{money(b.total_claimed)}</td>
                        {/* Only on a settled batch. A short figure on a batch
                            that has not been paid yet is not short, it is
                            unpaid. */}
                        <td className="num">
                          {money(b.total_settled)}
                          {b.status === "settled" && short > 0.005 && (
                            <div className="muted small cu-diff">
                              {money(short)} short
                            </div>
                          )}
                        </td>
                        <td className="num">
                          {b.status === "open" && (
                            <button className="small" disabled={busy === `send-${b.id}`}
                              onClick={() => submit(b)}>
                              {busy === `send-${b.id}` ? "Sending…" : "Send"}
                            </button>
                          )}
                          {b.status === "submitted" && (
                            <button className="small"
                              onClick={() => {
                                setSettling(b);
                                setPaid(String(b.total_claimed));
                                setReference("");
                              }}>
                              Record payment
                            </button>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}

      {settling && (
        <div className="modal-backdrop" onClick={() => setSettling(null)}>
          <form className="modal" onClick={(ev) => ev.stopPropagation()} onSubmit={settle}>
            <ModalClose onClose={() => setSettling(null)} />
            <h2>Record payment for {settling.batch_number}</h2>
            <p className="muted">
              {officeName(settling.pay_office_id)} was claimed{" "}
              {money(settling.total_claimed)} for {settling.claim_count} claim(s).
              Enter what actually arrived. A scheme paying exactly what was
              claimed is the exception, and a settlement typed as the claimed
              figure hides every short payment.
            </p>
            <label>
              Amount received
              <input
                type="number" step="0.01" min="0" value={paid} autoFocus
                onChange={(ev) => setPaid(ev.target.value)}
              />
            </label>
            <label>
              Payment reference <span className="muted">(optional)</span>
              <input value={reference} onChange={(ev) => setReference(ev.target.value)} />
            </label>
            {Number(paid) < settling.total_claimed - 0.005 && (
              <p className="alert warn">
                {money(settling.total_claimed - Number(paid || 0))} short of what was
                claimed. The shortfall stays against the batch.
              </p>
            )}
            <div className="modal-actions">
              <button type="submit" className="btn primary" disabled={busy.startsWith("settle")}>
                {busy.startsWith("settle") ? "Saving…" : "Record it"}
              </button>
            </div>
          </form>
        </div>
      )}

      {/* What each scheme will pay for.
          Full CRUD on the server since it was written, and no screen: the
          coverage check on the dispensing page has been answering from
          formularies nobody could see, let alone maintain. */}
      {tab === "formularies" && (
        <>
          <div className="card">
            <div className="card-head">
              <h3>Formularies</h3>
              <button className="btn secondary" onClick={() => setNewFormulary(
                { code: "", name: "", default_rule: "covered", notes: "" })}><Plus size={14} weight="bold" /> 
                New formulary
              </button>
            </div>
            {formularyList.loading && formularies.length === 0 ? (
              <TableSkeleton cols={FORMULARIES.length}
                             headers={["Formulary", "What it does by default",
                                       "Listed", ""]}
                             widths={FORMULARIES} />
            ) : formularies.length === 0 ? (
              <div className="empty">
                <b>No scheme has a formulary on file.</b>
                <p>
                  Without one, every claim is priced as though the scheme pays
                  for everything. The rejections arrive weeks later, one at a
                  time, and by then the medicine has gone out.
                </p>
              </div>
            ) : (
              <table className="dt dt-wide">
                <Proportions widths={FORMULARIES} />
                <thead>
                  <tr>
                    <Th>Formulary</Th><Th>What it does by default</Th>
                    <Th className="num">Listed</Th><th className="actions" />
                  </tr>
                </thead>
                <tbody>
                  {formularies.map((f) => (
                    <tr key={f.id}
                        className={`${f.active ? "" : "row-flag"} ${rowClass(formularyList.stateOf(f))}`.trim()}>
                      <td>
                        <b>{f.name}</b>
                        <div className="muted small mono">
                          {f.code}{f.active ? "" : " · not in use"}
                        </div>
                      </td>
                      <td className="wrap">
                        {/* Spelled out rather than shown as the stored word.
                            "covered" and "excluded" read as a property of the
                            formulary; what they actually decide is the fate of
                            every product nobody has listed. */}
                        {f.default_rule === "covered"
                          ? <>Open. Pays for anything not explicitly excluded</>
                          : <>Closed. Pays only for what is listed below</>}
                        {f.notes && <div className="muted small">{f.notes}</div>}
                      </td>
                      <td className="num">
                        {openFormulary?.id === f.id ? entries.length
                          : <span className="muted">None</span>}
                      </td>
                      <td className="actions">
                        <button className="btn small secondary"
                                onClick={() => setOpenFormulary(
                                  openFormulary?.id === f.id ? null : f)}>
                          {openFormulary?.id === f.id ? "Close" : "Open"}
                        </button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>

          {openFormulary && (
            <div className="card">
              <div className="card-head">
                <h3>{openFormulary.name}</h3>
                <button className="btn secondary" onClick={() => setAddingEntry(true)}>
                  List a product
                </button>
              </div>
              <p className="muted">
                {openFormulary.default_rule === "covered"
                  ? "This formulary is open, so anything not listed here is paid for. List the exceptions."
                  : "This formulary is closed, so anything not listed here is refused. List what the scheme pays for."}
              </p>
              {entryList.loading && entries.length === 0 ? (
                <TableSkeleton cols={LISTED.length}
                               headers={["Product", "Standing",
                                         "Reference price",
                                         "Max per dispensing", "Note"]}
                               widths={LISTED} />
              ) : entries.length === 0 ? (
                <div className="empty">
                  Nothing is listed.{" "}
                  {openFormulary.default_rule === "covered"
                    ? "Every product is being claimed as covered."
                    : "Every claim against this scheme will be refused."}
                </div>
              ) : (
                <table className="dt dt-wide">
                  <Proportions widths={LISTED} />
                  <thead>
                    <tr>
                      <Th>Product</Th><Th>Standing</Th>
                      <Th className="num">Reference price</Th>
                      <Th className="num">Max per dispensing</Th><Th>Note</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {entries.map((e) => (
                      <tr key={e.id} className={rowClass(entryList.stateOf(e)) || undefined}>
                        <td>
                          <EntityLink kind="product" id={e.product_id}>
                            {/* The server sends the product with the entry.
                                Showing the id instead would make a formulary
                                a list of numbers to look up one at a time. */}
                            <b>{e.product?.name ?? `#${e.product_id}`}</b>
                            {e.product?.strength ? ` ${e.product.strength}` : ""}
                          </EntityLink>
                        </td>
                        <td>
                          {ENTRY_STATUS.find((x) => x.value === e.status)?.label
                            ?? e.status}
                          {e.requires_authorisation && (
                            <div className="muted small">needs an authorisation number</div>
                          )}
                        </td>
                        <td className="num">
                          {e.reference_price
                            ? money(e.reference_price)
                            : <span className="muted">None</span>}
                        </td>
                        <td className="num">
                          {e.max_quantity || <span className="muted">No limit</span>}
                        </td>
                        <td className="small wrap">{e.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          )}
        </>
      )}

      {newFormulary && (
        <div className="modal-backdrop" onClick={() => setNewFormulary(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <ModalClose onClose={() => setNewFormulary(null)} />
            <h2>New formulary</h2>
            <div className="form-row">
              <div className="field">
                <label>Name</label>
                <input value={newFormulary.name} autoFocus
                       onChange={(e) => setNewFormulary({ ...newFormulary, name: e.target.value })}
                       placeholder="e.g. CIMAS Private Hospital Plan" />
              </div>
              <div className="field">
                <label>Code</label>
                <input value={newFormulary.code}
                       onChange={(e) => setNewFormulary({ ...newFormulary, code: e.target.value.toUpperCase() })}
                       placeholder="as the scheme writes it" />
              </div>
            </div>
            <div className="field">
              <label>What happens to a product nobody has listed</label>
              <Select
                value={newFormulary.default_rule}
                onChange={(v) => setNewFormulary({ ...newFormulary, default_rule: v })}
                options={[
                  { value: "covered", label: "Open. Pay unless told otherwise" },
                  { value: "excluded", label: "Closed. Pay only what is listed" },
                ]}
              />
              {/* The model's own warning, put where the choice is made rather
                  than left in the source. */}
              <span className="field-hint">
                Getting this backwards is the difference between over-claiming
                and rejecting everything.
              </span>
            </div>
            <div className="field">
              <label>Notes</label>
              <input value={newFormulary.notes}
                     onChange={(e) => setNewFormulary({ ...newFormulary, notes: e.target.value })}
                     placeholder="optional" />
            </div>
            <div className="modal-actions">
              <BusyButton
                disabled={newFormulary.name.trim().length < 2 || !newFormulary.code.trim()}
                onClick={createFormulary}>
                Create it
              </BusyButton>
            </div>
          </div>
        </div>
      )}

      {addingEntry && openFormulary && (
        <div className="modal-backdrop" onClick={() => setAddingEntry(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
          <ModalClose onClose={() => setAddingEntry(false)} />
            <h2>List a product on {openFormulary.name}</h2>
            <div className="field">
              <label>Which product</label>
              {entryForm.product_id ? (
                <div className="product-pick">
                  <span>{entryForm.product_name}</span>
                  <button type="button" className="btn ghost small"
                          onClick={() => setEntryForm({ ...entryForm, product_id: 0, product_name: "" })}><PencilSimple size={14} weight="bold" /> 
                    Change
                  </button>
                </div>
              ) : (
                <>
                  <input type="search" autoFocus value={entryProductQ}
                         onChange={(e) => setEntryProductQ(e.target.value)}
                         placeholder="Search the catalogue…" />
                  {entryHits.map((pr: any) => (
                    <div key={pr.id} className="product-pick"
                         onClick={() => {
                           setEntryForm({ ...entryForm, product_id: pr.id,
                                          product_name: fullName(pr) });
                           setEntryProductQ("");
                         }}>
                      <span>{pr.name} {pr.strength}</span>
                    </div>
                  ))}
                </>
              )}
            </div>
            <div className="field">
              <label>What the scheme does with it</label>
              <Select value={entryForm.status}
                      onChange={(v) => setEntryForm({ ...entryForm, status: v })}
                      options={ENTRY_STATUS} />
            </div>
            {entryForm.status === "reference" && (
              <div className="field">
                <label>Reference price</label>
                <input type="number" step="0.01" min="0"
                       value={entryForm.reference_price}
                       onChange={(e) => setEntryForm({ ...entryForm, reference_price: e.target.value })} />
                <span className="field-hint">
                  The scheme pays up to this; the patient pays whatever the
                  product costs above it.
                </span>
              </div>
            )}
            <div className="field">
              <label>Most it will pay for in one dispensing</label>
              <input type="number" min="0" value={entryForm.max_quantity}
                     onChange={(e) => setEntryForm({ ...entryForm, max_quantity: e.target.value })}
                     placeholder="leave empty for no limit" />
            </div>
            <div className="field">
              <label>Note</label>
              <input value={entryForm.note}
                     onChange={(e) => setEntryForm({ ...entryForm, note: e.target.value })}
                     placeholder="e.g. chronic only, per the March memorandum" />
            </div>
            <div className="modal-actions">
              <BusyButton disabled={!entryForm.product_id} onClick={saveEntry}>
                File it
              </BusyButton>
            </div>
          </div>
        </div>
      )}

      {tab === "models" && (
        <div className="card">
          <h3>Fee models
            <InfoHint>
              How a claim is priced: what the fee is based on, the bands that
              apply, and whether the charge is capped at the published
              reference price.
            </InfoHint>
          </h3>
          {!models ? (
            <TableSkeleton cols={TIERS.length}
                           headers={["Up to", "Percentage", "Fixed fee",
                                     "Minimum", "Maximum"]}
                           widths={TIERS} />
          ) : models.map((m) => (
            <div className="fm-model" key={m.id}>
              <div className="fm-head">
                <div>
                  <span className="fm-name">{m.name}</span>
                  <span className="muted mono"> {m.code}</span>
                  {!m.active && <span className="badge muted">Inactive</span>}
                </div>
                <div className="fm-flags">
                  <span className="badge muted">basis: {m.basis}</span>
                  <span className="badge muted">
                    {m.vat_on_fee ? "VAT on fee" : "no VAT on fee"}
                  </span>
                </div>
              </div>

              {m.notes && <p className="muted small">{m.notes}</p>}

              <table className="fm-tiers">
                <Proportions widths={TIERS} />
                <thead>
                  <tr>
                    <Th>Up to</Th><Th className="num">Percentage</Th>
                    <Th className="num">Fixed fee</Th><Th className="num">Minimum</Th>
                    <Th className="num">Maximum</Th>
                  </tr>
                </thead>
                <tbody>
                  {m.tiers.map((t, i) => (
                    <tr key={i}>
                      <td>{t.up_to === null ? "and above" : money(t.up_to)}</td>
                      <td className="num">{t.percentage}%</td>
                      <td className="num">{money(t.fixed_fee)}</td>
                      <td className="num">{money(t.min_fee)}</td>
                      {/* No ceiling is a real term, not a missing figure: the band's
                          percentage runs all the way up. */}
                      <td className="num">
                        {t.max_fee === null
                          ? <span className="muted">No cap</span> : money(t.max_fee)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>

              {/* Try a price against the bands above. */}
              <div className="fm-try">
                <label className="muted small" htmlFor={`try-${m.id}`}>
                  What would it charge on
                </label>
                <input
                  id={`try-${m.id}`} type="number" min="0" step="0.01"
                  className="tender-amount"
                  value={tryBase[m.id] ?? ""}
                  onChange={(e) => setTryBase((t) => ({ ...t, [m.id]: e.target.value }))}
                  onKeyDown={(e) => { if (e.key === "Enter") quoteFee(m); }}
                  placeholder="40.00"
                />
                <button className="btn small secondary" onClick={() => quoteFee(m)}
                        disabled={!(Number(tryBase[m.id]) > 0)}><Calculator size={14} weight="bold" /> 
                  Work it out
                </button>
                {quoted[m.id] && (
                  <span className="fm-quote">
                    fee <b>{money(quoted[m.id]!.fee)}</b>
                    {" · "}total <b>{money(quoted[m.id]!.total)}</b>
                    <span className="muted"> on {quoted[m.id]!.basis}</span>
                  </span>
                )}
              </div>

              <div className="check-row fm-mmap">
                <Checkbox
                  id={`mmap-${m.id}`} checked={m.apply_mmap}
                  disabled={busy === `mmap-${m.id}`}
                  onChange={() => toggleMmap(m)}
                />
                <label htmlFor={`mmap-${m.id}`}>
                  Cap at the reference price (MMAP)
                  <span className="muted">
                    {": "}charges no more than the molecule's published reference
                    price, where one has been loaded.
                  </span>
                </label>
              </div>
            </div>
          ))}
        </div>
      )}
    </>
  );
}

function round2(n: number) {
  return Math.round(n * 100) / 100;
}

