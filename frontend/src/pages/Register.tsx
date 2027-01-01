import { useEffect, useState } from "react";
import { useToast } from "../components/Toast";
import { api, fmtDate, fmtDateTime, errorText  } from "../api";
import { printDocument } from "../document";
import { scheduleCode, scheduleRange, useScheduleCodes } from "../schedules";
import { letterhead } from "../letterhead";
import { RegisterEntry } from "../types";
import Pagination, { Paged } from "../components/Pagination";
import Select from "../components/Select";

import { EntityLink } from "../components/Filters";
import { ListSkeleton, Refreshable, TableSkeleton } from "../components/Skeleton";
import Person from "../components/Person";
import { Printer } from "@phosphor-icons/react";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import { useRowPicker } from "../hooks/useRowPicker";
import { CANCELLED, useStepUp } from "../components/StepUp";
import DateField from "../components/DateField";
import { fullName } from "../formulation";
import BulkBar from "../components/BulkBar";

/** One label or script printed a second time. */
/** One substance's page in the book. */
type Drug = {
  product_id: number;
  name: string;
  strength: string;
  stock_code: string;
  quantity_on_hand: number;
  entries: number;
  last_entry: string | null;
  dosage_form: string;
  route: string;
};

/** WHAT KIND OF MOVEMENT THIS LINE IS, IN A WORD AND IN A COLOUR.
 *
 *  Asked for: "when showcasing the recieval line or IBT line it should
 *  stand out which means it should have its own color... showing the
 *  invoice number etc if it was recieval and appropriate details if its
 *  IBT, maybe we transfered a DD to another branch or we recieved it."
 *
 *  The entry column printed the raw `entry_type` - "dispense", "receive",
 *  "adjustment" - which is the column's name for itself rather than an
 *  account of what happened, and every addition wore one green tint
 *  whether it came off a supplier's van or out of another branch's safe.
 *  Those are different questions to an inspector: one is a purchase with
 *  an invoice behind it, the other is the same group's own stock changing
 *  shelves, and the register has to be able to be read as either.
 *
 *  Stock LEAVING for another branch is the loud one. It is controlled
 *  stock going out of this building on nobody's prescription, and it is
 *  the line somebody is looking for when they are checking a shortfall.
 */
function look(kind: string, delta: number):
    { word: string; tone: string; row: string } {
  if (kind === "transfer_out") {
    return { word: "to a branch", tone: "danger", row: "reg-ibt-out" };
  }
  if (kind === "transfer_in") {
    return { word: "from a branch", tone: "waiting", row: "reg-ibt-in" };
  }
  if (kind === "receive") return { word: "received", tone: "ok", row: "reg-in" };
  if (kind === "return") return { word: "returned", tone: "ok", row: "reg-in" };
  // BOTH SPELLINGS. The product writes "dispense"; older rows and the
  // seeded registers carry "dispensed", and one of the two was falling
  // through to the grey default - the commonest line in the book drawn as
  // the kind this screen had never heard of.
  if (kind === "dispense" || kind === "dispensed") {
    return { word: "dispensed", tone: "warn", row: "" };
  }
  if (kind === "adjustment") {
    return { word: delta > 0 ? "added" : "taken off", tone: "muted",
             row: delta > 0 ? "reg-in" : "" };
  }
  if (kind === "compound") {
    return { word: "compounded", tone: "muted", row: "" };
  }
  // Everything else keeps the word the register stored and the tint that
  // says which way the stock went, which is the honest answer for a kind
  // this function has not been taught.
  return { word: kind, tone: "muted", row: delta > 0 ? "reg-in" : "" };
}

export default function Register() {
  /* The code this country writes, not the ordinal the database stores. A
     register printed for an inspector in Harare said "S5" where the law, the
     box and the inspector all say PP10. */
  const sched = useScheduleCodes();
  const [entries, setEntries] = useState<RegisterEntry[]>([]);
  /* THE CONTROLLED REGISTER IS THE ONE AN INSPECTOR ASKS FOR, and they ask for
     a date range or one substance, not the lot. Ticking the rows that answer
     the question and taking those is the difference between handing over a
     page and handing over a year. */
  const pick = useRowPicker(entries, (e) => e.id, {
    noun: "register entry",
    columns: [
      { header: "Date & time", value: (e) => e.created_at },
      { header: "Substance", value: (e) => [e.product?.name, e.product?.strength]
          .filter(Boolean).join(" ") },
      /* THE CODE, NOT THE ORDINAL - and this is the copy that leaves the
         building. The badge on screen was corrected and the export was
         not, so the register an inspector is handed said "5" where the
         law says PP10 and "6" where it says N. A fix that covers the
         screen and not the artefact fixes nobody. */
      { header: "Schedule", value: (e) => scheduleCode(e.schedule) },
      { header: "Entry", value: (e) => e.entry_type },
      /* AND THE EXPORT CARRIES THE BOOK'S TWO COLUMNS TOO. The note
         above is about this exact failure: the screen was corrected once
         and the artefact was not, and the register an inspector is handed
         is the artefact. Received and supplied are two columns on the
         paper form, so they are two columns in the file. */
      { header: "Received", value: (e) => (e.quantity_delta > 0
          ? e.quantity_delta : "") },
      { header: "Supplied", value: (e) => (e.quantity_delta < 0
          ? -e.quantity_delta : "") },
      { header: "Balance", value: (e) => e.balance_after },
      { header: "Patient", value: (e) => (e.patient
          ? `${e.patient.first_name} ${e.patient.last_name}` : "") },
      { header: "Prescriber", value: (e) => e.doctor?.name ?? "" },
      { header: "Reference", value: (e) => e.reference ?? "" },
    ],
  });
  /** DD, BECAUSE THAT IS WHAT A REGISTER IS.
   *
   *  Schedule 6 is DD - dangerous drugs, the Act the category is named
   *  for, and the bound book with a page per drug. Schedule 5 is PP10,
   *  the Tenth Schedule: a statutory record too, and a different one.
   *  Both were listed together, which is how a pregabalin hand-over came
   *  to sit in what a pharmacist calls the DD register.
   *
   *  Asked for: "the controlled register should only have DDs, dangerous
   *  drugs". PP10 stays one choice away rather than being deleted - it is
   *  still a legal record, just not this one. */
  const [schedule, setSchedule] = useState("6");
  /** Which drug's page is open. The book is a page per substance, headed
   *  "Name of Drug", and a single list of every controlled movement in
   *  date order is a different document from the one an inspector reads. */
  const [drug, setDrug] = useState<Drug | null>(null);
  const [drugs, setDrugs] = useState<Drug[] | null>(null);
  /** Why the drug list is empty, when it is empty for a reason. */
  const [whyEmpty, setWhyEmpty] = useState("");
  /** THE FORMS BEING SHOWN. Empty means all of them, which is the state
   *  somebody opens the register in - a filter that starts switched on is
   *  a filter nobody knows is there. */
  const [forms, setForms] = useState<string[]>([]);
  /** What was typed into the search. Matched against the name AND the
   *  stock code, because half the people who open this know the code and
   *  the other half know what the box says. */
  const [find, setFind] = useState("");
  /** The drugs ticked for a combined export. Counted, not a boolean per
   *  card, because the bar has to say how many before it offers to make
   *  a document out of them. */
  const [picked, setPicked] = useState<number[]>([]);
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [meta, setMeta] = useState<Paged<RegisterEntry> | null>(null);
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(50);
  const [loading, setLoading] = useState(true);
  const toast = useToast();
  /* Taking the register out as a document asks for a code. Reading down the
     screen does not: a grant is single-use, so a prompt on the paged read
     would be one per page turn. See `register_router.list_entries`. */
  const { guarded, prompt: stepUpPrompt } = useStepUp();

  /** THE DRUGS THAT HAVE A PAGE. Asked once per schedule, not per drug.
   *
   *  A product is listed whether or not it has moved: an empty page is
   *  the honest answer for a drug held and not yet dispensed, and leaving
   *  it out would make the register look like the shelf. */
  useEffect(() => {
    setDrugs(null);
    setDrug(null);
    // THE DIALOG OPENS ITSELF, because the screen knows the register
    // needs a code before anybody touches it. This called `api.get`
    // directly, so the server's 428 - "this needs more authority" - came
    // back as an error message and the counter was told to re-enter a
    // password with no way to do it. `guarded` is the whole mechanism
    // for this: it catches the 428, raises the code dialog, and retries
    // with the grant. The export on this same page already used it.
    guarded("register.view",
            (token) => api.get<{ drugs: Drug[] }>(
              `/api/register/drugs?schedule=${schedule || "6"}`, token))
      .then((r) => {
        // Cancelled is not a failure and must not read as one: somebody
        // closed the dialog, which is an answer.
        if (r === CANCELLED) { setDrugs([]); setWhyEmpty(""); return; }
        setDrugs(r.drugs || []); setWhyEmpty("");
      })
      // AN EMPTY LIST AND A REFUSED REQUEST ARE NOT THE SAME ANSWER.
      //
      // This caught everything and set the list to []. A register that
      // has no dangerous drugs in it and a register this user was not
      // allowed to open then looked identical on screen - a quiet page
      // saying nothing is here - and the one thing a person needs to
      // know, that the request did not succeed, was the thing thrown
      // away. `register.view` is behind a code, so being refused is the
      // likeliest reason of all for this screen to be blank.
      .catch((e) => { setDrugs([]); setWhyEmpty(errorText(e)); });
  }, [schedule]);

  useEffect(() => {
    if (!drug) return;
    const params = new URLSearchParams();
    if (schedule) params.set("schedule", schedule);
    if (dateFrom) params.set("date_from", dateFrom);
    if (dateTo) params.set("date_to", dateTo);
    // THE PAGE OF THE BOOK THAT IS OPEN. Nothing is fetched for the list
    // of drugs itself, which is its own request below.
    if (drug) params.set("product_id", String(drug.product_id));
    params.set("page", String(page));
    params.set("per_page", String(perPage));
    api
      .get<Paged<RegisterEntry>>(`/api/register/paged?${params}`)
      .then((r) => {
        setEntries(r.items);
        setMeta(r);
        if (r.page !== page) setPage(r.page);
      })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [schedule, dateFrom, dateTo, page, perPage, drug]);

  // Narrowing the filters must return to the first page, or you land past the
  // end of a set that just got smaller.
  useEffect(() => setPage(1), [schedule, dateFrom, dateTo]);

  /** The forms held on this register, commonest first, with their counts.
   *
   *  Built from what is actually here rather than from a fixed list: a
   *  register that holds no inhalers must not offer to filter by inhaler,
   *  and one that holds something this product has never heard of must
   *  still offer it. */
  const shelves = (() => {
    const n = new Map<string, number>();
    for (const d of drugs || []) {
      const f = (d.dosage_form || "").trim();
      n.set(f, (n.get(f) || 0) + 1);
    }
    return [...n.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
  })();

  /** The cards actually on screen, after the form filter. */
  const looking = find.trim().toLowerCase();
  const shown = (drugs || []).filter(
    (d) => (forms.length === 0 || forms.includes((d.dosage_form || "").trim()))
      && (!looking
          // THROUGH fullName EVEN HERE. It is a haystack rather than a
          // label, so a repeated strength would do no visible harm - but
          // the one function is also the one place that knows a name may
          // already carry its strength, and a second way of joining those
          // two fields is how the first ten crept in.
          || `${fullName(d)} ${d.stock_code}`.toLowerCase()
               .includes(looking)));

  /** Ticked AND still visible. Narrowing the forms must not leave a
   *  selection behind that the person can no longer see or untick - an
   *  export of drugs nobody can point at is the worst of both. */
  const chosen = shown.filter((d) => picked.includes(d.product_id));

  // A form filter that hides a ticked card drops the tick with it.
  useEffect(() => {
    setPicked((was) => was.filter(
      (id) => shown.some((d) => d.product_id === id)));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [forms, drugs]);


  /** The register as a document, because an inspector may ask for it on paper.
   *
   *  This is a statutory record. A screen print of it — browser chrome, the
   *  navigation, a table cut through the middle by a page break — is not a
   *  register, and an inspector handed one draws exactly the conclusion you
   *  would expect about the rest of the controls.
   *
   *  The whole filtered range prints, not the visible page: a controlled-drugs
   *  register that stops at row twenty-five is not a register at all.
   */
  async function printRegister() {
    try {
      const q = new URLSearchParams();
      if (schedule) q.set("schedule", String(schedule));
      if (dateFrom) q.set("date_from", dateFrom);
      if (dateTo) q.set("date_to", dateTo);
      // `limit`, not `per_page`: this endpoint answers with a plain list. Set
      // far above any real month so the printed register is the whole filtered
      // range rather than the page on screen.
      q.set("limit", "2000");
      const rows = await guarded(
        "register.view",
        (token) => api.get<RegisterEntry[]>(`/api/register?${q}`, token),
        "Printing the controlled-substances register");
      // Cancelling is not a failure. Nothing was printed and nothing went
      // wrong, so there is nothing to announce.
      if (rows === CANCELLED) return;
      const head = await letterhead();
      printDocument(head, {
        kind: "Controlled substances register",
        meta: [
          // The code this country uses, on the document an inspector reads.
          { label: "Schedule",
            value: schedule ? scheduleCode(Number(schedule)) : scheduleRange(5, 6) },
          { label: "From", value: dateFrom ? fmtDate(dateFrom) : "the beginning" },
          { label: "To", value: dateTo ? fmtDate(dateTo) : "today" },
          { label: "Entries", value: String(rows.length) },
        ],
        columns: [
          { key: "when", label: "Date and time", width: "32mm" },
          { key: "substance", label: "Substance" },
          { key: "sched", label: "Sch.", width: "12mm" },
          { key: "type", label: "Entry", width: "22mm" },
          { key: "qty", label: "Qty", numeric: true, width: "16mm" },
          { key: "balance", label: "Balance", numeric: true, width: "18mm" },
          { key: "patient", label: "Patient", width: "34mm" },
          { key: "prescriber", label: "Prescriber", width: "30mm" },
          { key: "reference", label: "Reference", width: "26mm" },
        ],
        rows: rows.map((e) => ({
          when: fmtDateTime(e.created_at),
          substance: `${e.product?.name ?? ""} ${e.product?.strength ?? ""}`.trim(),
          sched: scheduleCode(e.schedule),
          type: e.entry_type,
          qty: e.quantity_delta > 0 ? `+${e.quantity_delta}` : String(e.quantity_delta),
          balance: String(e.balance_after),
          patient: e.patient ? `${e.patient.first_name} ${e.patient.last_name}` : "none",
          prescriber: e.doctor?.name ?? "none",
          reference: e.reference,
        })),
        note: "Every entry in this register is written once and never altered. "
            + "A correction appears as a further entry, never as a change to an "
            + "existing one.",
      });
    } catch (e) {
      toast.error(errorText(e, "The register could not be printed."));
    }
  }

  return (
    <>
      {stepUpPrompt}
      <PageHead
        title="Controlled Register"
        sub={<>Fully electronic {scheduleRange(5, 6)} controlled-substance
            register, immutable audit trail</>}
        /* AN INSPECTOR TAKES THIS AWAY.
           Printing was the only way it could leave, and a printed register
           cannot be searched or totalled. The sheet carries the running
           balance rather than leaving it to be added up. */
        take={<ExportButton dataset="register" />}
        also={
          <button className="btn secondary" onClick={printRegister}
                  aria-label="Print the register" title="Print the register">
            <Printer size={14} /></button>
        }
      />

      <div className="card">
        {/* Each filter in a `.filter-dim`, which is what stops it stretching.
            Without it the schedule picker took the whole 1,146px rail on its
            own and pushed the two dates onto a second line — so the rail was
            three lines tall and the controls that ended up in its corners had
            square focus rings inside its round ones. */}
        <div className="toolbar">
          <div className="filter-dim">
            <Select
              value={String(schedule ?? "")}
              onChange={(__value) => setSchedule(__value)}
              /* Named the way the pharmacist filtering them says them out loud.
                 A Zimbabwean register offered "Schedule 5" and "Schedule 6" for
                 the two things everybody in the room calls PP10 and N. */
              options={[{ value: "", label: "All schedules" },
                        { value: "5", label: sched(5) },
                        { value: "6", label: sched(6) }]}
            />
          </div>
          {/* SEARCH WHERE THE DATES WERE. A register is opened to find ONE
              substance, and this list runs to hundreds of cards - so the
              first control after the schedule is the one that gets you to
              a page. The date range belongs to a page once it is open,
              which is where it has moved: narrowing a list of drugs by
              date answers a question nobody asks of the index. */}
          <input type="search" className="filter-search"
                 value={find} onChange={(e) => setFind(e.target.value)}
                 placeholder="Find a drug by name or code" />
          {/* THE FORMS, TO THE RIGHT OF THE DATES AND IN THE SAME ROW.
              Asked for twice: beside the date filters, built like the
              dispensary's own view chips - the "shortfall" and "rejected"
              row - rather than as something new. So they are `view-chip`,
              the same control at the same height with its count inside,
              and they sit in the filter rail where a filter belongs
              instead of under the cards where one has to be found. */}
          {!drug && shelves.length > 1 && (
            <div className="view-strip reg-forms" role="group"
                 aria-label="Narrow by form">
              {shelves.map(([form, n]) => (
                <button key={form} type="button"
                        aria-pressed={forms.includes(form)}
                        title={`Show only the ${form || "unrecorded"} lines`}
                        className={`view-chip${forms.includes(form) ? " on" : ""}`}
                        onClick={() => setForms((was) => was.includes(form)
                          ? was.filter((f) => f !== form)
                          : [...was, form])}>
                  {form || "not recorded"}
                  <b className="view-count">{n.toLocaleString()}</b>
                </button>
              ))}
            </div>
          )}
        </div>
        {/* THE LIST OF DRUGS, WHICH IS THE MAIN PAGE OF THE BOOK.
            Asked for: "there should be a list of the drigs in the main
            page and when we click the drug we should be able to see the
            register". A drug with no entries is still listed - the page
            exists for everything held, and an empty one says so. */}
        {!drug && (
          <div className="reg-browse">
          <div className="reg-drugs">
            {/* A SKELETON SHAPED LIKE WHAT IS COMING. ListSkeleton draws
                rows, and this is a grid of cards - so the page jumped from
                six lines to a wall of boxes the moment it loaded. These
                are the card's own shape, and they hold its place. */}
            {drugs === null && Array.from({ length: 8 }, (_, i) => (
              <div className="reg-drug reg-drug-ghost" key={i} aria-hidden>
                <span className="sk-line sk-name" />
                <span className="sk-line sk-fact" />
                <span className="sk-line sk-fact" />
              </div>
            ))}
            {/* "Nothing is stocked here" is a CLAIM, and it must only be
                made when the register was actually read. Where the request
                was refused - this screen is behind a code - the page now
                says that instead of asserting an empty shelf. */}
            {drugs !== null && drugs.length === 0 && whyEmpty && (
              <p data-said className="warn-text">
                This register could not be opened: {whyEmpty}
              </p>
            )}
            {drugs !== null && drugs.length === 0 && !whyEmpty && (
              <p data-said className="muted">
                Nothing on this register is stocked here, so there is no
                page to open.
              </p>
            )}
            {/* A CARD IS NOT A BUTTON ANY MORE, because it holds one.
                A download control inside a <button> is invalid markup and
                the browser's own recovery for it is to pull the inner
                button out, which is how a card can end up unclickable in
                one engine and fine in another. The card is a container;
                the part you press to open the page is a button inside it,
                and so is the download. */}
            {drugs !== null && drugs.length > 0 && shown.length === 0 && (
              <p data-said className="muted">
                No drug on this register has that form. The counts beside
                each form say what is here.
              </p>
            )}
            {shown.map((d) => (
              /* THE WHOLE CARD OPENS THE PAGE, not the name alone.
                 A card is a hit target the size of a card, and this one
                 behaved like a link with a card drawn round it: the figures,
                 the stock code and all the space beside them did nothing.
                 Asked for as "make sure the card body is clickable not just
                 the name".
                 THE CONTROLS INSIDE STILL WIN, which is the rule `RowLink`
                 exists to enforce on a table row and the same one here: a
                 press that lands on the tick or the download is theirs, and
                 must not also open the register. `RowLink` itself is a
                 `<tr>` that navigates to a route; this opens a page in
                 place, so it borrows the rule rather than the component.
                 The name is still a real button, so the card is still
                 reachable and operable from the keyboard - a div with an
                 onClick is not. */
              <div key={d.product_id}
                   className={`reg-drug${picked.includes(d.product_id) ? " picked" : ""}`}
                   onClick={(e) => {
                     if (e.defaultPrevented || e.button !== 0) return;
                     const hit = e.target as HTMLElement | null;
                     if (hit?.closest("a, button, input, label")) return;
                     setDrug(d);
                     setPage(1);
                   }}>
                {/* The full name stays reachable on hover and to a
                    screen reader: a register page you cannot identify is
                    not one you should be opening. */}
                <button type="button" className="reg-drug-open"
                        title={fullName(d)}
                        onClick={() => { setDrug(d); setPage(1); }}>
                  <span className="reg-drug-name ent-medicine">
                    {fullName(d)}
                  </span>
                </button>
                {/* ONE LINE OF FACTS, NOT TWO ROWS OF LABELLED FIELDS.
                    A card is a thing you scan a wall of, so what it owes
                    is the few words that tell one apart from the next -
                    how much is held, how much the book has to say, and
                    when it last moved. Spread over two labelled rows it
                    was a small form; on one line, divided, it is a
                    caption, and twenty of them read down the page.

                    The stock code earns its place because it is what
                    people say out loud here, and the dot dividers keep
                    the parts apart without drawing anything. */}
                <span className="reg-drug-meta">
                  <span className="reg-drug-code">{d.stock_code || "no code"}</span>
                  <span className="reg-dot" aria-hidden>·</span>
                  <span className={d.quantity_on_hand > 0
                                   ? "reg-drug-held" : "reg-drug-held none"}>
                    {d.quantity_on_hand > 0
                      ? `${d.quantity_on_hand.toLocaleString()} held`
                      : "none held"}
                  </span>
                  <span className="reg-dot" aria-hidden>·</span>
                  <span className="reg-drug-said">
                    {d.entries === 0
                      ? "no entries"
                      : `${d.entries.toLocaleString()} ${d.entries === 1
                          ? "entry" : "entries"}`}
                    {d.last_entry ? `, ${fmtDate(d.last_entry)}` : ""}
                  </span>
                </span>
                {/* TICKED FOR A COMBINED DOCUMENT, and THIS DRUG'S OWN
                    download beside it. Both sit on the name's row so the
                    card reads as one line of controls over two lines of
                    figures, rather than three things at three heights. */}
                <span className="reg-drug-controls">
                <label className="reg-drug-tick"
                       title={`Include ${d.name} in a combined register`}>
                  <input type="checkbox"
                         checked={picked.includes(d.product_id)}
                         onChange={(e) => setPicked((was) => e.target.checked
                           ? [...was, d.product_id]
                           : was.filter((id) => id !== d.product_id))} />
                  <span className="sr-only">
                    Include {d.name} in a combined register
                  </span>
                </label>
                <span className="reg-drug-get">
                  <ExportButton
                    dataset="register"
                    label=""
                    className="btn ghost small icon-only"
                    title={`Download the register for ${d.name}`}
                    params={{ schedule: schedule || "6",
                              product_id: String(d.product_id) }} />
                </span>
                </span>
              </div>
            ))}
          </div>

          </div>
        )}

        {/* THE SAME FLOATING BAR AS EVERY OTHER MULTI-SELECT HERE.
            Asked for: "just like our normal multi select functionality in
            the system this one should also show floating options at the
            bottom center of the screen, with its action buttons". BulkBar
            is that control - it counts what is held, pluralises the noun,
            holds the actions and clears them - so this screen uses it
            rather than growing a second one of its own. */}
        {!drug && (
          <BulkBar count={chosen.length} noun="drug"
                   onClear={() => setPicked([])}>
            <ExportButton
              dataset="register"
              label="Export these registers"
              className="btn primary small"
              title={"One file, each drug's page in turn and each page in "
                     + "date order"}
              params={{ schedule: schedule || "6",
                        product_ids: chosen.map((d) => d.product_id).join(",") }} />
            <button type="button" className="btn secondary small"
                    onClick={() => setPicked(shown.map((d) => d.product_id))}
                    disabled={chosen.length === shown.length}>
              Tick all {shown.length}
            </button>
          </BulkBar>
        )}

        {drug && (
        <>
        {/* THE WAY BACK COMES FIRST, THEN WHAT YOU ARE LOOKING AT, THEN
            HOW IT IS FILTERED.
            This row read: two date boxes, then the back button, then the
            name of the drug at the far right - so the heading of the page
            you were on was the last thing on the line and the way off it
            was in the middle. A reader coming to this row wants, in order:
            where am I, what is this, and only then how do I narrow it.
            Rendered and looked at before and after. */}
        <div className="reg-open">
          <button type="button" className="btn ghost small reg-back"
                  onClick={() => { setDrug(null); setPage(1); }}>
            &larr; All drugs
          </button>
          <span className="reg-open-title">
            <span className="reg-open-name ent-medicine">
              {fullName(drug)}
            </span>
            <span className="muted reg-open-held">
              {drug.quantity_on_hand} on hand
            </span>
          </span>
          <span className="filter-range reg-open-dates">
            <DateField value={dateFrom}
                   onChange={(e) => setDateFrom(e.target.value)} />
            <span className="muted reg-to">to</span>
            <DateField value={dateTo}
                   onChange={(e) => setDateTo(e.target.value)} />
          </span>
        </div>
        <Refreshable
          loading={loading}
          hasData={entries.length > 0}
          skeleton={<TableSkeleton cols={8}
            headers={["Date & time", "Entry", "Received",
                      "Supplied", "Balance", "Patient", "Prescriber",
                      "Reference"]}
            widths={["16ch", "10ch", "6ch", "6ch", "8ch", "16ch",
                     "16ch", "18ch"]} />}
        >
        {/* The controlled register: nine columns wanting 1,168px in a
            1,002px card, and not one of them droppable — this is the page an
            inspector reads. The schedule, the entry kind, the two figures and
            the reference say what they want; the timestamp, the substance, the
            patient and the prescriber share the rest, and the table carries a
            floor so none of the four is squeezed below a name. */}
        <table className="reg-table">
          <thead>
            <tr>
              {pick.head}
              <Th>Date &amp; time</Th>
              {/* THE SUBSTANCE COLUMN HAS GONE, AND IT SAID NOTHING.
                  This table only ever draws inside `{drug && ...}` - one
                  medicine, filtered - so every row of it repeated the name
                  in the heading directly above, 20 times a page, for 169px
                  of an 11-column table that had none to spare. Taking it
                  out is what let the reference column hold "IBT-...-0006/1
                  to MAIN" and the prescriber column hold "DR F SIBANDA"
                  instead of "DR F SIBA...". The export still carries the
                  substance on every line, because a spreadsheet leaves its
                  page and a column header does not travel with it. */}
              {/* AND SO HAS THE SCHEDULE, FOR THE SAME REASON. One
                  medicine has one schedule, so this column printed "DD"
                  against every line of a page already headed DD, and the
                  picker above it is literally the schedule being read.
                  Its 80px is what let the reference hold a receipt -
                  "IBT-...-0006/1 from MAIN-OLD" measures 233px - while
                  the patient and the prescriber each gained 11px back and
                  stopped reading "DR T CHIKWAN...". The export carries
                  the schedule on every line. */}
              <Th className="reg-entry">Entry</Th>
              {/* TWO COLUMNS, BECAUSE THE BOOK HAS TWO. The paper
                  register is headed "Amount received" and "Amount
                  supplied" and they are never the same column. One signed
                  figure asks a reader to work out which of the two it is
                  from the sign in front of it, every line, down a page -
                  and a minus sign is the easiest thing on a form to miss.
                  An empty cell says "not this kind of movement" more
                  plainly than a zero would. */}
              <Th className="num reg-qty">Received</Th>
              <Th className="num reg-qty">Supplied</Th>
              <Th className="num reg-balance">Balance</Th>
              <Th>Patient</Th>
              <Th>Prescriber</Th>
              <Th className="reg-ref">Reference</Th>
            </tr>
          </thead>
          <tbody>
            {entries.map((e) => (
              /* RECEIVED STOCK IS MARKED AND COLOURED.
                 Asked for: "we should show every deduction and addition
                 which means whern the stock is recived we should be able
                 to see it, the recieval line should be marked and
                 colored". The paper book has two columns, Amount received
                 and Amount supplied, and a line that is one is never the
                 other - so the row says which rather than leaving a
                 reader to work it out from the sign on a number. */
              <tr key={e.id}
                  className={look(e.entry_type, e.quantity_delta).row}>
                {pick.cell(e)}
                <td>{fmtDateTime(e.created_at)}</td>
                <td><span className={`badge ${look(e.entry_type, e.quantity_delta).tone}`}>
                  {look(e.entry_type, e.quantity_delta).word}</span></td>
                <td className="num reg-recd">
                  {e.quantity_delta > 0 ? e.quantity_delta : ""}</td>
                <td className="num reg-suppl">
                  {e.quantity_delta < 0 ? -e.quantity_delta : ""}</td>
                <td className="num"><b>{e.balance_after}</b></td>
                <td><EntityLink kind="patient" id={e.patient?.id}>
                  <Person name={e.patient ? `${e.patient.first_name} ${e.patient.last_name}` : ""}
                          absent="No patient on this entry" />
                </EntityLink></td>
                <td><EntityLink kind="prescriber" id={e.doctor?.id}>
                  <Person kind="prescriber" name={e.doctor?.name} absent="No prescriber recorded" />
                </EntityLink></td>
                <td className="mono">{e.reference}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {meta && (
          <Pagination
            meta={meta}
            noun="register entries"
            onPage={setPage}
            onPerPage={(n) => { setPerPage(n); setPage(1); }}
          />
        )}
        {pick.bar}
        {entries.length === 0 && !loading && (
          <div className="empty">
            <b>No register entries for this filter</b>
            <p>
              The controlled register records every {scheduleRange(5, 6)} movement.
              Widen the dates or clear the schedule to see more.
            </p>
          </div>
        )}
        </Refreshable>
        </>
        )}
      </div>

    </>
  );
}
