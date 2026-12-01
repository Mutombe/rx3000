/** The X read and the Z read, on one sheet a cashier hands over.
 *
 *  WHAT THESE ARE
 *
 *  An **X read** is a question, taken mid-shift as often as anybody likes,
 *  which changes nothing. A supervisor takes one before relieving a cashier,
 *  or when the drawer looks wrong and nobody wants to close the shift to find
 *  out why.
 *
 *  A **Z read** is the close: the figure the cash in the bag is checked
 *  against, and the number that goes in the book.
 *
 *  THREE FIGURES, NOT ONE
 *
 *  Invoiced, tendered and owed. Measured on a real shift, 104 sales invoiced
 *  USD 5,344.61 while the tenders came to 3,981.94 — and the missing 1,362.67
 *  is the schemes' share, which never passed through the drawer. A sheet that
 *  loses it holds a cashier to a figure that does not add up; one that counts
 *  it as takings asks them to find money that was never there. So all three
 *  are here, and they meet.
 *
 *  AND PER CURRENCY, NEVER SUMMED. Both currencies sit in one drawer and are
 *  counted, banked and reconciled separately.
 */
import { useEffect, useState } from "react";
import { Printer } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import ModalClose from "./ModalClose";
import { inCurrency } from "../money";

/** The tenders, in the order a cashier thinks of them: the one that can be
 *  miscounted first, then the ones a machine or a scheme vouches for. */
const METHODS: [keyof Book, string][] = [
  ["cash", "Cash"],
  ["card", "Card"],
  ["mobile_money", "Mobile money"],
  ["medical_aid", "Medical aid"],
  ["account", "On account"],
  ["other", "Other"],
];

interface Book {
  currency: string;
  cash: number;
  card: number;
  mobile_money: number;
  medical_aid: number;
  account: number;
  other: number;
  invoiced: number;
  tendered: number;
  owed: number;
  sales: number;
  items: number;
  ex_vat: number;
  vat: number;
}

interface Reading {
  kind: "x" | "z";
  shift_id: number;
  till_no: string;
  cashier: string;
  opened_at: string | null;
  closed_at: string | null;
  taken_at: string;
  status: string;
  books: Book[];
  voided: { count: number; value: number };
  refunded: { count: number; value: number };
  opening_float: number | null;
  counted: number | null;
  expected: number | null;
  variance: number | null;
  says: string;
}

export default function TillReading({ shiftId, kind, onClose }: {
  shiftId: number;
  kind: "x" | "z";
  onClose: () => void;
}) {
  const [data, setData] = useState<Reading | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    setData(null);
    api.get<Reading>(`/api/shifts/${shiftId}/${kind}-report`)
      .then(setData)
      .catch((e) => setError(errorText(e, "The reading could not be taken.")));
  }, [shiftId, kind]);

  const title = kind === "x" ? "X read" : "Z read";

  return (
    <div className="modal-backdrop" onClick={onClose}>
      {/* `print-area`, WITHOUT WHICH THE PRINT BUTTON PRINTED THE CASH OFFICE.
          The rule for this is in styles.css under "printing from a modal" and
          says exactly what went wrong here: "Printing one without this puts
          the dimmed backdrop and the page behind it on the paper." So a
          supervisor taking an X read got the stat tiles, the cash-up panel,
          both takings tables and the whole shift history, with the read
          itself clipped to the height of its own scrollport. One class, and
          what comes out is the read. */}
      <div className="modal tr-sheet print-area"
           onClick={(e) => e.stopPropagation()}>
        {/* `onClose`, NOT `close`. This read `onClose={close}`, and there is
            no `close` in this module — so it resolved to `window.close`,
            which a page the user navigated to is not allowed to call. The X
            on both of the cash office's dialogs did nothing whatever, and
            nothing threw: a bare global is a valid identifier, so neither
            TypeScript nor the console had anything to say about it. */}
        <ModalClose onClose={onClose} />
        <div className="imp-head">
          <h2>
            {title}
            <span className="muted"> · till {data?.till_no || "not numbered"}</span>
          </h2>
          <div className="page-actions">
            <button className="btn secondary small" aria-label="Print this read"
                    title="Print this read"
                    disabled={!data}
                    onClick={() => {
                      if (!data) return;
                      /* NO TOAST AFTER IT. `window.print()` hands over to
                         the machine's own print dialogue and comes back the
                         same way whether somebody printed, saved a PDF or
                         pressed Cancel — so "has gone to the printer" was a
                         claim this code cannot make, and it was made every
                         time. The print dialogue is its own feedback. */
                      window.print();
                    }}>
              <Printer size={15} weight="bold" />
            </button>
          </div>
        </div>

        {error && <div className="alert error">{error}</div>}

        {!data && !error && <p className="muted">Taking the reading.</p>}

        {data && (
          <>
            {/* THE SHEET IN ONE SENTENCE, for somebody who reads nothing
                else — which at the end of a shift is most people. */}
            <p className={data.kind === "x" ? "alert" : "alert info"}>
              {data.says}
            </p>

            <dl className="kv tr-who">
              <dt>Cashier</dt><dd>{data.cashier}</dd>
              <dt>Shift</dt>
              <dd>
                #{data.shift_id}
                {data.opened_at && `, opened ${new Date(data.opened_at)
                  .toLocaleString("en-ZW")}`}
                {data.closed_at
                  ? `, closed ${new Date(data.closed_at).toLocaleString("en-ZW")}`
                  : ", still open"}
              </dd>
              <dt>Read taken</dt>
              <dd>{new Date(data.taken_at).toLocaleString("en-ZW")}</dd>
            </dl>

            {data.books.length === 0 ? (
              <p data-said className="muted">
                Nothing went through this till during the shift, so there is no
                reading to take.
              </p>
            ) : data.books.map((book) => (
              <section className="tr-book" key={book.currency}>
                <div className="card-head">
                  <h3>{book.currency}</h3>
                  <span className="muted">
                    {book.sales.toLocaleString()} sale
                    {book.sales === 1 ? "" : "s"}, {book.items.toLocaleString()}{" "}
                    item{book.items === 1 ? "" : "s"}
                  </span>
                </div>

                <table className="tr-lines">
                  <tbody>
                    {METHODS.map(([key, label]) => (
                      <tr key={key}>
                        <td>{label}</td>
                        <td className="num">
                          {book[key]
                            ? inCurrency(book.currency, book[key] as number)
                            : <span className="muted">none</span>}
                        </td>
                      </tr>
                    ))}
                    <tr className="tr-sum">
                      <td><b>Taken at this till</b></td>
                      <td className="num">
                        <b>{inCurrency(book.currency, book.tendered)}</b>
                      </td>
                    </tr>
                    {/* THE SHARE THAT NEVER REACHED THE DRAWER, named. This
                        is the figure that used to sit on the report under no
                        heading at all. */}
                    <tr>
                      <td>
                        Invoiced and owed
                        <div className="muted small">
                          schemes and accounts, not in the drawer
                        </div>
                      </td>
                      <td className="num">
                        {book.owed
                          ? inCurrency(book.currency, book.owed)
                          : <span className="muted">nothing outstanding</span>}
                      </td>
                    </tr>
                    <tr className="tr-sum">
                      <td><b>Invoiced in total</b></td>
                      <td className="num">
                        <b>{inCurrency(book.currency, book.invoiced)}</b>
                      </td>
                    </tr>
                    <tr>
                      <td>Of which VAT</td>
                      <td className="num">
                        {inCurrency(book.currency, book.vat)}
                      </td>
                    </tr>
                  </tbody>
                </table>
              </section>
            ))}

            <section className="tr-book">
              <div className="card-head"><h3>The drawer</h3></div>
              <dl className="kv">
                <dt>Opening float</dt>
                <dd>{data.opening_float === null
                  ? <span className="muted">not counted</span>
                  : inCurrency(data.books[0]?.currency ?? "USD",
                               data.opening_float)}</dd>
                <dt>Expected</dt>
                <dd>{data.expected === null
                  // SAID, NOT SHOWN AS A GAP. Mid-shift there is nothing
                  // counted to compare against, and a variance of zero
                  // against an uncounted drawer is a lie.
                  ? "Nothing is expected yet: this is a reading, not a close"
                  : inCurrency(data.books[0]?.currency ?? "USD", data.expected)}</dd>
                <dt>Counted</dt>
                <dd>{data.counted === null
                  ? "The drawer has not been counted"
                  : inCurrency(data.books[0]?.currency ?? "USD", data.counted)}</dd>
                <dt>Variance</dt>
                <dd className={data.variance ? "tr-off" : ""}>
                  {data.variance === null
                    ? "There is nothing to compare until the drawer is counted"
                    : data.variance === 0
                      ? "The drawer counted to exactly what was expected"
                      : `${data.variance > 0 ? "Over" : "Short"} by `
                        + inCurrency(data.books[0]?.currency ?? "USD",
                                     Math.abs(data.variance))}
                </dd>
                <dt>Voided</dt>
                <dd>{data.voided.count
                  ? `${data.voided.count} sale${data.voided.count === 1 ? "" : "s"}`
                    + `, worth ${data.voided.value.toLocaleString()}, not in `
                    + `the totals above`
                  : "No sale was voided during this shift"}</dd>
                <dt>Refunded</dt>
                <dd>{data.refunded.count
                  ? `${data.refunded.count} refund`
                    + `${data.refunded.count === 1 ? "" : "s"}, `
                    + `${Math.abs(data.refunded.value).toLocaleString()} out of `
                    + `the drawer`
                  : "Nothing was refunded during this shift"}</dd>
              </dl>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
