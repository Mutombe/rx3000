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
import { useOpenDocument } from "../openDocument";
import { useConfirm } from "./Confirm";
import Select from "./Select";
import { Block } from "./Skeleton";
import Th from "./Th";
import InfoHint, { HintedHeading } from "./InfoHint";
import { CaretDown, FilePdf } from "@phosphor-icons/react";

/** Placeholders for the two lists this sheet is sent: eight note and coin
 *  faces, three other instruments. Both are close to what every branch has, so
 *  the sheet settles rather than jumps when the real list lands. */
const GHOST_TILES = [0, 1, 2, 3, 4, 5, 6, 7];
const GHOST_TENDERS = [0, 1, 2];

/** The key the server reconciles this row under.
 *
 *  `instrument:currency`, which the cash-up service has always accepted and
 *  nothing ever sent. Sending the bare instrument code instead means every
 *  currency row on that instrument is compared against the SAME typed figure:
 *  a pharmacy taking EcoCash in both USD and ZiG had one count checked twice,
 *  once against each, and the second one was a variance that was never real.
 *
 *  An instrument the till could not name has no code to key on, so it falls
 *  back to its method, which the service apportions across that method's rows
 *  in proportion to what it saw.
 */
function keyOf(r: { instrument: string; currency: string; method: string }) {
  return r.instrument ? `${r.instrument}:${r.currency}` : r.method;
}

/** The instrument list, as rows, for an API too old to have recorded totals.
 *
 *  Nothing is filled in here because nothing is known. The sheet is the one it
 *  always was rather than an empty panel, which is what matters: a till
 *  running against last month's API still has to be cashed up tonight.
 */
function fallbackRows(setup: Setup | null): Recorded[] {
  return (setup?.tenders ?? [])
    .filter((t) => !t.is_cash_drawer && !t.is_delivery)
    .map((t) => ({
      instrument: t.instrument, label: t.label, method: t.method,
      currency: "", unnamed: false, in_base: 0, amount: 0, count: 0,
    }));
}

interface Tender {
  method: string; instrument: string; label: string;
  currencies: string[]; is_cash_drawer: boolean; is_delivery: boolean;
}
interface Setup {
  currencies: string[]; currency: string;
  denominations: number[]; tenders: Tender[];
}
/** What the till already recorded on one non-cash tender.
 *
 *  One row per instrument AND currency, because that is the unit somebody
 *  ticks off: an EcoCash USD statement and an EcoCash ZiG statement arrive
 *  separately and on different days.
 */
interface Recorded {
  instrument: string; label: string; method: string; currency: string;
  unnamed: boolean;
  /** The figure the count is judged against. */
  in_base: number;
  /** The figure the slip in their hand shows, before any conversion. */
  amount: number;
  count: number;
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
  const openDocument = useOpenDocument();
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

  /** What the till recorded on each non-cash tender, and whether it answered.
   *
   *  `null` is "not asked yet or could not be read", which is NOT the same as
   *  "nothing was taken" and must not be drawn as zeroes somebody then
   *  commits. */
  const [recorded, setRecorded] = useState<Recorded[] | null>(null);
  const [recordedUnknown, setRecordedUnknown] = useState(false);
  /** The faces the till's own figure comes to, offered for the boxes. Null
   *  where no figure could be worked out, in which case nothing is filled and
   *  the count is the only number there is. */
  const [offered, setOffered] = useState<Record<string, number> | null>(null);
  /** The currency the reconciliation is done in. Named by the server rather
   *  than assumed from the sheet's own selector, which chooses which drawer is
   *  being counted and is a different question. */
  const [base, setBase] = useState("");

  /** THE AUTOFILL, AND WHY IT HAPPENS EXACTLY ONCE.
   *
   *  Refilling on every answer would reach into boxes somebody has already
   *  corrected and put our figure back, which is the single worst thing a
   *  prefill can do: they would commit a count they had changed and watched
   *  change back. So a box is filled when it has never been touched, and
   *  never again. */
  const [prefilled, setPrefilled] = useState(false);
  /** What the system says should be in the drawer, offered for the operator
   *  to accept or correct. `null` where it could not be worked out, which is
   *  said in words rather than drawn as a zero. */
  const [offeredCash, setOfferedCash] = useState<number | null>(null);
  /** THE WINDOW THIS SHEET IS ABOUT, and who worked it.
   *
   *  The sheet is a document about one stretch of time - the shift the
   *  operator came in for and went home from - and that was the one thing it
   *  did not say. Two people sharing a till get two sheets a day, and a cash
   *  office counting at eight in the evening has to know which drawer is in
   *  front of them. */
  const [window_, setWindow] = useState<{
    opened: string; closed: string; who: string } | null>(null);
  /** WHETHER A HAND HAS BEEN IN THE FACE BOXES.
   *
   *  The boxes arrive filled from the till's own figure, so "a box has a
   *  number in it" no longer means anybody counted. This does, and it is what
   *  the record is written from: a sheet that balanced because nothing was
   *  changed is a different document from one that balanced after a count,
   *  and the two must never read the same afterwards. */
  const [facesTouched, setFacesTouched] = useState(false);
  /** The drawer figure as it will be committed, when nobody has counted
   *  faces. Typed as a string so a half-typed "12." behaves. */
  const [cashTyped, setCashTyped] = useState("");
  const [cashTouched, setCashTouched] = useState(false);

  /** Whether the tenders nothing came in on are showing.
   *
   *  THE SHEET OFFERS ELEVEN INSTRUMENTS AND A TILL USES TWO.
   *
   *  Every instrument the pharmacy accepts gets a row, at zero if nobody used
   *  it, and that is deliberate: a column that disappears on a quiet day is
   *  how an instrument stops being checked at all, and a cash-up sheet is a
   *  control document. But nine empty boxes above the two that matter is nine
   *  chances to type a figure into the wrong one, and it buries the row the
   *  statement in their hand is about.
   *
   *  So the quiet ones are folded, counted on the fold, and one press away.
   *  Nothing is removed and nothing is hidden — the sentence on the fold says
   *  exactly how many there are and what to do if one of them is wrong. */
  const [showQuiet, setShowQuiet] = useState(false);

  useEffect(() => {
    setRecorded(null); setPrefilled(false); setRecordedUnknown(false);
    setFacesTouched(false); setOffered(null); setWindow(null);
    let gone = false;
    api.get<{ rows: Recorded[]; base_currency: string;
              expected_cash: number | null;
              offered_faces: Record<string, number> | null;
              opened_at: string | null; closed_at: string | null;
              operator: string;
              till_no: string; draw_no: string }>(
      `/api/shifts/${shiftId}/cashup/recorded`)
      .then((r) => {
        if (gone) return;
        setRecorded(r.rows ?? []);
        if (r.base_currency) setBase(r.base_currency);
        // The two boxes that were retyped every evening out of the record of
        // the drawer the operator is standing at. Only filled where they are
        // still empty, so anything already typed is never overwritten.
        if (r.till_no) setTill((was) => was || r.till_no);
        if (r.draw_no) setDraw((was) => was || r.draw_no);
        setOfferedCash(typeof r.expected_cash === "number" ? r.expected_cash : null);
        setOffered(r.offered_faces || null);
        setWindow(r.opened_at
          ? { opened: r.opened_at, closed: r.closed_at || "", who: r.operator || "" }
          : null);
      })
      // Said rather than swallowed, because the difference between "nothing
      // came in on EcoCash" and "we could not find out" is the difference
      // between a balanced sheet and a missing payment.
      .catch(() => { if (!gone) setRecordedUnknown(true); });
    return () => { gone = true; };
  }, [shiftId]);

  useEffect(() => {
    if (!recorded || prefilled) return;
    // THE FACES, FILLED IN. Asked for three times by the pharmacy, having
    // been told twice why they were empty, and it is their control to spend:
    // what it costs is the blind count, and what it buys is a cash office
    // that does the sheet properly rather than at speed. Only ever into boxes
    // nobody has touched - our figure landing back on top of a correction
    // somebody watched happen is the worst thing a prefill can do.
    if (offered && Object.keys(offered).length) {
      setCoins((c) => {
        const next = { ...c };
        Object.entries(offered).forEach(([face, many]) => {
          if (next[face] === undefined) next[face] = String(many);
        });
        return next;
      });
    }
    setOthers((o) => {
      const next = { ...o };
      recorded.forEach((r) => {
        const k = keyOf(r);
        // Two decimals, because this box sits beside a money column and
        // "248.5" next to "248.50" reads as a different figure at a glance.
        if (next[k] === undefined && r.in_base) next[k] = r.in_base.toFixed(2);
      });
      return next;
    });
    setPrefilled(true);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [recorded, prefilled, offered]);

  // Shown as the operator counts, because it is their own arithmetic, not the
  // system's opinion. Seeing the drawer total build up is how a miscount gets
  // noticed before it is committed.
  const coinageCash = useMemo(
    () => Object.entries(coins).reduce(
      (sum, [face, n]) => sum + Number(face) * (Number(n) || 0), 0),
    [coins],
  );
  /** Whether there are figures in the face boxes at all - ours or theirs. */
  const countedFaces = useMemo(
    () => Object.values(coins).some((n) => Number(n) > 0), [coins]);

  /** Whether the notes and coins are on screen.
   *
   *  THE ONE THING ON THIS SHEET THAT CANNOT BE FILLED IN, FOLDED AWAY.
   *
   *  Everything else here is offered from what the till recorded, so the
   *  ordinary evening is a glance and a save - and then twelve empty boxes
   *  sat underneath it, which reads as twelve things still to do. Somebody
   *  typing a zero into each of them is not counting; they are clearing a
   *  form, and a sheet that teaches that is worse than one that asks for
   *  nothing.
   *
   *  So the faces fold away whenever a drawer figure could be offered. They
   *  open on one tap for whoever is actually emptying the drawer onto a
   *  table, and counting still beats everything when they do.
   *
   *  Where NO figure could be offered they are open from the start, because
   *  then the count is the only number there is. */
  const [facesOpen, setFacesOpen] = useState(false);
  const facesShown = facesOpen || countedFaces || offeredCash === null;
  /** Whether what is in those boxes came from us rather than from a hand. */
  const facesOffered = !facesTouched && !!offered
    && Object.keys(offered).length > 0;

  /** THE FIGURE THAT WILL BE COMMITTED, AND WHERE IT CAME FROM.
   *
   *  Counting faces wins over everything. It is the only number in the whole
   *  exercise produced by putting hands on money rather than by arithmetic,
   *  and the server takes the same view - `coinage` overrides `counted` there
   *  too, so the two cannot disagree about which is authoritative.
   *
   *  Otherwise the operator's own typed figure, and otherwise the one the
   *  system offered. Three sources, and the sheet says which it used, because
   *  a variance of zero means something quite different when the figure was
   *  accepted rather than counted. */
  const cashSource: "counted" | "typed" | "accepted" =
    facesTouched ? "counted" : (cashTouched ? "typed" : "accepted");
  const countedCash = countedFaces
    ? coinageCash
    : (cashTouched ? (Number(cashTyped) || 0) : (offeredCash ?? 0));

  /** The rows with money on them, then — if asked for — the rest.
   *
   *  Split rather than filtered: the quiet ones are still rendered, still
   *  keyed the same way and still submitted, so opening the fold and typing
   *  into one behaves exactly as it did when all eleven were on the sheet. */
  const allRows = useMemo(
    () => recorded ?? fallbackRows(setup), [recorded, setup]);
  /** A CURRENCY NEVER HIDES BEHIND ITS SIBLING.
   *
   *  INV261100738 at Chinamano was swiped for 665.00 ZWG and recorded as a
   *  USD swipe. The sheet duly showed `Swipe (card) · USD 19.00` — and put
   *  `Swipe (card) · ZWG`, which took nothing in the system, into the fold
   *  with the ten instruments nobody used that day. So the cashier stood at
   *  the cash office holding a ZiG slip with nowhere on the sheet to put it,
   *  and was asked for nineteen dollars she had never taken in dollars.
   *
   *  The fix is not a warning. It is that an instrument which took money
   *  shows EVERY currency it can take, together, so how much was a USD swipe
   *  and how much was a ZiG swipe is on the sheet before anybody counts. A
   *  zero beside a figure is a question; a zero that is not drawn at all is
   *  not. */
  const earning = useMemo(() => {
    const took = (r: Recorded) => r.count || Math.abs(r.in_base) >= 0.005;
    return new Set(allRows.filter(took).map((r) => r.instrument || r.method));
  }, [allRows]);
  const busyRows = useMemo(() => {
    const keep = allRows.filter(
      (r) => r.count || Math.abs(r.in_base) >= 0.005
          || earning.has(r.instrument || r.method));
    /* Siblings adjacent, each group where its biggest row already sat. The
       server sorts by size, so without this a promoted zero lands at the far
       end of the sheet from the row it belongs beside — which is a split
       nobody can read. */
    const order = new Map<string, number>();
    keep.forEach((r) => {
      const g = r.instrument || r.method;
      if (!order.has(g)) order.set(g, order.size);
    });
    return keep.slice().sort((a, b) => {
      const ga = order.get(a.instrument || a.method) ?? 0;
      const gb = order.get(b.instrument || b.method) ?? 0;
      return ga - gb || b.in_base - a.in_base
          || (a.currency || "").localeCompare(b.currency || "");
    });
  }, [allRows, earning]);
  const quietRows = useMemo(
    () => allRows.filter((r) => !r.count && Math.abs(r.in_base) < 0.005
                             && !earning.has(r.instrument || r.method)),
    [allRows, earning]);
  /** Instruments showing more than one currency on this sheet. Both rows name
   *  their currency where so, including the base one — "Swipe (card)" above
   *  "Swipe (card) ZWG" reads as one real row and one afterthought. */
  const split = useMemo(() => {
    const seen = new Map<string, number>();
    busyRows.forEach((r) => {
      const g = r.instrument || r.method;
      seen.set(g, (seen.get(g) ?? 0) + 1);
    });
    return new Set([...seen].filter(([, n]) => n > 1).map(([g]) => g));
  }, [busyRows]);
  /* A shift that took nothing but cash has no busy rows at all, and a fold
     over an empty sheet is a screen that looks broken. */
  const quietOpen = showQuiet || busyRows.length === 0;
  const tenderRows = quietOpen ? [...busyRows, ...quietRows] : busyRows;

  async function submit() {
    const ok = await confirm({
      title: "Commit this count?",
      body: (
        <>
          <p>
            You are recording <b>{money(countedCash)}</b> in the drawer
            {Object.keys(others).length > 0 && " plus the other tenders you entered"}.
          </p>
          <p data-said>
It cannot be entered again afterwards, so check it before you
            commit.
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
      // Where nobody counted faces, the drawer figure travels as an ordinary
      // counted row. The server lets `coinage` override it, so sending both
      // can never put a typed figure ahead of a real count.
      if (!countedFaces) counted.cash = countedCash;
      setResult(await api.post<Result>(`/api/shifts/${shiftId}/cashup`, {
        counted, coinage, currency, till_no: till, draw_no: draw,
        // Kept on the record itself and not only in the note, because a
        // figure that was accepted and a drawer that was counted cannot be
        // told apart from the numbers afterwards.
        cash_source: cashSource,
        // WHICH OF THE THREE IT WAS, kept with the count. A variance of zero
        // on a figure that was accepted rather than counted is not the same
        // finding as a variance of zero on a drawer somebody emptied onto a
        // table, and the sheet must not read identically for both.
        notes: notes.trim()
          ? `${notes.trim()} | drawer figure ${cashSource}`
          : `drawer figure ${cashSource}`,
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

  /** The committed cash-up as a sheet, opened for printing or saving.
   *
   *  Fetched rather than linked, because the API needs the session's own
   *  header and a bare href carries none: a link would open a tab that asks
   *  for a login.
   *
   *  THIS USED TO BE `window.open` ON A BLOB URL, which is right in a browser
   *  and does nothing at all in the desktop shell — see openDocument.ts, and
   *  the report it was written for: "the sheet button does nothing when i
   *  click it in the [cash office] page".
   */
  function sheet() {
    return openDocument(`/api/shifts/${shiftId}/cashup.pdf`, "that sheet",
                        `cash-up-shift-${shiftId}.pdf`);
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
          {/* THE SHEET THAT GOES WITH THE BAG.
              This reconciliation exists on this screen and nowhere else, and
              it is produced at the exact moment the money is handed to
              somebody else to bank. What travelled with the bag until now was
              a screenshot or a figure written on it, so a banking queried a
              month later had nothing behind it. One page, signed at both
              ends. */}
          <button className="small ghost" onClick={() => sheet()}>
            <FilePdf size={14} /> Print the sheet
          </button>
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
          <HintedHeading hint="Every figure on this sheet is filled in from the shift named under this heading - the drawer from what the till recorded, the notes and coins from what that comes to, and each other tender from its own total. Correct anything that disagrees with the money or the slip in front of you. A face you change makes this a count rather than a figure accepted.">
            Count the drawer
          </HintedHeading>
          {/* WHICH SHIFT, IN WORDS. The sheet is about one window and said so
              nowhere: a cash office counting in the evening, on a till two
              people have been on, had to take it on trust that the figures
              belonged to the drawer in front of them. */}
          {window_ && (
            <div className="sub cu-window">
              {window_.who ? `${window_.who}, ` : ""}
              in at {fmtDateTime(window_.opened)}
              {window_.closed
                ? `, out at ${fmtDateTime(window_.closed)}`
                : ", still on"}
            </div>
          )}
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

      {/* THE HEADING IS THE WAY IN.
          Folded, it says what is true of the drawer - nobody has counted it -
          rather than hiding that behind a twisty with no state in it. */}
      <div className="cu-faces-head">
        <HintedHeading as="h4" className="cu-section" hint="Faces come from this currency's own set. Type how many of each you are holding; the line beside each face is your own arithmetic, echoed back. Nothing else on this sheet can fill them in: a till records how much cash it took, never which notes.">
          Notes and coins
        </HintedHeading>
        {!facesShown && (
          <button type="button" className="cu-faces-open"
                  aria-expanded={false}
                  onClick={() => setFacesOpen(true)}>
            Not counted. Open to count them
            <CaretDown size={12} weight="bold" aria-hidden="true" />
          </button>
        )}
        {facesShown && !facesTouched && offeredCash !== null && (
          <button type="button" className="cu-faces-open is-open"
                  aria-expanded
                  onClick={() => setFacesOpen(false)}>
            Put them away
            <CaretDown size={12} weight="bold" aria-hidden="true" />
          </button>
        )}
      </div>
      {facesShown && (<>
      {/* ON THE SCREEN, NOT BEHIND THE ICON.
          Somebody who has just watched the tenders below fill themselves in
          will look at these empty boxes and wonder what went wrong, and
          "nothing went wrong" is exactly the sort of thing that has to be
          said where it cannot be missed. */}
      <p data-said className="cu-why muted">
        {facesOffered
          ? "These are what the till's own figure comes to, in the fewest "
            + "notes and coins that make it. It is arithmetic, not a record of "
            + "the tray: change whatever disagrees with the money in front of "
            + "you, and a box you change makes this a count."
          : facesTouched
            ? "Counted by hand, so this is what the drawer is judged on, "
              + "whatever the figure below says."
            : "Count what is in front of you here and it is used instead of "
              + "the figure below, whatever that figure says."}
      </p>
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
                onChange={(e) => {
                  setFacesTouched(true);
                  setCoins((c) => ({ ...c, [key]: e.target.value }));
                }}
                placeholder="0"
              />
              {/* Their own arithmetic, echoed back. Not the system's view. */}
              <span className="cu-sub mono">{n ? money(face * n) : ""}</span>
            </label>
          );
        })}
      </div>
      </>)}
      {/* THE DRAWER FIGURE, OFFERED AND EDITABLE.
          A cash office retyping figures the system already holds exactly,
          every evening on every till, is slow enough that it gets done badly.
          So the figure is offered. What it costs is the blind count, which is
          why the sheet is careful to say which of the three things happened -
          counted, corrected, or accepted as offered - rather than printing a
          zero variance that reads the same either way. */}
      <div className="cu-total">
        <span>
          {facesTouched ? "Counted in the drawer" : "Cash in the drawer"}
          {facesTouched ? (
            <span className="cu-filled">counted by hand</span>
          ) : facesOffered ? (
            <span className="cu-filled">as the till recorded it</span>
          ) : cashTouched ? (
            <span className="cu-filled">corrected</span>
          ) : offeredCash !== null ? (
            <span className="cu-filled">as the till recorded it</span>
          ) : null}
        </span>
        {countedFaces ? (
          <span className="mono">{money(coinageCash)}</span>
        ) : (
          <input
            className="cu-cash-total mono"
            type="number"
            step="0.01"
            min={0}
            aria-label="Cash in the drawer"
            value={cashTouched
              ? cashTyped
              : (offeredCash !== null ? offeredCash.toFixed(2) : "")}
            placeholder={offeredCash === null ? "0.00" : undefined}
            onFocus={(e) => e.currentTarget.select()}
            onChange={(e) => { setCashTouched(true); setCashTyped(e.target.value); }}
          />
        )}
      </div>
      {offeredCash === null && !countedFaces && (
        /* NOT A ZERO. What the drawer should hold could not be worked out,
           and drawing that as 0.00 is a sheet claiming no cash came in. */
        <p data-said className="cu-why is-warn">
          What this till should be holding could not be worked out, so nothing
          has been filled in. Count the drawer, or enter the figure yourself.
        </p>
      )}

      <HintedHeading as="h4" className="cu-section" hint="Filled in from what the till recorded on each tender, and editable. Check each one against the statement or totals slip in your hand and change whatever disagrees — a row you change is a row where the two do not match, which is the finding this sheet exists to produce.">
        Other tenders
        {recorded && recorded.length > 0 && !recordedUnknown && (
          <span className="cu-filled">filled in from this shift</span>
        )}
      </HintedHeading>
      {recordedUnknown && (
        /* NOT ZEROES. An unanswered question drawn as 0.00 is a sheet that
           balances by claiming nothing came in on any card all day. */
        <p data-said className="cu-why is-warn">
          What the till recorded on these tenders could not be read, so nothing
          has been filled in. Enter each from the statement or slip, or reload
          before committing.
        </p>
      )}
      <div className="cu-others">
        {/* One row per instrument AND currency, from what actually moved
            through this till plus every standard instrument at zero. Cash is
            counted by denomination above; anything a driver is holding is not
            this drawer's to count and is left off entirely rather than
            offered to somebody being helpful. */}
        {!recorded && !recordedUnknown && GHOST_TENDERS.map((i) => (
          <label key={i} className="rr-param" aria-hidden="true">
            <span><Block w="12ch" h="1em" className="sk-val" /></span>
            <input disabled placeholder="0.00" />
          </label>
        ))}
        {tenderRows.map((r) => {
          const k = keyOf(r);
          const typed = others[k] ?? "";
          /* A ROW THEY HAVE CHANGED SAYS WHAT IT WAS.
             Without this, correcting 119.00 to 109.00 leaves no trace of the
             ten on the screen, and the person loses the one number that makes
             their correction meaningful. */
          const moved = r.in_base !== 0 || typed !== ""
            ? Math.abs((Number(typed) || 0) - r.in_base) >= 0.005
            : false;
          /* The slip in their hand is in the tender's own currency. If that
             is not the base currency, the box is holding a converted figure
             and must say so, or they will "correct" it to the slip and create
             a variance that is not one. */
          const converted = !!r.currency && r.currency !== base
            && Math.abs(r.amount - r.in_base) >= 0.005;
          return (
            <label key={k} className={`rr-param cu-other${moved ? " is-moved" : ""}`}>
              <span>
                {r.label}
                {r.currency
                  && (r.currency !== base
                      || split.has(r.instrument || r.method)) && (
                  <span className="cu-ccy">{r.currency}</span>
                )}
                {r.unnamed && (
                  <InfoHint label="Why this has no name">
                    The till took money on an instrument it could not name, so
                    it is grouped by family here. The money is counted and
                    reconciled either way; naming it on the till stops this
                    column reading as "Other".
                  </InfoHint>
                )}
              </span>
              <input
                type="number"
                step="0.01"
                value={typed}
                onChange={(e) => setOthers(
                  (o) => ({ ...o, [k]: e.target.value }))}
                placeholder="0.00"
              />
              <span className="cu-was">
                {converted
                  ? `${money(r.amount)} ${r.currency}, recorded as ${money(r.in_base)} ${base}`
                  /* EVERY BOX ON THIS SHEET IS IN THE BASE CURRENCY, and on
                     a row that took nothing there is no converted figure
                     beside it to say so. A cashier holding a 665 ZWG slip
                     will type 665, and the sheet will report a variance of
                     six hundred and sixty-five against a row worth nineteen.
                     So the row says it, on exactly the rows where nothing
                     else does. */
                  : (r.currency && r.currency !== base
                     && Math.abs(r.in_base) < 0.005)
                  ? `in ${base}, converted from ${r.currency}`
                  : moved ? `the till recorded ${money(r.in_base)}` : ""}
              </span>
            </label>
          );
        })}
      </div>
      {quietRows.length > 0 && busyRows.length > 0 && (
        <button type="button" className="cu-quiet"
                onClick={() => setShowQuiet((q) => !q)}>
          {showQuiet
            ? `Hide the ${quietRows.length} tenders nothing came in on`
            : `${quietRows.length} tenders took nothing on this shift — open
               them if one of them did`}
        </button>
      )}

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
