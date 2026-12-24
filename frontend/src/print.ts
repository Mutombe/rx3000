import { Label, LabelSpot, Sale } from "./types";
import type { PharmacyIdentity } from "./hooks/usePharmacy";
import { billingMix, customerTenders, howItWasPaid, inAnotherCurrency, isDispensing, roundedBy, schemePaid, scriptCharge, shopAddress, tenderWords, worthBreakingDown }
  from "./howPaid";
import { money } from "./api";
import { toast } from "./components/Toast";
import { printView } from "./printView";
import { code128Rects, code128Width } from "./code128";
import { PT, typedFurniture, typedPlacement } from "./labelPdf";
import { sticker } from "./shellPrinter";
import type { Line } from "./escpos";
import { handedOver, onTheLabel } from "./formulation";

/** Print standalone HTML — keeps thermal/label output independent of the
 *  app's screen styling.
 *
 *  AN IFRAME, NOT A POP-UP.
 *
 *  This opened a window. A window is a pop-up, and the desktop shell's WebView
 *  blocks pop-ups outright with no setting to allow them, so inside the
 *  installed application this path could not work at all — it only ever
 *  produced "The print window was blocked. Allow pop-ups for this site", on a
 *  till where there is no site and no pop-up blocker to find. It was also the
 *  fallback that every other label route falls back TO, so when direct
 *  printing failed, the dispensary's last resort was a message about a browser
 *  setting that does not exist.
 *
 *  A hidden iframe prints identically, is not a pop-up, and needs no
 *  permission from anybody. Same document, same stylesheet, same output.
 */
function printHtml(title: string, css: string, body: string) {
  // Never a window. A receipt and a label are not read before they are
  // printed, so a window here is one more thing to close at a counter with a
  // queue — and in the desktop shell it is a pop-up that is simply refused.
  const ok = printView(
    `<!doctype html><html><head><meta charset="utf-8"><title>${title}</title>` +
      `<style>${css}</style>` +
      // Waits for artwork to decode before printing, otherwise the logo comes
      // out blank. In the document rather than around it, because the frame
      // owns its own load event and this is the only thing that has to happen
      // between writing and printing.
      `</head><body>${body}</body></html>`,
  );
  if (!ok) {
    // A toast, not `alert`. This fires exactly when somebody is standing at a
    // counter waiting for a receipt, and a native box freezes the whole
    // application until it is dismissed, so the till stops responding at the
    // one moment it must not.
    toast.error("This machine would not open a print view for the document.");
  }
}

const RECEIPT_CSS = `
  /* THE MARGIN IS THE BODY'S, NOT THE PAGE'S.
     A @page margin is the browser's to honour, and Chrome's print dialog
     overrides it with whatever the user last chose — "Default" margins on an
     80mm roll push the content sideways, and what falls off the edge falls off
     silently. Padding inside a full-width body is ours and survives the
     dialog.
     The width is no longer pinned to 72mm either: a roll that is not 80mm, or
     a driver whose printable area is narrower than the paper, had the content
     laid out for a page it was not printing on. Letting it take the
     printable area it is given keeps the two in step. */
  @page { size: 80mm auto; margin: 0; }
  body {
    font-family: "Courier New", monospace; font-size: 12px;
    margin: 0; padding: 3mm 4mm; color: #000;
    /* Black on thermal paper, not the browser's dark grey. */
    -webkit-print-color-adjust: exact; print-color-adjust: exact;
  }
  .c { text-align: center; }
  .r { text-align: right; }
  h1 { font-size: 15px; margin: 0 0 2px; }
  .sub { font-size: 10px; margin-bottom: 6px; }
  hr { border: none; border-top: 1px dashed #000; margin: 6px 0; }
  table { width: 100%; border-collapse: collapse; font-size: 11.5px; }
  td { padding: 1px 0; vertical-align: top; }
  .tot { font-weight: bold; font-size: 13px; }
  .foot { font-size: 10px; margin-top: 8px; text-align: center; }
  .logo { width: 13mm; height: 13mm; object-fit: contain; margin-bottom: 1mm; }
  /* The document's own name, the way a till slip heads itself. */
  .doc { font-weight: bold; font-size: 12px; margin: 4px 0 6px; }
  /* Six columns on 72mm. The description takes what is left, the numbers take
     exactly what they need, and the code is small because nobody reads it
     unless they are looking for it. */
  table.items { font-size: 10.5px; }
  table.items .hd td { border-bottom: 1px dashed #000; font-weight: bold; }
  table.items .cd { width: 13mm; }
  table.items .qt { width: 6mm; text-align: right; padding-right: 2mm; }
  table.items .ds { word-break: break-word; }
`;

/** A line list as a slip in the browser's print dialog.
 *
 *  THE THIRD ROUTE, AND THE ONLY ONE THAT ALWAYS EXISTS.
 *
 *  `printLines` speaks ESC/POS to a real thermal printer and `printLinesOnAgent`
 *  speaks it to the bench. A browser tab has neither, and a document that
 *  cannot be produced at all in a browser is a feature that does not work on
 *  the machine most of this product is demonstrated on. So the same `Line[]`
 *  is laid out as HTML, 80mm wide, through the same frame and the same CSS a
 *  receipt uses - which is why it lives here and not beside the slip builder.
 *
 *  It honours the flags that change a line's MEANING - centring, bold, double,
 *  tall, underline and the blank lines after it - and ignores `image`, because
 *  a raster is a thermal head's format and the browser route has the real
 *  picture available to it anyway. A slip with no logo prints; a slip with a
 *  box where the logo should be is worse than one without.
 *
 *  The monospace font is load-bearing, not a style choice: every pair on the
 *  slip was padded to a fixed character width by the builder, and in a
 *  proportional font that padding lands in the wrong place and the figures
 *  stop lining up in a column.
 */
export function printLinesHtml(lines: Line[], title = "Slip"): void {
  const rows = lines.map((line) => {
    const classes = [
      line.align === "centre" ? "c" : "",
      line.align === "right" ? "r" : "",
      line.bold ? "b" : "",
      // `double` is twice the width AND twice the height on paper; `tall` is
      // height only. Both come out as a font size here because there is no
      // other way to be bigger in a flowed document.
      line.double ? "dbl" : "",
      line.tall ? "tall" : "",
      line.underline ? "u" : "",
    ].filter(Boolean).join(" ");
    // A SPACE FOR AN EMPTY LINE. An empty <div> collapses to nothing in a
    // flowed document, so the blank lines the builder put in - which are the
    // whole of the slip's spacing - would disappear.
    const text = esc(line.text || " ");
    const after = "<div class=\"ln\">&#160;</div>".repeat(
      Math.max(0, line.feed || 0));
    return `<div class="ln ${classes}">${text}</div>${after}`;
  }).join("");
  printHtml(title, RECEIPT_CSS + SLIP_CSS, `<div class="slip">${rows}</div>`);
}

/** WHITESPACE HAS TO SURVIVE. The builder lines its columns up with runs of
 *  spaces, and HTML collapses them by default - so every figure on the slip
 *  would sit one space after its label instead of at the right-hand edge. */
const SLIP_CSS = `
  .slip { white-space: pre; font-family: "Courier New", monospace;
          font-size: 11.5px; line-height: 1.25; }
  .slip .ln { min-height: 1em; }
  .slip .b { font-weight: bold; }
  .slip .u { text-decoration: underline; }
  .slip .c { text-align: center; }
  .slip .r { text-align: right; }
  /* Tall is height only, which on screen and on paper is a bigger font on a
     line that still holds the same number of characters. Double is both, and
     the builder has already refused to use it on anything that would not fit
     at half the width. */
  .slip .tall { font-size: 15px; font-weight: bold; }
  .slip .dbl { font-size: 17px; font-weight: bold; }
`;


/** The item rows of a till slip, and whether any of them carries a discount.
 *
 *  LIFTED OUT OF `printReceipt` SO IT CAN BE TESTED. What it encodes is a
 *  privacy rule - which lines a receipt may name and which it may only total -
 *  and a privacy rule nothing checks is one that breaks quietly, which is
 *  exactly how a bill carrying a script and a toothbrush came to withhold the
 *  toothbrush. The rest of `printReceipt` wants a window, a letterhead and a
 *  print frame; this wants a sale. See `qa/one-bill-two-counters.mjs`.
 */
export function receiptItemRows(
  sale: Sale,
): { lines: string; anyDiscount: boolean } {
  const dispensed = isDispensing(sale);
  const discreet = dispensed
    || !!(sale as { receipt_private?: boolean }).receipt_private;
  const itemCount = sale.items.reduce((n, i) => n + (i.quantity || 0), 0);
  // THE LINES. Code, quantity, description, unit price, discount and total —
  // the six columns a real till slip carries, because a customer querying a
  // price needs the unit price and a bookkeeper needs the code.
  const anyDiscount = sale.items.some(
    (i) => Number((i as { discount_percent?: number }).discount_percent) > 0);
  /** The six-column span, which is five columns on a slip with no discounts. */
  const wide = anyDiscount ? 4 : 3;

  // ONE BILL FOR TWO COUNTERS IS WITHHELD BY HALVES, NOT WHOLE.
  //
  // A script collected with a toothbrush on the same receipt is a dispensing
  // by `isDispensing` - and so the whole slip collapsed into a single "Script
  // charge" row, priced at the medicines PLUS the toothbrush. The customer
  // then held a tax invoice for $27.40 that itemised nothing, including the
  // $4 of it they are perfectly entitled to see, and a price query had nowhere
  // to start.
  //
  // So the dispensed lines are collapsed and the shop lines are printed. The
  // privacy rule is untouched: no medicine is named, and the figure beside the
  // script number is now the script's own, which is also more honest than the
  // old one.
  //
  // TWO CONDITIONS, AND BOTH ARE LOAD-BEARING.
  //   `mix.aggregated`  nothing is split out unless the dispensed lines can
  //                     actually be identified AND there is a shop line to
  //                     print. An imported Care Xpress sale carries a script
  //                     number and no linked lines, so its medicines would
  //                     read as shop goods and be itemised in a queue. See
  //                     `billingMix`.
  //   `receipt_private` a sale somebody deliberately marked discreet stays
  //                     whole. That is a choice about the sale, not about
  //                     where its lines came from, and it is not ours to
  //                     narrow.
  const mix = billingMix(sale);
  const byHalves = dispensed && mix.aggregated
    && !(sale as { receipt_private?: boolean }).receipt_private;

  /** One itemised row, as a till slip prints it. */
  const itemRow = (i: typeof sale.items[number]) => {
    const code = (i as { product_code?: string }).product_code || "";
    const disc = Number((i as { discount_percent?: number }).discount_percent) || 0;
    return `<tr class="ln">
            <td class="cd">${code}</td>
            <td class="qt">${i.quantity}</td>
            <td class="ds">${i.description}</td>
            <td class="r">${money(i.unit_price)}</td>
            ${anyDiscount ? `<td class="r">${disc ? disc.toFixed(0) + "%" : ""}</td>` : ""}
            <td class="r">${money(i.line_total)}</td>
          </tr>`;
  };

  /** The script, as one row, at whatever that half of the bill came to. */
  const scriptRow = (units: number, amount: number) =>
    `<tr><td class="cd"></td><td class="r">${units}</td>`
    + `<td colspan="${wide - 1}">${dispensed
        ? esc(scriptCharge(sale))
        : `${units} item${units === 1 ? "" : "s"} dispensed`}</td>`
    + `<td class="r">${money(amount)}</td></tr>`
    + `<tr><td colspan="${wide + 2}" class="sub">`
    + `${dispensed
        ? "Itemised against the script number, at the pharmacy."
        : "Itemised copy on request"}</td></tr>`;

  const lines = byHalves
    ? scriptRow(mix.rxUnits, mix.rxTotal)
      + sale.items.filter((i) => i.prescription_item_id == null)
          .map(itemRow).join("")
    : discreet
      ? scriptRow(itemCount,
                  sale.items.reduce((n, i) => n + (i.line_total || 0), 0))
      : sale.items.map(itemRow).join("");
  return { lines, anyDiscount };
}

export function printReceipt(
  sale: Sale,
  // The whole letterhead, not a name and a number. It used to take two
  // strings, which is why the slip carried two facts: a Zimbabwean tax invoice
  // has to name the shop, where it is, how to telephone it, and the numbers it
  // is registered under, and none of those had anywhere to come from.
  shop: PharmacyIdentity,
  branchName = "",
) {
  const when = new Date(sale.created_at);
  // A receipt that must not say what the medicines were.
  //
  // A dispensing slip carries somebody's health on it, and one handed across a
  // counter in a queue discloses it to whoever is standing there. The choice is
  // made at the dispensary before anything prints and travels on the sale, so a
  // cashier who never met the patient still honours it.
  //
  // What is withheld is the NAMES. The count, the totals, the tax and the
  // invoice number all print, because it is a tax invoice and because the
  // pharmacy can reconstruct the lines from the number when it has to.
  // BY ORIGIN AS WELL AS BY CHOICE.
  //
  // `receipt_private` is a decision somebody makes at the dispensary, and a
  // privacy rule that depends on being remembered fails on the day it matters.
  // A sale that came off a script is withheld whether or not anybody ticked
  // anything: see `isDispensing`.
  const dispensed = isDispensing(sale);
  const discreet = dispensed
    || !!(sale as { receipt_private?: boolean }).receipt_private;
  const itemCount = sale.items.reduce((n, i) => n + (i.quantity || 0), 0);

  /** A row, only when there is something to put in it.
   *
   *  The house rule: a label with nothing after it is not information, and a
   *  dash in its place is worse. A shop that has not filled in its VAT number
   *  prints no VAT line rather than an empty one. */
  const row = (label: string, value: unknown, cls = "") =>
    value === null || value === undefined || value === "" || value === 0
      ? ""
      : `<tr><td>${label}</td><td class="r ${cls}">${value}</td></tr>`;

  const { lines, anyDiscount } = receiptItemRows(sale);

  // WHO PAID WHAT. The old block said "Shortfall", which is the pharmacy's
  // word for the gap in its own claim, not the customer's word for their own
  // money. On a slip handed to a patient it reads as a penalty.
  //
  // So the two payments are simply listed, each with who made it: the scheme
  // by name and what it approved, then what was taken at the till and how.
  // Nothing is labelled a shortfall and nothing is labelled a split, because
  // between them those two words describe an ordinary payment as a problem.
  const scheme = schemePaid(sale);
  // AND THE ROUNDING, ON THE PATIENT'S SIDE OF THE SLIP.
  //
  // A scheme settles a shortfall to the cent and there are no coins here, so
  // the counter was asked for the nearest figure it could take. The customer
  // is holding paperwork from their fund that says 7.37 beside a receipt that
  // says 7.40, and the one line that reconciles the two belongs on the
  // receipt rather than in an argument. Said as a rounding, which is what it
  // is - never as a discount, a surcharge or a fee.
  const rounded = roundedBy(sale);
  const paidHere = Math.max(0, (scheme
    ? Math.max(0, Number(sale.claim?.patient_liable ?? 0))
    : sale.total) + rounded);
  const settlement = `
    <table>
      ${scheme ? row(scheme.who, money(scheme.amount)) : ""}
      ${rounded
        ? row(rounded > 0 ? "Rounded up" : "Rounded down",
              money(Math.abs(rounded)))
        : ""}
      ${row(`Paid at till (${howItWasPaid(sale)})`,
            money(paidHere))}
      ${worthBreakingDown(sale)
        ? customerTenders(sale).map((t) => {
            if (!inAnotherCurrency(t)) {
              return row(`   ${tenderWords(t)}`,
                         money(t.amount_in_base || t.amount));
            }
            /* THE FACE AMOUNT, IN ITS OWN MONEY, AND THEN THE CONVERSION.
               This printed `money(t.amount_in_base)` with the currency code
               appended to the LABEL, so a ZiG swipe of 1,505.00 read
               "Card ZWG  $43.00" — a base figure wearing another currency's
               name, which is worse than omitting it. What the customer
               handed over is 1,505.00 ZWG; the 43.00 is what the shop
               counts it as, and the rate is the line that joins the two.
               `money`'s second argument is a SYMBOL, so the code is passed
               with a trailing space rather than used as a prefix. */
            return row(`   ${tenderWords(t)}`,
                       money(t.amount, `${t.currency_code} `))
                 + row(`      converted at ${t.rate_used}`,
                       money(t.amount_in_base));
          }).join("")
        : ""}
      ${row("Tendered", sale.amount_tendered ? money(sale.amount_tendered) : "")}
      ${row("Change", sale.change_due ? money(sale.change_due) : "")}
    </table>`;

  const claimRef = sale.claim
    ? `<table>
         ${row("Claim", sale.claim.claim_number)}
         ${row("Claim status", sale.claim.status.toUpperCase())}
       </table>`
    : "";

  const loyalty =
    sale.loyalty_points_earned || sale.loyalty_points_redeemed
      ? `<hr><table>
           ${/* "$1.50 off" rather than "-$1.50": a leading dash on a receipt
                 is the one character this product never prints for a value,
                 and a customer reads the word faster than the sign. */ ""}
           ${row("Points redeemed", sale.loyalty_points_redeemed
                 ? `${money(sale.loyalty_points_redeemed)} off` : "")}
           ${row("Points earned", sale.loyalty_points_earned
                 ? sale.loyalty_points_earned + " pts" : "")}
         </table>`
      : "";

  const customer = sale.patient as
    { tin?: string; vat_number?: string } | null | undefined;

  printHtml(
    `Receipt ${sale.sale_number}`,
    RECEIPT_CSS,
    `<div class="c"><img class="logo" src="${window.location.origin}/logo.png" alt="">
       <h1>${shop.name}</h1>
       <div class="sub">
         ${shop.registeredName && shop.registeredName !== shop.name
           ? `${shop.registeredName}<br>` : ""}
         ${branchName ? `${branchName}<br>` : ""}
         ${shopAddress(shop) ? `${esc(shopAddress(shop))}<br>` : ""}
         ${shop.phone ? `Tel ${shop.phone}<br>` : ""}
         ${/* No MCAZ registration number here. See the same place in
              deviceAgent.ts: a till slip is not the document it is read
              off, and the two renderers head the slip alike. */""}
         ${shop.vatNo ? `VAT No. ${shop.vatNo}<br>` : ""}
         ${shop.tin ? `TIN ${shop.tin}<br>` : ""}
       </div>
       <!-- The document's own name, with how it was settled, which is how
            every till slip in this market heads itself. -->
       <div class="doc">TAX INVOICE (${howItWasPaid(sale).toUpperCase()})</div>
     </div>
     <table>
       ${row("Invoice", sale.sale_number)}
       ${row("Date", when.toLocaleString("en-ZA"))}
       ${row("Served by", sale.settled_by_name || sale.cashier_name || "")}
       ${row("Till", (sale as { terminal_id?: string }).terminal_id || "")}
       ${row("Rx", sale.rx_number || "")}
       ${sale.patient && !dispensed
         ? row("Customer", `${sale.patient.first_name} ${sale.patient.last_name}`)
         : ""}
       ${row("Customer TIN", customer?.tin || "")}
       ${row("Customer VAT No", customer?.vat_number || "")}
     </table>
     <hr>
     <table class="items">
       <tr class="hd">
         <td>Code</td><td>Qty</td><td>Description</td><td class="r">Price</td>
         ${anyDiscount ? `<td class="r">Disc</td>` : ""}<td class="r">Total</td>
       </tr>
       ${lines}
     </table>
     <hr>
     <table>
       ${row("Subtotal (excl. VAT)", money(sale.subtotal))}
       ${row("VAT", money(sale.vat_amount))}
       <tr class="tot"><td>TOTAL</td><td class="r">${money(sale.total)}</td></tr>
       ${row("Items", itemCount)}
     </table>
     ${settlement}
     ${loyalty}
     ${claimRef}
     <div class="foot">Thank you for your business.<br>Goods remain the property of ${shop.name}<br>until paid in full.<br>CUSTOMER COPY</div>`,
  );
}

const LABEL_CSS = `
  /* The printed sticker, modelled on a real one.
     Kept in step with the preview in styles.css on purpose: a preview that does
     not match what the printer produces is worse than no preview, because
     somebody signs off on the screen and the roll disagrees.

     Millimetres throughout. A thermal label is a physical object and points
     drift between browsers; millimetres do not.

     ---

     **Everything now fits, and none of it is dropped.**

     An earlier version of this file cut batch, expiry, the prescriber and the
     price because forty-two real labels all overflowed — the worst needed 79mm
     of a 42mm sticker. That was the right call against that layout. It was the
     wrong conclusion about the label: a dispensed sticker from any Zimbabwean
     counter carries all of it, on the same size of paper.

     The room came from the layout, not from the paper:

       * the patient's name was a bold heading of its own, costing a full line
         at 8.4pt. It sits inside the audit block now, which is where a
         dispenser looks for it, with the time it was handed over on the line
         under it rather than butted against it.
       * the directions were 9.6pt bold with 1.2mm padding and two rules. Real
         labels set them in condensed monospace, which fits about a third more
         characters per line and is what a patient reads at arm's length.
       * one rule instead of two, and the footer's rule removed.

     What it must carry, and why each is not optional:

       batch + expiry   a recall starts with a batch number, and the only copy
                        the patient has is this sticker
       who dispensed    the pharmacist is accountable for the hand-over
       when             to the second, because two dispensings of the same item
                        on one day are told apart by nothing else
       prescriber       who to telephone about the script
       Rx no + item     which item of how many, so four boxes can be checked
       branch           the shop that handed it over, with its address, its
                        telephone number and its code — on a chain this is not
                        head office, and it is the number the patient rings

     qa/label-fits.mjs measures the real markup at the real size and fails on a
     single pixel of overflow, so this cannot quietly drift back. */
  /* THE STICKER DECIDES THE PAGE, NOT THIS FILE.

     It said a fixed 58mm by 42mm, which is one roll. Print that onto a sticker of
     any other size and Chrome centres the small page inside the big one, so the
     label came out with a band of white above the medicine and another below
     the telephone — a third of the sticker spent on nothing, and the text
     shrunk to fit the part that was left.

     Size auto takes whatever paper the printer says it has, and the label fills
     it. A pharmacy that changes its roll changes nothing here. */
  @page { size: auto; margin: 0; }
  body { margin: 0; color: #111; font-family: Arial, Helvetica, sans-serif; }

  /* THE BOX, AND WHAT IT COST.
     *
     * A dispensing label beside a competitor's: same information, ours with
     * more of it, and theirs read as a document because it sat in a ruled box
     * with air around the words. Ours began at the edge of the paper.
     *
     * This label clips rather than overflows - overflow hidden on a fixed
     * height - and it had nothing to spare, so the border is paid for out of
     * the padding rather than added to it: 1.3mm of padding and no border
     * becomes 1.1mm of padding and 0.2mm of border, which is the same
     * millimetre of paper doing a more useful job. Side padding comes down
     * too, because a border already says where the label ends and 2mm of
     * white inside a line is a wider gutter than the line needs. */
  .label {
    width: 100%; height: 100vh; padding: 1.1mm 1.5mm; box-sizing: border-box;
    border: 0.2mm solid #111; border-radius: 0.5mm;
    display: flex; flex-direction: column;
    font-size: 6pt; line-height: 1.16;
    page-break-after: always; overflow: hidden;
  }
  .label:last-child { page-break-after: auto; }

  /* The medicine, with what it cost at the right. One line, truncated rather
     than wrapped: a second line here costs the directions a line, and a
     medicine is recognised from its first half. */
  .med {
    flex: 0 0 auto;
    display: flex; align-items: baseline; gap: 1.5mm;
    font-weight: bold; font-size: 6.6pt; line-height: 1.06;
  }
  /* The medicine's name, in full, wrapping onto as many lines as it needs.
     It was clipped with an ellipsis on one line, which printed
     "SODIUM CHLORIDE 0.9% 1000M" on a real label — the strength losing its last
     letter, and 1000M is not a unit. This is the line a patient reads to know
     what is in the box, so it is the last thing on the sticker allowed to be
     shortened, and break-word so a name longer than the sticker breaks rather
     than running off the edge. */
  .med .name {
    flex: 1 1 auto; min-width: 0;
    white-space: normal; overflow-wrap: break-word; word-break: break-word;
    line-height: 1.15;
  }
  .med { align-items: flex-start; }
  .med .price { flex: 0 0 auto; font-size: 6.8pt; }

  /* The line the sticker exists for, and the only one allowed to grow.
     Monospace because that is what a dispensing label uses and because it fits
     more per line than Arial at the same legibility. */
  /* Allowed to GROW, which is not the same as allowed to claim the slack.
     With flex-grow it took every spare millimetre on the sticker, so a short
     direction line left a hole between itself and the batch number, and the
     same rule printed onto a sheet of A4 by somebody who picked the wrong
     printer spread one label over 216mm with the pharmacy name stranded at the
     foot of the page. It still shrinks and clips when the directions are long,
     which is the case this guards. The slack now collects below the barcode,
     where it reads as the edge of the sticker rather than as a mistake. */
  /* AND NEVER THE THING THAT GIVES WAY.
     *
     * A flex-shrink of 1 made this the only child of a fixed-height column that
     * could shrink, so on a full label it did - all the way. Measured on a real
     * one: the directions box came out 1.5px tall, which is the padding and
     * none of the words. The sticker looked finished. It said the medicine, the
     * batch, the patient, the shop and the telephone, and it did not say what to
     * take. There was still a millimetre and a half of slack on the label; the
     * crush was the flex rule, not the paper.
     *
     * So nothing above the audit block shrinks now, and the audit block - seven
     * lines of small print, each of which somebody can also read off the
     * system - gives way
     * instead. Losing "Prof# AH-11204" off the bottom of a sticker is a cost.
     * Losing "ONE CAPSULE THREE TIMES A DAY" is a patient taking it wrong. */
  .dose {
    flex: 0 0 auto; min-height: 0; overflow: hidden;
    margin-top: 0.5mm; padding-bottom: 0.4mm;
    font-family: "Courier New", monospace;
    font-size: 6.6pt; font-weight: bold; line-height: 1.13;
    text-transform: uppercase;
  }

  /* Printed on a monochrome thermal head the tint renders as a light stipple,
     which still reads as a band rather than as another paragraph. */
  .warn {
    flex: 0 0 auto;
    margin-top: 0.6mm; padding: 0.5mm 1mm;
    background: #f3efe4; border-left: 0.5mm solid #a8873f;
    font-size: 5.4pt; font-weight: bold; line-height: 1.15; color: #4a3c17;
    text-transform: uppercase;
    max-height: 4.4mm; overflow: hidden;
  }

  /* The audit block. Five short lines, each one thing somebody has to be able
     to read off the box without opening the system. */
  /* NO SECTION RULES HERE, AND THE THERMAL LABEL HAS THEM.
     *
     * Not an oversight. labelPdf lays its label out in the best dressing it
     * can afford and drops the rules, then the box, when the content needs
     * the millimetres - it measures, so it can. This renderer is CSS on a
     * fixed height that clips what does not fit, so it cannot measure and
     * cannot fall back: a rule added here is a rule taken out of the bottom
     * of the barcode on a busy script, silently. Adding them cost 5px of
     * overflow when tried, which is the foot of the label.
     *
     * So the browser label gets the box, which is free, and not the rules,
     * which are not. */
  /* THE ONE BLOCK ALLOWED TO GIVE WAY on a label with more on it than 34mm
     holds - see the paragraph above .dose for why it is this one and not
     that one. It shrinks and clips from the bottom, so the batch and the
     patient, which are first, survive. */
  .audit {
    flex: 0 1 auto; min-height: 0; overflow: hidden;
    margin-top: 0.5mm;
    font-size: 5.5pt; line-height: 1.16; color: #111;
  }
  .audit div { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .audit .who { font-weight: bold; }
  .audit .when { color: #333; }

  /* The shop that handed it over. Bold name, then address and telephone: a
     patient holding a box and a question needs these on the sticker, not in a
     system somebody else can log into. */
  .foot {
    flex: 0 0 auto; margin-top: 0.5mm;
    font-size: 5.5pt; line-height: 1.14; color: #111;
  }
  .sched {
    flex: 0 0 auto; align-self: center; margin-left: 1mm; padding: 0 0.7mm;
    border: 0.25mm solid #111; border-radius: 0.6mm;
    font-size: 5.6pt; font-weight: bold; vertical-align: 0.4mm;
  }
  .foot b {
    display: block; font-size: 6.4pt; font-weight: bold;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .foot div { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  /* The shop, then the street, then the number. The name carries the weight of
     a heading without being bigger than the telephone line, which is the one
     thing read in a hurry. The street is allowed to wrap onto a second line
     rather than lose its town to an ellipsis. */
  /* The bars sit on the floor of the sticker, below everything, and never
     shrink with the rest: a barcode narrower than about 0.19mm a module stops
     being readable, and one that cannot be scanned is worse than none because
     it looks like it works. */
  .barcode {
    flex: 0 0 auto; margin-top: 0.4mm; display: flex; justify-content: center;
  }
  .barcode .bars { display: block; }
  .foot-who { font-weight: bold; font-size: 5.8pt; }
  .foot-where {
    font-size: 5.3pt; color: #333;
    white-space: normal; overflow: visible; text-overflow: clip;
  }
`;

/** Escape anything that came from the database before it becomes markup.
 *
 *  Names and directions are free text typed by staff. A product called
 *  "Vitamin C <500mg>" or a patient named "Smith & Sons" silently swallowed the
 *  rest of the line when interpolated raw, and a label that prints half a dose
 *  instruction is worse than one that fails to print.
 */
function esc(v: unknown): string {
  return String(v ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;");
}

/** Send labels to the printer.
 *
 *  `copies` exists because one dispensing often spans several boxes and each
 *  needs its own sticker. Repeating whole sets rather than consecutive
 *  duplicates keeps a patient's items together when they come off the printer.
 */
/** The markup for a sheet of labels, without printing it.
 *
 *  Split out so the overflow check can render the real thing at the real size.
 *  The sticker clips what does not fit, so a label that is too tall does not look
 *  broken — it looks finished with the bottom missing, which is the worst way for
 *  a dispensing label to fail. Measuring it is the only way to know. */
/** A dispensing timestamp, to the second.
 *
 *  Two dispensings of the same item on the same day are told apart by nothing
 *  else, so the seconds are not decoration — they are what a query about "the
 *  one from Tuesday afternoon" is answered with.
 */
function stamp(iso: string): string {
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "";
  const day = when.toLocaleDateString("en-GB",
    { day: "2-digit", month: "short", year: "2-digit" });
  const time = when.toLocaleTimeString("en-GB", { hour12: false });
  return `${day} ${time}`;
}

/** A date as a pharmacy writes it on a box: 31/03/2028. */
function shortDate(iso: string | null): string {
  if (!iso) return "";
  const when = new Date(iso);
  if (Number.isNaN(when.getTime())) return "";
  return when.toLocaleDateString("en-GB",
    { day: "2-digit", month: "2-digit", year: "numeric" });
}

/** Every spot on a sticker, in the order they print, and what each is called
 *  when it is empty and somebody has to be told what belongs there.
 *
 *  Exported because the label editor draws this list: the spots a sticker is
 *  made of are a fact of the sticker, not of the screen that edits it, and two
 *  lists would drift the first time a line was added here.
 */
export const LABEL_SPOTS: ReadonlyArray<{ key: LabelSpot; says: string }> = [
  { key: "name", says: "Medicine" },
  { key: "sched", says: "Schedule" },
  { key: "qty", says: "Quantity" },
  { key: "dose", says: "Directions" },
  { key: "warn", says: "Warnings" },
  { key: "batch", says: "Batch and expiry" },
  { key: "mfr", says: "Manufacturer" },
  { key: "patient", says: "Patient" },
  { key: "when", says: "Dispensed at" },
  { key: "by", says: "Dispensed by" },
  { key: "doc", says: "Prescriber" },
  { key: "ref", says: "Script reference" },
  { key: "shop", says: "Pharmacy" },
  { key: "where", says: "Address" },
  { key: "tel", says: "Telephone" },
];

/** The three spots that are on every sticker ever printed, empty or not.
 *
 *  The medicine, what is in the box, and what to do with it. An empty one of
 *  these is a hole in the sticker that somebody has to be able to see and fill;
 *  an empty anything-else is a line that simply is not on this label.
 *
 *  Exported so the editor offers "add words here" for exactly the spots that
 *  are not drawn - two lists of which spots always appear would disagree the
 *  first time one moved. */
export const ALWAYS_DRAWN: ReadonlyArray<LabelSpot> = ["name", "qty", "dose"];

const SPOT_SAYS: Record<LabelSpot, string> =
  Object.fromEntries(LABEL_SPOTS.map((s) => [s.key, s.says])) as
    Record<LabelSpot, string>;

/** What this sticker says at this spot: what somebody typed over it, or what
 *  the record draws there.
 *
 *  `undefined` and `""` ARE DIFFERENT, deliberately. Nothing typed means the
 *  record draws the line. An empty string is somebody having rubbed the line
 *  out, which takes it off the sticker — and a pharmacist deleting the
 *  manufacturer from a label must not have it reappear on the print.
 */
export function spoken(l: Label, spot: LabelSpot, drawn: string): string {
  const over = l.said?.[spot];
  return over === undefined ? drawn : String(over);
}

/** The markup for a sheet of labels.
 *
 *  `show` names spots to draw even when they are empty, so the editor can put
 *  a warning band on a sticker that has never had one. Nothing else asks for
 *  it: an empty spot is off the sticker, because a label with no warnings must
 *  not print an empty band, and the height it would take is height the
 *  directions need.
 */
export function labelSheetHtml(labels: Label[], copies = 1,
                               opts: { show?: Iterable<LabelSpot> } = {}): string {
  const sheet = Array.from({ length: Math.max(1, copies) }, () => labels).flat();
  // The medicine, what is in the box and the directions are on every sticker
  // ever printed, empty or not. Seeded rather than special-cased below so that
  // "which spots can vanish" is one list in one place.
  const show = new Set<LabelSpot>([...ALWAYS_DRAWN, ...(opts.show || [])]);
  const body = sheet
    .map((l) => {
      /** One spot of the sticker, as markup.
       *
       *  The data attributes are the whole of what makes this editable: the
       *  editor finds `[data-spot]` in the rendered sticker, lets somebody type
       *  into it, and hands what they typed back as `said[spot]`. They cost the
       *  print nothing - a thermal head does not read attributes - which is why
       *  the editable sticker and the printed one can stay ONE document.
       */
      const spot = (key: LabelSpot, drawn: string,
                    tag = "div", cls = ""): string => {
        const text = spoken(l, key, drawn);
        if (!text && !show.has(key)) return "";
        return `<${tag}${cls ? ` class="${cls}"` : ""} data-spot="${key}"`
             + ` data-says="${esc(SPOT_SAYS[key])}">${esc(text)}</${tag}>`;
      };

      // Batch and expiry together, or neither. "Batch: - Exp: -" is a line of
      // punctuation that costs the directions a line and tells nobody anything;
      // stock received before batches were recorded genuinely has neither.
      //
      // Built RAW and escaped once, by `spot`. It used to escape each half and
      // join the results, which cannot be typed over: an override is one line
      // of text, and a half-escaped composite has no single place to put it.
      const batchLine = [
        // The words where the number would be. A sticker with no batch line at
        // all reads as a box nobody checked the batch on; "Batch not recorded"
        // says the record is missing, which is the true and different thing.
        l.batch_number ? `Batch. ${l.batch_number}` : (l.batch_note || ""),
        l.expiry_date ? `Exp. ${shortDate(l.expiry_date)}` : (l.expiry_note || ""),
      ].filter(Boolean).join("  ");

      // Who made it, on its own line: sharing with the batch cost both of them
      // their ends - "Batch: VX-4471 Exp: 31/03/2028 Mfr: Varichem Pharm..." -
      // and a manufacturer truncated to a syllable answers nobody's question.
      const madeBy = l.manufacturer ? `Mfr. ${l.manufacturer}` : "";

      // Which item of how many, so a patient carrying four boxes can tell
      // whether one is missing.
      const refLine = [
        l.rx_number ? `RxNo. ${l.rx_number}` : "",
        l.item_count > 1 ? `Item. ${l.item_number} of ${l.item_count}` : "",
        l.doctor_practice_no ? `Prof# ${l.doctor_practice_no}` : "",
        l.branch_code ? `[${l.branch_code}]` : "",
      ].filter(Boolean).join("  ");

      // How much is in the box, and not what it cost. A price on a sticker that
      // goes into somebody's bag tells the patient nothing they need and tells
      // anybody who sees it what they paid. Money belongs on the receipt.
      const qty = l.quantity ? handedOver(l) : "";

      const phone = l.branch_phone || l.pharmacy_phone;

      return `
      <div class="label">
        ${/* The schedule sits outside the name, which truncates: put inside
              it, an S4 on a long medicine name was the first thing to be cut
              off, and the schedule is the one word on the line that must not
              be. */ ""}
        <div class="med">
          ${spot("name", onTheLabel(l),
                 "span", "name")}
          ${/* The classification the law here uses, not the internal ordinal.
                This printed "S4" on a box handed over in Harare, where a
                schedule 4 medicine is a PP - a South African classification on
                a Zimbabwean pharmacy's own sticker. Falls back to the old form
                only for a label built before the code existed. */ ""}
          ${/* EMPTY, NOT GONE. The distribution category is off the
                sticker - see labelPdf.ts - but the spot itself stays wired,
                because a label somebody has edited refers to it by
                `data-spot` and deleting the element would strip their
                saved override rather than the letters. */ ""}
          ${spot("sched", "", "span", "sched")}
          ${spot("qty", qty, "span", "price")}
        </div>
        ${spot("dose", l.dosage_instructions || "", "div", "dose")}
        ${spot("warn", l.warnings || "", "div", "warn")}
        <div class="audit">
          ${spot("batch", batchLine)}
          ${spot("mfr", madeBy)}
          ${/* The patient on their own line, and when it was handed over under
                it. They shared a line to save one. What that produced was
                "Samuel Matoveru 17 Sept 26 14:22:09", where the name runs
                straight into a date with nothing between them but a gap - and
                the name is the one thing on the sticker somebody checks before
                handing the bag over. */ ""}
          ${spot("patient", l.patient_name || "", "div", "who")}
          ${spot("when", stamp(l.dispensed_at), "div", "when")}
          ${spot("by", l.dispensed_by ? `Dispensed by. ${l.dispensed_by}` : "")}
          ${spot("doc", l.doctor_name ? `Doc. ${l.doctor_name}` : "")}
          ${spot("ref", refLine)}
        </div>
        <div class="foot">
          ${/* WHOSE PHARMACY DISPENSED THIS, then how to reach them.

                The name and the street were taken off to save three lines on a
                small sticker, on the reasoning that the bag already says it.
                A bag is not what a patient still has at ten at night, and a box
                that cannot say where it came from is a box nobody can query or
                return. The shop that handed it over goes first, its street
                under it, and the number to ring in bold beneath both - read in
                that order because that is the order the questions come in.

                The branch's own details where it has them, the pharmacy's where
                it does not, so a single-shop pharmacy that never filled in a
                branch record still prints something true. */ ""}
          ${spot("shop", l.branch_name || l.pharmacy_name || "", "div", "foot-who")}
          ${spot("where", l.branch_address || l.pharmacy_address || "",
                 "div", "foot-where")}
          ${spot("tel", phone ? `Tel: ${phone}` : "", "b")}
        </div>
        ${/* The script's own number, as bars, along the bottom. MCAZ expects a
              dispensed script to carry one. Not escaped because it is not text:
              it is markup this file built from the number itself. Not a spot:
              bars are not words, and a barcode somebody can retype is a barcode
              that can name another script. */ ""}
        ${l.rx_number ? `<div class="barcode">${barcodeSvg(l.rx_number)}</div>` : ""}
      </div>`;
    })
    .join("");
  return `<style>${LABEL_CSS}</style>${body}`;
}

/** The script number as bars, as an SVG sized in millimetres.
 *
 *  The same encoder the PDF label uses, so the two paths cannot print different
 *  symbols. SVG rather than a canvas because this is built as a string on the
 *  way into a print window, where there is nothing to draw on yet, and because
 *  a vector scales to whatever density the driver rasterises at.
 */
/** Exported so the phone-pairing control draws its code with this same
 *  encoder. Two ways to draw a Code 128 in one product is two ways for it to
 *  be wrong, and only one of them has guards pointed at it. */
export function barcodeSvg(text: string, wideMm = 54, tallMm = 3.4): string {
  const clean = String(text ?? "").trim();
  const modules = clean ? code128Width(clean) : 0;
  if (!modules) return "";
  const unit = wideMm / modules;
  const bars = code128Rects(clean)
    .map((r) => `<rect x="${(r.x * unit).toFixed(3)}" y="0" `
              + `width="${(r.width * unit).toFixed(3)}" height="${tallMm}"/>`)
    .join("");
  return `<svg class="bars" viewBox="0 0 ${wideMm} ${tallMm}" `
       + `width="${wideMm}mm" height="${tallMm}mm" preserveAspectRatio="none" `
       + `shape-rendering="crispEdges" fill="#000" aria-hidden="true">${bars}</svg>`;
}

/** The labels as a standalone document, for showing what will be printed.
 *
 *  Rendered into an iframe by the preview so that the sticker on screen and the
 *  sticker on the roll are the same markup and the same stylesheet, not two
 *  designs that agree today. `LabelSheet` drew its own once; the layouts drifted
 *  apart at the first change, which is a preview that lies, and somebody signs
 *  off on the screen while the printer disagrees.
 */
export function labelPreviewDoc(
  labels: Label[],
  opts: { editable?: boolean; show?: Iterable<LabelSpot> } = {},
): string {
  const sheet = labelSheetHtml(labels, 1, { show: opts.show })
    .replace(/^<style>[\s\S]*?<\/style>/, "");
  // TYPED ON THE PAPER ITSELF, not into a form beside it.
  //
  // The attribute is added here and never in `labelSheetHtml`, so it cannot
  // reach a printer: a sticker on a roll is not editable, and a print path that
  // carried the attribute would be a path where the two documents differ again.
  // The regex rewrites markup THIS FILE wrote a line ago, on an attribute this
  // file spells - it is not parsing HTML it was handed.
  const paper = opts.editable
    ? sheet.replace(/ data-spot="/g,
                    ' contenteditable="plaintext-only" tabindex="0" data-spot="')
    : sheet;
  return `<!doctype html><html><head><meta charset="utf-8">` +
    `<style>${LABEL_CSS}` +
    // Stacked with a gap so the edges of each sticker are visible on screen.
    // The printer gets one per page and never sees this.
    `.label { page-break-after: auto; margin: 0 auto 3mm; ` +
    `box-shadow: 0 0 0 1px rgba(0,0,0,0.25); background: #fff; }` +
    `body { background: transparent; padding: 2mm 0; }` +
    (opts.editable ? EDITABLE_CSS : "") +
    `</style></head><body>${paper}</body></html>`;
}

/** What marks a spot as somewhere you can type, ON SCREEN ONLY.
 *
 *  Every rule here is cosmetic and none of it changes a box's size, which is
 *  the property that lets the editable sticker stay the printed sticker: an
 *  outline draws outside the box, a background paints inside it, and the
 *  placeholder only ever appears in a spot that is empty - where, by
 *  definition, nothing is being pushed out of the way.
 */
const EDITABLE_CSS = `
  /* THE FRAME IS THE STICKER, with nothing round it.
     Stacked for looking at, the labels get a margin and the page gets padding
     so their edges show. Typed on, there is one label in the frame and that
     padding pushed 8px of a 129px sticker out of the bottom of it - the
     barcode and the shop's telephone, gone from the preview and present on the
     print, which is the one thing this document may not do. */
  html, body { margin: 0; padding: 0; }
  .label { margin: 0; }

  [data-spot] { cursor: text; border-radius: 0.3mm; }
  [data-spot]:hover { background: #fff6cc; }
  [data-spot]:focus {
    outline: 0.25mm solid #2f6feb; outline-offset: 0.15mm;
    background: #fff;
  }
  /* WHAT BELONGS HERE, in a spot with nothing in it. A sticker whose
     manufacturer has been rubbed out is otherwise a gap nobody can find
     again. */
  [data-spot]:empty::before {
    content: attr(data-says);
    color: #9aa0a6; font-weight: normal; text-transform: none;
  }
`;

/** Why this label may not print, or "" when it may.
 *
 *  A medicine label names its batch and its expiry, or it does not go on a box:
 *  those two lines are what a recall is traced by. The server decides and says
 *  why; this applies the same rule when it has not, so an older server cannot
 *  let a label out that a newer one would refuse.
 */
export function labelRefusal(_l: Label): string {
  // NOTHING REFUSES A LABEL. Kept as a function because several call sites ask
  // it, and the honest answer is "no reason".
  //
  // This withheld a sticker whose batch was not on file. The reason somebody
  // reprints is usually that the sticker DID NOT COME OUT at dispensing - so
  // the rule bit exactly when the label was needed, with a patient waiting. On
  // imported history, where no `BatchAllocation` was ever written, for ever -
  // the importers write `Dispensing` rows directly and write no allocation.
  //
  // What is not on file is printed in words instead - `batch_note` and
  // `expiry_note`. The sticker tells the truth and the medicine goes out.
  return "";
}

export interface RefusedLabel { label: Label; why: string }

/** The labels that may print, and the ones held back with the reason for each. */
export function splitPrintable(labels: Label[]): { printable: Label[]; refused: RefusedLabel[] } {
  const printable: Label[] = [];
  const refused: RefusedLabel[] = [];
  for (const label of labels) {
    const why = labelRefusal(label);
    if (why) refused.push({ label, why });
    else printable.push(label);
  }
  return { printable, refused };
}

/** What to tell the dispenser about labels that were held back — by medicine,
 *  so they know which box is still without a sticker. */
export function refusedSummary(refused: RefusedLabel[]): string {
  const name = (l: Label) => `${l.product_name}${l.strength ? ` ${l.strength}` : ""}`;
  if (refused.length === 1) return `${name(refused[0].label)} was not printed. ${refused[0].why}`;
  return `${refused.length} labels were not printed. `
    + refused.map((r) => `${name(r.label)}. ${r.why}`).join(" ");
}

/** Print through the browser's dialog. Refused labels never reach the sheet,
 *  whoever called this; what was held back is returned so the caller can say. */
export function printLabels(labels: Label[], copies = 1): { printed: number; refused: RefusedLabel[] } {
  const { printable, refused } = splitPrintable(labels);
  if (printable.length === 0) return { printed: 0, refused };
  const sheet = Array.from({ length: Math.max(1, copies) }, () => printable).flat();
  // A SPACE, NOT A NAME.
  //
  // Chrome prints the document's title into the page header, and on a 42mm
  // sticker that header is a third of the label: a real one came off the roll
  // reading "3 PM" in one corner and "Dispensing labels" in the other, with the
  // medicine pushed into the bottom two thirds. The title is the half of that
  // we control, so it says nothing. A blank title is not enough — Chrome falls
  // back to printing the URL — so it is a space.
  //
  // The other half, the date and time, is the browser's and no stylesheet can
  // remove it. It is off when "Headers and footers" is unticked in the print
  // dialog, which Chrome then remembers for that printer; printing through the
  // label agent instead skips the browser dialog altogether.
  printHtml(" ", LABEL_CSS,
            labelSheetHtml(sheet).replace(/^<style>[\s\S]*?<\/style>/, ""));
  return { printed: sheet.length, refused };
}

/** The typed label's own rules, on top of the dispensing label's stylesheet.
 *
 *  One copy, used by the printer and by the preview on screen. The sticker in
 *  this file and the sticker in `styles.css` drifted apart once already, and
 *  the note on LABEL_CSS above records what that cost: somebody signed a label
 *  off on screen and the roll disagreed. There is nothing to drift here. */
const TYPED_CSS = `
  body { margin: 0; background: #fff; }
  .tl { display: block; page-break-after: always; }
  .tl:last-child { page-break-after: auto; }
`;

/** The lines the printer is actually handed.
 *
 *  Trailing blanks are the empty bottom of the form, not part of the label;
 *  blanks in the middle are spacing somebody asked for and stay. Written once
 *  and shared, so the sticker previewed on screen is built from exactly the
 *  array the printer gets: a preview assembled separately from the print is
 *  how the old label preview came to disagree with the roll.
 */
export function linesForTheRoll(lines: string[]): string[] {
  let last = -1;
  for (let i = lines.length - 1; i >= 0; i -= 1) {
    if ((lines[i] ?? "").trim() !== "") { last = i; break; }
  }
  return lines.slice(0, last + 1).map((l) => l.trimEnd());
}

/** One typed sticker, as markup — THE SAME DRAWING THE ROLL GETS.
 *
 *  WHAT WAS WRONG, AND WHY THE FIRST FIX MISSED IT.
 *
 *  A typed label is drawn by `typedPlacement`, which wraps each line to the
 *  paper, chooses one point size for the medicine and a smaller one for the
 *  pharmacy, rules where a blank line was typed and spreads the block down
 *  the sticker. That is what a Zebra prints and what the raster printer
 *  prints, and on 24 December it was rewritten so a short label fills its
 *  sticker instead of sitting in the corner.
 *
 *  This function was a FOURTH layout and did not change. It set every line
 *  at a flat `9pt`, in a flex column pinned to `flex-start`, with no
 *  wrapping, no second size, no rules and no spread. So a pharmacy printing
 *  through the browser — which is the fallback whenever the label route is
 *  not ready, and the only route for a pharmacy with no label printer —
 *  carried on getting the old sticker. Photographed at Kwekwe on 24
 *  December, after the fix shipped in 1.8.242: "IBUPROFEN 400MG TABLETS"
 *  and seven more lines of 9pt text in the top eighth of the paper, the
 *  address running unwrapped across the box, and five sixths of the sticker
 *  blank. The giveaway that it was this path and not the roll: the roll
 *  layout BREAKS "9281 Metro Hypermarket, Kwekwe Township, Kwekwe." over
 *  two lines, and on the photograph it is one.
 *
 *  THE RULE THIS RESTORES is the one `labelPdf.ts` is built on and states in
 *  its own header: one layout, several renderers, "there must not be three
 *  layouts". The typed label now has one too. Nothing here decides anything
 *  about where a word goes; it draws what `typedPlacement` worked out.
 *
 *  AS AN SVG, for one reason: `Placed.y` is a BASELINE. SVG `<text y>` is a
 *  baseline, and CSS `top` is the top of a line box, which is the baseline
 *  less an ascent the stylesheet cannot know. Positioning these with `top`
 *  would mean guessing a font metric and being a point or two out on every
 *  line — i.e. inventing a fourth layout again, quietly.
 */
function typedLabelHtml(lines: string[],
                        mm = sticker()): string {
  const paper = { wide: mm.wide, tall: mm.tall };
  //: Two decimals is a hundredth of a point - a thousandth of a millimetre
  //: on the paper - and keeps the markup readable.
  const f = (n: number) => Math.round(n * 100) / 100;
  const bars = typedFurniture(paper, lines)
    .map((r) => `<rect x="${f(r.x)}" y="${f(r.y)}"`
      + ` width="${f(r.w)}" height="${f(r.h)}"/>`)
    .join("");
  const body = typedPlacement(lines, paper)
    .map((t) => `<text x="${f(t.x)}" y="${f(t.y)}" font-size="${f(t.size)}"`
      // The faces `cssFontFor` names, so the browser, the canvas raster and
      // the PDF all set the same string in the same face at the same size.
      + (t.font === "mono"
        ? ` font-family="Courier New, Courier, monospace" font-weight="bold"`
        : ` font-family="Helvetica, Arial, sans-serif"`
          + (t.font === "bold" ? ` font-weight="bold"` : ""))
      + `>${esc(t.text)}</text>`)
    .join("");
  // `viewBox` in points and `width`/`height` in millimetres: the drawing is
  // computed in points and the paper is a physical object.
  return `<svg class="tl" xmlns="http://www.w3.org/2000/svg"`
    + ` width="${paper.wide}mm" height="${paper.tall}mm"`
    + ` viewBox="0 0 ${f(paper.wide * PT)} ${f(paper.tall * PT)}"`
    + ` fill="#111">${bars}${body}</svg>`;
}

/** A label somebody typed, printed through the browser.
 *
 *  The roll agent is the better path and takes it first; this is for the
 *  pharmacies that have no label printer, which are exactly the ones most
 *  likely to want a typed label in the first place.
 *
 *  It reuses the dispensing label's stylesheet rather than inventing a second
 *  one, so a typed label comes off the same size as every other label and not
 *  as a sheet of A4 with eight words on it.
 */
export function printTypedLabels(lines: string[], copies = 1,
                                 mm = sticker()): void {
  const sheet = Array.from({ length: Math.max(1, copies) },
                           () => typedLabelHtml(lines, mm)).join("");
  // THE PAPER THIS PHARMACY ACTUALLY LOADED.
  //
  // `LABEL_CSS` leaves the page at `size: auto` on purpose, which is right
  // for a roll that reports its own sticker and wrong for the printer this
  // path exists for: a pharmacy with no label printer, printing to whatever
  // is on the desk. On A4 the label became an A4 box with nine point text in
  // the corner of it. Naming the sticker makes the browser put the same
  // rectangle on the page that the preview shows and the roll would burn.
  const page = `@page { size: ${mm.wide}mm ${mm.tall}mm; margin: 0; }`;
  // A space for the title, for the reason given on printLabels above: Chrome
  // prints the document title into the page header, and on a 42mm sticker that
  // header is a third of the label.
  //
  // WITHOUT `LABEL_CSS`, which it used to carry. That stylesheet lays out a
  // DISPENSING label - a flex column, its own padding, its own border, its
  // own type sizes - and the typed sticker now arrives fully drawn, box
  // included. Handing it both meant a border inside a border and a
  // millimetre of padding pushing the drawing off its own paper.
  printHtml(" ", TYPED_CSS + page, sheet);
}

/** The typed sticker as a document, for the preview beside the typing.
 *
 *  THE WHOLE REASON THE DIALOG MAKES SENSE. Sixteen numbered boxes are a form;
 *  they say nothing about what comes off the roll, which is the only question
 *  somebody typing a label has. This is the same markup and the same
 *  stylesheet the printer is handed, in an iframe so the print rules — which
 *  set things on `body` — cannot leak into the application.
 *
 *  `width` is the roll in millimetres. The printed page is `size: auto` and
 *  takes whatever the printer says it has, so the preview has to be told; 58mm
 *  by 42mm is the common dispensing roll and the one the sticker was laid out
 *  against.
 */
export function typedLabelPreviewDoc(lines: string[],
                                     mm = { w: sticker().wide,
                                            h: sticker().tall }): string {
  return `<!doctype html><html><head><meta charset="utf-8">`
    + `<style>${TYPED_CSS}`
    // The sticker is its own object on screen, with an edge, rather than the
    // whole page: the point of looking is to see where the words stop.
    + `.tl { margin: 0 auto; page-break-after: auto;`
    + ` box-shadow: 0 0 0 1px rgba(0,0,0,0.3); background: #fff; }`
    + `body { background: transparent; padding: 0; }`
    + `</style></head><body>`
    + `${typedLabelHtml(lines, { wide: mm.w, tall: mm.h })}</body></html>`;
}
