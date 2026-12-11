/** Payments that have found their claim and still need somebody to decide.
 *
 *  Three queues, ONE PAGE, and that is deliberate. They are the same question
 *  asked three ways - the funder quoted our own claim number and one other
 *  fact on the line contradicts the claim - and a person clears all three in
 *  one sitting with the bank statement open beside them. Three routes, three
 *  tab badges and three sets of filters would turn one sitting into three
 *  visits, and the third would never happen.
 *
 *  What is NOT shared is the decision. Each group asks a different thing of a
 *  different person, so each has its own heading, its own count, and its own
 *  button:
 *
 *    THE SCHEME      another funder has settled this scheme's claim. It does
 *                    happen - a group paying for its subsidiary - and it is
 *                    authorised out loud rather than assumed. The refusal
 *                    itself lives in the matcher, which declines a
 *                    cross-scheme match unless it is told; this screen is
 *                    where it gets told.
 *
 *    THE CURRENCY    they settled in a currency we did not claim in.
 *                    NOTHING IS CONVERTED HERE UNTIL SOMEBODY SAYS SO,
 *                    because the rate decides how much was actually
 *                    recovered. The rate on record for that claim's own date
 *                    is offered and may be typed over - the rate the bank
 *                    gave is a fact about a bank statement, not about our
 *                    rate table.
 *
 *    THE MEMBERSHIP  the reference is ours and the member number is not. A
 *                    dependant billed under the policyholder, or a card
 *                    retyped. The dependant code itself is NOT a mismatch
 *                    and never appears here: it is ignored on both sides,
 *                    because a quarter of this book carries one.
 *
 *  AND EVERY GROUP CAN SAY NO. "Not ours" takes the line off the list
 *  without touching the money: it goes back to the unallocated pool to wait
 *  for the claim it does belong to. It is not a write-off, and the screen
 *  says so, because a button that quietly wrote money off would be used once
 *  and then feared.
 */
import { useCallback, useEffect, useState } from "react";
import { ArrowsLeftRight, CurrencyDollar, IdentificationCard,
         Prohibit } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import { useConfirm } from "../components/Confirm";
import { Figure, GhostTableRows } from "../components/Skeleton";
import SectionNav from "../components/SectionNav";
import { useToast } from "../components/Toast";
import { RECON_TABS } from "../reconTabs";
import PageHead from "../components/PageHead";
import Th from "../components/Th";
import BusyButton from "../components/BusyButton";
import InfoHint from "../components/InfoHint";

interface Row {
  line_id: number; claim_id: number; claim_number: string;
  scheme: string; patient: string; service_date: string;
  claimed: number; paid: number; advice: string; source: string;
  says: string;
  their_scheme?: string; our_scheme?: string;
  their_currency?: string; our_currency?: string;
  rate?: number | null; comes_to?: number | null;
  their_member?: string; our_member?: string;
}
interface Queue { rows: Row[]; nothing: string }

export default function ClaimDecisions() {
  const [scheme, setScheme] = useState<Queue | null>(null);
  const [cash, setCash] = useState<Queue | null>(null);
  const [member, setMember] = useState<Queue | null>(null);
  const [loading, setLoading] = useState(true);
  /** The rate the operator has typed over the offered one, by line. */
  const [rates, setRates] = useState<Record<number, string>>({});
  const toast = useToast();
  const confirm = useConfirm();

  const load = useCallback(() => {
    setLoading(true);
    Promise.all([
      api.get<Queue>("/api/claim-recon/cross-scheme"),
      api.get<Queue>("/api/claim-recon/currency"),
      api.get<Queue>("/api/claim-recon/member"),
    ])
      .then(([a, b, c]) => { setScheme(a); setCash(b); setMember(c); })
      .catch((e) => toast.error(errorText(e)))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  async function act(path: string, body?: unknown) {
    try {
      const out = await api.post<{ says?: string }>(path, body ?? {});
      if (out?.says) toast.ok(out.says);
      load();
    } catch (e) {
      // The matcher refuses in sentences and they are the product. Shown
      // whole rather than reduced to "could not do that".
      toast.error(errorText(e));
    }
  }

  async function notOurs(row: Row) {
    const ok = await confirm({
      title: "Take this payment off the list?",
      body: `${money(row.paid)} on advice `
            + `${row.advice || "with no number"} quotes `
            + `${row.claim_number}, and you are saying it is not for that `
            + `claim. THE MONEY IS NOT TOUCHED: it goes back to the `
            + `unallocated pool and waits for the claim it does belong to. `
            + `It is not a write-off.`,
      confirmLabel: "Not for this claim",
    });
    if (ok) await act(`/api/claim-recon/${row.line_id}/set-aside`,
                      { why: "not ours" });
  }

  const total = (scheme?.rows.length ?? 0) + (cash?.rows.length ?? 0)
                + (member?.rows.length ?? 0);

  /** The three bodies share everything but their last column, so the shell is
   *  written once. A group's heading, count and sentence are written HERE and
   *  drawn at once; only the rows are fetched, so only the rows are ghosted. */
  function Group({ icon: Glyph, title, hint, queue, cols, children }: {
    icon: typeof Prohibit; title: string; hint: string;
    queue: Queue | null; cols: number; children: React.ReactNode;
  }) {
    return (
      <section className="dec-group">
        <h3>
          <Glyph size={16} weight="bold" /> {title}
          {!!queue?.rows.length && (
            <span className="muted"> ({queue.rows.length})</span>
          )}
          {" "}
          <InfoHint label={`About ${title}`}>{hint}</InfoHint>
        </h3>
        {queue && !queue.rows.length
          ? <p className="muted">{queue.nothing}</p>
          : (
            <div className="dt-scroll">
              <table className="dt">
                <thead><tr>{children}</tr></thead>
                <tbody>
                  {loading && !queue && <GhostTableRows cols={cols} rows={3} />}
                  {queue?.rows.map((row) => (
                    <Row key={row.line_id} row={row} />
                  ))}
                </tbody>
              </table>
            </div>
          )}
      </section>
    );
  }

  /** One row, whose middle cell is whatever that group disagrees about. */
  function Row({ row }: { row: Row }) {
    const kind = row.their_scheme ? "scheme"
               : row.their_currency ? "currency" : "member";
    return (
      <tr>
        <td>
          <b>{row.claim_number}</b>
          <div className="muted sub">
            <span className="tone-person">{row.patient}</span> · {row.scheme}
            {row.service_date ? ` · ${row.service_date}`
                              : " · no service date on the advice"}
          </div>
        </td>
        <td>
          {row.advice || <span className="muted">advice has no number</span>}
          <div className="muted sub">
            {row.source || "source not recorded"}
          </div>
        </td>
        {kind === "scheme" && (
          <td>
            <b>{row.their_scheme}</b> paid it
            <div className="muted sub">filed under {row.our_scheme}</div>
          </td>
        )}
        {kind === "currency" && (
          <td>
            <b>{row.their_currency} {money(row.paid)}</b> arrived
            <div className="muted sub">
              claimed in {row.our_currency}
            </div>
          </td>
        )}
        {kind === "member" && (
          <td>
            <b>{row.their_member}</b> on the advice
            <div className="muted sub">
              {row.our_member
                ? `${row.our_member} on the claim`
                : "no membership on the claim"}
            </div>
          </td>
        )}
        <td className="num">{money(row.claimed)}</td>
        <td className="num">
          {kind === "currency"
            /* WHAT IT COMES TO, NOT WHAT ARRIVED. The figure on the left is
               their currency; this is the one that would be credited, and it
               is the only reason to look at this row. */
            ? (row.comes_to === null || row.comes_to === undefined
                ? <span className="tone-warn">
                    no rate on record for that date
                  </span>
                : <>{money(row.comes_to)}
                    <div className="muted sub">
                      at {row.rate} to the base
                    </div>
                  </>)
            : money(row.paid)}
        </td>
        <td className="actions">
          {kind === "scheme" && (
            <BusyButton
              className="btn small"
              icon={ArrowsLeftRight}
              onClick={() => act(
                `/api/claim-recon/cross-scheme/${row.line_id}/authorise`)}
            >Authorise</BusyButton>
          )}
          {kind === "currency" && (
            <>
              {/* THE RATE IS EDITABLE ON PURPOSE. The one on record is an
                  offer; the rate the bank actually gave is a fact about a
                  bank statement. Typed over, it is recorded with the name of
                  whoever typed it. */}
              <input
                className="dec-rate num"
                inputMode="decimal"
                aria-label="Rate to convert at"
                value={rates[row.line_id] ?? String(row.rate ?? "")}
                onChange={(e) => setRates(
                  (was) => ({ ...was, [row.line_id]: e.target.value }))}
              />
              <BusyButton
                className="btn small"
                icon={CurrencyDollar}
                onClick={() => {
                  const typed = Number(
                    rates[row.line_id] ?? row.rate ?? 0);
                  if (!typed || typed <= 0) {
                    toast.error(
                      "A conversion needs a positive rate. Without one "
                      + "there is no saying how much of this claim was "
                      + "actually recovered.");
                    return;
                  }
                  return act(
                    `/api/claim-recon/currency/${row.line_id}/convert`,
                    { rate: typed });
                }}
              >Convert</BusyButton>
            </>
          )}
          {kind === "member" && (
            <BusyButton
              className="btn small"
              icon={IdentificationCard}
              onClick={() => act(
                `/api/claim-recon/member/${row.line_id}/accept`)}
            >Same person</BusyButton>
          )}
          <BusyButton
            className="btn small ghost"
            icon={Prohibit}
            onClick={() => notOurs(row)}
          >Not ours</BusyButton>
        </td>
      </tr>
    );
  }

  return (
    <div className="page">
      <PageHead
        title="Decisions"
        sub="Payments that found their claim and need somebody to say yes."
      />
      <SectionNav tabs={RECON_TABS} end="/reconciliation" />

      <div className="dt-filters">
        <span className="muted dt-count">
          <Figure ready={!loading} w="2ch">{total}</Figure>
          {" "}waiting on a person. Each of these payments quotes one of our
          own claim numbers, so there is no doubt which claim it is for - only
          one other fact disagrees.
        </span>
      </div>

      <Group
        icon={ArrowsLeftRight}
        title="Another funder paid it"
        cols={6}
        hint={"The advice quotes our claim number, and the money came from a "
              + "different funder than the claim was filed under. That does "
              + "happen - a group settling for its subsidiary, or a society "
              + "paying through its other arm - but it is not something a "
              + "rule may assume, because taking one funder's money against "
              + "another's claim misstates what both of them owe. Authorising "
              + "it records who decided, which is what a month-end review "
              + "looks for."}
        queue={scheme}
      >
        <Th>Claim</Th><Th>Advice</Th><Th>Who paid it</Th>
        <Th className="num">Claimed</Th><Th className="num">Paid</Th>
        <th className="actions" />
      </Group>

      <Group
        icon={CurrencyDollar}
        title="Settled in another currency"
        cols={6}
        hint={"They paid in a currency we did not claim in. Converting means "
              + "choosing a rate, and the rate decides how much was actually "
              + "recovered - so nothing is converted until you say so, and "
              + "until then the claim credits nothing and its full value "
              + "still counts as outstanding. The rate offered is the one on "
              + "record for that claim's own date; type over it if the bank "
              + "gave you a different one. What the advice said and the rate "
              + "you chose are both kept on the line, because the funder will "
              + "quote their own figure back at you."}
        queue={cash}
      >
        <Th>Claim</Th><Th>Advice</Th><Th>What arrived</Th>
        <Th className="num">Claimed</Th><Th className="num">Comes to</Th>
        <th className="actions" />
      </Group>

      <Group
        icon={IdentificationCard}
        title="A different membership"
        cols={6}
        hint={"The reference is ours and the member number is not. Usually a "
              + "dependant billed under the policyholder, or a card retyped. "
              + "A dependant code on its own is NOT a mismatch and never "
              + "reaches this list - it is ignored on both sides, because "
              + "roughly a quarter of the memberships in this book carry one. "
              + "What is left is a real difference about whose balance this "
              + "payment touches, so it is looked at rather than assumed."}
        queue={member}
      >
        <Th>Claim</Th><Th>Advice</Th><Th>Membership quoted</Th>
        <Th className="num">Claimed</Th><Th className="num">Paid</Th>
        <th className="actions" />
      </Group>
    </div>
  );
}
