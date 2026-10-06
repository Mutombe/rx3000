/** One funder, and everything the pharmacy knows about dealing with them.
 *
 *  Every claims screen names a scheme and none of them could open one, which
 *  made the most consequential counterparty a pharmacy has the only thing on
 *  those screens that was not a link. A scheme decides what a line is worth,
 *  when the claim has to go, when the money comes back and what it will
 *  refuse — and all of that existed, scattered between a settings form nobody
 *  visits, a calendar, the recovery figures and the remittance history.
 *
 *  THE ORDER IS THE ORDER SOMEBODY ASKS IN
 *
 *  Are they paying us, what are they refusing, when do they want claims and
 *  when do they settle, and what do their terms do to a line. The money is
 *  first because that is why anybody opens a funder.
 *
 *  AND THE TERMS ARE EDITABLE WHERE THEY ARE READ
 *
 *  A cut-off day corrected on the phone is corrected here, in the sentence
 *  that was wrong, rather than by remembering which settings page owns it.
 */
import { useEffect, useState } from "react";
import { useParams } from "react-router-dom";

import { api } from "../api";
import { EntityLink } from "../components/Filters";
import JitValue from "../components/JitValue";
import { Highlights } from "../components/record";
import RecordPage from "../components/RecordPage";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { useToast } from "../components/Toast";
import { inCurrency } from "../money";

interface Book {
  currency: string;
  scripts: number;
  claimed: number;
  paid: number;
  outstanding: number;
  recovered: number;
  remitted: boolean;
}

interface Finding {
  kind: string;
  said: string;
  fix: string;
  lines: number;
  worth: number;
  currency: string;
}

interface Scheme {
  id: number;
  name: string;
  scheme_code: string;
  phone: string;
  currency_code: string;
  pay_office: string;
  patients: number;
  claim_cutoff_day: number;
  settlement_day: number;
  levy_fixed: number;
  levy_percent: number;
  discount_percent: number;
  extra_markup_percent: number;
  biometric_required: boolean;
  realtime: boolean;
  books: Book[];
  findings: Finding[];
  short_payments: number;
  short_value: number;
  typical_wait_days: number | null;
  slowest_wait_days: number | null;
  payments_seen: number;
}

/** A day of the month, said the way a person says it. */
function onTheDay(day: number): string {
  if (!day) return "";
  const suffix = day % 10 === 1 && day !== 11 ? "st"
    : day % 10 === 2 && day !== 12 ? "nd"
    : day % 10 === 3 && day !== 13 ? "rd" : "th";
  return `the ${day}${suffix}`;
}

export default function SchemeDetail() {
  const { id } = useParams();
  const [data, setData] = useState<Scheme | null>(null);
  const [error, setError] = useState("");
  const toast = useToast();

  /** Record one of the agreed dates, leaving the rest of the agreement alone.
   *
   *  THE DATES ARE EDITED HERE BECAUSE THIS IS WHERE THEY ARE MISSING FROM.
   *  Forty three of this pharmacy's funders have no agreed dates on file, and
   *  the calendar could only say so — the recording happened somewhere else,
   *  behind a modal on another screen. A cut-off day is heard on a phone call
   *  and written down in the sentence that was wrong.
   *
   *  The levy and the discount are deliberately NOT editable here: they
   *  reprice every future claim and sit behind a step-up, which is right. A
   *  double-click should not be able to change what a script is worth. */
  const saveDay = (field: "claim_cutoff_day" | "settlement_day",
                   what: string) => async (value: string) => {
    const day = value.trim() === "" ? 0 : Number(value);
    if (!Number.isInteger(day) || day < 0 || day > 31) {
      throw new Error("A day of the month is a whole number from 1 to 31.");
    }
    await api.put(`/api/claiming/schemes/${id}/agreement`, { [field]: day });
    setData((d) => (d ? { ...d, [field]: day } : d));
    toast.ok(day
      ? `${what} is now ${onTheDay(day)} of the month.`
      : `${what} is no longer recorded.`);
  };

  useEffect(() => {
    setData(null);
    setError("");
    api.get<Scheme>(`/api/claiming/schemes/${id}`)
      .then(setData)
      .catch((e) => setError(e?.message
        || "That scheme could not be opened just now."));
  }, [id]);

  // The headline book is the one with the most claimed against it, because a
  // pharmacy claiming mostly in USD does not want its ZWG tail first.
  const main = data?.books.slice().sort((a, b) => b.claimed - a.claimed)[0];

  return (
    <RecordPage
      trail={[{ label: "Claims", to: "/claim-recovery" },
              { label: data?.name ?? "Scheme" }]}
      eyebrow="Medical aid"
      title={data?.name ?? "Loading"}
      subtitle={data && (data.scheme_code
        ? `Scheme code ${data.scheme_code}`
        : "No scheme code recorded")}
      error={error}
      loading={!data}
      meta={data ? [
        { label: "Pay office",
          value: data.pay_office || "Not recorded" },
        { label: "Phone", value: data.phone || "Not recorded",
          // Corrected here because this is where a wrong number is noticed:
          // on the screen somebody is looking at when the call fails.
          edit: {
            label: "Their phone number",
            current: data.phone,
            kind: "tel" as const,
            vocabulary: "The number somebody rings when a claim is queried.",
            save: async (value: string) => {
              await api.put(`/api/claiming/schemes/${id}/contact`,
                            { phone: value });
              setData((d) => (d ? { ...d, phone: value.trim() } : d));
              toast.ok(value.trim()
                ? `${data.name} is now rung on ${value.trim()}.`
                : `${data.name} has no number on file.`);
            },
          } },
        { label: "Members on file",
          value: data.patients
            ? <EntityLink kind="patient" id={0}
                          to={`/patients?medical_aid=${data.id}`}>
                {data.patients.toLocaleString()}
              </EntityLink>
            : "None on file yet" },
        { label: "Claims go",
          value: data.realtime ? "Straight through, as they are dispensed"
            : "In a batch" },
      ] : undefined}
    >
      {/* ARE THEY PAYING US. The labels are written here and never change, so
          they are drawn at once and only the figures wait. */}
      <div className="card">
        <Highlights items={[
          { label: "Claimed",
            value: <Figure ready={!!data} w="10ch">
              {main && inCurrency(main.currency, main.claimed)}</Figure>,
            hint: main ? `${main.scripts.toLocaleString()} scripts` : "so far" },
          { label: "Paid back", tone: data ? "ok" : undefined,
            value: <Figure ready={!!data} w="10ch">
              {main && inCurrency(main.currency, main.paid)}</Figure>,
            hint: main ? `${main.recovered}% of what was claimed` : "of it" },
          { label: "Still owed",
            tone: main?.outstanding ? "bad" : undefined,
            value: <Figure ready={!!data} w="10ch">
              {main && inCurrency(main.currency, main.outstanding)}</Figure>,
            hint: !data ? "reading the remittances"
              : main?.remitted ? "after what they have sent"
              : "nothing received yet" },
          { label: "They usually take",
            value: <Figure ready={!!data} w="7ch">
              {data && (data.typical_wait_days === null
                ? "no payments yet"
                : `${data.typical_wait_days} days`)}</Figure>,
            hint: !data ? "measuring"
              : data.payments_seen
                ? `slowest ${data.slowest_wait_days} days, over `
                  + `${data.payments_seen.toLocaleString()} payments`
                : "nothing has been settled to measure" },
        ]} />
      </div>

      {/* The other currencies, where there are any. Never summed with the
          first: a pharmacy's USD book and its ZWG book are two debts owed by
          one funder and adding them makes a number that means nothing. */}
      {data && data.books.length > 1 && (
        <div className="card">
          <h2>The other books</h2>
          <p className="muted">
            Kept apart, because a debt in one currency and a debt in another are
            two debts and adding them makes a figure that means nothing.
          </p>
          <table className="dt">
            <thead>
              <tr>
                <th>Currency</th>
                <th className="num">Scripts</th>
                <th className="num">Claimed</th>
                <th className="num">Paid</th>
                <th className="num">Still owed</th>
                <th className="num">Recovered</th>
              </tr>
            </thead>
            <tbody>
              {data.books.map((b) => (
                <tr key={b.currency}>
                  <td className="mono">{b.currency}</td>
                  <td className="num">{b.scripts.toLocaleString()}</td>
                  <td className="num">{inCurrency(b.currency, b.claimed)}</td>
                  <td className="num">{inCurrency(b.currency, b.paid)}</td>
                  <td className="num">{inCurrency(b.currency, b.outstanding)}</td>
                  <td className="num">{b.recovered}%</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* WHAT ARE THEY REFUSING. A tariff disagreement is one conversation
          with one funder, and this is that funder's page. */}
      {!data && (
        <div className="card">
          <TableSkeleton cols={3} rows={3}
            headers={["What they said", "On how many", "Worth"]} />
        </div>
      )}
      {data && data.findings.length > 0 && (
        <div className="card">
          <h2>What they pay short on</h2>
          <p className="muted">
            {data.short_payments.toLocaleString()} lines paid under what was
            asked, holding back{" "}
            {inCurrency(main?.currency ?? "USD", data.short_value)}. Each row is
            one conversation rather than a stack of individual queries.
          </p>
          <table className="dt">
            <thead>
              <tr>
                <th>What they said</th>
                <th className="num">Lines</th>
                <th className="num">Worth</th>
                <th>What to do</th>
              </tr>
            </thead>
            <tbody>
              {data.findings.map((f, i) => (
                <tr key={i}>
                  <td>
                    <span className="clip-2" title={f.said}>{f.said}</span>
                  </td>
                  <td className="num">{f.lines.toLocaleString()}</td>
                  <td className="num">{inCurrency(f.currency, f.worth)}</td>
                  <td>
                    <span className="clip-2" title={f.fix}>{f.fix}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {data && data.findings.length === 0 && data.short_payments === 0 && (
        <div className="card">
          <h2>What they pay short on</h2>
          <p className="muted">
            Nothing. Every line they have settled came back at what was asked
            for it.
          </p>
        </div>
      )}

      {/* WHEN DO THEY WANT CLAIMS, AND WHEN DO THEY PAY. A cut-off missed
          costs a whole cycle, and this was answered from somebody's memory. */}
      {data && (
        <div className="card">
          <h2>Their calendar, and their terms</h2>
          <dl className="kv">
            <dt>Claims must be in by</dt>
            <dd>
              <JitValue edit={{
                label: "The cut-off day",
                current: data.claim_cutoff_day
                  ? String(data.claim_cutoff_day) : "",
                kind: "number",
                vocabulary: "A day of the month, 1 to 31. Blank where they "
                  + "have no cut-off.",
                save: saveDay("claim_cutoff_day", "The cut-off"),
              }}>
                {data.claim_cutoff_day
                  ? `${onTheDay(data.claim_cutoff_day)} of the month`
                  : "No cut-off has been recorded for them"}
              </JitValue>
            </dd>
            <dt>They settle on</dt>
            <dd>
              <JitValue edit={{
                label: "The settlement day",
                current: data.settlement_day ? String(data.settlement_day) : "",
                kind: "number",
                vocabulary: "A day of the month, 1 to 31. Blank where they "
                  + "pay on terms instead.",
                save: saveDay("settlement_day", "The settlement day"),
              }}>
                {data.settlement_day
                  ? `${onTheDay(data.settlement_day)} of the month`
                  : "No settlement day has been recorded for them"}
              </JitValue>
            </dd>
            <dt>Levy on a script</dt>
            <dd>{data.levy_fixed || data.levy_percent
              ? [data.levy_fixed
                  ? inCurrency(data.currency_code || "USD", data.levy_fixed)
                  : null,
                 data.levy_percent ? `${data.levy_percent}%` : null]
                .filter(Boolean).join(" plus ")
              : "None"}</dd>
            <dt>Their discount off the claim</dt>
            <dd>{data.discount_percent
              ? `${data.discount_percent}%`
              : "None"}</dd>
            <dt>Mark-up allowed on top</dt>
            <dd>{data.extra_markup_percent
              ? `${data.extra_markup_percent}%`
              : "None"}</dd>
            <dt>A fingerprint at the counter</dt>
            <dd>{data.biometric_required
              ? "Required before the claim will go"
              : "Not required"}</dd>
          </dl>
        </div>
      )}
    </RecordPage>
  );
}
