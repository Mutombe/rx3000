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

import { Said, api } from "../api";
import { EntityLink } from "../components/Filters";
import JitValue from "../components/JitValue";
import { Highlights } from "../components/record";
import RecordPage from "../components/RecordPage";
import { Figure, TableSkeleton } from "../components/Skeleton";
import { inCurrency } from "../money";
import InfoHint from "../components/InfoHint";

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
  /** Which currency `short_value` is in. It used to be printed with the
   *  biggest book's symbol whatever it was a sum of. */
  short_currency: string;
  short_by_currency: Record<string, { lines: number; lost: number }>;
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
  /** Change one of the terms that decide what a line is worth.
   *
   *  These sat read-only behind a step-up that the tenant cannot satisfy, so a
   *  wrong levy stayed wrong and the claim went out at the wrong value. A
   *  control that cannot be satisfied is not a control, it is a dead end. The
   *  server checks the figure and refuses a typing slip — 1500 where 15.00 was
   *  meant reprices a month of claims before anybody notices. */
  const saveTerm = (field: "levy_fixed" | "levy_percent"
                         | "discount_percent" | "extra_markup_percent",
                    what: string) => async (value: string) => {
    const n = value.trim() === "" ? 0 : Number(value);
    if (!Number.isFinite(n)) throw new Said("That needs to be a number.");
    const r = await api.put<{ message: string }>(
      `/api/claiming/schemes/${id}/terms`, { [field]: n });
    setData((d) => (d ? { ...d, [field]: n } : d));
    // RETURNED, NOT THROWN ON THE SCREEN HERE. JitValue says what a save did,
    // and a sentence said in both places is said twice.
    return r.message || `${what} is recorded.`;
  };

  /** Whether this funder verifies its members by fingerprint.
   *
   *  It rides on the agreement endpoint rather than the terms one because it
   *  is something agreed with the funder, not a figure in the pricing. */
  const saveFingerprint = async (value: string) => {
    const wanted = value === "yes";
    const r = await api.put<{ message: string }>(
      `/api/claiming/schemes/${id}/agreement`, { biometric_required: wanted });
    setData((d) => (d ? { ...d, biometric_required: wanted } : d));
    return r.message;
  };

  const saveDay = (field: "claim_cutoff_day" | "settlement_day",
                   what: string) => async (value: string) => {
    const day = value.trim() === "" ? 0 : Number(value);
    if (!Number.isInteger(day) || day < 0 || day > 31) {
      throw new Said("A day of the month is a whole number from 1 to 31.");
    }
    await api.put(`/api/claiming/schemes/${id}/agreement`, { [field]: day });
    setData((d) => (d ? { ...d, [field]: day } : d));
    return day
      ? `${what} is now ${onTheDay(day)} of the month.`
      : `${what} is no longer recorded.`;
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
              return value.trim()
                ? `${data.name} is now rung on ${value.trim()}.`
                : `${data.name} has no number on file.`;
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
          <h2>The other books
            <InfoHint>
              Kept apart, because a debt in one currency and a debt in another
              are two debts and adding them makes a figure that means nothing.
            </InfoHint>
          </h2>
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
          <TableSkeleton cols={3}
            headers={["What they said", "On how many", "Worth"]} />
        </div>
      )}
      {data && data.findings.length > 0 && (
        <div className="card">
          <h2>What they pay short on</h2>
          <p className="muted">
            {data.short_payments.toLocaleString()} lines paid under what was
            asked, holding back{" "}
            {/* THE CURRENCY THE SERVER NAMES, not the biggest book's symbol.
                Printed with the latter, USD 15 short and ZWG 2,000 short read
                as "US$2,015.00" — neither currency, matching nothing. */}
            {Object.keys(data.short_by_currency || {}).length > 1
              ? Object.entries(data.short_by_currency)
                  .map(([code, book]) => inCurrency(code, book.lost))
                  .join(" and ")
              : inCurrency(data.short_currency || main?.currency || "USD",
                           data.short_value)}
            . Each row is one conversation rather than a stack of individual
            queries.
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
          <p className="muted" data-said>
            Nothing. Every line they have settled came back at what was asked
            for it.
          </p>
        </div>
      )}

      {/* WHEN DO THEY WANT CLAIMS, AND WHEN DO THEY PAY. A cut-off missed
          costs a whole cycle, and this was answered from somebody's memory. */}
      {data && (
        <div className="card">
          <h2>Their calendar, and their terms
            <InfoHint>
              Everything here is changed by double-clicking it. The terms
              apply to claims raised from then on, never to ones already sent
              — a levy corrected today does not rewrite last month's claims.
            </InfoHint>
          </h2>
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
            <dt>Levy, as an amount</dt>
            <dd>
              <JitValue edit={{
                label: "The fixed levy",
                current: data.levy_fixed ? String(data.levy_fixed) : "",
                kind: "number",
                vocabulary: "What the member pays on every script, as an "
                  + "amount. Blank or zero where there is none.",
                save: saveTerm("levy_fixed", "The levy"),
              }}>
                {data.levy_fixed
                  ? inCurrency(data.currency_code || "USD", data.levy_fixed)
                  : "None"}
              </JitValue>
            </dd>
            <dt>Levy, as a share</dt>
            <dd>
              <JitValue edit={{
                label: "The levy percentage",
                current: data.levy_percent ? String(data.levy_percent) : "",
                kind: "number",
                vocabulary: "What the member pays as a percentage of the "
                  + "script. Between 0 and 100.",
                save: saveTerm("levy_percent", "The levy share"),
              }}>
                {data.levy_percent ? `${data.levy_percent}%` : "None"}
              </JitValue>
            </dd>
            <dt>Their discount off the claim</dt>
            <dd>
              <JitValue edit={{
                label: "The scheme discount",
                current: data.discount_percent
                  ? String(data.discount_percent) : "",
                kind: "number",
                vocabulary: "What the funder takes off the claim before "
                  + "paying it. Between 0 and 100.",
                save: saveTerm("discount_percent", "The discount"),
              }}>
                {data.discount_percent ? `${data.discount_percent}%` : "None"}
              </JitValue>
            </dd>
            <dt>Mark-up allowed on top</dt>
            <dd>
              <JitValue edit={{
                label: "The mark-up allowed",
                current: data.extra_markup_percent
                  ? String(data.extra_markup_percent) : "",
                kind: "number",
                vocabulary: "What the pharmacy may add for this funder, on "
                  + "top of the usual. Between 0 and 100.",
                save: saveTerm("extra_markup_percent", "The mark-up"),
              }}>
                {data.extra_markup_percent
                  ? `${data.extra_markup_percent}%` : "None"}
              </JitValue>
            </dd>
            <dt>A fingerprint at the counter</dt>
            {/* SETTABLE HERE, because this is the switch that puts the reader
                in front of a dispenser. It shipped read-only and arrived from
                the scheme import as "no" for every funder, including the ones
                whose own name carries the word — so a pharmacy that verifies
                by print had nowhere to say so and every claim travelled on the
                funder's bypass. */}
            <dd>
              <JitValue edit={{
                label: "fingerprint at the counter",
                current: data.biometric_required ? "yes" : "no",
                kind: "select",
                options: [
                  { value: "no", label: "Not required" },
                  { value: "yes", label: "Required before the claim will go" },
                ],
                note: "Whether this funder verifies its members by fingerprint. "
                  + "Where it does, the dispensary asks for a print before the "
                  + "claim goes, and the print is sent with it and kept nowhere.",
                save: saveFingerprint,
              }}>
                {data.biometric_required
                  ? "Required before the claim will go"
                  : "Not required"}
              </JitValue>
            </dd>
          </dl>
        </div>
      )}
    </RecordPage>
  );
}
