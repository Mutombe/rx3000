/** Sending a script's labels wherever this till sends labels.
 *
 *  WHY THIS IS A MODULE AND NOT A BUTTON'S HANDLER.
 *
 *  Four screens print a dispensing label: the dispensary the moment a script
 *  is finished, the dispensing history for a script that went out last week,
 *  a will-call bag at the point of handing it over, and the reprint dialog.
 *  The sequence is the same on all four — ask the server for the labels, hold
 *  back any that cannot name their batch, send them to the roll, write down
 *  that it happened — and it was written out twice, in two screens, with the
 *  two copies already disagreeing: one sent ESC/POS bytes whatever the till
 *  was set to, so a Zebra accepted the job, discarded it, and the screen said
 *  the labels had printed.
 *
 *  So it is written once here and the screens call it. A screen decides WHEN
 *  to print and what to say afterwards; it has no opinion about how a label
 *  reaches paper.
 *
 *  THE ROUTES, IN ORDER.
 *
 *    the shell   the desktop application hands bytes to the Windows spooler.
 *                No dialog, nothing installed, and the printer worked out
 *                from what Windows says is plugged in if nobody has chosen.
 *    the agent   the device agent, for a till running in a browser with the
 *                agent beside it. Also no dialog.
 *    the dialog  neither of those: a browser tab on a machine with no agent.
 *                The document is identical and somebody has to press Print.
 *
 *  A failure on one route falls through to the next rather than ending the
 *  attempt, because by the time a label is being printed the medicine is in
 *  the bag: a sticker that did not print is a bag that cannot go out, and the
 *  dialog is slower but it works.
 */
import { api, errorText } from "./api";
import { canPrintLabels, kickDrawer, printLabelsOnAgent, printReceiptOnAgent, probe }
  from "./deviceAgent";
import type { AgentStatus } from "./deviceAgent";
import type { PharmacyIdentity } from "./hooks/usePharmacy";
import { printLabels, printReceipt, splitPrintable } from "./print";
import type { RefusedLabel } from "./print";
import * as roll from "./shellPrinter";
import type { Label, Sale } from "./types";

/** How the labels went, in enough detail for a screen to say so. */
export interface Sent {
  printed: number;
  /** Labels held back, each with the reason. Never silently dropped. */
  refused: RefusedLabel[];
  /** Which route took it.
   *
   *  "dialog" means somebody still has to press Print, which only happens in a
   *  browser tab. "none" means nothing printed and nothing was going to: this
   *  till has no printer set, and `said` is the sentence that says so. */
  how: "shell" | "agent" | "dialog" | "none";
  /** The printer's name, where it went to a named one. */
  where: string;
  /** How often this script's labels have now been printed, this run included.
   *  Zero where nothing was recorded. */
  times: number;
  /** One sentence for a toast, in the words a dispenser would use. */
  said: string;
  /** What a printer complained about on the way to a slower route. Empty
   *  where nothing complained. A route that failed and a route that was never
   *  there are different things to somebody standing at a printer that is
   *  switched off, and only the first is worth saying out loud. */
  trouble: string;
}

/** What the device agent said about itself, asked once.
 *
 *  `undefined` means not yet asked, `null` means asked and not running. The
 *  probe waits 1.2 seconds for an answer, which is a long time to hold a
 *  button on a counter, so it is held for the rest of the visit. A till does
 *  not acquire a label roll between two clicks.
 */
let seen: AgentStatus | null | undefined;

async function agent(): Promise<AgentStatus | null> {
  if (seen !== undefined) return seen;
  // Asked only where it might be needed, which is why every call to this sits
  // behind a shell route that was absent or refused. A desktop till can have
  // an agent beside it — the agent owns the hardware and the shell owns the
  // window — so skipping the probe because the shell exists would lose the
  // one route left when the spooler says no.
  seen = await probe().catch(() => null);
  return seen;
}

/** Forget what the agent said. For the settings screen, where somebody has
 *  just started it and is looking at the screen that should notice. */
export function forgetAgent() {
  seen = undefined;
}

/** Where a label would go if one were printed now, without printing one.
 *
 *  Asked by a screen that wants to say where the button leads before it is
 *  pressed — "to the roll on this till" rather than a dialog appearing in
 *  front of a patient and nobody having been warned.
 */
export async function labelRoute(): Promise<{ how: Sent["how"]; where: string }> {
  const printer = await roll.labelRouteReady();
  if (printer) return { how: "shell", where: printer };
  const bench = await agent();
  if (canPrintLabels(bench)) {
    return {
      how: "agent",
      where: bench?.printers?.label?.port || bench?.printers?.receipt?.port || "",
    };
  }
  // On a till, nothing. In a browser tab, the dialog, because there the dialog
  // is not a fallback: it is the only printer there is.
  return { how: roll.canPrintDirect() ? "none" : "dialog", where: "" };
}

/** What a screen says where this till has no printer for its labels.
 *
 *  One sentence, in one place, so the toast after pressing the button and the
 *  hint on the button before it is pressed cannot drift apart.
 */
export const NO_PRINTER =
  "No printer is set for the dispensing label on this till, so nothing was "
  + "printed. Choose one under This till, Printers.";

/** True where pressing print will print, with nothing else to answer.
 *
 *  Deliberately asynchronous. The question cannot be answered without asking
 *  the machine what is plugged into it, and the synchronous version of this
 *  answered "no printer" on every till that had never opened the settings
 *  screen — which is every till on the day it is installed.
 */
export async function labelsPrintThemselves(): Promise<boolean> {
  const { how } = await labelRoute();
  return how === "shell" || how === "agent";
}

export interface Run {
  /** Labels already in hand, where the caller has fetched them to preview. */
  labels?: Label[];
  copies?: number;
  /** Write a reprint record. True for a second printing of an old script,
   *  false for the labels a dispensing produces, which are the first. */
  record?: boolean;
  reason?: string;
  /** WHICH BAG. A label belongs to a dispensing, not to a script.
   *
   *  A script can be dispensed more than once - a repeat, a further supply,
   *  or a claim reversed and the script dispensed again with two of the three
   *  medicines taken off the screen. Printing without saying which bag asked
   *  for every line the script had ever carried, and a one-item bag came out
   *  with three stickers: one right and two naming medicine that had gone
   *  back on the shelf.
   *
   *  `itemIds` where the screen knows exactly what it handed over, `saleId`
   *  or `dispensingId` where it is sitting on one dispensing, and none of
   *  them where it means the newest bag. */
  itemIds?: number[];
  saleId?: number | null;
  dispensingId?: number | null;
}

/** The bag, as the server's own question. Empty where nothing was named. */
export function scope(run: Run): string {
  const asked: string[] = [];
  if (run.itemIds && run.itemIds.length) {
    asked.push(`item_ids=${run.itemIds.join(",")}`);
  }
  if (run.saleId) asked.push(`sale_id=${run.saleId}`);
  if (run.dispensingId) asked.push(`dispensing_id=${run.dispensingId}`);
  return asked.length ? `?${asked.join("&")}` : "";
}

/** Print one script's labels, by whichever route this till has.
 *
 *  Throws only where the labels themselves could not be fetched. A printer
 *  that refuses is not an exception: it is a route that did not work, and the
 *  next one is tried.
 */
export async function sendLabels(rxId: number, run: Run = {}): Promise<Sent> {
  const { copies = 1, record = false, reason = "" } = run;
  const labels = run.labels
    ?? await api.get<Label[]>(
      `/api/prescriptions/${rxId}/labels${scope(run)}`);

  // A label that cannot name its batch and expiry does not print, by any
  // route. What was held back travels back with the result so the screen can
  // name the box that will be without a sticker.
  const { printable, refused } = splitPrintable(labels);
  if (printable.length === 0) {
    // NOTHING PRINTED, AND IT USED TO SAY NOTHING EITHER.
    //
    // `said` was empty here, and every caller guards its toast with
    // `if (sent.said)` - so when every label on a script was refused, the
    // button did nothing and explained nothing. On the reprint dialog that is
    // somebody pressing print on a script whose labels did not come out the
    // first time, getting silence, and pressing it again.
    //
    // The server's own reason is carried, because it names the hop that
    // broke - no sale line, no stock booked out, a batch with no number -
    // and a dispenser can act on some of those and escalate the rest. Where
    // several lines were refused for the same reason it is said once.
    const reasons = [...new Set(refused
      .map((r) => (r.why || "").trim())
      .filter(Boolean))];
    const said = reasons.length === 0
      ? "There is nothing on this script to print a label for."
      : reasons.length === 1
        ? (labels.length === 1
            ? reasons[0]
            : `No label printed. ${reasons[0]}`)
        : `No label printed, for ${refused.length} items. ${reasons[0]}`;
    return { printed: 0, refused, how: "none", where: "", times: 0,
             said, trouble: "" };
  }

  const sheets = printable.length * Math.max(1, copies);
  let how: Sent["how"] = "none";
  let where = "";
  let trouble = "";

  const printer = await roll.labelRouteReady();
  if (printer) {
    try {
      await roll.printLabelsDirect(printable, copies);
      how = "shell";
      where = printer;
    } catch (e) {
      // Carried rather than swallowed: the printer's own complaint names the
      // thing to go and fix. The next route is tried regardless.
      trouble = errorText(e, `${printer} did not take the labels.`);
    }
  }

  if (how === "none") {
    const bench = await agent();
    if (canPrintLabels(bench)) {
      try {
        await printLabelsOnAgent(printable, copies,
                                 bench?.printers?.label?.width ?? 32);
        how = "agent";
        where = bench?.printers?.label?.port
          || bench?.printers?.receipt?.port || "";
      } catch (e) {
        trouble = errorText(e, "The label roll did not answer.");
      }
    }
  }

  // NO PRINTER MEANS NO PRINTER, AND NOT A PRINT DIALOG.
  //
  // This fell back to the browser's dialog, which on a desktop till is the
  // worst of the three outcomes and was by far the commonest: a dialog on a
  // counter screen, in front of a patient, laying the sticker out the way a
  // web page prints rather than the way the label was designed. A pharmacy
  // reasonably read that as the software being unable to print.
  //
  // Nothing is printed instead, and the screen says which setting is empty. A
  // browser tab is the one exception, because there the dialog is not a
  // fallback, it is the only printer there is.
  if (how === "none" && !roll.canPrintDirect()) {
    printLabels(printable, copies);
    how = "dialog";
  }

  // Not recorded where nothing was printed. A reprint trail that counts the
  // times somebody pressed a button is not a record of labels in the world.
  const times = record && how !== "none" ? await write(rxId, reason) : 0;

  return {
    printed: how === "none" ? 0 : sheets,
    refused, how, where, times, trouble,
    said: sentenceFor(sheets, how, where, times),
  };
}

/** A receipt, by the same three routes, for the same reason.
 *
 *  Not a label, and in this module anyway: the question is identical and it
 *  had three answers. The till asked the shell, then the agent, then the
 *  dialog; the dispensary's script path asked the shell and then gave up to
 *  the dialog; and the dispensary's COUNTER path asked nothing at all and went
 *  straight to the dialog, so a pharmacy with a receipt roll got a Windows
 *  dialog every time somebody bought a packet of paracetamol.
 *
 *  Never throws. The money is taken and the sale is recorded by the time this
 *  runs, so a receipt that will not print is a warning and never a failure.
 *  What it returns is the complaint, or empty where there was none.
 *
 *  `noDialog` IS FOR SEVERAL RECEIPTS AT ONCE, and it exists because the
 *  dialog is the one route that does not scale. A cashier settling five bags
 *  in one action on a till with a receipt roll gets five slips and notices
 *  nothing; on a till with no roll, the same action would open five browser
 *  print dialogs, each of which blocks the page until somebody dismisses it,
 *  stacked in front of a counter with a customer at it. That is not a
 *  fallback, it is the page being taken away.
 *
 *  So a batch passes `noDialog` and gets a sentence instead of a dialog. The
 *  sale is settled either way and every receipt can be reprinted from the
 *  register, which is what the sentence says. ONE receipt still gets the
 *  dialog, because for one slip it is the only printer there is.
 */
export async function sendReceipt(
  sale: Sale, shop: PharmacyIdentity,
  options?: { noDialog?: boolean },
): Promise<string> {
  const quiet = !!options?.noDialog;
  if (await roll.willPrintDirectly("receipt")) {
    try {
      await roll.printReceiptDirect(sale, shop);
      return "";
    } catch (e) {
      const said = errorText(e, "The receipt printer did not take it.");
      if (quiet) return said;
      printReceipt(sale, shop);
      return `${said} Opening the print dialogue instead.`;
    }
  }
  const bench = await agent();
  if (bench?.printer?.ready) {
    try {
      await printReceiptOnAgent(sale, shop);
      return "";
    } catch (e) {
      const said = errorText(e, "The receipt roll did not answer.");
      if (quiet) return said;
      printReceipt(sale, shop);
      return `${said} Opening the print dialogue instead.`;
    }
  }
  if (quiet) return "This till has no receipt roll, so nothing was printed.";
  printReceipt(sale, shop);
  return "";
}


/** Will a receipt reach a roll without opening a dialog?
 *
 *  Asked ONCE before a batch, so that "no roll on this till" is said as one
 *  sentence at the start rather than discovered five times over. The two
 *  routes are `sendReceipt`'s own first two, in its order, because a third
 *  answer to the same question is how the dispensary came to open a Windows
 *  dialog for a packet of paracetamol.
 */
export async function receiptHasARoll(): Promise<boolean> {
  if (await roll.willPrintDirectly("receipt")) return true;
  return !!(await agent())?.printer?.ready;
}

/** Open the cash drawer, by whichever route this till has.
 *
 *  WHY THIS IS NEEDED AT ALL, when a receipt already opens it. Because money
 *  moves at moments that print nothing: the float going in at eight o'clock,
 *  a petty-cash payout, the count at the end of the day, and the one a
 *  cashier does twenty times a shift — breaking a note for somebody, or
 *  shutting a drawer that was never properly shut. A cashier with no way to
 *  open it from the software opens it with a key, and a drawer with a key in
 *  it is a drawer anybody can open.
 *
 *  THE ROUTES ARE THE RECEIPT'S ROUTES, in the same order, for the same
 *  reason: the coil is on the back of the receipt printer, so whatever can
 *  reach that printer can open the drawer. There is no third route. A browser
 *  tab with no agent cannot open a drawer at all — `window.print()` renders a
 *  document and the drawer is not a document — so this says so plainly rather
 *  than resolving quietly and leaving somebody waiting for a noise.
 *
 *  Returns "" when the drawer was opened and a sentence when it was not.
 */
/** Can this till open the drawer at all.
 *
 *  A separate question from whether an opening succeeded, and it has to be,
 *  because the two have opposite handling. A browser tab with no printer
 *  cannot open a drawer and never will: that is a fact about the machine, and
 *  announcing it every time a cash-up is opened would be a sentence nobody
 *  can act on, several times a day. A printer that is switched off is an
 *  event, and has to be said.
 *
 *  So the moments that pulse on their own — a count, a payout — ask this
 *  first and keep quiet where the answer is no. The no-sale button does not
 *  ask: somebody pressed it meaning to open the drawer, and they are owed the
 *  reason it did not.
 */
export async function drawerIsWired(): Promise<boolean> {
  if (await roll.willPrintDirectly("receipt")) return true;
  const bench = await agent();
  return Boolean(bench?.printer?.ready);
}

export async function openTheDrawer(): Promise<string> {
  if (await roll.willPrintDirectly("receipt")) {
    try {
      await roll.kickDrawerDirect();
      return "";
    } catch (e) {
      return errorText(e, "The receipt printer did not take the command.");
    }
  }
  const bench = await agent();
  if (bench?.printer?.ready) {
    try {
      const said = await kickDrawer();
      return said?.opened === false
        ? "The printer took the command and the drawer did not open. Check "
          + "the cable on the socket marked DK, and that the drawer is not "
          + "already open."
        : "";
    } catch (e) {
      return errorText(e, "The receipt roll did not answer.");
    }
  }
  return "This till cannot open the drawer: the cash drawer plugs into the "
       + "receipt printer, and this screen is a browser tab with no printer "
       + "of its own. Open it with the key under the counter, and ask for the "
       + "desktop app on this machine so the software can do it.";
}

/** Write down that a label was printed again.
 *
 *  Never blocking and never fatal. The sticker is on the box by the time this
 *  runs, so a trail that will not write must not look like a label that did
 *  not print — but it must not be silent either, which is why the count comes
 *  back and the caller says it.
 *
 *  Returns how often these labels have now been printed, this one included,
 *  or zero where it could not be recorded.
 */
async function write(rxId: number, reason: string): Promise<number> {
  try {
    const r = await api.post<{ previously_printed?: number }>("/api/reprints", {
      kind: "label", prescription_id: rxId, reason: reason.trim(),
    });
    return Number(r?.previously_printed ?? 0);
  } catch {
    return 0;
  }
}

/** WHAT THE DISPENSER IS TOLD, which is where the count earns its keep.
 *
 *  The reprint dialog asks why before printing, and asking is right there:
 *  somebody has opened a dialog and is deciding. One click from a list has no
 *  such moment, and inventing one would be the dialog again. So the fact is
 *  stated AFTER instead — a second label is how one dispensing comes to look
 *  like two, and the person who should know is the one who just pressed the
 *  button.
 */
function sentenceFor(sheets: number, how: Sent["how"], where: string,
                     times: number): string {
  // NOTHING PRINTED, AND WHAT TO DO ABOUT IT.
  //
  // Named as a setting and a place rather than as a failure, because it is
  // neither the printer's fault nor the dispenser's: nobody has said which
  // printer the labels come off on this machine, and that is one choice made
  // once.
  if (how === "none") return NO_PRINTER;
  const many = sheets === 1 ? "The label" : `${sheets} labels`;
  const head = how === "dialog"
    ? `${many} ${sheets === 1 ? "has" : "have"} gone to the print dialog.`
    : `${many} ${sheets === 1 ? "is" : "are"} printing${where ? ` on ${where}` : ""}.`;
  // Said from the second printing on. On the first there is nothing to notice.
  return times > 1
    ? `${head} That is the ${ordinal(times)} time this script's labels have`
      + ` been printed.`
    : head;
}

function ordinal(n: number): string {
  const teens = n % 100;
  if (teens >= 11 && teens <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
}
