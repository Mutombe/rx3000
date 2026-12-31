import { useEffect, useRef, useState } from "react";
/** Take this grid away as a spreadsheet.
 *
 *  The endpoint behind it puts the reason plainly: a pharmacy manager
 *  reconciles in Excel whatever the software offers, so a report that cannot
 *  leave the system is a report they will not trust. It had seven datasets
 *  ready and no button anywhere, which made that sentence a promise the product
 *  did not keep.
 *
 *  Fetched rather than linked. A plain `<a href>` cannot carry the
 *  Authorization header, and the usual workaround — the token in the query
 *  string — writes it into every access log, proxy log and browser history it
 *  passes through.
 */
import { CaretDown, DownloadSimple, FileCsv, FilePdf, MicrosoftExcelLogo } from "@phosphor-icons/react";
import { TracingEdge, useDownloads } from "../downloads";
import BusyButton from "./BusyButton";

/** The datasets the server will produce. Named here so a typo is a build
 *  error rather than a 404 somebody meets at the end of a long month. */
export type Dataset =
  | "products" | "batches" | "claims" | "to-follows" | "patients"
  | "money-owed" | "deliveries"
  | "journal" | "trial-balance" | "accounts" | "account-ledger"
  | "scripts" | "dispensings" | "will-call" | "repeats-due"
  | "suppliers" | "orders" | "drivers" | "shifts"
  | "payables" | "compliance" | "register" | "samples" | "count-sheet"
  | "count-variance" | "count-batches"
  | "leads" | "deals" | "tickets" | "branches" | "till-register"
  | "dispensary-day" | "dispensary-today" | "script-by-dispenser"
  | "branch-scorecard"
  | "branch-movement" | "branch-targets" | "patient-requests"
  | "request-turnaround" | "expenses-vs-sales" | "cashup-variance"
  | "cashbook"
  | "historic-months";

export default function ExportButton({
  dataset, label = "Export", className = "btn secondary small", params,
  title,
}: {
  dataset: Dataset;
  label?: string;
  className?: string;
  /** WHAT THE SCREEN WAS NARROWED TO, sent with the request.
   *
   *  A register narrowed to yesterday and to cash, exported, must produce
   *  yesterday's cash. Without this the file is the whole dataset and says
   *  nothing about it, so the person who pressed the button gets a spreadsheet
   *  that answers a question they did not ask. Empty values are dropped, so a
   *  filter nobody set is absent rather than blank. */
  params?: Record<string, string | undefined>;
  title?: string;
}) {
  const { fetchFile } = useDownloads();
  const [open, setOpen] = useState(false);
  /** Which format is being built, or null. The button says so on itself. */
  const [fetching, setFetching] = useState<string | null>(null);
  const box = useRef<HTMLSpanElement>(null);

  // Shut when the attention goes elsewhere. A menu left hanging over a table
  // is a menu somebody closes by clicking a row they did not mean to open.
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const key = (e: KeyboardEvent) => {
      // SPENT, so the dialog this may be inside does not close too.
      if (e.key === "Escape") { e.preventDefault(); setOpen(false); }
    };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("mousedown", away);
      document.removeEventListener("keydown", key);
    };
  }, [open]);

  async function download(format: "xlsx" | "csv" | "pdf") {
    setOpen(false);
    // SAID ON THE BUTTON AND IN THE LIST, because this used to be awaited in
    // silence. A spreadsheet of fourteen thousand patients takes seconds to
    // build on the server, and for those seconds nothing moved — so the only
    // reasonable conclusion was that the button was broken, and the
    // reasonable response was to press it again.
    setFetching(format);
    const narrowed = new URLSearchParams({ format });
    for (const [key, value] of Object.entries(params || {})) {
      if (value) narrowed.set(key, value);
    }
    try {
      await fetchFile(`/api/export/${dataset}?${narrowed.toString()}`,
                      `${label} as ${format.toUpperCase()}`,
                      // The extension follows the format, because a PDF that
                      // arrives called `patients.csv` is one Windows opens in
                      // Excel.
                      `${dataset}.${format}`);
    } finally {
      setFetching(null);
    }
  }

  return (
    /* WHICH FILE, ASKED RATHER THAN ASSUMED.
     *
     * This said "Spreadsheet" and handed over a CSV, which is two untruths at
     * once: a CSV is not a spreadsheet, and nobody was asked. It says Export,
     * and the format is a choice — Excel first, because that is what is open
     * on the counter machine; PDF for what gets sent to somebody; CSV for
     * whatever has to swallow it next.
     *
     * THREE WORDS, NO EXPLANATIONS. Each of these carried a line underneath
     * saying what it was — "Formatted, with the header held in place" — which
     * doubled the height of the menu to tell a pharmacist what Excel is. They
     * know. A menu is a list of things you can have, and a sentence under each
     * one makes it a page to be read before a choice that took no thought. */
    <span className="exp" ref={box}>
      <BusyButton className={`${className}${fetching ? " is-fetching" : ""}`}
                  onClick={() => setOpen((o) => !o)}
                  aria-haspopup="menu" aria-expanded={open}
                  title={title}
                  aria-busy={!!fetching}>
        <DownloadSimple size={14} /> {label}
        <CaretDown size={10} weight="bold" className="exp-caret" />
        {/* The line travels the button's own edge, so what is working is the
            thing that was pressed rather than a disc somewhere near it. */}
        {fetching && <TracingEdge />}
      </BusyButton>
      {open && (
        <span className="exp-menu" role="menu">
          <button role="menuitem" onClick={() => download("xlsx")}>
            <MicrosoftExcelLogo size={14} weight="bold" /> Excel
          </button>
          <button role="menuitem" onClick={() => download("pdf")}>
            <FilePdf size={14} weight="bold" /> PDF
          </button>
          <button role="menuitem" onClick={() => download("csv")}>
            <FileCsv size={14} weight="bold" /> CSV
          </button>
        </span>
      )}
    </span>
  );
}
