/** What the medical aids owe this pharmacy, and how long they have owed it.
 *
 *  WHY THIS IS NOT THE RECOVERY SCREEN AGAIN
 *
 *  Recovery answers the dispenser's question — who has paid, who has not, what
 *  is worth chasing this morning. This answers the bookkeeper's: how much is
 *  owed, how old it is, and what share has gone past the age where it usually
 *  stops arriving on its own. The same arithmetic, a different question, and
 *  it is reached from both Claims and Accounts because both people need it.
 *
 *  THE AGE IS THE REPORT
 *
 *  A total is nearly useless alone. A pharmacy owed 80,000 is in good health
 *  if all of it is current and in trouble if half is past ninety days, and the
 *  same number appears on the balance sheet either way.
 *
 *  AND IT RECONCILES WITH RECOVERY OUT LOUD
 *
 *  Recovery counts refused claims; this does not, because a claim the funder
 *  has refused is not money the pharmacy is owed. So the two legitimately
 *  differ, and the refused figure is printed rather than left to be hunted —
 *  two screens disagreeing about one thing is how a pharmacy ends up with two
 *  numbers and no answer.
 */
import { useCallback, useEffect, useState } from "react";
import { Coins } from "@phosphor-icons/react";

import { api, errorText } from "../api";
import CurrencySwitch from "../components/CurrencySwitch";
import { EntityLink } from "../components/Filters";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { Highlights } from "../components/record";
import Th from "../components/Th";
import { useToast } from "../components/Toast";
import { inCurrency } from "../money";

interface Scheme {
  scheme_id: number;
  scheme: string;
  scripts: number;
  submitted: number;
  paid: number;
  outstanding: number;
  buckets: Record<string, number>;
  oldest_days: number;
}

interface Book {
  currency: string;
  schemes: Scheme[];
  submitted: number;
  paid: number;
  outstanding: number;
  buckets: Record<string, number>;
  past_90: number;
  past_90_percent: number;
  /** What recovery counts and this does not: claims the funder refused. */
  refused: number;
  /** AND WHAT NOBODY HAS BEEN ASKED FOR. Claims worked out in this software
   *  for schemes that reach no funder: not owed by a funder, who has never
   *  seen them, and not owed by the patient either. They sat in this book as
   *  debt, which had a pharmacy chasing funders for claims they were never
   *  sent. Carried so the two screens reconcile; `says` states it. */
  never_sent: number;
  says: string;
}

interface Owed {
  as_at: string;
  books: Book[];
  bucket_names: string[];
}

/** How far back to look. A claims cycle is a month, so the useful windows are
 *  a quarter, a half year and a year. */
const WINDOWS: [string, string][] = [
  ["90", "The last 90 days"],
  ["180", "The last 6 months"],
  ["365", "The last year"],
];

export default function ClaimReceivables() {
  const [data, setData] = useState<Owed | null>(null);
  const [days, setDays] = useState("365");
  const [currency, setCurrency] = useState("");
  const [failed, setFailed] = useState(false);
  const toast = useToast();

  const load = useCallback(() => {
    setData(null);
    setFailed(false);
    api.get<Owed>(`/api/claiming/receivables?days=${days}`)
      .then(setData)
      .catch((e) => {
        setFailed(true);
        toast.error(errorText(e, "What the funders owe could not be read."));
      });
  }, [toast, days]);
  useEffect(load, [load]);

  const books = (data?.books ?? [])
    .filter((b) => !currency || b.currency === currency);
  const main = books[0];

  return (
    <>
      <PageHead
        title="What the funders owe"
        hint="Claims receivable, by age, in the currency they were claimed in"
        bring={
          <Select value={days} onChange={setDays}
                  options={WINDOWS.map(([value, label]) => ({ value, label }))} />
        }
      />

      {/* Drawn at once: these labels are written here and never change. */}
      <div className="card">
        <Highlights items={[
          { label: "Submitted",
            value: <Figure ready={!!data} w="11ch">
              {main && inCurrency(main.currency, main.submitted)}</Figure>,
            hint: main ? `${main.schemes.reduce((n, s) => n + s.scripts, 0)
              .toLocaleString()} scripts` : "to the funders" },
          { label: "Paid back", tone: data ? "ok" : undefined,
            value: <Figure ready={!!data} w="11ch">
              {main && inCurrency(main.currency, main.paid)}</Figure>,
            hint: main && main.submitted
              ? `${Math.round((main.paid / main.submitted) * 100)}% of it`
              : "of what was asked" },
          { label: "Still owed",
            tone: main?.outstanding ? "bad" : undefined,
            value: <Figure ready={!!data} w="11ch">
              {main && inCurrency(main.currency, main.outstanding)}</Figure>,
            hint: main ? `${main.schemes.length} funders` : "by the funders" },
          { label: "Past 90 days",
            tone: main?.past_90 ? "bad" : undefined,
            value: <Figure ready={!!data} w="11ch">
              {main && inCurrency(main.currency, main.past_90)}</Figure>,
            // THE SHARE IS THE HEALTH OF THE BOOK. The same total is a
            // different business depending on this number.
            hint: main ? `${main.past_90_percent}% of what is owed`
              : "the part that needs a call" },
        ]} />
      </div>

      {failed && (
        <div className="alert error">
          What the funders owe could not be read just now. Nothing is lost; try
          again.
        </div>
      )}

      {data && data.books.length > 1 && (
        <div className="toolbar">
          <CurrencySwitch currencies={data.books.map((b) => b.currency)}
                          value={currency} onChange={setCurrency}
                          counts={Object.fromEntries(data.books.map(
                            (b) => [b.currency, b.schemes.length]))} />
          <span className="muted">
            Kept apart: a debt in one currency and a debt in another are two
            debts.
          </span>
        </div>
      )}

      {data === null && !failed && (
        <div className="card">
          <TableSkeleton cols={7} rowHeight={44}
            headers={["Funder", "Scripts", "Submitted", "Paid", "Still owed",
                      "Past 90 days", "Oldest"]} />
        </div>
      )}

      {books.map((book) => (
        <section className="card" key={book.currency}>
          <div className="card-head">
            <h2><Coins size={16} weight="bold" /> {book.currency}</h2>
            <span className={`badge ${book.past_90 ? "danger" : "ok"}`}>
              {book.past_90_percent}% past 90 days
            </span>
          </div>

          {/* The book in one sentence, including why this disagrees with the
              recovery screen — stated rather than left to be hunted. */}
          <p className="muted">{book.says}</p>

          <table className="dt">
            <thead>
              <tr>
                <Th>Funder</Th>
                <Th className="num">Scripts</Th>
                <Th className="num">Submitted</Th>
                <Th className="num">Paid</Th>
                <Th className="num">Still owed</Th>
                {data?.bucket_names.map((name) => (
                  <Th className="num" key={name}>{name}</Th>
                ))}
                <Th className="num">Oldest</Th>
              </tr>
            </thead>
            <tbody>
              {book.schemes.map((s) => (
                <tr key={s.scheme_id}>
                  <td>
                    {/* To this funder's CLAIMS rather than to the funder:
                        somebody on this screen is asking what makes up the
                        figure, and the scheme's own page answers a different
                        question. It is one click further on from there. */}
                    <EntityLink to={`/claim-receivables/${s.scheme_id}`}>
                      {s.scheme}
                    </EntityLink>
                  </td>
                  <td className="num">{s.scripts.toLocaleString()}</td>
                  <td className="num">
                    {inCurrency(book.currency, s.submitted)}
                  </td>
                  <td className="num">{inCurrency(book.currency, s.paid)}</td>
                  <td className="num">
                    <b>{inCurrency(book.currency, s.outstanding)}</b>
                  </td>
                  {data?.bucket_names.map((name) => (
                    <td className="num" key={name}>
                      {s.buckets[name]
                        ? inCurrency(book.currency, s.buckets[name])
                        : <span className="muted">none</span>}
                    </td>
                  ))}
                  <td className="num">
                    {s.oldest_days
                      ? `${s.oldest_days} days`
                      : <span className="muted">nothing owed</span>}
                  </td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <td><b>All funders</b></td>
                <td className="num">
                  {book.schemes.reduce((n, s) => n + s.scripts, 0)
                    .toLocaleString()}
                </td>
                <td className="num">
                  {inCurrency(book.currency, book.submitted)}
                </td>
                <td className="num">{inCurrency(book.currency, book.paid)}</td>
                <td className="num">
                  <b>{inCurrency(book.currency, book.outstanding)}</b>
                </td>
                {data?.bucket_names.map((name) => (
                  <td className="num" key={name}>
                    {inCurrency(book.currency, book.buckets[name] || 0)}
                  </td>
                ))}
                <td />
              </tr>
            </tfoot>
          </table>
        </section>
      ))}

      {data && data.books.length === 0 && (
        <div className="card">
          <h2>Nothing is outstanding</h2>
          <p className="muted" data-said>
            Every claim raised in this window has been settled, or there are
            none yet. Widen the window above to look further back.
          </p>
        </div>
      )}
    </>
  );
}
