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
): number {
  if (!rows.length) return 0;
  // The byte order mark. Without it Excel reads the file as the machine's
  // code page and a patient called Mugwagwa‑Ncube comes out mangled.
  const blob = new Blob(["﻿" + toCsv(rows, columns)],
                        { type: "text/csv;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = fileNameFor(what, rows.length);
  document.body.appendChild(a);
  a.click();
  a.remove();
  // Released on the next turn of the loop: revoking it synchronously races the
  // download on some browsers and produces an empty file.
  setTimeout(() => URL.revokeObjectURL(url), 1000);
  return rows.length;
}
