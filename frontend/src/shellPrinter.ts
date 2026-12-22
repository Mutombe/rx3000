/** Printing through the desktop shell, with no dialog.
 *
 *  The shell can hand bytes to the Windows spooler; a browser cannot, because
 *  `window.print()` always asks. So a till running the desktop app prints its
 *  labels the instant a sale completes, and a browser tab falls back to the
 *  dialog: the same document either way.
 *
 *  Which printer is a per-machine choice, not a per-pharmacy one: the label
 *  roll is plugged into this till and called whatever Windows calls it here.
 *  It is kept in local storage for that reason, and nowhere near the database.
 */
import { layoutOn, rasteriseLines } from "./linesRaster";
import type { PharmacyIdentity } from "./hooks/usePharmacy";
import { Said } from "./api";
import { labelLines, quoteLabelLines, receiptLines }
  from "./deviceAgent";
import { drawerPulse, render, type Line, type Raster, dotsAcross, rasterise,
         MARGIN_CHARS } from "./escpos";
import { tookCash } from "./howPaid";
import { barcodePdf, labelPdf, quotePages, type Quote }
  from "./labelPdf";
import { artOfQuotePage, rasteriseArt,
  graphicField, labelZpl, rasterise as rasteriseLabel,
         rasteriseTyped, typedZpl, zplBytes }
  from "./labelZpl";
import { readStored, writeStored } from "./storage";
import type { Label, Sale } from "./types";

const CHOSEN = "label_printer";
const WIDTH = "label_printer_width";
const STICKER = "label_sticker_mm";
const MODE = "label_printer_mode";
//: Which pin of the printer's DK socket the drawer's coil is wired to. Two on
//: almost every drawer sold, five on a handful of older Epson ones, and the
//: wrong one does nothing at all — no error, no noise, a drawer that stays
//: shut. Per machine, like the printer itself, because it is a fact about the
//: cable behind this till and not about the pharmacy.
const DRAWER_PIN = "cash_drawer_pin";

/** The kinds of thing this pharmacy prints, and what each one is called.
 *
 *  `label` keeps the original storage key, so a till that already chose a roll
 *  carries on using it with nothing to set up. The rest fall back to it, which
 *  means one printer still works for everything until somebody says otherwise.
 */
export type DocKind = "label" | "receipt" | "price" | "delivery" | "claim" | "barcode";

export const DOC_KINDS: { kind: DocKind; name: string; hint: string; paper: "roll" | "page" }[] = [
  { kind: "label", name: "Dispensing label", paper: "roll",
    hint: "The sticker that goes on the box." },
  { kind: "receipt", name: "Receipt", paper: "roll",
    hint: "The tax invoice the customer takes away, when the money is taken here." },
  { kind: "price", name: "Price label", paper: "roll",
    hint: "What something costs, for somebody deciding whether to buy it." },
  { kind: "delivery", name: "Delivery label", paper: "roll",
    hint: "Name, address and script number, for the driver." },
  { kind: "claim", name: "Claim copy", paper: "page",
    hint: "A4. The copy that goes in the file or to the funder." },
  { kind: "barcode", name: "Script barcode", paper: "roll",
    hint: "A second sticker carrying only the barcode. The dispensing label "
        + "already has one along its bottom, so this is for a pack that needs "
        + "the number somewhere else." },
];

function keyFor(kind: DocKind): string {
  return kind === "label" ? CHOSEN : `printer_${kind}`;
}

/** Nothing is routed here, said so somebody knows which setting to open.
 *
 *  One sentence, naming the document in the words the settings page uses and
 *  the place to fix it. These were four different sentences, two of which said
 *  only "this document", which is no help to somebody who has just pressed
 *  Dispense and does not know a claim copy from a price ticket.
 */
function noPrinter(kind: DocKind): Error {
  const said = DOC_KINDS.find((d) => d.kind === kind)?.name.toLowerCase()
    ?? "document";
  // WHY, AND NOT ONLY WHAT.
  //
  // This sentence was reported from a counter as happening "even when the
  // printer is set by default, even just after selecting it", and there was no
  // way to tell from it which of three different states the till was in: a
  // setting nobody filled in, a machine that had not been asked yet, or a
  // machine that was asked and found nothing it would print a label on. They
  // need three different actions and the message named none of them.
  const chosen = readStored(CHOSEN);
  const why = chosen
    ? `${chosen} is set as the label roll but nothing is routed for this.`
    : adopted
      ? `${adopted} was worked out for labels but this kind does not follow it.`
      : known.length
        ? `${known.length} printer(s) were found and none of them is a label `
          + `roll this till would print on by itself.`
        : "This till has not been able to read a printer list from Windows.";
  return new Said(
    `No printer is set for the ${said} on this till. ${why} `
    + `Choose one under This till, Printers.`);
}

/** The label roll: what somebody chose, or what the machine worked out.
 *
 *  Two answers in one function because every caller wants the same thing —
 *  "where does a label go on this till" — and only the settings screen cares
 *  which of the two it is. A human choice always wins and is never overwritten
 *  by what was worked out; see `adoptPrinter`.
 */
export function labelPrinter(): string {
  return readStored(CHOSEN) || adopted;
}

/** Which printer this kind goes to. Falls back to the label roll.
 *
 *  The fallback is what makes this safe to ship: a till that has only ever
 *  chosen one printer keeps printing everything on it, exactly as before, and
 *  nothing has to be configured for the upgrade to be invisible.
 *
 *  `||` rather than `??`, which was a quiet fault: choosing "Same as the
 *  dispensing label" in the settings WRITES an empty string, and an empty
 *  string is a stored value, so the fallback never ran and that kind printed
 *  nowhere. The setting says in words that empty means "follow the roll", so
 *  empty has to mean that here.
 *
 *  WHAT THE MACHINE WORKED OUT IS A LABEL ROLL, AND ONLY A LABEL ROLL.
 *
 *  A printer somebody CHOSE is a statement about this pharmacy and everything
 *  may fall back to it, which is the paragraph above. A printer the machine
 *  worked out is a reading of a driver that said "ZPL", and a receipt sent to
 *  a Zebra as ESC/POS is a job the printer takes and discards: nothing comes
 *  out, nothing says so, and the customer is standing there without a receipt.
 *  So the last line is not `labelPrinter()`.
 */
export function printerFor(kind: DocKind): string {
  const own = readStored(keyFor(kind));
  if (own) return own;
  const chosen = readStored(CHOSEN);
  if (chosen) return chosen;
  return kind === "label" ? adopted : "";
}

/** Point one kind of document at a printer. "" means "follow the label roll". */
export function routeTo(kind: DocKind, printer: string) {
  writeStored(keyFor(kind), printer);
}

/** What has been set explicitly, as against inherited from the label roll. */
export function explicitRoute(kind: DocKind): string {
  return readStored(keyFor(kind)) ?? "";
}

interface Bridge {
  core?: { invoke: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T> };
  invoke?: <T>(cmd: string, args?: Record<string, unknown>) => Promise<T>;
}

function bridge(): Bridge | null {
  const shell = (globalThis as unknown as { __TAURI__?: Bridge }).__TAURI__;
  return shell ?? null;
}

/** True when this is the desktop app rather than a browser tab. */
export function canPrintDirect(): boolean {
  const shell = bridge();
  return Boolean(shell?.core?.invoke || shell?.invoke);
}

async function invoke<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  const shell = bridge();
  const call = shell?.core?.invoke ?? shell?.invoke;
  if (!call) throw new Said("This is not the desktop application.");
  return call<T>(cmd, args);
}

/** The same bridge, for a shell command that is not about printing.
 *
 *  The fingerprint reader is read by the shell for the same reason the label
 *  roll is - a web page cannot reach either - and it has no business owning a
 *  second copy of this plumbing. See `reader.ts`. */
export function invokeShell<T>(cmd: string, args?: Record<string, unknown>): Promise<T> {
  return invoke<T>(cmd, args);
}

/** A printer as Windows describes it. The driver is what says which language
 *  it speaks, so it is carried rather than thrown away. */
export interface PrinterInfo { name: string; driver: string; port: string }

/** What Windows last said about the printers on this machine.
 *
 *  Held because printing has to decide which language to speak and cannot
 *  wait on an enumeration in the middle of a dispense. Filled the first time
 *  the printer list is asked for, which every screen that prints does on the
 *  way in.
 */
let known: PrinterInfo[] = [];

export function describe(printer: string): PrinterInfo {
  return known.find((p) => p.name === printer)
    ?? { name: printer, driver: "", port: "" };
}

/** Every printer Windows can see on this machine, with its driver. */
export async function listPrinterInfo(): Promise<PrinterInfo[]> {
  if (!canPrintDirect()) return [];
  try {
    const found = await invoke<PrinterInfo[]>("list_printers");
    // An older shell answered with plain names. Accept both rather than lose
    // the printer list to a version mismatch.
    known = found.map((p) => typeof p === "string"
      ? { name: p as unknown as string, driver: "", port: "" } : p);
    return known;
  } catch {
    // A shell that cannot enumerate is not a failure worth a message: the
    // application simply offers the print dialog instead.
    return [];
  }
}

/** Every printer Windows can see on this machine. Empty in a browser. */
export async function listPrinters(): Promise<string[]> {
  return (await listPrinterInfo()).map((p) => p.name);
}

/** Which printer this till sends labels to, if somebody has chosen one.
 *
 *  Deliberately NOT `labelPrinter`: this is the setting, and the settings
 *  screen has to be able to show an empty box where nobody has chosen
 *  anything, even while labels are already coming off a roll the machine
 *  worked out for itself.
 */
export function chosenPrinter(): string {
  return readStored(CHOSEN) ?? "";
}

export function choosePrinter(name: string, width = 32) {
  writeStored(CHOSEN, name);
  writeStored(WIDTH, String(width));
}

/** How many characters fit across a roll of this width in millimetres.
 *
 *  THE SAME PRINCIPLE AS THE DRAWN LABELS, IN THE UNIT A THERMAL ROLL
 *  SPEAKS. `labelPdf` measures millimetres and sets the largest type that
 *  fits the paper; an ESC/POS sticker has no type size to choose - it has
 *  a column count.
 *
 *  A Font A character is 12 dots wide and these printers are 203dpi, eight
 *  dots to the millimetre, so a character is 1.5mm. One column is held
 *  back for the margin the head cannot reach.
 *
 *  Floors and ceilings for the same reason the drawn labels have them: a
 *  sticker with eight columns is not a sticker, and one with ninety is a
 *  receipt roll somebody has set up as a label.
 */
export function charsAcross(wideMm: number): number {
  return Math.max(24, Math.min(64, Math.floor(wideMm / 1.5) - 1));
}

export function printerWidth(): number {
  const stored = Number(readStored(WIDTH));
  if (Number.isFinite(stored) && stored > 0) return stored;
  // FROM THE PAPER, NOT FROM A CONSTANT. This fell back to a flat 32
  // whatever roll was loaded, so a pharmacy that set its sticker to 56mm
  // and never opened the other setting printed every delivery and quote
  // label five characters narrow, with the margin on one side. Two
  // settings that have to agree, and only one of them was being asked.
  return charsAcross(sticker().wide);
}

/** The characters a line may actually use, once the margins have their share.
 *
 *  `printerWidth` is the roll: how many characters the head can lay down edge
 *  to edge. A slip wants white down both sides, so what a line may use is that
 *  less a margin twice — and everything that lays out a line has to agree
 *  about which of the two numbers it is working in, or the right-aligned
 *  column lands two characters past the paper.
 */
export function textWidth(): number {
  return Math.max(16, printerWidth() - MARGIN_CHARS * 2);
}

/** HOW THIS TILL'S LABEL PRINTER IS DRIVEN.
 *
 *  "zpl"   the label is drawn at the printer's own resolution and sent as a
 *          ZPL graphic, straight to the spooler in RAW mode. This is what a
 *          Zebra speaks. Nothing has to be installed on the till for it to
 *          work, because the driver is bypassed entirely.
 *
 *  "page"  the label is drawn straight onto the printer through its own
 *          Windows driver, as a picture: the right answer for any printer
 *          Windows can see, and it needs nothing installed on the till.
 *
 *          It used to be a small PDF handed to Windows to print, which needs
 *          the "printto" verb registered by whatever owns PDFs. On Windows 11
 *          that is Edge, and Edge does not register it, so this route failed
 *          on a stock machine and the dispensary fell back to the browser's
 *          print dialog — on a till that HAD chosen a printer. See
 *          `print_raster` in the shell.
 *
 *  "raw"   the label is ESC/POS bytes written straight to the spooler. Faster
 *          and what a receipt-style thermal head wants, and complete nonsense
 *          to a printer that speaks ZPL — it prints blank or prints rubbish,
 *          and never says which.
 *
 *  "auto"  work it out from what Windows says the printer is, which is the
 *          default and what a pharmacy should never have to think about. A
 *          label printer announces itself: this one is called
 *          "ZDesigner ZD421-203dpi ZPL", which names the language and the
 *          resolution. Asking a pharmacist to pick a printer language is
 *          asking a question the machine already knows the answer to.
 */
export type LabelMode = "auto" | "zpl" | "page" | "raw";

export function labelMode(): LabelMode {
  const stored = readStored(MODE);
  return stored === "raw" || stored === "page" || stored === "zpl" ? stored : "auto";
}

export function setLabelMode(mode: LabelMode) {
  writeStored(MODE, mode);
}

/** What a printer's own name and driver say about it.
 *
 *  Windows names a label printer after its driver, and a label driver names
 *  its language and usually its resolution: "ZDesigner ZD421-203dpi ZPL",
 *  "ZDesigner GK420d (EPL)", "TSC TTP-244". So the answer is already on the
 *  machine and nobody needs to be asked for it.
 *
 *  Deliberately narrow. Claiming a printer speaks ZPL when it does not means
 *  sending it bytes it will print as rubbish, so anything not recognised is
 *  left alone and takes the route it took before.
 */
export type Language = "zpl" | "unknown";

export function languageOf(printer: string, driver = ""): Language {
  const said = `${printer} ${driver}`.toLowerCase();
  // EPL is the older Zebra language and is NOT ZPL: a printer in EPL mode
  // ignores ZPL completely. Named first so "ZDesigner GK420d (EPL)" is not
  // caught by the Zebra rule underneath it.
  if (/\bepl\b|\beltron\b/.test(said)) return "unknown";
  if (/\bzpl\b|zdesigner|zebra/.test(said)) return "zpl";
  return "unknown";
}

/** The printer's resolution in dots per inch.
 *
 *  Read off the name where it says so, which a label driver almost always
 *  does, and 203 otherwise because that is what the overwhelming majority of
 *  label printers in a pharmacy are. Getting this wrong does not produce a
 *  wrong label; it produces one printed at the wrong size, which is visible
 *  immediately and fixable in the printer settings.
 */
export function dpiOf(printer: string, driver = ""): number {
  const found = /(\d{3})\s*dpi/i.exec(`${printer} ${driver}`);
  const dpi = found ? Number(found[1]) : 0;
  return dpi === 203 || dpi === 300 || dpi === 600 ? dpi : 203;
}

/** THE PRINTER NOBODY CHOSE.
 *
 *  Everything above is the setting. This is what happens when there is no
 *  setting, which on a fresh install is every till in the pharmacy: the label
 *  printer is "not chosen.", so the first script dispensed opens a Windows
 *  print dialog in front of a patient, and does so again for every script
 *  after it until somebody finds This till, Printers.
 *
 *  That question has an answer the machine already holds. Windows names a
 *  label printer after its driver and the driver names the make, so a roll
 *  announces itself; and where it does not, the printer the dialog would have
 *  PRE-SELECTED is the Windows default — so sending the document straight
 *  there is what pressing Enter in that dialog does, without the keystroke.
 *
 *  Three rules, and the third is as important as the other two: where the
 *  machine cannot tell, it says nothing and the dialog opens as before. A
 *  guess that prints a patient's label on the wrong counter's roll is worse
 *  than a dialog.
 *
 *  Held in memory and never written down. It is a reading of what is plugged
 *  in now, and a stored copy would outlive the printer it named — the one
 *  fault this is meant to prevent, in slower motion.
 */
let adopted = "";

/** What the machine worked out, as against what somebody chose. Empty where
 *  nothing was worked out, or where a person has chosen. */
export function adoptedPrinter(): string {
  return readStored(CHOSEN) ? "" : adopted;
}

/** Forget everything this machine was asked about its printers.
 *
 *  For the settings screen, where somebody has just plugged a roll in and is
 *  looking at the screen that ought to notice, and for a guard that has to
 *  start each case on a machine nobody has configured. Everything here is a
 *  reading of the hardware, so the only honest way to refresh it is to throw
 *  it away and ask again.
 */
export function forgetPrinters() {
  known = [];
  adopted = "";
  itsDefault = null;
  working = null;
}

/** Forget, and have the answer back before anybody can act on its absence.
 *
 *  `forgetPrinters` empties what the till worked out in the same instant it is
 *  called, and the settings screen calls it on the way in - so for as long as
 *  the re-reading takes, that screen is the one place in the application most
 *  likely to be asked to print and least able to say where. Pressing Test
 *  label in that window got "no printer is set" with a printer named on the
 *  screen above it.
 *
 *  Nothing here is new work: re-adoption was already being kicked off by the
 *  screen. What changes is that the promise is returned, so the screen can
 *  wait for it instead of racing it.
 */
export function readPrintersAgain(): Promise<string> {
  forgetPrinters();
  return adoptPrinter();
}

/** A printer that is not a printer: it writes a file or asks for a filename.
 *
 *  Named because adopting one is the worst outcome available here. "Microsoft
 *  Print to PDF" is the default printer on a great many Windows machines, and
 *  a dispensing label silently written to a PDF — or, worse, a Save As dialog
 *  in front of a patient — is not printing automatically by any reading.
 */
function isVirtual(p: PrinterInfo): boolean {
  const said = `${p.name} ${p.driver}`.toLowerCase();
  const port = p.port.toLowerCase();
  if (/portprompt:|^file:|^nul:|shrfax:/.test(port)) return true;
  return /print to pdf|xps|onenote|fax|pdf24|cutepdf|adobe pdf|bullzip|dopdf|pdfcreator|\bpdf printer\b/
    .test(said);
}

/** True where the printer's own name and driver say it is a label roll.
 *
 *  Deliberately a list of makes rather than the word "label", because what
 *  Windows shows is the DRIVER's name: "ZDesigner ZD421-203dpi ZPL",
 *  "TSC TTP-244 Pro", "DYMO LabelWriter 450". A pharmacy that renamed its roll
 *  to "Counter 2" still has that driver underneath it.
 *
 *  A receipt printer is NOT matched. It is also a thermal roll and it is also
 *  by the counter, but the paper in it is receipt paper, and a pharmacy with
 *  both would find its labels on the receipt roll. Where it is the only
 *  printer on the machine the rule below picks it up anyway, which is the case
 *  where there is nothing else it could have meant.
 */
export function looksLikeLabelRoll(p: PrinterInfo): boolean {
  const said = `${p.name} ${p.driver}`.toLowerCase();
  if (isVirtual(p)) return false;
  return /zdesigner|zebra|\bzpl\b|\bepl\b|\btsc\b|godex|argox|\bsato\b|intermec|labelwriter|brother ql|\bql-\d|citizen cl-|bixolon slp|\blabel\b/
    .test(said);
}

/** The printer Windows would have used if nobody chose one.
 *
 *  Asked of the shell once per run and remembered, because the answer is a
 *  machine setting and this is consulted in the middle of a dispensing.
 *  Empty on an older shell that has no such command, which is why the failure
 *  is swallowed: a till that has not been updated keeps the behaviour it had.
 */
let itsDefault: string | null = null;

export async function defaultPrinter(): Promise<string> {
  if (itsDefault !== null) return itsDefault;
  if (!canPrintDirect()) { itsDefault = ""; return ""; }
  try {
    itsDefault = (await invoke<string>("default_printer")) || "";
  } catch {
    itsDefault = "";
  }
  return itsDefault;
}

/** Work out which printer the labels should come off, and remember it.
 *
 *  Returns the printer, or empty where the machine cannot tell — which is the
 *  signal to open the dialog. Never overwrites a choice somebody made.
 */
export function adoptPrinter(): Promise<string> {
  const chosen = readStored(CHOSEN);
  if (chosen) return Promise.resolve(chosen);
  if (!canPrintDirect()) return Promise.resolve("");
  if (adopted) return Promise.resolve(adopted);
  // ONE ENUMERATION, HOWEVER MANY ASK.
  //
  // Startup asks so the screens can SAY where a label goes, and the screen
  // that has a printer button on it asks on the way in, and the two land in
  // the same millisecond. Each then found nothing remembered and went off to
  // Windows: two printer enumerations and two default lookups on every till,
  // for one answer. The promise is held, not the result, so the second caller
  // waits on the first instead of starting again.
  //
  // The promise and not the value, because the value is the thing being
  // worked out.
  working ??= work().finally(() => { working = null; });
  return working;
}

let working: Promise<string> | null = null;

async function work(): Promise<string> {
  const all = known.length ? known : await listPrinterInfo();
  const real = all.filter((p) => !isVirtual(p));
  const rolls = real.filter(looksLikeLabelRoll);
  const theirs = await defaultPrinter();

  // One roll on the machine: there is nothing else it could be.
  if (rolls.length === 1) adopted = rolls[0].name;
  // Several rolls: only the default breaks the tie. Two counters with a roll
  // each is a real arrangement and guessing between them is how a patient's
  // label prints in another room.
  else if (rolls.length > 1) adopted = rolls.find((p) => p.name === theirs)?.name ?? "";
  // No roll at all: the printer the dialog would have offered first, and
  // failing that the only printer there is.
  else adopted = real.find((p) => p.name === theirs)?.name
    ?? (real.length === 1 ? real[0].name : "");

  return adopted;
}

/** Where a label is about to go, having asked the machine if nobody has said.
 *
 *  The one call a screen should make before printing a label. Everything that
 *  prints labels used to ask `labelsGoStraightToRoll`, which can only read
 *  what is already known and therefore answered "no printer" on every till
 *  that had never opened the settings — the whole of the fault this fixes.
 */
export async function labelRouteReady(): Promise<string> {
  const now = printerFor("label");
  if (now) return now;
  return adoptPrinter();
}

/** The sticker on the roll, in millimetres. The label is drawn to this, so it
 *  is the one measurement that has to match the physical paper. */
export function sticker(): { wide: number; tall: number } {
  const [w, h] = String(readStored(STICKER) ?? "").split("x").map(Number);
  return Number.isFinite(w) && Number.isFinite(h) && w > 0 && h > 0
    ? { wide: w, tall: h }
    : { wide: 58, tall: 42 };
}

/** HOW MANY ROWS OF TEXT ONE STICKER HOLDS ON THIS TILL.
 *
 *  The question a label BUILDER has to be able to ask. Without it a builder
 *  writes whatever it thinks a delivery label should say, the drawing splits
 *  it across however many stickers that turns out to need, and nothing
 *  anywhere notices: a live roll produced a delivery label whose patient and
 *  address were on one sticker and whose script number was on the next, and
 *  a driver sticks ONE of those on the bag.
 *
 *  Answered from the same `layoutOn` the drawing itself uses, so the budget a
 *  builder trims to and the room it actually gets cannot drift apart.
 *
 *  The ESC/POS fallback has no sticker - it streams lines at whatever the
 *  roll feeds - so this is advisory there rather than a limit. Trimming to it
 *  anyway is right: a continuous roll is not a reason to print a driver four
 *  lines they did not need.
 */
export function stickerRows(): number {
  const printer = printerFor("label");
  const dpi = resolvedLabelMode(printer) === "zpl"
    ? dpiOf(printer, describe(printer).driver)
    : pageDpi(printer, describe(printer).driver);
  return layoutOn(sticker(), textWidth(), dpi).rows;
}

export function setSticker(wide: number, tall: number) {
  writeStored(STICKER, `${wide}x${tall}`);
}

/** Send a rendered page document to a printer by name, with no dialog.
 *
 *  Separate from `printLines` because it is a different thing entirely. That
 *  sends RAW bytes — ESC/POS — which is what a thermal roll speaks and what an
 *  A4 laser cannot render at all: it would print the escape codes as text, or
 *  eject a hundred blank pages, both of which have happened to somebody.
 *
 *  A page document is handed over as a file and Windows chooses the driver.
 */
export async function printPage(bytes: Uint8Array | ArrayBuffer,
                                kind: DocKind = "claim"): Promise<void> {
  const printer = await routeFor(kind);
  if (!printer) throw noPrinter(kind);
  const data = Array.from(
    bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes));
  await invoke<number>("print_page", { printer, data });
}

/** True when this kind will go straight to a printer with no dialog.
 *
 *  SYNCHRONOUS, AND THEREFORE ONLY EVER A HINT. It can read what is already
 *  known and nothing else, so on a till that has not yet asked Windows it
 *  answers no. Fine for drawing a line of help text, wrong for deciding
 *  whether to print: `willPrintDirectly` is the one to decide on.
 */
export function goesStraightToPrinter(kind: DocKind = "label"): boolean {
  return canPrintDirect() && Boolean(printerFor(kind));
}

/** Where this kind goes, having asked the machine if nobody has said.
 *
 *  THE SAME FAULT, THROUGH FIVE OTHER DOORS.
 *
 *  `labelsGoStraightToRoll` was removed from this module for reading the
 *  setting rather than asking the machine, and `labelRouteReady` was written
 *  to replace it. Only `labelRun` was moved onto it. Every function that
 *  actually sends something to a printer went on resolving synchronously
 *  through `printerFor`, which returns the worked-out roll from a variable
 *  held in memory - empty until adoption has run, and emptied again by
 *  `forgetPrinters` every single time the Printers screen is opened.
 *
 *  So: open This till, Printers, choose a roll, press Test label, and the test
 *  could throw "no printer is set" while the screen behind it displayed the
 *  printer it had just been given. Re-adoption was in flight. The same gap
 *  swallowed the first label of a shift on any till that relied on the Windows
 *  default rather than an explicit choice.
 *
 *  Adoption decides the LABEL ROLL only, which is why this re-reads
 *  `printerFor` afterwards rather than returning what adoption found: a
 *  receipt must never be sent to a roll that was guessed from a driver name.
 *  See `printerFor`.
 */
export async function willPrintDirectly(kind: DocKind = "label"): Promise<boolean> {
  if (!canPrintDirect()) return false;
  return Boolean(await routeFor(kind));
}

export async function routeFor(kind: DocKind): Promise<string> {
  const now = printerFor(kind);
  if (now) return now;
  await adoptPrinter();
  return printerFor(kind);
}

/* `labelsGoStraightToRoll` was here, and it is gone rather than kept for
   compatibility. It answered "will a label print without a dialog" by reading
   `chosenPrinter` — the SETTING — so on every till where nobody had opened the
   settings screen it said no, and three screens believed it. A function that
   answers the right question with the wrong fact is worse than no function:
   its name is a promise. `labelRun.labelRoute` answers it by asking the
   machine. */

/** Print one label. Throws with the printer's own complaint if it refuses.
 *
 *  `kind` chooses the printer. It defaults to the dispensing label so every
 *  existing caller keeps its behaviour without being edited.
 */
/** The kinds that come off the label roll as stickers.
 *
 *  A receipt is not one of them, and that is the whole point of the list: a
 *  receipt printer is an ESC/POS printer and there is no ambiguity about its
 *  language, so nothing below may touch it. These four are stickers, and a
 *  sticker speaks whatever the roll speaks.
 */
const STICKER_KINDS: DocKind[] = ["label", "price", "delivery", "barcode"];

/** A STICKER FOLLOWS THE ROLL'S OWN LANGUAGE. THE COST OF IT NOT DOING SO.
 *
 *  `printLines` renders ESC/POS and sends it RAW, which is right for a receipt
 *  and was applied to every sticker that was not the dispensing label. The
 *  dispensing label alone asked `resolvedLabelMode` first, through
 *  `printLabelsDirect`; the price, delivery and barcode stickers asked
 *  nothing.
 *
 *  On a roll driven as ZPL, ESC/POS is not a language the printer has. It
 *  takes the job, prints nothing, says nothing — `printerFor` has a paragraph
 *  about exactly this — and an unterminated escape can leave it waiting for
 *  the rest of a command that is never coming, with every job behind it queued
 *  behind the stuck one. The dispensing label then stops printing too, and so
 *  does the test label in the printer settings, and nothing on screen is
 *  wrong: the spooler accepted all of it.
 *
 *  So this draws the lines, as the designed sticker is drawn, and sends them
 *  the way the roll is already being spoken to.
 */
async function printStickerAsPicture(printer: string, lines: Line[],
                                     copies: number,
                                     mode: "zpl" | "page"): Promise<number> {
  const paper = sticker();
  const info = describe(printer);
  const dpi = mode === "zpl" ? dpiOf(printer, info.driver)
    : pageDpi(printer, info.driver);
  const pictures = rasteriseLines(lines, paper, textWidth(), dpi);
  let done = 0;
  for (let i = 0; i < Math.max(1, copies); i += 1) {
    for (const picture of pictures) {
      if (mode === "zpl") {
        await invoke<number>("print_raw", {
          printer,
          data: Array.from(zplBytes([
            "^XA", "^LH0,0",
            `^PW${picture.width}`, `^LL${picture.height}`,
            "^FO0,0", graphicField(picture), "^FS", "^XZ",
          ].join("\n"))),
        });
      } else {
        await invoke<void>("print_raster", {
          printer,
          width: picture.width,
          height: picture.height,
          wideMm: paper.wide,
          tallMm: paper.tall,
          bits: Array.from(flatten(picture)),
        });
      }
      done += 1;
    }
  }
  return done;
}

/** How many ESC/POS characters fit across a sticker of this width.
 *
 *  ONLY FOR THE "raw" FALLBACK, where the head takes bytes and not pictures
 *  and there is nothing to measure with. A built-in Font A character is 12
 *  dots wide, which at 203 dots to the inch is 1.5mm - so a 58mm sticker
 *  holds 38, not the 40 the receipt roll was handing it, and a 38mm roll
 *  holds 23. Taking the count from `textWidth()` meant the quote was laid
 *  out for the receipt printer and printed on the labels.
 *
 *  A character shaved off each side, because a die-cut sticker is never
 *  exactly where the roll thinks it is.
 */
function labelColumns(paper: { wide: number }): number {
  const ESCPOS_CHAR_MM = 1.5;
  return Math.max(16, Math.floor(paper.wide / ESCPOS_CHAR_MM) - 2);
}

/** The quote as characters, for a roll that can only take characters. */
function quoteFallbackLines(q: Quote, paper: { wide: number }): Line[] {
  return quoteLabelLines({
    lines: q.lines,
    admin: q.admin, gross: q.gross, levy: q.levy,
    scheme: q.scheme, patient: q.patient, rx_number: q.rx_number,
    quoted_by: q.quoted_by, holds_days: q.holds_days,
    pharmacy_name: q.pharmacy_name, pharmacy_address: q.pharmacy_address,
    pharmacy_phone: q.pharmacy_phone, quoted_at: q.quoted_at,
    stored: q.stored,
  }, labelColumns(paper));
}

/** A PRICE QUOTE, DRAWN RATHER THAN TYPED.
 *
 *  WHY THIS DOES NOT GO THROUGH `printLines`. That renders a `Line[]` - text
 *  padded to a column count - and the column count it uses is `textWidth()`,
 *  which is the RECEIPT roll's width less the receipt's margins. A die-cut
 *  label is a different piece of paper and has no reason to share either
 *  number. The photograph that prompted this shows what it costs: the quote
 *  clipped at both edges, and its shop block printed on the sticker after the
 *  one carrying the quote, because characters on a grid have no page.
 *
 *  `quotePages` lays the quote out in millimetres against the sticker the
 *  pharmacy actually loaded, measures every column with the real face, and
 *  breaks it where the paper ends. So this sends one picture per sticker.
 *
 *  WHAT IT FALLS BACK TO, AND WHAT THAT COSTS. On a roll set to "raw" there
 *  is no picture route - the head takes ESC/POS and nothing else - so the old
 *  `Line[]` path is still there behind it. That path is now laid out to the
 *  label's own width rather than the receipt's, which is as close to right as
 *  a character grid gets on a die-cut sticker. It is a fallback, not a
 *  second design.
 */
export async function printQuote(q: Quote, copies = 1): Promise<number> {
  const printer = await routeFor("price");
  if (!printer) throw noPrinter("price");
  if (known.length === 0) await listPrinterInfo();
  const paper = sticker();
  const mode = resolvedLabelMode(printer);
  const pages = quotePages(q, paper);
  if (!pages.length) throw new Said("That quote will not fit the label roll "
                                    + "this till is set to. This till > "
                                    + "Printers.");
  if (mode === "raw") return printLines(quoteFallbackLines(q, paper), copies,
                                        "price");

  const info = describe(printer);
  const dpi = mode === "zpl" ? dpiOf(printer, info.driver)
    : pageDpi(printer, info.driver);
  let done = 0;
  for (let i = 0; i < Math.max(1, copies); i += 1) {
    for (const page of pages) {
      const picture = rasteriseArt(artOfQuotePage(page, paper), paper, dpi);
      if (mode === "zpl") {
        await invoke<number>("print_raw", {
          printer,
          data: Array.from(zplBytes([
            "^XA", "^LH0,0",
            `^PW${picture.width}`, `^LL${picture.height}`,
            "^FO0,0", graphicField(picture), "^FS", "^XZ",
          ].join("\n"))),
        });
      } else {
        await invoke<void>("print_raster", {
          printer,
          width: picture.width,
          height: picture.height,
          wideMm: paper.wide,
          tallMm: paper.tall,
          bits: Array.from(flatten(picture)),
        });
      }
      done += 1;
    }
  }
  return done;
}

export async function printLines(lines: Line[], copies = 1,
                                 kind: DocKind = "label",
                                 openDrawer = false): Promise<number> {
  const printer = await routeFor(kind);
  if (!printer) throw noPrinter(kind);
  // A sticker goes out in the roll's language, whatever that is. Never when a
  // drawer kick is riding on the job: that is a receipt, the pulse is ESC/POS
  // bytes on the end of an ESC/POS stream, and a picture has nowhere to put
  // it. See `STICKER_KINDS` and `printStickerAsPicture`.
  if (!openDrawer && STICKER_KINDS.includes(kind)) {
    // The driver is unknown until Windows has been asked, and the language
    // would otherwise be guessed from the printer's name. One enumeration per
    // run, as `printLabelsDirect` does it, for the same reason.
    if (known.length === 0) await listPrinterInfo();
    const mode = resolvedLabelMode(printer);
    if (mode !== "raw") {
      try {
        return await printStickerAsPicture(printer, lines, copies, mode);
      } catch (e) {
        // A SHELL THAT PREDATES `print_raster`, or a machine with no canvas.
        //
        // Falling through to ESC/POS is the old behaviour, which is wrong on a
        // ZPL roll — but a pharmacy mid-upgrade is better served by the route
        // that at least worked on its page printers than by no sticker at all.
        if (mode === "zpl" || !unknownCommand(e)) throw e;
      }
    }
  }
  const width = textWidth();
  const payload = Array.from(render(lines, width));
  // ON THE END OF THE SAME JOB, not a second one. The drawer's coil hangs off
  // this printer, so the kick is bytes in this stream; sending it separately
  // would mean a second spool, and a spooler under load is free to put the
  // two in either order — the drawer flying open before the slip has started
  // printing is how a cashier comes to hand over change for the sale before.
  // On the end rather than the front so the paper is out when the bolt goes.
  if (openDrawer) payload.push(...Array.from(drawerPulse(drawerPin())));
  let done = 0;
  for (let i = 0; i < Math.max(1, copies); i += 1) {
    await invoke<number>("print_raw", { printer, data: payload });
    done += 1;
  }
  return done;
}

/** Send bytes a server has already made, raw, with no driver in the path.
 *
 *  WHY NOT `printPage`. That hands the file to Windows and lets a driver
 *  render it, which is right for a PDF and catastrophic for an impact
 *  printer feeding a pre-printed pad: the driver is entitled to scale, and a
 *  claim form printed at 97% has every figure in the wrong box while looking
 *  perfectly normal.
 *
 *  WHY NOT `printLines`. That builds ESC/POS from a line list. This stream is
 *  ESC/P and it was built on the server, from the form's own measurements, so
 *  there is nothing here to lay out — only to deliver.
 *
 *  So: exactly the bytes, in the order they were made, to the printer routed
 *  for that kind.
 */
export async function printRawBytes(bytes: Uint8Array | ArrayBuffer,
                                    kind: DocKind = "claim"): Promise<void> {
  const printer = await routeFor(kind);
  if (!printer) throw noPrinter(kind);
  const data = Array.from(
    bytes instanceof Uint8Array ? bytes : new Uint8Array(bytes));
  await invoke<number>("print_raw", { printer, data });
}

/** The name of the printer a kind is actually routed to, or "".
 *
 *  So a screen can SAY where it sent something. Every success message in this
 *  app that claims a document printed is really claiming the spooler accepted
 *  it, and the two part company exactly when somebody needs to know: a paused
 *  queue, an offline roll, or a route left pointing at a printer that is not
 *  the one on the counter. Naming the destination turns "nothing came out"
 *  from a mystery into a sentence somebody can act on.
 */
export async function routedName(kind: DocKind = "label"): Promise<string> {
  try {
    return (await routeFor(kind)) || "";
  } catch {
    return "";
  }
}

/** Which pin this till's drawer is wired to. Two unless somebody said five. */
export function drawerPin(): 2 | 5 {
  return readStored(DRAWER_PIN) === "5" ? 5 : 2;
}

export function setDrawerPin(pin: 2 | 5) {
  writeStored(DRAWER_PIN, String(pin));
}

/** Open the cash drawer through the shell, with nothing printed.
 *
 *  For the moments that move money without producing a slip: a float going
 *  in, a petty-cash payout, the count at the end of the day. Throws with the
 *  printer's own complaint, which the caller turns into a sentence — a drawer
 *  that did not open has to say so, because the alternative is a cashier
 *  standing there waiting for it.
 */
export async function kickDrawerDirect(): Promise<void> {
  const printer = await routeFor("receipt");
  if (!printer) throw noPrinter("receipt");
  await invoke<number>("print_raw",
                       { printer, data: Array.from(drawerPulse(drawerPin())) });
}

/** Print labels the way this till is set up to print them, with no dialog.
 *
 *  One place that decides, so the dispensary, the till and the reprint screen
 *  cannot disagree about how a label reaches the paper. Returns how many were
 *  printed; throws with the printer's own complaint if it refuses, which is
 *  what the callers fall back to the print dialog on.
 */
/** How a label will actually be sent, with "auto" worked out.
 *
 *  Exported because a preview has to show what the printer is about to be
 *  given. ZPL and a picture through the driver are both the designed sticker;
 *  ESC/POS is lines of text and looks nothing like it.
 */
export function resolvedLabelMode(printer = printerFor("label")): "zpl" | "page" | "raw" {
  const chosen = labelMode();
  if (chosen !== "auto") return chosen;
  return languageOf(printer, describe(printer).driver) === "zpl" ? "zpl" : "page";
}

export async function printLabelsDirect(labels: Label[], copies = 1): Promise<number> {
  const printer = await routeFor("label");
  if (!printer) throw noPrinter("label");
  // Ask Windows what this printer is, if nothing has yet.
  //
  // The dispensary prints without ever opening the printer list, so on a fresh
  // launch the driver is unknown and the language would be guessed from the
  // printer's NAME alone. That is usually the driver's name and usually right,
  // and "usually" means a pharmacy that renamed its roll to "Labels" silently
  // takes the route that cannot deliver. One enumeration per run, before the
  // first sticker, costs nothing anybody can feel.
  if (known.length === 0) await listPrinterInfo();
  const info = describe(printer);
  const mode = resolvedLabelMode(printer);

  if (mode === "raw") {
    let done = 0;
    for (const label of labels) done += await printLines(labelLines(label, textWidth()));
    return done * Math.max(1, copies);
  }

  const paper = sticker();
  let done = 0;
  if (mode === "zpl") {
    const dpi = dpiOf(printer, info.driver);
    for (let i = 0; i < Math.max(1, copies); i += 1) {
      for (const label of labels) {
        await invoke<number>("print_raw", {
          printer, data: Array.from(zplBytes(labelZpl(label, paper, dpi))),
        });
        done += 1;
      }
    }
    return done;
  }

  // EVERY OTHER PRINTER WINDOWS CAN SEE.
  //
  // This made a small PDF and asked Windows to print the FILE to the chosen
  // printer, which needs the "printto" verb registered by whatever owns PDFs.
  // On Windows 11 that is Edge, and Edge does not register it: the call comes
  // back 31, SE_ERR_NOASSOC. So on a stock machine the label was drawn
  // correctly and handed to a door with nothing behind it, and the dispensary
  // fell back to the browser's print dialog — on a till that HAD chosen a
  // printer, which made the choosing look as though it did nothing.
  //
  // The same label, as the same picture the Zebra gets, drawn straight onto
  // the printer through its driver. Nothing has to be installed and nothing
  // can be un-registered.
  const dpi = pageDpi(printer, info.driver);
  for (let i = 0; i < Math.max(1, copies); i += 1) {
    for (const label of labels) {
      const picture = rasteriseLabel(label, paper, dpi);
      try {
        await invoke<void>("print_raster", {
          printer,
          width: picture.width,
          height: picture.height,
          wideMm: paper.wide,
          tallMm: paper.tall,
          bits: Array.from(flatten(picture)),
        });
      } catch (e) {
        // A SHELL THAT PREDATES THIS COMMAND.
        //
        // A pharmacy with four tills updates them one at a time, and an
        // unknown command across the bridge is an error like any other. The
        // old route is tried rather than the label being lost: it worked
        // wherever somebody happened to have a PDF reader installed, which is
        // exactly the population that never reported this fault.
        if (!unknownCommand(e)) throw e;
        await printPage(labelPdf(label, paper), "label");
      }
      done += 1;
    }
  }
  return done;
}

/** A TYPED LABEL, ON THE LABEL PRINTER.
 *
 *  WHAT WAS WRONG. A typed label was sent with `printLines(rows, 1, "price")`
 *  - down the PRICE roll, as plain ESC/POS text. So it came off a receipt
 *  printer as receipt lines: no sticker, no box, nothing like the preview
 *  beside the typing, and no relation to the size of the label paper. The one
 *  label in the product that is purely words was the one label not drawn to
 *  the roll it goes on.
 *
 *  This is `printLabelsDirect` with the typed drawing in place of the
 *  dispensed one, and it takes the same three routes for the same reasons:
 *
 *    raw    a text-only roll gets the lines as text, which for THIS label is
 *           not a compromise - a typed label is lines, and a dumb roll
 *           printing them is exactly right.
 *    zpl    the same picture a Zebra gets for a dispensing label.
 *    else   drawn on the printer through its driver, at the sticker's own
 *           millimetres.
 */
export async function printTypedDirect(lines: string[],
                                       copies = 1): Promise<number> {
  const printer = await routeFor("label");
  if (!printer) throw noPrinter("label");
  if (known.length === 0) await listPrinterInfo();
  const info = describe(printer);
  const mode = resolvedLabelMode(printer);
  const paper = sticker();
  const times = Math.max(1, copies);

  if (mode === "raw") {
    const rows: Line[] = lines.map((text, i) => ({ text, bold: i === 0 }));
    if (rows.length) rows[rows.length - 1] = { ...rows[rows.length - 1], feed: 3 };
    let done = 0;
    for (let i = 0; i < times; i += 1) done += await printLines(rows, 1, "label");
    return done;
  }

  if (mode === "zpl") {
    const dpi = dpiOf(printer, info.driver);
    for (let i = 0; i < times; i += 1) {
      await invoke<number>("print_raw", {
        printer, data: Array.from(zplBytes(typedZpl(lines, paper, dpi))),
      });
    }
    return times;
  }

  const dpi = pageDpi(printer, info.driver);
  for (let i = 0; i < times; i += 1) {
    const picture = rasteriseTyped(lines, paper, dpi);
    await invoke<void>("print_raster", {
      printer,
      width: picture.width,
      height: picture.height,
      wideMm: paper.wide,
      tallMm: paper.tall,
      bits: Array.from(flatten(picture)),
    });
  }
  return times;
}

/** Whether the shell simply does not have that command.
 *
 *  Tauri answers an unregistered command with a sentence rather than a code,
 *  so this reads the sentence. Wrong in the safe direction: taking a real
 *  failure for an old shell costs one more attempt down a route that will also
 *  fail, and the complaint the caller reports is the second one.
 */
function unknownCommand(e: unknown): boolean {
  return /not (?:found|allowed|exist)|unknown command|no such command|not implemented/i
    .test(String((e as { message?: string })?.message ?? e));
}

/** What to draw the label at for a printer that is not a label printer.
 *
 *  A label roll says its own resolution in its driver and 203 is the usual
 *  answer. Anything else is a page printer, where 300 is sharp enough for
 *  5.5pt type on a 58mm sticker and small enough to cross the bridge quickly:
 *  a 58 by 42 sticker at 300 is about forty kilobytes, and at 600 it is four
 *  times that for a difference nobody can see on a thermal or laser sticker.
 */
function pageDpi(printer: string, driver: string): number {
  return languageOf(printer, driver) === "zpl" ? dpiOf(printer, driver) : 300;
}

/** The picture as one run of bytes, which is what crosses to the shell.
 *
 *  Rows are already packed a bit to the dot; the shell pads them out to what
 *  Windows wants, so that rule lives on the side that cares about it.
 */
function flatten(picture: { width: number; height: number; rows: Uint8Array[] }): Uint8Array {
  const wide = picture.rows[0]?.length ?? 0;
  const out = new Uint8Array(wide * picture.rows.length);
  picture.rows.forEach((row, i) => out.set(row, i * wide));
  return out;
}

/** Print a receipt on the receipt printer, with no dialog.
 *
 *  A receipt is ESC/POS on a roll, always — that is what a receipt printer is,
 *  and unlike a label printer there is no ambiguity about the language. The
 *  routing has allowed a separate receipt printer since `DOC_KINDS` was
 *  written; nothing used it, so a till with a receipt roll chosen in its
 *  settings still opened the browser's dialog to print one.
 */
/** Print a script's barcode on whichever printer that kind goes to.
 *
 *  Its own kind rather than the dispensing label's, because a pharmacy that
 *  buys a dedicated barcode roll wants it there, and one that has not simply
 *  falls back to the label roll like everything else does. Always a page
 *  through the driver: a barcode is bars at exact widths, and that is the one
 *  thing a text-mode ESC/POS stream cannot express.
 */
export async function printBarcodeDirect(text: string, below = ""): Promise<void> {
  if (!await routeFor("barcode")) throw noPrinter("barcode");
  await printPage(barcodePdf(text, below, sticker()), "barcode");
}

export async function printReceiptDirect(sale: Sale,
                                         shop: PharmacyIdentity): Promise<void> {
  if (!await routeFor("receipt")) throw noPrinter("receipt");
  await printLines(
    receiptLines(sale, shop, textWidth(), await receiptLogo(shop)),
    // The drawer opens on the shell route too. It did not, for the whole life
    // of this route, and this is the route a till with the desktop app
    // actually prints on: the agent path had the kick and was the fallback,
    // so the hardware worked at every counter running the browser and at
    // none of the ones running the app.
    1, "receipt", tookCash(sale));
}

/** The pharmacy's wordmark as dots, or nothing.
 *
 *  A quarter of the roll across: wide enough to read on 58mm paper and not so
 *  wide that it pushes the whole letterhead down the slip. The conversion is
 *  the only slow thing on this path — decoding a picture and reading its
 *  pixels back — so the result is kept, because the logo does not change
 *  between one sale and the next.
 *
 *  NOTHING IS PRINTED RATHER THAN SOMETHING WRONG. A pharmacy with no logo
 *  uploaded, a picture that will not decode, a canvas the browser will not let
 *  us read back: all of them come back empty and the slip prints its name the
 *  way it always has.
 */
let rememberedLogo: { from: string; dots: number; raster: Raster | null } | null = null;

async function receiptLogo(shop: PharmacyIdentity): Promise<Raster | null> {
  const source = shop.logo || "";
  if (!source) return null;
  const dots = Math.round(dotsAcross(textWidth()) / 4);
  if (rememberedLogo
      && rememberedLogo.from === source
      && rememberedLogo.dots === dots) {
    return rememberedLogo.raster;
  }
  const raster = await rasterise(source, dots).catch(() => null);
  rememberedLogo = { from: source, dots, raster };
  return raster;
}

/** Where a downloaded file went, as the shell reports it. */
export interface Saved {
  path: string;
  filename: string;
  folder: string;
  /** True where a file of that name was already there and this became "(2)". */
  renamed: boolean;
}

/** Write a downloaded file into the machine's Downloads folder.
 *
 *  WHY THE SHELL AND NOT THE PAGE
 *
 *  A browser has a downloads folder, a shelf and a history. A WebView has a
 *  window with a web page in it and none of the rest, so the ordinary
 *  `<a download>` either raises a dialog nobody expected or writes the file
 *  somewhere nobody looks. The report from the counter is "I exported it and I
 *  cannot see it", which is the worst kind of fault: nothing failed.
 *
 *  Returns null in a browser tab, where the ordinary download is right and
 *  this must not take it over.
 */
export async function saveToDownloads(
  filename: string, body: Blob,
): Promise<Saved | null> {
  if (!canPrintDirect()) return null;
  const bytes = Array.from(new Uint8Array(await body.arrayBuffer()));
  return invoke<Saved>("save_download", { filename, bytes });
}

/** Open a saved file with whatever this machine opens that kind of file with.
 *
 *  Returns false in a browser tab, where a blob URL in a new tab is the right
 *  answer and this must not take it over. In the shell there is no tab to open
 *  anything into, so the machine is asked instead - which also means every
 *  kind of file opens, not only the two a WebView can draw.
 */
export async function openSaved(path: string): Promise<boolean> {
  if (!canPrintDirect()) return false;
  await invoke<void>("open_download", { path });
  return true;
}

/** Open the folder a saved file is in, with the file picked out.
 *
 *  The question after "it saved" is always "where", and a path in a toast is
 *  something to retype rather than somewhere to go.
 */
export async function revealDownload(path: string): Promise<void> {
  if (!canPrintDirect()) return;
  await invoke<void>("reveal_download", { path });
}
