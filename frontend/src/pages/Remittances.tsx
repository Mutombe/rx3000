/** Remittance advices: what a scheme actually paid, and what it did not.
 *
 *  Eight endpoints and no screen, including both importers, so the 132 advices
 *  in the database are there because they were seeded, not because anybody could
 *  load one.
 *
 *  The screen is built around the shortfall rather than the payment, because the
 *  payment needs no attention. A scheme paying a claim in full is the end of the
 *  matter; a scheme paying $1,008 against $1,400 leaves $392 that belongs to
 *  somebody, and until it is billed to the patient or written off it is money
 *  sitting in the air. That list is the first thing on the page and it carries a
 *  running total.
 *
 *  Writing off is deliberately as easy to reach as billing the patient, and
 *  neither is the default. A pharmacy that bills every shortfall to patients
 *  loses them; one that writes every shortfall off funds the scheme's shortfall
 *  out of its own margin. It is a judgement each time, and the reason the scheme
 *  gave is shown next to the buttons so it can be made.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, errorText, fmtDate, money, prefetchRoute } from "../api";
import { inCurrency } from "../money";
import { useConfirm } from "../components/Confirm";
import RowLink from "../components/RowLink";
import { TableSkeleton } from "../components/Skeleton";
import Pagination, { Paged } from "../components/Pagination";
import { useDebounced } from "../hooks/useDebounced";
import { useToast } from "../components/Toast";

import { EntityLink } from "../components/Filters";
import { CloudArrowDown, FilePdf, Paperclip, Prohibit, UserCircle }
  from "@phosphor-icons/react";
import BusyButton from "../components/BusyButton";
import { TabStrip } from "../components/PageTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import BulkAction from "../components/BulkAction";
import InfoHint from "../components/InfoHint";
import DateField from "../components/DateField";
import Select from "../components/Select";
import { useJitAdd } from "../hooks/useJitAdd";
type Tab = "outstanding" | "advices" | "import";

interface Line {
  id: number; remittance_id: number; remittance_number: string; funder_id: string;
  claim_id: number | null;
  claim_reference: string; member_name: string; service_date: string | null;
  amount_claimed: number; amount_paid: number; variance: number;
  /** The money this line is in, off the advice that carries it. Without it
   *  the three figures above can only be drawn in the base currency. */
  currency?: string;
  reason_code: string; reason: string; status: string;
  written_off: boolean; patient_billed: boolean; resolution_note: string;
}
/** The open shortfalls, a page at a time.
 *
 *  `outstanding_count` and `outstanding_total` are over every open line, not over
 *  this page — they are what the pharmacy is owed, and the pager must never be
 *  able to change them. They are named apart from the envelope's own `total`
 *  (which counts rows) because the two were briefly the same key, and a money
 *  value answering "how many rows" is a wrong number that looks right. */
interface Outstanding extends Paged<Line> {
  outstanding_count: number;
  outstanding_total: number;
  /** The same money, split by which money it is. A ZiG advice and a USD
   *  advice are open at once and run about 35:1; their sum is a figure in
   *  no currency at all. */
  outstanding_by_currency?: { currency: string; lines: number; total: number }[];
  showing: number;
  lines: Line[];
}
interface Advice {
  id: number; remittance_number: string; funder_id: string;
  payment_date: string | null; payment_reference: string; currency_code: string;
  status: string; line_count: number; total_claimed: number; total_paid: number;
  shortfall: number; outstanding: number; unmatched: number;
  counts: Record<string, number>;
}
interface Reason { reason_code: string; meaning: string }

export default function Remittances() {
  const toast = useToast();
  const confirm = useConfirm();
  const [params, setParams] = useSearchParams();
  const tab = ((["outstanding", "advices", "import"] as Tab[])
    .find((t) => t === params.get("tab")) ?? "outstanding") as Tab;
  const setTab = (t: Tab) =>
    setParams(t === "outstanding" ? {} : { tab: t }, { replace: true });

  const [open, setOpen] = useState<Outstanding | null>(null);
  const [openPage, setOpenPage] = useState(1);
  const [advices, setAdvices] = useState<Advice[]>([]);
  const [adviceMeta, setAdviceMeta] = useState<Paged<Advice> | null>(null);
  const [advicePage, setAdvicePage] = useState(1);
  const [adviceSearch, setAdviceSearch] = useState("");
  const settledSearch = useDebounced(adviceSearch);
  const [reasons, setReasons] = useState<Reason[]>([]);

  /** Ask each funder's switch for what it has published.
   *
   *  Every funder is tried rather than made a choice: a pharmacy does not know
   *  which scheme paid this morning, and picking one from a list is the step
   *  that stops anybody doing it at all. Funders with no live connection
   *  simply return nothing.
   */
  async function fetchFromSwitch() {
    const offices = await api.get<any[]>("/api/claiming/pay-offices").catch(() => []);
    if (!offices.length) {
      toast.warn("No pay offices on file to ask.");
      return;
    }
    let imported = 0;
    const refused: string[] = [];
    for (const office of offices) {
      try {
        const r = await api.post<any>(
          `/api/remittances/fetch?funder_id=${encodeURIComponent(office.code || office.id)}`, {});
        imported += (r.imported?.length ?? 0);
      } catch (e) {
        // A funder that is not connected is not a failure worth a toast each;
        // they are counted and named once at the end.
        refused.push(office.name ?? office.code);
      }
    }
    if (imported) {
      toast.ok(`${imported} advice${imported === 1 ? "" : "s"} pulled in.`);
      load();
    } else {
      toast.warn(refused.length
        ? `Nothing new. ${refused.length} of ${offices.length} funders are not connected to the switch.`
        : "Nothing new to pull.");
    }
  }
  const [busy, setBusy] = useState("");

  // import
  const [funder, setFunder] = useState("");
  /** WHAT THE ADVICE IS PAYING IN, because the document often will not say.
   *
   *  A CIMAS statement prints no currency anywhere on either page - no
   *  symbol, no code, not even on the payment line. `era` refuses to settle
   *  a claim across a currency nobody has stated, and it is right to: a
   *  funder echoes our own figure back in their money, so the figures agree
   *  and only the currencies can tell you that USD 45 came back as ZiG 45.
   *
   *  Proved end to end on a real statement: every matched line landed
   *  `wrong_money` and not one claim was settled, because there was nowhere
   *  to say. Blank still means unstated and still refuses to settle; this is
   *  for the person holding the document and the bank deposit. */
  const [currency, setCurrency] = useState("");
  const [number, setNumber] = useState("");
  const [payRef, setPayRef] = useState("");
  const [payDate, setPayDate] = useState("");
  const [content, setContent] = useState("");
  /** THE FILE THE FUNDER ACTUALLY SENT.
   *
   *  Reported: "there is no field for importing the remittance file sent by
   *  the medical aids." There was not - this screen asked for the advice as
   *  PASTED TEXT in a comma-separated shape nobody receives. Both importers
   *  that take a real document, `/advice/pdf` and `/advice/excel`, had been
   *  written and had no screen at all, so a pharmacy holding the PDF CIMAS
   *  emailed them could only retype it.
   *
   *  The extension decides where it goes, because the person holding the
   *  file should not have to know which of three importers theirs is. */
  const [file, setFile] = useState<File | null>(null);
  const [aids, setAids] = useState<{ id: number; name: string;
                                     scheme_code?: string }[]>([]);

  const load = useCallback(() => {
    api.get<Outstanding>(`/api/remittances/outstanding?page=${openPage}&per_page=25`)
      .then((res) => {
        setOpen(res);
        // A page that no longer exists (the last shortfall on it was just
        // settled) must not leave the table empty with no way back.
        if (res.page !== openPage) setOpenPage(res.page);
      })
      .catch((e) => toast.error(errorText(e, "The outstanding shortfalls could not be listed.")));
    api.get<Paged<Advice>>(
      `/api/remittances/paged?page=${advicePage}&per_page=25`
      + `&q=${encodeURIComponent(settledSearch)}`)
      .then((res) => {
        setAdvices(res.items);
        setAdviceMeta(res);
        if (res.page !== advicePage) setAdvicePage(res.page);
      })
      .catch(() => undefined);
    api.get<Reason[]>("/api/remittances/reasons/vocabulary").then(setReasons).catch(() => undefined);
  }, [toast, advicePage, settledSearch, openPage]);

  useEffect(load, [load]);

  // Narrowing the set sends you back to the first page of it.
  const firstSearch = useRef(true);
  useEffect(() => {
    if (firstSearch.current) { firstSearch.current = false; return; }
    setAdvicePage(1);
  }, [settledSearch]);

  async function resolve(line: Line, action: "bill_patient" | "write_off") {
    const billing = action === "bill_patient";
    const ok = await confirm({
      title: billing
        ? `Bill ${money(line.variance)} to the patient?`
        : `Write off ${money(line.variance)}?`,
      body: billing
        ? `${line.member_name || "The patient"} becomes liable for the shortfall on `
          + `claim ${line.claim_reference}. The scheme's reason was. ${line.reason}`
        : `The pharmacy absorbs the shortfall on claim ${line.claim_reference}. `
          + `It goes to the write-off account and shows in the margin, not in debtors.`,
      confirmLabel: billing ? "Bill the patient" : "Write it off",
      destructive: !billing,
    });
    if (!ok) return;
    setBusy(`line-${line.id}`);
    try {
      // A short note, so that six months later the decision has a reason
      // attached. It goes in its own field — appending it to the scheme's stated
      // reason is how that column ended up saying "uneconomic" eight times.
      const note = billing ? "billed to patient" : "Uneconomic to pursue";
      await api.post(
        `/api/remittances/lines/${line.id}/resolve?action=${action}`
        + `&note=${encodeURIComponent(note)}`, {});
      toast.ok(billing
        ? `${money(line.variance)} billed to the patient.`
        : `${money(line.variance)} written off.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /** The schemes already known, for the picker. */
  const loadAids = useCallback(() => {
    api.get<{ id: number; name: string; scheme_code?: string }[]>(
      "/api/medical-aids").then(setAids).catch(() => setAids([]));
  }, []);
  useEffect(() => { loadAids(); }, [loadAids]);

  /** A funder nobody has billed before.
   *
   *  The first advice from a new scheme arrives with no row to file it
   *  against, and the honest thing somebody does next is pick the nearest
   *  wrong one - after which the advice is filed against the wrong funder
   *  for ever. So it is added from here, where it is needed. */
  const newFunder = useJitAdd<{ id: number; name: string }>({
    noun: "scheme",
    path: "/api/medical-aids",
    option: (a) => ({ value: a.name, label: a.name }),
    after: loadAids,
    fields: [
      { key: "name", label: "What the scheme is called", required: true },
      { key: "scheme_code", label: "Their code",
        hint: "As it appears on their advice. Left blank, one is made from "
            + "the name." },
    ],
  });

  async function importAdvice(e: React.FormEvent) {
    e.preventDefault();
    setBusy("import");
    try {
      let said = "";
      if (file) {
        // WHICHEVER IMPORTER THIS FILE IS FOR. The person holding it should
        // not have to know that a PDF and a spreadsheet are read by
        // different code.
        const name = file.name.toLowerCase();
        const where = name.endsWith(".pdf") ? "/api/claiming/advice/pdf"
          : /\.xlsx?$/.test(name) ? "/api/claiming/advice/excel"
          : "";
        if (!where) {
          toast.error("That file is neither a PDF nor a spreadsheet. Paste "
                    + "the figures below instead.");
          return;
        }
        const form = new FormData();
        form.append("file", file);
        if (funder.trim()) form.append("funder_id", funder.trim());
        if (currency.trim()) form.append("currency_code", currency.trim());
        const res = await api.post<{ remittance_number?: string;
                                     lines?: number; matched?: number }>(
          where, form);
        said = `${res.remittance_number ?? file.name} imported with `
             + `${res.lines ?? 0} line(s)`
             + (res.matched != null ? `, ${res.matched} matched to a claim.`
                                    : ".");
      } else {
        const res = await api.post<{ remittance_number?: string;
                                     line_count?: number }>(
          "/api/remittances/import-csv", {
            funder_id: funder.trim().toUpperCase(),
            remittance_number: number.trim(),
            payment_reference: payRef.trim(),
            payment_date: payDate || null,
            content,
          });
        said = `${res.remittance_number ?? number} imported with `
             + `${res.line_count ?? 0} line(s).`;
      }
      toast.ok(said);
      setContent(""); setNumber(""); setPayRef(""); setFile(null);
      setTab("advices");
      load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy("");
    }
  }

  /* Ticks, the bar and the export. The rows passed are the ones ON
     SCREEN, so a filter or a page turn drops the ticks for anything
     that left; see hooks/useRowPicker.tsx. */
  /* A remittance comes back short on forty lines for ONE reason, which is why
     these are ticked rather than opened: the scheme applied a rule, and the
     pharmacy either absorbs it or passes it on, once, for all of them. The
     note is asked for once and written against every line, which is the point.
     That column already says "uneconomic" eight times because the row button
     hardcodes its note; a reason somebody typed while looking at forty lines
     is worth more six months later than the same phrase repeated. */
  const pick = useRowPicker(open?.lines ?? [], (l) => l.id, {
    noun: "shortfall",
    actions: (picked, picker) => {
      const total = picked.reduce((sum, l) => sum + (l.variance || 0), 0);
      const settle = (action: "bill_patient" | "write_off") =>
        (l: Line, note: string) => api.post(
          `/api/remittances/lines/${l.id}/resolve?action=${action}`
          + `&note=${encodeURIComponent(note)}`, {});
      return (
        <>
          <BulkAction rows={picked} label="Bill the patients"
                      icon={<UserCircle size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Bill ${money(total)} to the patients?`,
                          body: `Each member becomes liable for the shortfall `
                              + `on their own claim. ${picked.length} line`
                              + `${picked.length === 1 ? "" : "s"}, and the `
                              + `note below goes against every one of them.`,
                          confirmLabel: "Bill them",
                          field: "Why",
                          placeholder: "billed to patient",
                          required: true,
                          maxLength: 120,
                        },
                        each: settle("bill_patient"),
                        name: (l) => l.claim_reference,
                        ok: (n) => `${money(total)} billed across ${n} line`
                                 + `${n === 1 ? "" : "s"}.`,
                        refused: "could not be billed",
                        after: load, settle: picker.keepOnly,
                      }} />
          <BulkAction rows={picked} label="Write off" tone="danger"
                      icon={<Prohibit size={14} weight="bold" />}
                      plan={{
                        ask: {
                          title: `Write off ${money(total)}?`,
                          body: `The pharmacy absorbs the shortfall on `
                              + `${picked.length} claim`
                              + `${picked.length === 1 ? "" : "s"}. It goes to `
                              + `the write-off account and shows in the margin, `
                              + `not in debtors.`,
                          confirmLabel: "Write it off",
                          destructive: true,
                          field: "Why",
                          placeholder: "Uneconomic to pursue",
                          required: true,
                          maxLength: 120,
                        },
                        each: settle("write_off"),
                        name: (l) => l.claim_reference,
                        ok: (n) => `${money(total)} written off across ${n} line`
                                 + `${n === 1 ? "" : "s"}.`,
                        refused: "could not be written off",
                        after: load, settle: picker.keepOnly,
                      }} />
        </>
      );
    },
  });
  return (
    <>
      <PageHead
        title="Remittances"
        hint="What each scheme actually paid, and where the difference went"
        /* Advices arrive two ways: a CSV somebody downloads and imports, and
           the switch, where the funder publishes them. The second has existed
           since the gateway was written and nothing called it, so every
           pharmacy on a live switch was still importing by hand. */
        bring={
          <BusyButton className="btn secondary" onClick={fetchFromSwitch}
                      busyLabel="Asking the switch…">
            <CloudArrowDown size={15} /> Fetch from the switch
          </BusyButton>
        }
      />

      <TabStrip>
        <button className={tab === "outstanding" ? "active" : ""}
          onClick={() => setTab("outstanding")}>
          Money in the air{open ? ` (${open.outstanding_count})` : ""}
        </button>
        <button className={tab === "advices" ? "active" : ""} onClick={() => setTab("advices")}>
          Advices
        </button>
        <button className={tab === "import" ? "active" : ""} onClick={() => setTab("import")}>
          Import
        </button>
      </TabStrip>

      {tab === "outstanding" && (
        <div className="card">
          <h3>Shortfalls not yet settled</h3>
          {!open ? <TableSkeleton pageSize={25} cols={7}
            headers={["Claim", "Service", "Claimed", "Paid", "Short",
                      "Scheme's reason", ""]}
            widths={["12ch","11ch","8ch","8ch","8ch","30ch","9ch"]} /> : open.outstanding_count === 0 ? (
            <p className="st-note is-ok">
              Every shortfall has been billed or written off. Nothing is in the air.
            </p>
          ) : (
            <>
              <p className="muted">
                {open.outstanding_count} line(s),{" "}
                {(open.outstanding_by_currency?.length
                  ? open.outstanding_by_currency
                      .map((c) => inCurrency(c.currency, c.total)).join(" and ")
                  : money(open.outstanding_total))} between what was claimed
                and what was paid. Each one is owed by the patient, or by nobody.
                {/* The count and the money are over everything open; the table
                    below is the worst of them. Reporting the cap as the total is
                    how this endpoint said $70,000 when $98,096 was outstanding. */}
                {open.outstanding_count > open.showing && (
                  <> Largest first, showing {open.showing} of them on this page.</>
                )}
              </p>
              <div className="cu-scroll">
                <table>
                  <thead>
                    <tr>
              {pick.head}
                      {/* Member folded into the claim cell. It was a column of
                          em-dashes taking 130px from the scheme's reason, which
                          was being clipped to "Reduced by…". The one column on
                          this table somebody actually has to read before
                          deciding who pays. */}
                      <Th className="rm-claim">Claim</Th>
                      <Th className="rm-when">Service</Th>
                      <Th className="num rm-money">Claimed</Th>
                      <Th className="num rm-money">Paid</Th>
                      <Th className="num rm-money">Short</Th>
                      <Th>Scheme's reason</Th><th className="actions rm-acts" />
                    </tr>
                  </thead>
                  <tbody>
                    {open.lines.map((l) => (
                      <tr key={l.id}>
                {pick.cell(l)}
                        <td>
                          <EntityLink kind="claim" id={l.claim_id}>
                            <span className="clip mono" title={l.claim_reference}>
                              {l.claim_reference}
                            </span>
                          </EntityLink>
                          {l.member_name && (
                            <span className="clip muted small" title={l.member_name}>
                              {l.member_name}
                            </span>
                          )}
                          {/* SAID, BECAUSE THE REFERENCE LOOKS THE SAME EITHER WAY.
                              A line the importer could not tie to a claim shows
                              its reference as plain text, and a line that was
                              tied shows the same reference as a link. On a
                              screen where most rows are one and some are the
                              other, the difference is a colour nobody reads as
                              a fact. It matters: an untied line has settled no
                              claim, so the claim it paid still reads as
                              outstanding in the ledger. */}
                          {!l.claim_id && (
                            <span className="badge warn"
                                  title={"The scheme quoted a reference this "
                                         + "pharmacy has no claim for, so nothing "
                                         + "was settled against it."}>
                              no claim found
                            </span>
                          )}
                        </td>
                        <td>{l.service_date ? fmtDate(l.service_date) : "No date"}</td>
                        <td className="num">
                          {inCurrency(l.currency || "USD", l.amount_claimed)}
                        </td>
                        <td className="num">
                          {inCurrency(l.currency || "USD", l.amount_paid)}
                        </td>
                        <td className="num cu-diff">
                          {inCurrency(l.currency || "USD", l.variance)}
                        </td>
                        <td>
                          <span className="clip clip-2" title={l.reason}>
                            {l.reason || <span className="muted">Not given</span>}
                          </span>
                          {l.reason_code && (
                            <div className="muted mono small">{l.reason_code}</div>
                          )}
                        </td>
                        <td className="num lb-actions">
                          <button className="small" disabled={busy === `line-${l.id}`}
                            onClick={() => resolve(l, "bill_patient")}>
                            Bill patient
                          </button>
                          <button className="small ghost" disabled={busy === `line-${l.id}`}
                            onClick={() => resolve(l, "write_off")}>
                            Write off
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                      {pick.bar}
      </table>
              </div>
              <Pagination meta={open} onPage={setOpenPage} noun="shortfalls" />
            </>
          )}
        </div>
      )}

      {tab === "advices" && (
        <div className="card">
          <h3>Advices received</h3>
          <input
            className="page-search"
            value={adviceSearch}
            onChange={(e) => setAdviceSearch(e.target.value)}
            placeholder="Search advice number or payment reference"
          />
          {/* `advices` starts as an empty array, so it cannot tell an advice
              list of none from one nobody has asked for yet. The envelope can:
              it is null until the server has answered. */}
          {!adviceMeta ? (
            <TableSkeleton pageSize={25} cols={9}
              headers={["Advice", "Funder", "Paid on", "Reference", "Lines",
                        "Claimed", "Paid", "Short", "Unmatched"]}
              widths={["14ch", "10ch", "11ch", "14ch", "6ch", "10ch", "10ch",
                       "10ch", "10ch"]} />
          ) : advices.length === 0 ? (
            <div className="empty">No remittance advices yet.</div>
          ) : (
            <div className="cu-scroll">
              <table>
                <thead>
                  <tr>
                    <Th>Advice</Th><Th>Funder</Th><Th>Paid on</Th><Th>Reference</Th>
                    <Th className="num">Lines</Th><Th className="num">Claimed</Th>
                    <Th className="num">Paid</Th><Th className="num">Short</Th>
                    <Th>Unmatched</Th>
                  </tr>
                </thead>
                <tbody>
                  {advices.map((a) => (
                    // An advice that cannot be opened is a total nobody can
                    // act on: the shortfall is only work once you can see which
                    // claims it came from.
                    <RowLink key={a.id} to={`/remittances/${a.id}`}
                             prefetch={prefetchRoute}>
                      <td className="mono">{a.remittance_number}</td>
                      <td>{a.funder_id}</td>
                      <td>{a.payment_date ? fmtDate(a.payment_date) : "No date"}</td>
                      <td className="mono muted">{a.payment_reference || "none"}</td>
                      <td className="num">{a.line_count}</td>
                      {/* IN THE ADVICE'S OWN MONEY. An advice carries a
                          `currency_code` and these three figures are in it;
                          `money()` falls back to the BASE symbol when it is
                          not told one, so a ZiG advice listed its totals
                          with a dollar sign on a table sitting next to USD
                          advices. The two run about 35:1. */}
                      <td className="num">
                        {inCurrency(a.currency_code || "USD", a.total_claimed)}
                      </td>
                      <td className="num">
                        {inCurrency(a.currency_code || "USD", a.total_paid)}
                      </td>
                      <td className={`num${a.shortfall > 0.005 ? " cu-diff" : ""}`}>
                        {a.shortfall > 0.005
                          ? inCurrency(a.currency_code || "USD", a.shortfall)
                          : "none"}
                      </td>
                      <td>
                        {/* A line the advice mentions that we cannot tie to a
                            claim is the one worth chasing: either they paid for
                            something we did not send, or our reference is wrong. */}
                        {a.unmatched > 0
                          ? <span className="badge danger">{a.unmatched}</span>
                          : <span className="muted">None</span>}
                      </td>
                    </RowLink>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {adviceMeta && (
            <Pagination meta={adviceMeta} onPage={setAdvicePage} noun="advices" />
          )}
        </div>
      )}

      {tab === "import" && (
        <>
          <div className="card">
            <h3>Import an advice
              <InfoHint>
                Give it the file the scheme sent - the PDF or the
                spreadsheet - and the figures are read off it. Where there
                is no file, paste the claim reference, what was claimed and
                what was paid, and a reason code where the scheme gives one.
              </InfoHint>
            </h3>
            <form onSubmit={importAdvice}>
              <div className="form-row">
                <div className="field">
                  <label htmlFor="rm-funder">Funder</label>
                  {/* A LIST, NOT A BOX. It asked for a code - "e.g.
                      PSMAS_ZW" - which nobody has in front of them while
                      holding an advice, and a mistyped one files the
                      payment against a funder that does not exist. The
                      schemes are all on file; the one that is not is added
                      from here. */}
                  <Select
                    id="rm-funder"
                    value={funder}
                    onChange={setFunder}
                    searchable
                    clearable
                    placeholder="Which scheme sent it"
                    onCreate={newFunder.onCreate}
                    createLabel={newFunder.label}
                    options={newFunder.with(
                      aids.map((a) => ({ value: a.name, label: a.name })))}
                  />
                </div>
                <div className="field">
                  <label>Advice number</label>
                  <input value={number} onChange={(e) => setNumber(e.target.value)}
                    placeholder="As printed on the advice" required />
                </div>
                <div className="field">
                  <label htmlFor="rm-ccy">Paid in</label>
                  <Select
                    id="rm-ccy"
                    value={currency}
                    onChange={setCurrency}
                    clearable
                    placeholder="If the advice does not say"
                    options={[{ value: "USD", label: "USD" },
                              { value: "ZWG", label: "ZWG" }]}
                  />
                  <span className="hint">
                    Left empty, a claim is not settled from this advice: a
                    funder quotes our own figure back in their money, so the
                    amounts agree whichever it is.
                  </span>
                </div>
              </div>
              <div className="form-row">
                <div className="field">
                  <label>Payment reference</label>
                  <input value={payRef} onChange={(e) => setPayRef(e.target.value)}
                    placeholder="The EFT reference on the bank statement" />
                </div>
                <div className="field">
                  <label>Paid on</label>
                  <DateField value={payDate} onChange={(e) => setPayDate(e.target.value)} />
                </div>
              </div>
              {/* THE DOCUMENT THE FUNDER SENT. */}
              <div className="field">
                <label htmlFor="rm-file">The advice itself</label>
                {/* NOT THE NATIVE BUTTON. A bare file input is drawn by
                    the operating system - a grey "Choose File" in another
                    typeface - which is the same reason `DateField` exists.
                    The input is still the control and is still reachable
                    from the keyboard through its label; it simply is not
                    what is drawn. */}
                <div className="pick-file">
                  <label className="btn secondary small" htmlFor="rm-file">
                    <Paperclip size={14} /> Choose the advice
                    <input
                      id="rm-file"
                      type="file"
                      className="pick-file-input"
                      accept=".pdf,.xlsx,.xls"
                      onChange={(e) => setFile(e.target.files?.[0] ?? null)}
                    />
                  </label>
                  {file && (
                    <span className="pick-file-name">
                      <FilePdf size={14} weight="fill" /> {file.name}
                      <button type="button" className="btn ghost small"
                              onClick={() => setFile(null)}>Remove</button>
                    </span>
                  )}
                </div>
                <span className="hint">
                  {file
                    ? "The figures are read off it, and the import is "
                      + "refused if they do not reach the total the advice "
                      + "states for itself."
                    : "The PDF or spreadsheet the scheme emailed. Nothing "
                      + "else below is needed when there is one."}
                </span>
              </div>

              {!file && (
                <div className="field">
                  <label htmlFor="rm-paste">Or paste the figures</label>
                  <textarea id="rm-paste" rows={6} value={content}
                    onChange={(e) => setContent(e.target.value)}
                    placeholder={"claim_reference,amount_claimed,amount_paid,reason_code\n"
                      + "SIM-0048143,1400.00,1008.00,LEVY"} />
                </div>
              )}

              <div className="cu-actions">
                <button className="btn primary" type="submit"
                  disabled={busy === "import" || (!file && !content.trim())}>
                  {busy === "import" ? "Importing…" : "Import the advice"}
                </button>
              </div>
            </form>
          </div>

          {newFunder.modal}

          <div className="card">
            <h3>Reason codes
              <InfoHint>
                What each code means once it has been normalised. Schemes word
                the same refusal differently; these are what they are recorded
                as.
              </InfoHint>
            </h3>
            <table>
              <tbody>
                {reasons.map((r) => (
                  <tr key={r.reason_code}>
                    <td className="mono">{r.reason_code}</td>
                    <td>{r.meaning}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
