/** What is outstanding, by how long it has been outstanding.
 *
 *  A pharmacy carries a funder for sixty days without noticing, because each
 *  claim is small and the delay is invisible one claim at a time. The
 *  remittances screen shows the claims; it cannot show the shape. Bucketed by
 *  scheme it is one number and one telephone call.
 *
 *  WHAT "OUTSTANDING" MEANS HERE, said once so it is not re-derived: what the
 *  funder ALLOWED, less what arrived - and where they have not answered, what
 *  was claimed. Measuring everything against the ask would report a patient's
 *  own share as a shortfall and send somebody to argue about money the funder
 *  never owed. This is the same rule the NH263 page uses, so the two screens
 *  cannot report different debts for one claim.
 *
 *  THE LAST BUCKET IS OPEN AT THE TOP. "Over 90 days" is one conversation
 *  with a funder, not four: splitting it into 91-120, 121-150 and the rest
 *  makes four small columns out of one big problem, and the four get read as
 *  less serious than the one.
 */
import { useDownloads } from "../downloads";
import { useEffect, useState } from "react";
import Pagination from "../components/Pagination";
import {
  DownloadSimple,
  Warning,
} from "@phosphor-icons/react";
import { api, errorText } from "../api";
import { inCurrency } from "../money";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { RECON_TABS } from "../reconTabs";
import PageHead from "../components/PageHead";
import Select from "../components/Select";
import Th from "../components/Th";
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";

interface Cell {
  scheme: string; currency: string; claims: number; total: number;
  [bucket: string]: string | number;
}
interface Detail {
  claim_number: string; rx_date: string; age_days: number | null;
  bucket: string; scheme: string; currency: string;
  surname: string; member: string; outstanding: number;
}
interface Answer {
  buckets: string[]; matrix: Cell[]; detail: Detail[]; nothing: string;
  /** Paging covers the DETAIL only. `buckets` and `matrix` are built from
   *  every claim in range and do not change from page to page. */
  total: number; page: number; pages: number; per_page: number;
  showing_from: number; showing_to: number; has_more: boolean;
  scanned: number; capped: boolean; cap: number;
}

export default function ClaimAging() {
  const [data, setData] = useState<Answer | null>(null);
  const [loading, setLoading] = useState(true);
  const [code, setCode] = useState("");
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(100);
  const toast = useToast();
  const { saveBlob } = useDownloads();

  useEffect(() => {
    setLoading(true);
    api.get<Answer>(`/api/claim-recon/aging?page=${page}`
                    + `&per_page=${perPage}`
                    + (code ? `&currency=${encodeURIComponent(code)}` : ""))
      .then(setData)
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, [code, page, perPage]);

  useEffect(() => { setPage(1); }, [code]);

  /** Two sheets in one file, because they answer different questions.
   *
   *  The matrix is what goes to a manager and the detail is what goes to the
   *  funder - and a funder arguing about a total always asks which claims.
   *  Shipping only the matrix means building the detail by hand afterwards,
   *  which is how a reconciliation stops being done.
   *
   *  Written in the browser from what is already on screen: a second endpoint
   *  would be a second query, and two queries are two chances to disagree
   *  with the page the operator is looking at.
   */
  async function download() {
    if (!data) return;
    const esc = (v: unknown) => {
      const s = String(v ?? "");
      return /[",\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const matrix = [
      ["Scheme", "Currency", "Claims", ...data.buckets, "Total"],
      ...data.matrix.map((c) => [
        c.scheme, c.currency, c.claims,
        ...data.buckets.map((b) => c[b] ?? 0), c.total,
      ]),
    ];
    // EVERY ROW, NOT THIS PAGE. The note under the table has always
    // promised that "the export carries every one of them", and the
    // moment the table started showing a hundred at a time, building the
    // file out of `data.detail` would have quietly made that false - a
    // claims export is taken to a funder, and a short one loses money.
    const whole = await api.get<Answer>(
      `/api/claim-recon/aging?page=1&per_page=200`
      + (code ? `&currency=${encodeURIComponent(code)}` : ""));
    const every: Detail[] = [...whole.detail];
    for (let p = 2; p <= whole.pages; p += 1) {
      const more = await api.get<Answer>(
        `/api/claim-recon/aging?page=${p}&per_page=200`
        + (code ? `&currency=${encodeURIComponent(code)}` : ""));
      every.push(...more.detail);
    }
    const detail = [
      ["Claim", "Rx date", "Days", "Bucket", "Scheme", "Currency",
       "Surname", "Membership", "Outstanding"],
      ...every.map((d) => [
        d.claim_number, d.rx_date, d.age_days ?? "no date on the claim",
        d.bucket, d.scheme, d.currency, d.surname,
        d.member || "not recorded", d.outstanding,
      ]),
    ];
    const text = ["Aging matrix", ...matrix.map((r) => r.map(esc).join(",")),
                  "", "Claim detail",
                  ...detail.map((r) => r.map(esc).join(","))].join("\n");
    const blob = new Blob([text], { type: "text/csv;charset=utf-8" });
    // Through the shell, which is the only thing that saves a file in the
    // desktop app. It also says where it landed, so the toast here would be
    // a second, quieter claim about the same event.
    void saveBlob(blob,
                  `claims-aging-${new Date().toISOString().slice(0, 10)}.csv`,
                  "The aging matrix, and every claim behind it");
  }

  const worst = data?.matrix[0];
  const codes = Array.from(new Set((data?.detail ?? []).map((d) => d.currency)));

  /** The matrix totalled PER CURRENCY, which is the only way it can be
   *  totalled at all. Each scheme's row is in its own money and the two
   *  this estate trades in run about 35:1, so one sum over all of them is
   *  a number that belongs to neither. */
  const sumBy = (pick: (row: Cell) => number): [string, number][] => {
    const by = new Map<string, number>();
    for (const row of data?.matrix ?? []) {
      by.set(row.currency, (by.get(row.currency) ?? 0) + pick(row));
    }
    return [...by.entries()].sort((a, b) => b[1] - a[1]);
  };
  const totalsByCurrency = sumBy((r) => r.total);
  const oldByCurrency = sumBy(
    (r) => Number((r as never)[data?.buckets?.[3] ?? ""] ?? 0));

  return (
    <div className="page">
      <PageHead
        title="Aging"
        sub="How long each scheme has been holding our money."
      />
      <SectionNav tabs={RECON_TABS} end="/reconciliation" />

      <div className="dt-filters">
        <span className="filter-dim">
          <Select
            value={code}
            onChange={setCode}
            ariaLabel="Currency"
            options={[{ value: "", label: "every currency" },
                      ...codes.map((c) => ({ value: c, label: c }))]}
          />
        </span>
        <span className="muted dt-count">
          <Figure ready={!!data} w="3ch">{data?.total}</Figure>
          {" "}claims outstanding
          {" "}
          <InfoHint label="What outstanding means on this page">
            What the funder allowed, less what arrived - and where they have
            not answered, what was claimed. A claim they part-allowed and then
            paid in full is not outstanding: the rest of it is the patient's
            share, not a shortfall to chase.
          </InfoHint>
        </span>
        <BusyButton className="btn small ghost" icon={DownloadSimple}
                    onClick={download}>
          Export
        </BusyButton>
      </div>

      {/* ONE BAND PER CURRENCY, BECAUSE THESE WERE SUMS ACROSS BOTH.
          `matrix.reduce((t, c) => t + c.total, 0)` adds every scheme's row
          together, and a row carries its own currency - so a ZiG scheme's
          outstanding was added to a USD scheme's and the result drawn with
          a dollar sign. The two run about 35:1, which is most of why the
          numbers on this screen looked impossible. */}
      {worst && (
        <div className="wc-bands">
          <div className="wl-stat wc-abandoned">
            <b className="tone-danger">
              <Figure ready={!!data} w="9ch">
                {data && totalsByCurrency.map(
                  ([cur, sum]) => inCurrency(cur, sum)).join(" · ")}
              </Figure>
            </b>
            <span>Outstanding across every scheme</span>
          </div>
          <div className="wl-stat">
            <b><Figure ready={!!data} w="9ch">
              {inCurrency(worst.currency, worst.total)}
            </Figure></b>
            <span>Worst single scheme: {worst.scheme}</span>
          </div>
          <div className="wl-stat">
            <b>
              <Figure ready={!!data} w="9ch">
                {data && oldByCurrency.map(
                  ([cur, sum]) => inCurrency(cur, sum)).join(" · ")}
              </Figure>
            </b>
            <span>
              Older than ninety days
              {" "}
              <InfoHint label="Why this one is grouped">
                Over ninety days is one conversation with a funder, not four.
                Split into further bands it becomes several small columns out
                of one large problem, and the small ones get read as less
                serious than the large one.
              </InfoHint>
            </span>
          </div>
        </div>
      )}

      <h3>By scheme</h3>
      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Scheme</Th><Th>Currency</Th><Th className="num">Claims</Th>
              {(data?.buckets ?? ["0-30 days", "31-60 days", "61-90 days",
                                  "over 91 days"]).map((b) => (
                <Th key={b} className="num">{b}</Th>
              ))}
              <Th className="num">Total</Th>
            </tr>
          </thead>
          <tbody>
            {loading && !data && <GhostTableRows cols={8} rows={5} />}
            {data?.matrix.map((c) => (
              <tr key={`${c.scheme}-${c.currency}`}>
                <td><b>{c.scheme}</b></td>
                <td>{c.currency}</td>
                <td className="num">{c.claims}</td>
                {data.buckets.map((b) => (
                  <td key={b} className="num">
                    {Number(c[b] ?? 0) > 0.01
                      ? inCurrency(c.currency, Number(c[b]))
                      : <span className="muted">nothing in this band</span>}
                  </td>
                ))}
                <td className="num"><b>{inCurrency(c.currency, c.total)}</b></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h3>The claims behind it</h3>
      <div className="dt-scroll">
        <table className="dt">
          <thead>
            <tr>
              <Th>Claim</Th><Th>Scheme</Th><Th>Patient</Th>
              <Th className="num">Days</Th><Th className="num">Outstanding</Th>
            </tr>
          </thead>
          <tbody>
            {loading && !data && <GhostTableRows cols={5} rows={6} />}
            {data?.detail.map((d) => (
              <tr key={d.claim_number}>
                <td>
                  <b>{d.claim_number}</b>
                  <div className="muted sub">
                    {d.rx_date || "no date on the claim"}
                  </div>
                </td>
                <td>{d.scheme}</td>
                <td>
                  {d.surname || <span className="muted">no surname held</span>}
                  <div className="muted sub">
                    {d.member || "no membership recorded"}
                  </div>
                </td>
                <td className="num">
                  {/* NEVER A DASH. A claim with no date has not aged zero
                      days; nobody knows how old it is, and that is the thing
                      worth saying. */}
                  {d.age_days === null
                    ? <span className="muted">no date to age it from</span>
                    : d.age_days}
                </td>
                {/* It read "$6,370.00 ZWG" - a dollar sign and a ZWG
                    label on one figure, which is worse than either alone. */}
                <td className="num">{inCurrency(d.currency, d.outstanding)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* A REAL PAGER, replacing a hand-written note that said "showing
          200 of N" over a list the browser had cut down itself. */}
      {data && (
        <Pagination
          meta={data}
          noun="claim"
          onPage={setPage}
          onPerPage={(n) => { setPerPage(n); setPage(1); }}
        />
      )}
      {/* THE SUMMARY IS STANDING ON PART OF THE EVIDENCE, said out loud.
          Measured on the development database: 422 claims in range against
          a cap of 400, and the screen showed 400 of them with nothing to
          suggest there were more. "Did they pay us for everything" is the
          question this page exists to answer, and it was being answered
          confidently and wrongly. */}
      {data?.capped && (
        <p className="alert warn">
          <Warning size={16} weight="fill" />
          <span>
            {data.scanned.toLocaleString()} claims are in range and this
            reads the most recent {data.cap.toLocaleString()}. The figures
            above describe those {data.cap.toLocaleString()} — narrow the
            period or the funder to bring the whole set inside the limit.
          </span>
        </p>
      )}
      {data?.nothing && <p className="alert">{data.nothing}</p>}
    </div>
  );
}
