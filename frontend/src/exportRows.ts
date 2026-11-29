/** Take the rows somebody ticked away as a spreadsheet.
 *
 *  WHY THIS IS NOT THE EXPORT BUTTON ALREADY HERE
 *
 *  `ExportButton` asks the SERVER for a whole dataset: every product, every
 *  claim, every patient. It is the right thing for "give me the lot" and it is
 *  the wrong thing for "give me these eleven". A pharmacy reconciling a
 *  delivery run, or chasing six accounts, or sending one scheme's claims to a
 *  broker, wants exactly what is on their screen and exactly what they ticked.
 *
 *  So this writes the selection, from the rows the browser already holds. No
 *  request, no waiting, and it works on a filtered list, a searched list, or
 *  three rows picked out of four hundred. That is the freedom the whole-dataset
 *  export cannot give: the operator decides what leaves, not the endpoint.
 *
 *  WHAT IT WRITES
 *
 *  The column's own `value()` where it has one, which is what the table already
 *  sorts and searches on, and the raw field otherwise. Never the rendered cell:
 *  a cell is a badge, an icon, a button, a formatted date — none of which is a
 *  thing a spreadsheet can add up. The header is the column's own header, so
 *  the file reads like the screen it came from.
 */

/** A column, reduced to the two things an export needs from it. */
export interface ExportColumn<T> {
  header: string;
  value: (row: T) => unknown;
}

/** One cell, escaped for the format somebody is about to open in Excel. */
function cell(value: unknown): string {
  if (value === null || value === undefined) return "";
  const text = String(value);
  // A FORMULA IS NOT A VALUE. Excel executes a cell beginning with one of
  // these, so a product literally named "=PARACETAMOL" would be a formula on
  // open, and a malicious one is worse. Prefixed with a quote, which Excel
  // reads as "this is text" and shows exactly as typed.
  const safe = /^[=+\-@\t\r]/.test(text) ? `'${text}` : text;
  return /[",\n\r]/.test(safe) ? `"${safe.replace(/"/g, '""')}"` : safe;
}

/** The rows as comma separated values, header first. */
export function toCsv<T>(rows: T[], columns: ExportColumn<T>[]): string {
  const lines = [columns.map((c) => cell(c.header)).join(",")];
  for (const row of rows) {
    lines.push(columns.map((c) => cell(c.value(row))).join(","));
  }
  // CRLF, which is what the format actually specifies and what Excel on
  // Windows expects; this pharmacy's machines are Windows.
  return lines.join("\r\n");
}

/** A name somebody will recognise in their downloads folder a week later. */
export function fileNameFor(what: string, count: number): string {
  const when = new Date().toISOString().slice(0, 10);
  const slug = what.toLowerCase().replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "") || "rows";
  return `${slug}-${count}-${when}.csv`;
}

/**
 * Write the selection to the operator's machine.
 *
 * A BLOB AND AN OBJECT URL, not a `data:` link. A data URL carries the whole
 * file in the href, which browsers cap at a size a few hundred rows reach, and
 * which some of them refuse to download at all when it is navigated to.
 */
export function exportRows<T>(
  rows: T[], columns: ExportColumn<T>[], what: string,
  /** How to put the bytes on the machine.
   *
   *  THE DESKTOP SHELL HAS TO DO IT. The anchor click below works in a
   *  browser and does nothing at all in a WebView - no downloads folder, no
   *  download manager, no error - so every ticked-rows export was a dead
   *  button on every till. `downloads.tsx` already knew this and said so in
   *  a comment; this function was written without it.
   *
   *  Optional, and the anchor stays as the fallback, because this is also
   *  called from places that are not inside the provider and a CSV must not
   *  depend on one. A caller that has `useDownloads()` passes its `saveBlob`
   *  and gets the shell save, the job on the list and the toast. */
  save?: (body: Blob, named: string, what: string) => Promise<boolean>,
): number {
  if (!rows.length) return 0;
  // The byte order mark. Without it Excel reads the file as the machine's
  // code page and a patient called Mugwagwa‑Ncube comes out mangled.
  const blob = new Blob(["﻿" + toCsv(rows, columns)],
                        { type: "text/csv;charset=utf-8" });
  const named = fileNameFor(what, rows.length);
  if (save) {
    void save(blob, named, what);
    return rows.length;
  }
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = named;
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Released on the next turn of the loop: revoking it synchronously races the
  // download on some browsers and produces an empty file.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return rows.length;
}

/** A column name a person will recognise, from the field it came from.
 *
 *  `quantity_outstanding` becomes "Quantity outstanding". Not as good as a
 *  hand-written header and much better than nothing, which is what the
 *  alternative was: forty-six tables left without an export because each one
 *  needed somebody to sit down and name its columns.
 */
function humanise(key: string): string {
  const words = key.replace(/_/g, " ").replace(/([a-z])([A-Z])/g, "$1 $2")
    .trim().toLowerCase();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

/**
 * Every plain fact on a row, as columns, in the order the row declares them.
 *
 * WHY A TABLE'S OWN COLUMNS ARE NOT ALWAYS THE RIGHT ANSWER
 *
 * A screen shows what somebody needs at a glance. A spreadsheet is opened to
 * do something the screen could not: reconcile against a delivery note, send a
 * broker a list, work out why a month is short. The fields the screen left out
 * are often exactly the ones that question needs, and the row already carries
 * them.
 *
 * So this takes everything scalar and leaves out what cannot survive the trip:
 * nested objects, arrays, and functions. An id stays, because the one thing
 * somebody does with an exported row is come back and find it.
 */
export function fieldsOf<T extends Record<string, unknown>>(
  rows: T[],
): ExportColumn<T>[] {
  const first = rows.find((r) => r && typeof r === "object");
  if (!first) return [];
  return Object.keys(first)
    .filter((key) => {
      const v = first[key];
      return v === null || v === undefined
        || ["string", "number", "boolean"].includes(typeof v);
    })
    .map((key) => ({
      header: humanise(key),
      value: (row: T) => {
        const v = row[key];
        // A boolean is "yes" or "no" in a spreadsheet; TRUE and FALSE are
        // what a formula produces, not what a person reads.
        if (typeof v === "boolean") return v ? "yes" : "no";
        return v as unknown;
      },
    }));
}
