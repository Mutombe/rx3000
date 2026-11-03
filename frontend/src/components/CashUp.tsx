/** Cashing up a till, counted blind.
 *
 *  The screen this replaces puts the expected figure next to the box you type
 *  the counted figure into. Nobody sets out to copy it and almost everybody
 *  eventually does, and a till that always balances is telling you nothing.
 *
 *  So this screen cannot show the expected figure, because it has not been sent
 *  one. The server does not release it until a count has been committed. That
 *  distinction matters: a control that relies on the front end choosing not to
 *  display something it was given is not a control, it is an honour system with
 *  extra steps.
 *
 *  Cash is counted by denomination rather than as a total. The operator counts
 *  objects, seven singles, two hundreds, and asking them to do the
 *  multiplication in their head is asking for exactly the arithmetic error the
 *  count exists to catch.
 */
import { useEffect, useMemo, useState } from "react";
import { api, money, errorText, fmtDateTime } from "../api";
import { drawerIsWired, openTheDrawer } from "../labelRun";
import { useToast } from "./Toast";
import { useConfirm } from "./Confirm";
import Select from "./Select";
import { Block } from "./Skeleton";
import Th from "./Th";

/** Placeholders for the two lists this sheet is sent: eight note and coin
 *  faces, three other instruments. Both are close to what every branch has, so
 *  the sheet settles rather than jumps when the real list lands. */
const GHOST_TILES = [0, 1, 2, 3, 4, 5, 6, 7];
const GHOST_TENDERS = [0, 1, 2];

interface Tender {
  method: string; instrument: string; label: string;
  currencies: string[]; is_cash_drawer: boolean; is_delivery: boolean;
}
interface Setup {
  currencies: string[]; currency: string;
  denominations: number[]; tenders: Tender[];
}
interface Line {
  method: string; instrument: string; label: string; currency: string;
  counted: number; system: number; difference: number;
  counted_in_drawer: boolean; is_delivery: boolean; unnamed: boolean;
}
interface OnRoad { label: string; currency: string; amount: number; count: number }
/** Money that moved while this drawer was open and belongs to no drawer.
 *
 *  Reads zero on anything rung up on a current till, because the counter will
 *  not take money from a customer unless the operator has a drawer open. It is
 *  here for the cases where it will not be zero: trade carried over from the
 *  system being replaced, a till still on an older release, and a sale taken
 *  while the line was down into a drawer that has since been counted.
 */
interface NoDrawer {
  sales: number; cash: number; petty_cash: number; any: boolean;
  /** Absent on an answer from an older API. */
  openings?: number;
}
interface Result {
  lines: Line[]; opening_float: number | null;
  //: False where nobody counted the opening float, in which case the variance
  //: below is the difference from an assumption and is not shown as a verdict.
  float_counted?: boolean;
  expected_cash: number | null; counted_cash: number; cash_variance: number;
  total_counted: number; total_system: number; variance: number;
  unattributed: number;
  on_the_road: OnRoad[]; on_the_road_total: number; unnamed_total: number;
  // Till / Run / Draw — what the run is keyed on, and what somebody quotes when
  // they come back to ask about it.
  till_no?: string | null; run_number?: number | null;
  void_count: number; void_total: number;
  credit_count: number; credit_total: number;
  // Absent on an answer from an older API, which is why every read is optional.
  no_drawer?: NoDrawer;
  no_sale_count?: number;
  no_sale_openings?: Opening[];
}
/** The drawer coming open with no sale behind it. Never a figure: nobody
 *  records what came out, so the reasons are listed and the count is stated. */
interface Opening { at: string; reason: string; note: string; by: string }

interface RunDoc {
  id: number; sale_number: string; at: string | null;
  status: string; total: number; methods: string[];
}
interface RunList {
  documents: number; showing: number;
  paid: { count: number; total: number };
  void: { count: number; total: number };
  credited: { count: number; total: number };
  pending: { count: number; total: number };
  invoices: RunDoc[];
  till_no?: string | null; run_number?: number | null; draw_no?: string | null;
}

export default function CashUp(
  { shiftId, onCounted }: { shiftId: number; onCounted?: () => void },
) {
  const toast = useToast();
  const confirm = useConfirm();
  const [setup, setSetup] = useState<Setup | null>(null);
  const [currency, setCurrency] = useState("");
  const [coins, setCoins] = useState<Record<string, string>>({});
  const [others, setOthers] = useState<Record<string, string>>({});
  const [notes, setNotes] = useState("");
  const [till, setTill] = useState("");
  const [draw, setDraw] = useState("");
  const [result, setResult] = useState<Result | null>(null);
  const [busy, setBusy] = useState(false);
  // The run's documents, fetched only once a count exists — the server refuses
  // before that, because a list of invoices adds up to the figure the count is
  // supposed to reach on its own.
  const [run, setRun] = useState<RunList | null>(null);
  const [showRun, setShowRun] = useState(false);

  /* THE DRAWER OPENS SO IT CAN BE COUNTED.
   *
   * A blind count means counting the money, which means having the money in
   * your hands, and the drawer this sheet is about is locked. It opened by
   * key until now, and a cash-up that starts with somebody fetching a key is
   * a cash-up that gets put off until the keyholder is free — by which time
   * the till has taken another forty sales and the count is of a different
   * drawer.
   *
   * Nothing is said when it works, because opening the drawer at the start of
   * a count is not news. Nothing is said on a till that has no printer
   * either: see `drawerIsWired`. A printer that is switched off is said,
   * once, because the person is about to go looking for a key and may as well
   * know why. */
  useEffect(() => {
    let gone = false;
    drawerIsWired().then((wired) => {
      if (!wired || gone) return;
      openTheDrawer().then((trouble) => {
        if (trouble && !gone) toast.error(`The drawer did not open: ${trouble}`);
      });
    });
    return () => { gone = true; };
  }, [shiftId]);

  useEffect(() => {
    const q = currency ? `?currency=${currency}` : "";
    api.get<Setup>(`/api/shifts/cashup/denominations${q}`)
      .then((s) => { setSetup(s); if (!currency) setCurrency(s.currency); })
      // Without these there is nothing to count into, so it is said rather
      // than leaving somebody looking at an empty cash-up sheet.
      .catch((e) => toast.error(errorText(e,
        "The note and coin list could not be loaded.")));
  }, [currency]);

  // Shown as the operator counts, because it is their own arithmetic, not the
  // system's opinion. Seeing the drawer total build up is how a miscount gets
  // noticed before it is committed.
  const countedCash = useMemo(
    () => Object.entries(coins).reduce(
      (sum, [face, n]) => sum + Number(face) * (Number(n) || 0), 0),
    [coins],
  );

  async function submit() {
    const ok = await confirm({
      title: "Commit this count?",
      body: (
        <>
          <p>
            You are recording <b>{money(countedCash)}</b> in the drawer
            {Object.keys(others).length > 0 && " plus the other tenders you entered"}.
          </p>
          <p>
            The expected figure appears once you commit, and the count cannot be
            entered again afterwards. That is what makes it worth anything.
          </p>
        </>
      ),
      confirmLabel: "Commit the count",
    });
    if (!ok) return;

    setBusy(true);
    try {
      const counted: Record<string, number> = {};
      Object.entries(others).forEach(([k, v]) => { if (v) counted[k] = Number(v) || 0; });
      const coinage: Record<string, number> = {};
      Object.entries(coins).forEach(([k, v]) => { if (Number(v)) coinage[k] = Number(v); });
      setResult(await api.post<Result>(`/api/shifts/${shiftId}/cashup`, {
        counted, coinage, currency, notes, till_no: till, draw_no: draw,
      }));
      toast.ok("Count recorded and the shift is closed.");
      // Deliberately NOT telling the page to reload here. Committing closes the
      // shift, so a reload makes the parent stop rendering this component — and
      // the reconciliation, which is the entire output of the exercise, would
      // disappear the instant it was produced. The operator dismisses it when
      // they have read it.
    } catch (e: any) {
      toast.error(errorText(e, "That count could not be recorded."));
    } finally {
      setBusy(false);
    }
  }

  async function loadRun() {
    setShowRun(true);
    if (run) return;
    try {
      setRun(await api.get<RunList>(`/api/shifts/${shiftId}/invoices`));
    } catch (e) {
      toast.error(errorText(e, "The invoices for this run could not be listed."));
      setShowRun(false);
    }
  }

  if (result) {
    const runLabel = [
      result.till_no ? `Till ${result.till_no}` : "",
      result.run_number ? `run ${result.run_number}` : "",
    ].filter(Boolean).join(" · ");

    return (
      <div className="card">
        <div className="cu-head">
          <h3 style={{ margin: 0 }}>Cash-up</h3>
          {/* Only rendered when there is something to render. A shift opened
              before runs were numbered has no run, and "run 0" reads as a real
              answer. */}
          {runLabel && <span className="cu-run mono">{runLabel}</span>}
        </div>
        <div className="cu-scroll">
          <table className="cu-table">
            <thead>
              <tr>
                <Th>Tender</Th>
                <Th className="st-amount">Counted</Th>
                <Th className="st-amount">System</Th>
                <Th className="st-amount">Difference</Th>
              </tr>
            </thead>
            <tbody>
              {result.lines.filter(
                (l) => l.counted || l.system || Math.abs(l.difference) >= 0.01,
              ).map((l) => {
                const off = Math.abs(l.difference) >= 0.01;
                return (
                  <tr key={`${l.instrument || l.method}-${l.currency}`}
                      className={off ? "is-off" : ""}>
                    <td>
                      {l.label}
                      {/* The wallet or the bank is the whole point of the
                          split. "Mobile money 119.00" is not something
                          anybody can tick off against a statement. */}
                      {l.currency && l.currency !== currency && (
                        <span className="muted small"> · {l.currency}</span>
                      )}
                      {l.is_delivery && (
                        <span className="muted small"> · on the road</span>
                      )}
                    </td>
                    <td className="st-amount mono">{money(l.counted)}</td>
                    <td className="st-amount mono">{money(l.system)}</td>
                    <td className={`st-amount mono${off ? " cu-diff" : ""}`}>
                      {off ? money(l.difference) : "none"}
                    </td>
                  </tr>
                );
              })}
            </tbody>
            <tfoot>
              <tr>
                <td>Total</td>
                <td className="st-amount mono">{money(result.total_counted)}</td>
                <td className="st-amount mono">{money(result.total_system)}</td>
                <td className="st-amount mono">{money(result.variance)}</td>
              </tr>
            </tfoot>
          </table>
        </div>

        {/* THE ONE SENTENCE A CASHIER READS, AND IT HAS TO BE TRUE.
            Where nobody counted the float, the arithmetic above still runs —
            it has to, so the count itself is recorded — but it runs against an
            assumed opening balance of nothing. Printing its result here would
            tell somebody who opened a drawer holding forty dollars that they
            are forty dollars over, by name, at the end of their shift. The sum
            is not wrong; it is an answer to a question nobody asked. So it is
            not given as a verdict, and what was actually counted is. */}
        {result.float_counted === false ? (
          <p className="st-note is-warn">
            <b>This drawer cannot be checked.</b>{" "}
            You counted {money(result.counted_cash)} in cash, and that is
            recorded. Whether it is right cannot be said, because nobody
            recorded what the drawer started with — so there is nothing to
            compare it against. Counting the float at the start of the next run
            is what makes tomorrow answerable.
          </p>
        ) : (
        <p className={`st-note ${Math.abs(result.variance) < 0.01 ? "is-ok" : "is-bad"}`}>
          {Math.abs(result.variance) < 0.01
            ? "The drawer agrees with the system."
            : result.variance > 0
              ? `The drawer is over by ${money(result.variance)}. Recorded against your name.`
              : `The drawer is short by ${money(Math.abs(result.variance))}. Recorded against your name.`}
        </p>
        )}

        {result.on_the_road_total > 0 && (
          // Beside the variance, not inside it. Cash on delivery is cash, and
          // it is on a motorbike somewhere — counted against this drawer it
          // tells a cashier they are short by the size of the round, and
          // people stop reading variances they know are wrong.
          <p className="st-note">
            {money(result.on_the_road_total)} is out with drivers and not in
            this drawer:{" "}
            {result.on_the_road.map((r) => (
              `${r.count} on ${r.label.toLowerCase()}`
            )).join(", ")}. It lands in a till when the round is handed in.
          </p>
        )}

        {result.no_drawer?.any && (
          // Beside the variance, never inside it, for the same reason the
          // delivery money is: this is money no count can be measured
          // against, so adding it to what this drawer should hold would
          // accuse whoever happened to be counting. It is a question rather
          // than a figure, and it is put where the questions are read.
          <p className="st-note is-bad">
            {result.no_drawer.cash > 0 && (
              <>{money(result.no_drawer.cash)} was taken in cash on{" "}
                {result.no_drawer.sales} sale
                {result.no_drawer.sales === 1 ? "" : "s"} with no drawer open.{" "}</>
            )}
            {result.no_drawer.petty_cash !== 0 && (
              <>{money(Math.abs(result.no_drawer.petty_cash))} of petty cash
                moved with no drawer open.{" "}</>
            )}
            {!!result.no_drawer.openings && result.no_drawer.openings > 0 && (
              // No amount, because nobody wrote one down: the drawer came
              // open, somebody said why, and that somebody had no drawer of
              // their own for it to be counted against.
              <>The drawer was opened {result.no_drawer.openings} time
                {result.no_drawer.openings === 1 ? "" : "s"} by somebody with
                no drawer of their own open.{" "}</>
            )}
            It is not counted against this drawer, because nobody's count can
            account for it. It needs looking at rather than signing off.
          </p>
        )}

        {result.unnamed_total > 0 && (
          // Not an error and not hidden. The money is in the totals; it just
          // cannot be matched to a wallet or a bank until whatever sent it is
          // fixed, and saying so is how that gets fixed.
          <p className="st-note is-bad">
            {money(result.unnamed_total)} came in without an instrument, so it
            is grouped under its payment type and cannot be ticked off against
            a statement.
          </p>
        )}

        {result.unattributed > 0 && (
          // Named rather than absorbed. Money we cannot attribute to a tender
          // is a gap in how something was recorded, and quietly folding it into
          // a total is how it stays a gap.
          <p className="st-note is-bad">
            {money(result.unattributed)} was taken on split payments with no tender
            breakdown, so it could not be attributed to a column. It is excluded
            from the figures above.
          </p>
        )}

        {/* Voids and credits sit next to the variance because that is where they
            are read. A sale voided after the cash was taken leaves the drawer
            over by exactly the voided amount, so a clean variance with a large
            void total is a different story from a clean variance without one. */}
        {(result.void_count > 0 || result.credit_count > 0) && (
          <p className="st-note">
            {result.void_count > 0 && (
              <>{result.void_count} sale{result.void_count === 1 ? "" : "s"} voided
                during this run, {money(result.void_total)} in total. </>
            )}
            {result.credit_count > 0 && (
              <>{result.credit_count} credit{result.credit_count === 1 ? "" : "s"} raised,
                {" "}{money(result.credit_total)}.</>
            )}
          </p>
        )}

        {/* The drawer coming open for no sale, in the same place and for the
            same reason. Eleven openings and a short drawer is one story; a
            short drawer and none is another. No amount, because nobody wrote
            one down and a figure here would be invented. */}
        {!!result.no_sale_count && result.no_sale_count > 0 && (
          <p className="st-note">
            This drawer was opened {result.no_sale_count} time
            {result.no_sale_count === 1 ? "" : "s"} without a sale.
            {(result.no_sale_openings ?? []).length > 0 && (
              <> Who, when and why:{" "}
                {(result.no_sale_openings ?? []).map((o, i) => (
                  <span key={i}>
                    {i > 0 ? "; " : ""}
                    {o.at ? new Date(o.at).toLocaleTimeString([], {
                      hour: "2-digit", minute: "2-digit" }) : "no time recorded"}
                    {o.by ? ` ${o.by}` : ""}
                    {o.note ? `, ${o.note}` : ""}
                  </span>
                ))}.
              </>
            )}
            {(result.no_sale_count ?? 0) > (result.no_sale_openings ?? []).length && (
              <> The first {(result.no_sale_openings ?? []).length} are listed;
                the count covers all {result.no_sale_count}.</>
            )}
          </p>
        )}

        {showRun && run && (
          <div className="cu-scroll cu-run-list">
            <p className="muted small">
              {run.documents} document{run.documents === 1 ? "" : "s"} in this run
              {run.showing < run.documents
                // Said plainly. A shortened list presented as the whole thing is
                // the mistake this codebase has made repeatedly.
                ? `. Showing the first ${run.showing}. The totals above cover all ${run.documents}.`
                : "."}
            </p>
            {/* Only when there is something to list. A table of headings above no
                rows reads as a failure to load rather than as an empty run. */}
            {run.invoices.length > 0 && (
            <table className="cu-table">
              <thead>
                <tr>
                  <Th>Invoice</Th><Th>Time</Th><Th>Status</Th>
                  <Th>Tender</Th><Th className="st-amount">Total</Th>
                </tr>
              </thead>
              <tbody>
                {run.invoices.map((d) => (
                  <tr key={d.id} className={d.status === "void" ? "is-off" : ""}>
                    <td className="mono">{d.sale_number}</td>
                    <td>{d.at ? fmtDateTime(d.at) : "No date"}</td>
                    <td>{d.status}</td>
                    <td>{d.methods.join(", ") || "none"}</td>
                    <td className="st-amount mono">{money(d.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            )}
          </div>
        )}

        <div className="cu-actions">
          {!showRun && (
            <button className="small ghost" onClick={loadRun}>
              Show the invoices in this run
            </button>
          )}
          <button className="small" onClick={() => onCounted?.()}>Done</button>
        </div>
      </div>
    );
  }

  /* SCOPED LOADING.
   *
   * "Reading the drawer…" used to replace this entire sheet, so a cashier
   * standing at a till with a handful of notes saw one grey sentence. Everything
   * here except the faces and the tender names is written in this file: the
   * heading, the explanation of why the expected figure is withheld, the Till
   * and Drawer boxes they can fill in straight away, both section headings, the
   * running total of their own arithmetic, the notes box and the commit button.
   *
   * Only two things are genuinely the server's: which notes and coins this
   * currency has, and which instruments this pharmacy takes. Those, and nothing
   * else, are what pulse. */
  return (
    <div className="card">
      <div className="cu-head">
        <div>
          <h3 style={{ margin: 0 }}>Count the drawer</h3>
          <p className="muted" style={{ margin: "4px 0 0", maxWidth: "56ch" }}>
            Count what is physically there. The expected figure appears after you
            commit, so the count is yours rather than a copy of ours.
          </p>
        </div>
        <div className="cu-ident">
          <label className="rr-param">
            <span>Till</span>
            <input value={till} onChange={(e) => setTill(e.target.value)} />
          </label>
          <label className="rr-param">
            <span>Drawer</span>
            <input value={draw} onChange={(e) => setDraw(e.target.value)} />
          </label>
          {setup && setup.currencies.length > 1 && (
            <label className="rr-param">
              <span>Currency</span>
              <Select
                value={String(currency ?? "")}
                onChange={(__value) => { setCurrency(__value); setCoins({}); }}
                options={[...setup.currencies.map((c) => ({ value: String(c), label: c }))]}
              />
            </label>
          )}
        </div>
      </div>

      <h4 className="cu-section">Notes and coins</h4>
      <div className="cu-denoms">
        {/* Which faces exist is the one thing here only the server knows, so the
            tiles are held at their real size until it says. */}
        {!setup && GHOST_TILES.map((i) => (
          <label key={i} className="cu-denom" aria-hidden="true">
            <span className="cu-face"><Block w="6ch" h="1em" className="sk-val" /></span>
            <input disabled placeholder="0" />
            <span className="cu-sub mono" />
          </label>
        ))}
        {(setup?.denominations ?? []).map((face) => {
          const key = String(face);
          const n = Number(coins[key]) || 0;
          return (
            <label key={key} className="cu-denom">
              <span className="cu-face">
                {face >= 1 ? money(face) : `${Math.round(face * 100)}c`}
              </span>
              <input
                type="number"
                min={0}
                inputMode="numeric"
                value={coins[key] ?? ""}
                onChange={(e) => setCoins((c) => ({ ...c, [key]: e.target.value }))}
                placeholder="0"
              />
              {/* Their own arithmetic, echoed back. Not the system's view. */}
              <span className="cu-sub mono">{n ? money(face * n) : ""}</span>
            </label>
          );
        })}
      </div>
      <div className="cu-total">
        <span>Counted in the drawer</span>
        <span className="mono">{money(countedCash)}</span>
      </div>

      <h4 className="cu-section">Other tenders</h4>
      <div className="cu-others">
        {/* The pharmacy's own instruments, from the same list the till offers.
            Cash is counted by denomination above; anything a driver is holding
            is not this drawer's to count and is left off entirely rather than
            offered to somebody being helpful. */}
        {!setup && GHOST_TENDERS.map((i) => (
          <label key={i} className="rr-param" aria-hidden="true">
            <span><Block w="12ch" h="1em" className="sk-val" /></span>
            <input disabled placeholder="0.00" />
          </label>
        ))}
        {(setup?.tenders ?? []).filter((t) => !t.is_cash_drawer && !t.is_delivery)
          .map((t) => (
          <label key={t.instrument} className="rr-param">
            <span>{t.label}</span>
            <input
              type="number"
              step="0.01"
              value={others[t.instrument] ?? ""}
              onChange={(e) => setOthers(
                (o) => ({ ...o, [t.instrument]: e.target.value }))}
              placeholder="0.00"
            />
          </label>
        ))}
      </div>

      <label className="rr-param" style={{ marginTop: "var(--s4)" }}>
        <span>Notes</span>
        <input
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
          placeholder="Anything that explains a difference"
        />
      </label>

      <div className="cu-actions">
        {/* Present from the first frame, shut until there is a denomination
            list to have counted into. A button that appears late is a button
            somebody presses twice. */}
        <button className="small" onClick={submit} disabled={busy || !setup}>
          {busy ? "Recording…" : "Commit the count"}
        </button>
      </div>
    </div>
  );
}
