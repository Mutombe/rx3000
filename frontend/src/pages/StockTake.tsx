/** Counting the shelves.
 *
 *  Six endpoints, step-up gated, with no way in. A stock take is the largest
 *  single adjustment anybody in the building can make — closing one posts every
 *  variance as a stock movement, and it could not be started.
 *
 *  The count is blind, and the screen has to work at keeping it that way. The
 *  server reveals what it expected only in the reply to a submitted count, so
 *  the one thing this page must never do is show a quantity beside a product
 *  before it has been counted. That rules out the ordinary product picker, which
 *  puts stock on hand next to every result: it would hand the counter the answer
 *  while they are still holding the box.
 *
 *  So the search here shows name, pack and bin — enough to find the right line on
 *  a shelf, and nothing about how many there should be.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { api, errorText, fmtDateTime, money , sentence} from "../api";
import { useConfirm } from "../components/Confirm";
import { useStepUp, CANCELLED } from "../components/StepUp";
import { useToast } from "../components/Toast";
import { useScanFeed } from "../components/ScannerHub";
import { Product } from "../types";
import Select from "../components/Select";

/** One count on file, as the history list needs it. */
interface PastTake {
  id: number;
  reference: string;
  status: string;
  closed_at: string | null;
  counted_lines: number;
  variance_units: number;
  variance_value: number;
  over_units: number;
  short_units: number;
}
import { EntityLink } from "../components/Filters";
import { Block, Figure, TableSkeleton } from "../components/Skeleton";
import PageHead from "../components/PageHead";
import ExportButton from "../components/ExportButton";
import Th from "../components/Th";
import InfoHint from "../components/InfoHint";
import { ArrowCounterClockwise, PencilSimple, Plus,
         Warning } from "@phosphor-icons/react";
import { useSearchParams } from "react-router-dom";
import SectionNav from "../components/SectionNav";
import { COUNT_TABS } from "../countTabs";
import CountWorksheet, { SheetRow } from "../components/CountWorksheet";
import CountProductEdit from "../components/CountProductEdit";
import { perPackOf } from "../packs";
import DateField from "../components/DateField";

interface Scope {
  category: string; bin: string; schedule: string; stale_days: number;
}
/** One batch on the shelf, with its date. A count is the only occasion
 *  anybody looks at every box, so it is when out-of-date stock is found. */
interface SheetBatch {
  batch: string; expires: string; left: number;
  standing: string; days: number | null;
}
/** A difference big enough to be worth walking back to the shelf for. */
interface Recount {
  product_id: number; product: string; bin: string;
  counted: number; expected: number; variance: number;
  at_stake: number; says: string;
}
interface Take {
  id: number; reference: string; status: string; scope: Scope;
  says: string;
  opened_at: string | null; closed_at: string | null;
  counted_lines: number; variance_units: number; variance_value: number;
  over_units: number; short_units: number;
  /** Found out of date while counting. Not a variance - the boxes are on the
   *  shelf and the system knows about them. A different job, for a different
   *  person, and the count is the only time anybody looks at every box. */
  expired_units: number;
  awaiting_recount: number;
}
interface Line {
  product_id: number; product: string; counted: number; expected: number;
  variance: number; value: number; note: string;
}
interface SheetLine {
  product_id: number; product: string; stock_code: string; bin: string;
  pack_size: string;
  /** Null unless somebody asked for it. Blind is the default: a counter who
   *  can see 40 printed beside the box writes 40. */
  expected: number | null;
  counted: number | null;
  variance: number | null;
  batches: SheetBatch[];
  expiry_warning: string;
}
interface Sheet {
  reference: string;
  scope: Scope;
  /** The scope in words, written by the service that owns the wording, so
   *  the screen and the top of the printed sheet cannot describe the same
   *  count differently. */
  says: string;
  blind: boolean;
  lines: SheetLine[];
  expected_lines: number;
  counted_lines: number;
  outstanding: number;
  expiring: number;
  unbinned: number;
  nothing: string;
}
interface Detail extends Take { lines: Line[] }
interface CountReply {
  product: string; counted: number; expected: number;
  variance: number; value: number;
  expired_units?: number;
  /** What the first pass said, where this was a recount. */
  first_counted?: number | null;
  /** Whether this difference is big enough to be worth walking back to the
   *  shelf for. Asked AT THE SHELF, because whoever is standing there with
   *  the box in their hand is the cheapest person in the building to ask,
   *  and by the time a manager reads the variance report they have gone
   *  home. */
  recount?: boolean;
  /** The fuller sentence, carrying the recount advice and the expiry
   *  figure. `message` is the older, shorter wording and stays so a server
   *  that has not been restarted still says something true. */
  says?: string;
  message: string;
}


/** What is still to count, grouped by the shelf it is on.
 *
 *  A stock take is walked, not searched. The screen gave a search box and a
 *  running total, which answers "have I counted this one" and never answers
 *  the question somebody standing in an aisle actually has, which is "what is
 *  left on this shelf, and which shelf do I do next".
 *
 *  Nothing here reveals a quantity. The count is blind and the sheet carries
 *  what the system expects, so only the product, its pack and its bin are
 *  read off it: handing the counter the answer while they are holding the box
 *  is the one thing this page must never do.
 */
const NO_SHELF = "No shelf recorded";

function shelvesLeft(sheet: Sheet | null): { bin: string; lines: SheetLine[] }[] {
  if (!sheet) return [];
  const byBin = new Map<string, SheetLine[]>();
  for (const line of sheet.lines) {
    if (line.counted !== null) continue;
    const where = line.bin || NO_SHELF;
    const rows = byBin.get(where);
    if (rows) rows.push(line); else byBin.set(where, [line]);
  }
  // Fullest shelf first: it is the one that decides how long this takes, and
  // the lines with no shelf go last because they need finding rather than
  // walking to.
  return [...byBin.entries()]
    .map(([bin, lines]) => ({ bin, lines }))
    .sort((a, b) => (a.bin === NO_SHELF ? 1
      : b.bin === NO_SHELF ? -1 : b.lines.length - a.lines.length));
}

export default function StockTake() {
  const toast = useToast();
  /** Counts already closed. Null while loading, so the panel can hold its
   *  shape rather than flashing an empty state at somebody. */
  const [past, setPast] = useState<PastTake[] | null>(null);
  useEffect(() => {
    api.get<{ items: PastTake[] }>("/api/stock-takes?page=1&per_page=25")
      .then((r) => setPast(r.items))
      .catch((e) => toast.error(errorText(e, "The count history could not be read.")));
  }, []);
  useScanFeed("Stock count", (code) => void fromPhone(code));
  const confirm = useConfirm();
  const { guarded, prompt } = useStepUp();

  const [take, setTake] = useState<Take | null>(null);
  const [detail, setDetail] = useState<Detail | null>(null);
  /** What this count is supposed to cover, and how much of it is done.
   *
   *  The scope fields have been on the record since it was written and were
   *  used for nothing, so a count of one line out of a thousand closed and
   *  posted as if the aisle had been checked. */
  const [sheet, setSheet] = useState<Sheet | null>(null);
  /** Which shelf is open in the walk. One at a time: a list of every
   *  uncounted line in the shop is the thing this replaced. */
  const [walking, setWalking] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");

  /** The shelves with something still on them, fullest first. */
  const shelves = shelvesLeft(sheet);

  // ---- planning a count -------------------------------------------------
  //
  // FOUR DIMENSIONS, NOT TWO. The department and the shelf were here; the
  // schedule and "how long since" were not, and they are the two that decide
  // whether a pharmacy keeps counting at all. A controlled cabinet is a
  // weekly exercise where the front shop is quarterly, and a count scoped to
  // "nothing counted in ninety days" always points at the shelf that has
  // been ignored longest rather than the one nearest the door.
  //
  // READ OUT OF THE URL, so the coverage screen's "Count this" arrives with
  // the scope already filled in - and so a scope somebody has set up is a
  // link they can send to whoever is doing the counting.
  const [params, setParams] = useSearchParams();
  const [category, setCategory] = useState(params.get("category") || "");
  const [bin, setBin] = useState(params.get("bin") || "");
  const [schedule, setSchedule] = useState(params.get("schedule") || "");
  const [stale, setStale] = useState(params.get("stale_days") || "");
  /** How big the count would be, before anybody commits to it. A count
   *  opened over a scope nobody sized is a count abandoned at four o'clock. */
  const [planned, setPlanned] = useState<Sheet | null>(null);
  const [sizing, setSizing] = useState(false);
  /** The differences worth a second walk. */
  const [recounts, setRecounts] = useState<
    { threshold: number; rows: Recount[]; nothing: string } | null>(null);
  /* THE SHOP'S OWN SHELVES AND DEPARTMENTS, RATHER THAN TWO EMPTY BOXES.
     Scope was two free-text fields reading "e.g. medicine" and "e.g. A3", so
     starting a count began by remembering what this pharmacy calls its
     departments and how its shelf labels are spelled. Get either wrong and the
     count opens over nothing and says so only once somebody has walked to the
     shelf. Both are on file; both are offered. */
  const [bins, setBins] = useState<{ bin: string; lines: number }[]>([]);
  const [departments, setDepartments] = useState<{ id: number; name: string }[]>([]);
  const [scopeUnknown, setScopeUnknown] = useState(false);
  useEffect(() => {
    api.get<{ bins: { bin: string; lines: number }[] }>("/api/stock/bins")
      .then((r) => setBins(Array.isArray(r?.bins)
        ? r.bins.filter((b) => b.bin) : []))
      // An empty picker reads as "this shop has no shelves", and the option
      // left standing is "Every shelf". So a failed read turned a count of one
      // shelf into a count of the whole shop, which is the difference between
      // a quiet afternoon and closing the doors.
      .catch(() => { setBins([]); setScopeUnknown(true); });
    // `/api/stock-categories` answers `{items, untagged}`, not a bare list.
    // This read the response as an array because that is what it was typed
    // as, and a type annotation on `api.get` is an assertion rather than a
    // check: TypeScript believed it, the compiler passed, and the page threw
    // "map is not a function" the moment anybody opened it without a count
    // already running.
    //
    // `Array.isArray` on both, because the crash was not the wrong key so
    // much as trusting a shape nobody verified. A picker with nothing in it
    // is a screen somebody can still work; a white page is not.
    api.get<{ items: { id: number; name: string }[] }>("/api/stock-categories")
      .then((r) => setDepartments(Array.isArray(r?.items) ? r.items : []))
      .catch(() => { setDepartments([]); setScopeUnknown(true); });
  }, []);

  // counting
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<Product[]>([]);
  const [searchFailed, setSearchFailed] = useState(false);
  const [answered, setAnswered] = useState("");
  const [picked, setPicked] = useState<Product | null>(null);
  const [counted, setCounted] = useState("");
  /* Whole packs, beside the loose units above. Separate fields rather than a
     switch between them: a shelf is three boxes AND seven loose, and asking
     for one figure asks for arithmetic at the top of a ladder. */
  const [packs, setPacks] = useState("");
  /* THE BOXES, where somebody counts them that way. Optional throughout - a
     bin of twelve identical packets does not need breaking down, and a count
     that demanded it would not get done. */
  const [batches, setBatches] = useState<{
    batch_id: number | null; batch_number: string;
    expiry_date: string; counted: string;
    /** What the system believes about this box. Display only - never sent,
     *  because the count is what the shelf says and not what we told it. */
    on_system?: number | null; standing?: string;
  }[]>([]);
  /* Bumped whenever a line is recorded, so the worksheet follows the work
     rather than waiting to be refreshed by hand. */
  const [sheetKey, setSheetKey] = useState(0);

  /** THE BOXES THE SYSTEM THINKS ARE THERE, AS ROWS YOU COUNT INTO.
   *
   *  This screen knew every batch, its expiry and what it believed was left,
   *  and it PRINTED them - a read-only list above a set of empty fields in
   *  which you typed the same batch numbers again. "I'm not seeing anywhere
   *  to put expiry dates" was the report, and it was fair twice over: the
   *  fields only appeared after pressing "Add a box", and even then they
   *  asked you to copy what was already on the screen.
   *
   *  The point of a count is to tell the system what is actually on the
   *  shelf. So it now opens with one row per box it believes in, each
   *  carrying its own batch number and expiry already, and one empty space
   *  to write what you found. Anything it does not know about is added
   *  underneath and says so.
   *
   *  Seeded on the product, not on every change of the sheet, so a line
   *  being recorded elsewhere cannot wipe what somebody is halfway through
   *  typing.
   */
  useEffect(() => {
    if (!picked) { setBatches([]); return; }
    const line = sheet?.lines.find((l) => l.product_id === picked.id);
    setBatches((line?.batches ?? []).map((b) => ({
      batch_id: null,
      batch_number: b.batch || "",
      // Already ISO off the server - see `shelf_batches` - so it drops
      // straight into a date field without being parsed back out of words.
      expiry_date: b.expires || "",
      counted: "",
      on_system: b.left,
      standing: b.standing,
    })));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [picked?.id]);
  /* The product being corrected from a worksheet row, if any. A count is the
     one occasion anybody holds every box, so a wrong cost or a missing shelf
     is cheapest to fix here rather than on another screen. */
  const [pricing, setPricing] = useState<SheetRow | null>(null);
  const [note, setNote] = useState("");
  /** How many of the units counted were out of date.
   *
   *  A stock take is the only occasion anybody looks at every box on a
   *  shelf, so it is when expired stock is found - and a count that comes
   *  back as one number throws that away. INSIDE the counted figure, never
   *  beside it: the boxes are physically on the shelf and the count has to
   *  agree with the shelf. */
  const [expired, setExpired] = useState("");
  const [lastCount, setLastCount] = useState<CountReply | null>(null);
  const countBox = useRef<HTMLInputElement>(null);

  /** ARRIVING WITH A PRODUCT ALREADY IN MIND.
   *
   *  Reconciliation names a stock take as the thing that settles a
   *  disagreement and could not open one: somebody read "Methylphenidate,
   *  own count 0, 518 in the batches", came here, and typed the name in
   *  again from memory. `?product=` picks it on arrival, exactly as a
   *  scanned pack does, so the line that raised the question is the line
   *  being counted.
   *
   *  Silent when the id is nonsense or the product has since gone: the
   *  screen still works, it just opens without a pick. An error toast for a
   *  stale link would be shouting about the one thing that does not matter.
   */
  useEffect(() => {
    const wanted = Number(new URLSearchParams(window.location.search).get("product"));
    if (!wanted) return;
    let live = true;
    api.get<{ product: Product }>(`/api/products/${wanted}`)
      .then((r) => {
        if (!live || !r.product) return;
        setPicked(r.product);
        setLastCount(null);
        window.setTimeout(() => countBox.current?.focus(), 0);
      })
      // Deliberately silent: a link carrying a product that has since been
      // retired, or a number somebody typed into the address bar, leaves the
      // count screen open with nothing picked — which is exactly what it looks
      // like when you arrive here without a link, and the search box below is
      // right there. A toast about a stale bookmark would be shouting about
      // the one thing on this screen that does not matter.
      .catch(() => {});
    return () => { live = false; };
  }, []);

  /** A pack scanned on a phone at the shelf.
   *
   *  Picks the product straight away and puts the cursor in the count box, so
   *  the whole interaction is: point the phone, type what is on the shelf,
   *  press record. Nothing is typed twice and nothing is carried anywhere.
   */
  async function fromPhone(code: string) {
    try {
      const r = await api.post<{ found: boolean; product: Product | null }>(
        "/api/scan", { code, context: "stock" });
      if (!r.found || !r.product) {
        toast.error("That pack is not one this pharmacy stocks.");
        return;
      }
      setPicked(r.product);
      setLastCount(null);
      window.setTimeout(() => countBox.current?.focus(), 0);
    } catch (e) {
      toast.error(errorText(e, "That pack could not be read."));
    }
  }

  /** The scope as query parameters, used for the sizing read and for the
   *  sheet download, so the paper and the figure on screen cannot be about
   *  different scopes. */
  function scopeQuery(extra?: Record<string, string>) {
    const q = new URLSearchParams();
    if (category.trim()) q.set("category", category.trim());
    if (bin.trim()) q.set("bin", bin.trim());
    if (schedule.trim()) q.set("schedule", schedule.trim());
    if (stale.trim()) q.set("stale_days", stale.trim());
    for (const [k, v] of Object.entries(extra || {})) q.set(k, v);
    return q;
  }

  /* HOW MANY LINES THIS WOULD BE, AS THE SCOPE IS BUILT.
     "Open a stock take" used to be a leap: the scope said nothing about how
     long the job was, so a count opened over the whole shop on a Tuesday
     afternoon and was abandoned at four. Asked without a count open, which is
     the whole point of the scoped sheet endpoint. */
  useEffect(() => {
    if (take) return;
    setSizing(true);
    const q = scopeQuery();
    // `with_batches` is left on: the expiring figure below is the second
    // reason to look at this card, and it is read off the same answer.
    api.get<Sheet>(`/api/stock-takes/sheet?${q.toString()}`)
      .then(setPlanned)
      .catch(() => setPlanned(null))
      .finally(() => setSizing(false));
  }, [category, bin, schedule, stale, take]);

  /* THE SCOPE STAYS IN THE URL. A count somebody is about to open is a thing
     they may want to hand to the person who will actually walk it. */
  useEffect(() => {
    if (take) return;
    const q = scopeQuery();
    setParams(q, { replace: true });
  }, [category, bin, schedule, stale, take]);

  const load = useCallback(() => {
    setSheet(null);
    api.get<Take | null>("/api/stock-takes/open")
      .then((open) => {
        setTake(open);
        if (open) {
          api.get<Detail>(`/api/stock-takes/${open.id}`).then(setDetail).catch(() => undefined);
          // What the count is supposed to cover, so the screen can say how
          // much is left rather than only what has been done.
          api.get<Sheet>(`/api/stock-takes/${open.id}/sheet`)
            .then(setSheet).catch(() => undefined);
          // The differences worth walking back to the shelf for. Asked here
          // rather than computed on screen, because the threshold that
          // decides is a setting and the screen must not hold a second
          // opinion about it.
          api.get<{ threshold: number; rows: Recount[]; nothing: string }>(
            `/api/stock-takes/${open.id}/recounts`)
            .then(setRecounts).catch(() => undefined);
        } else {
          setDetail(null);
        }
      })
      .catch((e) => toast.error(errorText(e, "The stock take could not be loaded.")))
      .finally(() => setLoading(false));
  }, [toast]);

  useEffect(load, [load]);

  useEffect(() => {
    if (query.trim().length < 2) {
      setResults([]); setSearchFailed(false); setAnswered("");
      return;
    }
    api.get<Product[]>(`/api/products?q=${encodeURIComponent(query)}&limit=8`)
      // `answered` is the query these results are an answer to, so the line
      // below the box never says "nothing matches" about a search still in
      // flight. There is no debounce here; every keystroke asks again.
      .then((r) => { setResults(r); setSearchFailed(false); setAnswered(query); })
      // Somebody is standing at a shelf holding the box. A blank list told them
      // the catalogue does not have it, and the next thing they do is walk away
      // from a line that needed counting.
      .catch(() => { setResults([]); setSearchFailed(true); });
  }, [query]);

  async function open() {
    setBusy("open");
    try {
      const made = await api.post<Take & { message: string }>(
        "/api/stock-takes", {
          scope_category: category.trim(), scope_bin: bin.trim(),
          scope_schedule: schedule.trim(),
          scope_stale_days: Number(stale.trim() || 0) || 0,
        });
      toast.ok(made.message);
      setCategory(""); setBin(""); setSchedule(""); setStale("");
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /* PACKS AND LOOSE, SUMMED HERE, because that is what a shelf looks like.
   * A bay holding three full boxes of thirty and seven loose tablets is
   * neither "3" nor "97" to the person looking at it, and a count that makes
   * them multiply is a count with an arithmetic mistake in it. Units remain
   * the figure the variance is posted from - a pack is a way of counting,
   * not a second kind of stock. */
  /* `perPackOf` reads `units_per_pack`, an integer. `pack_size` is a
     VARCHAR label off the supplier's catalogue - "21s", "1000s" - so
     Number() on it is NaN and the packs field would silently never appear.
     The whole product already has one reader for this; use it. */
  const perPack = perPackOf(picked);
  const countedUnits = (perPack > 1 ? (Number(packs.trim() || 0) || 0) * perPack
                        : 0) + (Number(counted.trim() || 0) || 0);
  const saidSomething = counted.trim() !== "" || packs.trim() !== "";

  async function recordCount(e: React.FormEvent) {
    e.preventDefault();
    if (!take || !picked) return;
    const n = countedUnits;
    // TWO EMPTY BOXES IS NOT A COUNT OF NOUGHT. It is nobody having typed
    // yet, and recording it as nought would write a shelf to zero and post
    // the whole of it as a loss.
    if (!saidSomething || !Number.isInteger(n) || n < 0) {
      toast.error("Enter how many are on the shelf, as whole packs, loose "
                  + "units, or both.");
      return;
    }
    const boxes = batches
      .filter((b) => b.batch_number.trim() !== "" || b.counted.trim() !== "")
      .map((b) => ({
        batch_id: b.batch_id,
        batch_number: b.batch_number.trim(),
        expiry_date: b.expiry_date || null,
        counted: Number(b.counted.trim() || 0) || 0,
      }));
    setBusy("count");
    try {
      const reply = await api.post<CountReply>(
        `/api/stock-takes/${take.id}/count`, {
          product_id: picked.id, counted: n,
          expired_units: Number(expired.trim() || 0) || 0,
          note: note.trim(),
          // Only where somebody actually broke it down. A bin of twelve
          // identical packets does not need a batch table, and sending an
          // empty list would wipe batches recorded on an earlier walk.
          ...(boxes.length ? { batches: boxes } : {}),
        });
      // Shown, not toasted away: the variance for the line just counted is the
      // only moment the counter learns what the system believed, and it is worth
      // reading before moving to the next shelf.
      setLastCount(reply);
      setPicked(null); setCounted(""); setNote(""); setExpired("");
      setPacks(""); setBatches([]);
      setQuery("");
      setSheetKey((n) => n + 1);
      load();
    } catch (err) {
      toast.error(errorText(err));
    } finally {
      setBusy("");
    }
  }

  async function close() {
    if (!take) return;
    const ok = await confirm({
      title: `Close ${take.reference}?`,
      body: `This posts every variance as a stock movement: ${take.over_units} unit(s) `
          + `over and ${take.short_units} short, ${money(Math.abs(take.variance_value))} `
          + `in all. Stock on hand changes to what was counted, and it cannot be undone.`,
      confirmLabel: "Close and adjust stock",
      destructive: true,
    });
    if (!ok) return;
    setBusy("close");
    try {
      // A count that has not covered its own scope is refused, and the
      // refusal names what is left. Offering to post it anyway is a separate
      // decision the person has to make out loud, because an uncounted line
      // keeps its old figure while the paperwork says the shelf was checked.
      let asPartial = false;
      const left = sheet ? sheet.outstanding : 0;
      if (left > 0) {
        // The house dialog, not the browser's. A native confirm freezes the
        // whole application until somebody clicks OK and cannot name the
        // action or park focus on Cancel, which is the wrong default when
        // the answer posts an incomplete count.
        asPartial = await confirm({
          title: "Post an incomplete count?",
          body: <>
            {left} line{left === 1 ? " has" : "s have"} not been counted yet.
            {" "}The lines you did not count keep their present figures, and
            {" "}this count is recorded as incomplete so the next person knows
            {" "}what it covered. Shut this to carry on counting.
          </>,
          // "Keep counting" used to be the second button here, and it is the
          // one place in the product where leaving the dialog meant something
          // worth naming. Shutting it still means exactly that — the count is
          // untouched and the screen it returns to is the count — so the
          // sentence says so instead of a button label.
          confirmLabel: "Post what was counted",
          destructive: true,
        });
        if (!asPartial) return;
      }

      /* THE BIG DIFFERENCES, AND THE WAY ROUND THE HOLD.
         A difference worth more than the threshold has been counted once,
         and counting again catches almost every data-entry error there is.
         But a pharmacy that has already walked back twice and knows the
         difference is real must not be sent round the building for a third
         opinion - a wall somebody cannot get past is a wall they go round,
         which here means abandoning the count and adjusting the stock by
         hand with no record of anything at all. So it is asked, and the
         answer is written into the take's own notes either way. */
      let overrule = false;
      const waiting = recounts?.rows.length ?? 0;
      if (waiting > 0) {
        overrule = await confirm({
          title: "Post without counting these again?",
          body: <>
            {waiting} difference{waiting === 1 ? "" : "s"} on this count
            {" "}{waiting === 1 ? "is" : "are"} worth more than
            {" "}{money(recounts!.threshold)} each and{" "}
            {waiting === 1 ? "has" : "have"} only been counted once. Posting
            them moves real stock, and a figure typed twice looks exactly like
            shrinkage on the report afterwards. Shut this to go and count
            them - the count is untouched, and the lines are listed below with
            the shelf they are on.
          </>,
          confirmLabel: "I have checked, post them",
          destructive: true,
        });
        if (!overrule) return;
      }

      const query = [asPartial ? "partial=true" : "",
                     overrule ? "recounts=ignore" : ""]
        .filter(Boolean).join("&");
      const res = await guarded(
        "stocktake.close",
        (token) => api.post<{ message: string }>(
          `/api/stock-takes/${take.id}/close${query ? "?" + query : ""}`,
          {}, token),
        take.reference,
      );
      if (res === CANCELLED) return;
      toast.ok(res.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /** Throw away a count nobody has worked on.
   *
   *  NOT ABANDON, AND THE DIFFERENCE IS WHETHER THERE IS AN AFTERNOON TO KEEP.
   *
   *  Abandoning keeps the row, because somebody counted on it and that is a
   *  record. A count opened by a misfire holds nothing, and keeping it files
   *  a record of a button press. Seven of those were open at this pharmacy -
   *  all opened over the wrong shop by the branch fault, none of them
   *  touched - and a list of counts nobody meant to open is something you
   *  have to read past to find the real one.
   *
   *  Only offered while nothing is counted. The server refuses it anyway and
   *  names `abandon` instead, but a button that is going to be refused is a
   *  button that should not be there.
   */
  async function discard() {
    if (!take) return;
    const ok = await confirm({
      title: `Throw away ${take.reference}?`,
      body: "Nothing has been counted on it, so there is nothing to keep. "
          + "The count is removed outright rather than filed as abandoned, "
          + "and no stock is adjusted.",
      confirmLabel: "Throw it away",
      destructive: true,
    });
    if (!ok) return;
    setBusy("discard");
    try {
      const said = await api.delete<{ message: string }>(
        `/api/stock-takes/${take.id}`);
      toast.ok(said.message);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  async function abandon() {
    if (!take) return;
    const ok = await confirm({
      title: `Abandon ${take.reference}?`,
      body: `The ${take.counted_lines} line(s) already counted are discarded and no `
          + `stock is adjusted. Use this when a count has gone wrong, not to avoid `
          + `a variance.`,
      confirmLabel: "Abandon the count",
      destructive: true,
    });
    if (!ok) return;
    setBusy("abandon");
    try {
      await api.post(`/api/stock-takes/${take.id}/abandon`, {});
      toast.ok(`${take.reference} abandoned. Nothing was adjusted.`);
      load();
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy("");
    }
  }

  /* THE SCREEN IS NOT REPLACED WHILE IT LOADS.
   *
   * There was a branch here that returned one card holding a five column grey
   * table, so the page title, the sentence under it, the count sheet button,
   * the "Start a count" heading and its paragraph, and the Department and
   * Shelf field labels were all absent on arrival and appeared together. None
   * of them is fetched. Everything below reads through `take?`, so the frame
   * is drawn at once and only the count pulses.
   */

  return (
    <>
      {prompt}
      <PageHead
        title="Stock Take"
        hint="Count what is on the shelf. Nothing is adjusted until the count is closed"
        /* How far the count has got, not what it is called. The reference is
           on the card below with the rest of the count's own facts; a chip
           beside the title that reads ST260800003 answers a question nobody
           standing on a ladder is asking. The chip is drawn from the first
           frame and only the figure in it waits, because one that arrives
           late shoves the title sideways; and once the answer is in, "no
           count open" is an answer rather than a blank. */
        count={<Figure ready={!loading} w="12ch">
          {!loading && (take ? `${take.counted_lines} counted` : "No count open")}
        </Figure>}
        /* THE COUNT SHEET, BECAUSE SOMEBODY IS UP A LADDER.
           Every pharmacy that has ever done a stock take has counted it on
           paper first, and this screen offered no way to get one. The sheet
           carries the bin, the medicine and an empty column to write the real
           number in, with what the system believes last so a manager can fold
           it out of sight and not influence the count. */
        /* THE COUNT SHEET, AND IT IS NOW THE SHEET FOR THIS COUNT.
           Somebody is up a ladder with a pen, so whatever is on this screen
           the count happens on paper - which makes the sheet the feature
           rather than a convenience beside it. It was built from the product
           table instead of from the count, and every consequence followed
           from that: it covered the whole catalogue however narrow the scope,
           listed it alphabetically when a shelf is not alphabetical, read the
           group's quantity rather than this shop's, and printed that quantity
           beside the blank box. It now carries the open count's own scope, or
           the scope being built below when nothing is open. */
        take={<>
          <ExportButton dataset="count-sheet" label="Count sheet"
                        params={take
                          ? { take_id: String(take.id) }
                          : Object.fromEntries(scopeQuery())} />
          {/* THE TWO SHEETS A COUNT LEAVES BEHIND, and only once there is a
              count to leave them. The variance report is what a manager
              signs; the batch trail is what answers "where did that expiry
              come from" six weeks later. */}
          {take && (
            <ExportButton dataset="count-variance" label="Variance report"
                          params={{ take_id: String(take.id) }} />
          )}
          {take && (
            <ExportButton dataset="count-batches" label="Batch trail"
                          params={{ take_id: String(take.id) }} />
          )}
        </>}
      />
      <SectionNav tabs={COUNT_TABS} end="/stock-take" />

      {/* THREE STATES, AND "WE HAVE NOT LOOKED YET" IS ONE OF THEM.
          Before this, `!take` meant "no count is open" and was also what a
          page that had not asked yet looked like, so for a moment the screen
          offered to start a count that was already running.

          The wait now draws the count's own frame rather than one grey table:
          "Still to count", "Count a product", "Counted so far" and every stat
          label under them are written here and were being withheld until the
          server said whether a count was open, then appearing all at once. The
          offer to start one stays behind the answer, because it is the
          sentence that asserts an absence. */}
      {!loading && !take ? (
        <div className="card">
          <h3>Plan a count
            <InfoHint>
              Narrow it on any of these four, or none of them for the whole
              shop. The schedule is here because the controlled cabinet is
              counted on its own cycle - the register has to tie to the shelf,
              and that is a weekly job where the front shop is quarterly. "Not
              counted for" is cycle counting, and it is the only kind a busy
              pharmacy keeps up: it always points at the shelf that has been
              ignored longest instead of the one nearest the door.
            </InfoHint>
          </h3>
          <div className="form-row">
            <div className="field">
              <label>Department</label>
              <Select value={category} onChange={setCategory}
                options={[{ value: "", label: "Every department" },
                          ...departments.map((d) => ({
                            value: d.name, label: d.name }))]} />
            </div>
            <div className="field">
              <label>Shelf</label>
              {/* Each shelf says how many lines are on it, because that is the
                  question somebody is actually answering: not "which shelf"
                  but "how long is this going to take". */}
              <Select value={bin} onChange={setBin}
                options={[{ value: "", label: "Every shelf" },
                          ...bins.map((b) => ({
                            value: b.bin,
                            label: `${b.bin}. ${b.lines} line${b.lines === 1 ? "" : "s"}`,
                          }))]} />
            </div>
          </div>
          <div className="form-row">
            <div className="field">
              <label>Schedule</label>
              <Select value={schedule} onChange={setSchedule}
                options={[
                  { value: "", label: "Every schedule" },
                  { value: "controlled",
                    label: "The controlled cabinet only" },
                  { value: "0", label: "Unscheduled lines only" },
                ]} />
            </div>
            <div className="field">
              <label>Not counted for</label>
              <Select value={stale} onChange={setStale}
                options={[
                  { value: "", label: "However recently it was counted" },
                  { value: "30", label: "Over a month" },
                  { value: "90", label: "Over three months" },
                  { value: "180", label: "Over six months" },
                  { value: "365", label: "Over a year" },
                ]} />
            </div>
          </div>

          {/* HOW BIG THIS IS, BEFORE ANYBODY COMMITS TO IT.
              Opening a count used to be a leap: the scope said nothing about
              the size of the job, so one opened over the whole shop on a
              Tuesday afternoon and was abandoned at four. */}
          <p className="muted">
            <Figure ready={!sizing} w="6ch">
              {!sizing && (planned ? planned.expected_lines : "no")}
            </Figure>
            {" "}line{planned?.expected_lines === 1 ? "" : "s"} to walk:{" "}
            <Figure ready={!sizing} w="28ch">
              {!sizing && (planned?.says || "nothing matches that scope")}
            </Figure>
          </p>

          {/* THE BOXES WITH DATES ON THEM. A count is the only occasion
              anybody looks at every box on a shelf, so it is when out-of-date
              stock is found - said here so the counter knows to look before
              they set off, not discovered on the report afterwards. */}
          {planned && planned.expiring > 0 && (
            <p data-said className="hint is-warn">
              <b>{planned.expiring}</b> line{planned.expiring === 1 ? "" : "s"}
              {" "}in this scope {planned.expiring === 1 ? "has" : "have"} a
              batch that is out of date or close to it. The sheet names them,
              and the count box takes how many of what you count are expired -
              nothing is written off by counting them, because the boxes are
              physically on the shelf and taking them off it is a separate
              decision.
            </p>
          )}
          {planned && planned.unbinned > 0 && (
            <p data-said className="hint">
              <b>{planned.unbinned}</b> of these have no shelf recorded, so
              they cannot be walked to in order and land in a heap at the end
              of the sheet. Setting a bin location on them turns that pile into
              a round.
            </p>
          )}
          {planned?.nothing && (
            <p data-said className="hint is-warn">{planned.nothing}</p>
          )}
          {scopeUnknown && (
            <p data-said className="hint is-warn">
              The departments and shelves could not be read, so both boxes are
              empty for a reason that has nothing to do with this shop. Opening
              now counts everything. Reload the page to narrow it.
            </p>
          )}
          <div className="cu-actions">
            {/* THE SHEET COMES FIRST, AND BEFORE THE COUNT IS OPEN.
                This is the order the job actually happens in: print it, walk
                the shelf, then type it in. Being made to open a session in
                order to get a piece of paper is the kind of thing that makes
                people count from memory. */}
            <ExportButton dataset="count-sheet" label="Print the sheet"
                          className="btn secondary"
                          params={Object.fromEntries(scopeQuery())} />
            <button className="btn primary" disabled={busy === "open"}
                    onClick={open}>
              {busy === "open" ? "Opening…" : "Open a stock take"}
            </button>
          </div>
        </div>
      ) : (
        <>
          <div className="card">
            {/* The reference and the scope are the count's own facts and are
                left ghosted rather than guessed at: this card is named by
                whatever the server opened. */}
            <div className="cu-head">
              <h3 style={{ margin: 0 }}>
                <Figure ready={!!take} w="12ch">{take?.reference}</Figure>
              </h3>
              {take && <span className="badge ok">{sentence(take.status)}</span>}
            </div>
            <p className="muted">
              Opened{" "}
              <Figure ready={!!take} w="16ch">
                {take && (take.opened_at ? fmtDateTime(take.opened_at) : "No date")}
              </Figure>
              <Figure ready={!!take} w="20ch">
                {take && (take.scope.category || take.scope.bin
                  ? ` · counting ${[take.scope.category, take.scope.bin].filter(Boolean).join(" / ")}`
                  : " · counting everything")}
              </Figure>
            </p>

            {/* HOW FAR THROUGH THIS IS, AS A SHAPE.
                Two numbers beside each other are a sum somebody does in their
                head every time they look. A count of eleven hundred lines is
                walked over an afternoon and the question at every pause is the
                same one: how much of this is left. */}
            {sheet && sheet.expected_lines > 0 && (
              <div className="st-progress"
                   role="progressbar" aria-valuemin={0}
                   aria-valuemax={sheet.expected_lines}
                   aria-valuenow={sheet.counted_lines}
                   aria-label={`${sheet.counted_lines} of ${sheet.expected_lines} lines counted`}>
                <div className="st-progress-done" style={{
                  width: `${Math.round(
                    (sheet.counted_lines / sheet.expected_lines) * 100)}%` }} />
              </div>
            )}

            <div className="stat-row">
              <div className="stat">
                <span className="stat-label">Lines counted</span>
                <span className="stat-value">
                  <Figure ready={!!take} w="3ch">{take?.counted_lines}</Figure>
                  {/* Out of how many. A count that shows only what has been
                      done cannot tell anybody it is unfinished, which is how
                      one line out of a thousand used to close and post. */}
                  {sheet && <span className="muted"> of {sheet.expected_lines}</span>}
                </span>
              </div>
              {/* The tile stands whatever the answer, so the row does not
                  reflow when it lands, and the alarm colour waits for a
                  figure somebody has actually read. */}
              <div className="stat">
                <span className="stat-label">Still to count</span>
                <span className={`stat-value${
                  sheet && sheet.outstanding > 0 ? " tone-danger" : ""}`}>
                  <Figure ready={!!sheet} w="3ch">
                    {sheet && (sheet.outstanding || "none")}
                  </Figure>
                </span>
              </div>
              {/* Over and short separately, never netted. A count 40 over and 40
                  short is not a clean count, it is two errors. */}
              <div className="stat">
                <span className="stat-label">Units over</span>
                <span className="stat-value">
                  <Figure ready={!!take} w="3ch">{take?.over_units}</Figure>
                </span>
              </div>
              <div className="stat">
                <span className="stat-label">Units short</span>
                <span className="stat-value">
                  <Figure ready={!!take} w="3ch">{take?.short_units}</Figure>
                </span>
              </div>
              <div className="stat">
                <span className="stat-label">Value at cost</span>
                <span className="stat-value">
                  <Figure ready={!!take} w="9ch">
                    {take && money(take.variance_value)}
                  </Figure>
                </span>
              </div>
              {/* FOUND OUT OF DATE, which is not a variance and is reported
                  apart from one. The system knows about these boxes and they
                  are on the shelf; what is wrong with them is their date.
                  Netting them into the variance would say the shelf was
                  short when it is not. */}
              <div className="stat">
                <span className="stat-label">Found out of date</span>
                <span className={`stat-value${
                  take?.expired_units ? " tone-warn" : ""}`}>
                  <Figure ready={!!take} w="3ch">
                    {take && (take.expired_units || "none")}
                  </Figure>
                </span>
              </div>
            </div>

            <div className="cu-actions">
              {/* NOTHING COUNTED, SO NOTHING TO ABANDON. One or the other is
                  offered, never both: they read as alternatives and they are
                  not - one keeps the record and one removes it, and which is
                  right is decided by whether anybody walked the shelves, not
                  by the person in a hurry to clear the screen. */}
              {take && !take.counted_lines ? (
                <button className="btn ghost small"
                        disabled={busy === "discard"} onClick={discard}>
                  {busy === "discard" ? "Throwing it away…" : "Throw it away"}
                </button>
              ) : (
                <button className="btn ghost small"
                        disabled={!take || busy === "abandon"} onClick={abandon}>
                  {busy === "abandon" ? "Abandoning…" : "Abandon"}
                </button>
              )}
              <button className="btn primary"
                      disabled={!take || busy === "close"} onClick={close}>
                {busy === "close" ? "Closing…" : "Close and adjust stock"}
              </button>
            </div>
          </div>

          {/* COUNT THE BIG ONES AGAIN BEFORE ANY OF THEM POST.
              This was the missing control. A variance went from one person's
              single count straight to a posted stock movement behind a
              password - so a mistyped 400 for 40 moved the shelf by 360 units
              and the only evidence of a decision was a step-up somebody had
              already given. Counting again costs one walk and catches almost
              every data-entry error there is.

              The card is absent when there is nothing in it rather than
              present and empty: a count with no large differences is the
              normal case, and an empty card on every screen is furniture. */}
          {recounts && recounts.rows.length > 0 && (
            <div className="card">
              <div className="card-head">
                <div>
                  <h3>
                    <ArrowCounterClockwise size={16} weight="bold" />
                    {" "}Count these again
                  </h3>
                  <span className="muted small">
                    {recounts.rows.length} difference
                    {recounts.rows.length === 1 ? "" : "s"} worth more than
                    {" "}{money(recounts.threshold)} each, counted once.
                  </span>
                </div>
              </div>
              <p className="alert warn">
                <Warning size={16} weight="fill" />
                <span>
                  Almost every difference this size is a box behind another
                  box or a figure typed twice. Walking back costs one trip;
                  posting it wrong moves real stock and looks exactly like
                  shrinkage on the report afterwards. Closing is held until
                  these are counted again, and can be overruled if you have
                  already checked.
                </span>
              </p>
              <div className="dt-scroll">
                <table className="dt">
                  <thead>
                    <tr>
                      <Th>Product</Th><Th>Shelf</Th>
                      <Th className="num">Counted</Th>
                      <Th className="num">System</Th>
                      <Th className="num">At cost</Th>
                      <th className="actions" />
                    </tr>
                  </thead>
                  <tbody>
                    {recounts.rows.map((r) => (
                      <tr key={r.product_id} className="is-off">
                        <td><b className="tone-medicine">{r.product}</b></td>
                        <td>{r.bin || <span className="muted">
                          no shelf recorded</span>}</td>
                        <td className="num">{r.counted}</td>
                        <td className="num">{r.expected}</td>
                        <td className="num cu-diff">{money(r.at_stake)}</td>
                        <td className="actions">
                          <button className="btn small" onClick={() => {
                            /* Straight into the count box with the product
                               already chosen. Making somebody search for a
                               line this table has just named is work the
                               screen can do. */
                            setPicked({
                              id: r.product_id, name: r.product,
                              bin_location: r.bin,
                            } as unknown as Product);
                            setLastCount(null); setCounted("");
                            setNote(""); setExpired("");
                            setTimeout(() => countBox.current?.focus(), 0);
                          }}>Count again</button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* WHAT IS LEFT, AND WHERE IT IS.
              The screen could say how many lines had been counted and could
              not say which ones were missing, so finishing a count meant
              remembering the shop. This is the walk: the fullest shelf first,
              every uncounted line on it, and a tap to start counting one.
              Nothing here shows a quantity, because the count is blind. */}
          {/* THE FINISH LINE, ABOVE THE WALKING ORDER.
              The shelf list below answers "which shelf next". This answers
              "how far am I, what disagreed, and where is that product" -
              which is the question that was unanswerable, and the reason
              four counts were opened here and abandoned. */}
          {pricing && (
            <CountProductEdit
              productId={pricing.product_id} name={pricing.name}
              takeId={take?.id ?? 0}
              counted={pricing.counted !== null}
              onClose={() => setPricing(null)}
              onSaved={() => setSheetKey((n) => n + 1)} />
          )}

          <div className="card">
            <div className="card-head">
              <h3>Still to count</h3>
              <span className="muted small">
                <Figure ready={!!sheet} w="3ch">{sheet?.outstanding}</Figure>
                {" "}line{sheet?.outstanding === 1 ? "" : "s"} across{" "}
                <Figure ready={!!sheet} w="9ch">
                  {sheet && (shelves.length === 1
                    ? "one shelf" : `${shelves.length} shelves`)}
                </Figure>
              </span>
            </div>
            {!sheet ? (
              // The walk itself: three shelf heads at the height the real ones
              // stand, so the card does not lift when the sheet lands.
              <div className="st-shelves" aria-busy="true">
                {[0, 1, 2].map((i) => (
                  <div key={i} className="st-shelf">
                    <div className="st-shelf-head">
                      <Block w="10ch" h={14} />
                      <Block w="8ch" h={11} />
                    </div>
                  </div>
                ))}
              </div>
            ) : shelves.length === 0 ? (
              <div className="empty">
                Every line this count covers has been counted.
              </div>
            ) : (
              <>
                {/* THE SHELVES ALONG, NOT DOWN.
                    Asked for from the counter: "it should be lined
                    horizontally, I can scroll to see the bins, and then if I
                    select a bin I can see at the bottom the medicine that has
                    not been counted yet."

                    It was a stack of accordions, so a shop with twenty
                    shelves pushed the box you actually type into a screen and
                    a half down the page - and expanding one pushed it further
                    still. A row of shelves is read the way a shop is walked:
                    left to right, one of them at a time, and the lines for
                    the one you are standing at underneath. */}
                <div className="st-shelf-strip" role="tablist"
                     aria-label="Shelves still to count">
                  {shelves.map((shelf) => (
                    <button key={shelf.bin} type="button" role="tab"
                            aria-selected={walking === shelf.bin}
                            className={`st-shelf-chip${
                              walking === shelf.bin ? " is-on" : ""}`}
                            onClick={() => setWalking(
                              walking === shelf.bin ? "" : shelf.bin)}>
                      <b>{shelf.bin}</b>
                      <span>{shelf.lines.length} to count</span>
                    </button>
                  ))}
                </div>
                {/* THE LINES FOR THE ONE YOU ARE AT, under the row rather
                    than inside it, so choosing a different shelf swaps the
                    list instead of moving everything below it. */}
                {walking && (() => {
                  const shelf = shelves.find((x) => x.bin === walking);
                  if (!shelf) return null;
                  return (
                    <div className="st-shelf-open">
                      {shelf.bin === NO_SHELF && (
                        <p className="muted small st-noshelf">
                          These are not on any shelf on record, so they cannot
                          be walked to. Counting them means finding them.
                          Setting a bin location on each one turns this pile
                          into a round somebody can do in order.
                        </p>
                      )}
                      <ul className="st-results st-shelf-lines">
                        {shelf.lines.map((line) => (
                          <li key={line.product_id}>
                            <button type="button" onClick={() => {
                              // Straight into the count box, with the product
                              // already chosen. Searching for a line the screen
                              // has just listed is work the screen can do.
                              setPicked({
                                id: line.product_id, name: line.product,
                                pack_size: line.pack_size,
                                bin_location: line.bin,
                              } as unknown as Product);
                              setLastCount(null); setCounted("");
                              setNote(""); setExpired("");
                              setTimeout(() => countBox.current?.focus(), 0);
                            }}>
                              <b>{line.product}</b>
                              <span className="muted">
                                {line.pack_size ? ` · ${line.pack_size}` : ""}
                                {line.stock_code ? ` · ${line.stock_code}` : ""}
                              </span>
                            </button>
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                })()}
              </>
            )}
          </div>

          <div className="card">
            <h3>Count a product
              <InfoHint>
                What the system expected appears once you have entered a
                count, not before.
              </InfoHint>
            </h3>
            {/* No quantities in these results, deliberately. */}

            {picked ? (
              <form onSubmit={recordCount}>
                <div className="st-picked">
                  <b>{picked.name}</b>
                  <span className="muted">
                    {picked.strength ? ` ${picked.strength}` : ""}
                    {picked.pack_size ? ` · ${picked.pack_size}` : ""}
                    {picked.bin_location ? ` · bin ${picked.bin_location}` : ""}
                  </span>
                  <button type="button" className="btn ghost small"
                    onClick={() => { setPicked(null); setCounted(""); }}><PencilSimple size={14} weight="bold" /> 
                    Change
                  </button>
                </div>
                {/* The boxes the system believes in used to be printed here,
                    read-only, above a set of empty fields asking for the same
                    batch numbers. They are the fields now - see the seeding
                    effect above - so this list would be the same facts twice,
                    and the second copy is the one somebody types from. */}
                {/* THREE FIELDS, ONE ROW, EQUAL WIDTHS.
                    `.form-row` is a two-up grid, so the note dropped onto a
                    second line at half the width of the pair above it and the
                    card read as two different layouts stacked. Asked for
                    directly: "the fields have to be perfect and symmetrical."

                    The unit words sit INSIDE their boxes rather than as
                    captions underneath. A caption under one field of three
                    is the thing that made this crooked, and a word inside
                    the box is still there while somebody is typing into it -
                    which a placeholder is not. */}
                <div className="st-count-row">
                  <div className="field">
                    <label>Counted on the shelf</label>
                    {/* PACKS AND LOOSE, in the order a shelf is read: the
                        boxes, then what is loose beside them. One box only
                        where a pack is one unit - on a bottle of syrup the
                        two are the same thing and a second field would be a
                        control that does nothing. */}
                    <div className="adj-two">
                      {perPack > 1 && (
                        <div className="st-suffixed">
                          <input type="number" min={0} step={1} autoFocus
                            aria-label={`Whole packs of ${perPack}`}
                            value={packs}
                            onChange={(e) => setPacks(e.target.value)} />
                          <span className="st-suffix">
                            pack{Number(packs) === 1 ? "" : "s"} of {perPack}
                          </span>
                        </div>
                      )}
                      <div className="st-suffixed">
                        <input
                          ref={countBox} type="number" min={0} step={1}
                          autoFocus={perPack <= 1}
                          aria-label={perPack > 1
                            ? "Units beside the whole packs" : "Units counted"}
                          value={counted}
                          onChange={(e) => setCounted(e.target.value)} />
                        {/* "units", not "loose": a shelf holds boxes and
                            units, and "loose" is a word somebody has to have
                            been taught. */}
                        <span className="st-suffix">units</span>
                      </div>
                    </div>
                    {perPack > 1 && saidSomething && (
                      <p className="st-units">
                        That is {countedUnits.toLocaleString()} unit
                        {countedUnits === 1 ? "" : "s"} on the shelf.
                      </p>
                    )}
                  </div>
                  <div className="field">
                    <label>Of those, out of date{" "}
                      <span className="muted">(optional)</span>
                      <InfoHint label="What happens to expired units">
                        Counted inside the figure on the left, not instead of
                        it: the boxes are on the shelf and the count has to
                        agree with the shelf. Nothing is written off by
                        recording it. It is reported so somebody can take them
                        off the shelf deliberately, which is a different
                        decision by a different person.
                      </InfoHint>
                    </label>
                    <div className="st-suffixed">
                      <input type="number" min={0} step={1} value={expired}
                        onChange={(e) => setExpired(e.target.value)}
                        placeholder="0" />
                      <span className="st-suffix">units</span>
                    </div>
                  </div>
                  <div className="field">
                    <label>Note <span className="muted">(optional)</span></label>
                    <input value={note} onChange={(e) => setNote(e.target.value)}
                      placeholder="e.g. two boxes damaged" />
                  </div>
                </div>

                {/* BOX BY BOX, WHERE IT IS WORTH IT.
                    A product total can say ten are missing. Only the batches
                    can say that thirty of what IS there goes out of date in
                    March - money still on the shelf and not yet lost, which
                    is the one finding a count can act on in time.
                    Entirely optional: a bin of twelve identical packets does
                    not need this, and a count that demanded it would not get
                    done. */}
                <div className="st-boxes">
                  <div className="st-boxes-head">
                    <span>Box by box <span className="muted">(optional)</span></span>
                    <button type="button" className="btn sm ghost"
                            onClick={() => setBatches((b) => [...b, {
                              batch_id: null, batch_number: "",
                              expiry_date: "", counted: "",
                              on_system: null, standing: "" }])}>
                      <Plus size={13} weight="bold" />{" "}
                      A box it does not know about
                    </button>
                  </div>
                  {batches.length === 0 ? (
                    <p className="muted small st-boxes-why">
                      Nothing is on the system for this line. Add a box to
                      record its batch number and expiry while somebody is
                      still holding it.
                    </p>
                  ) : (
                    <ul
                      /* THE VERDICT COLUMN ONLY EXISTS WHERE THERE IS A
                         VERDICT. Held open on every row it is a 104px hole
                         between the quantity and the ×, and a gap with
                         nothing in it reads as something that failed to
                         load. Kept as a COLUMN rather than squeezed into
                         the row, so that when one box is expired every row
                         still lines up. */
                      className={`st-box-rows${
                        batches.some((b) => b.standing) ? " has-marks" : ""}`}>
                      {/* COLUMN HEADS, because three bare fields in a row
                          make somebody guess which is which, and the guess
                          that goes wrong here puts an expiry in a quantity.
                          Drawn once, above the rows, not repeated as
                          placeholders that vanish the moment you type. */}
                      <li className="st-box-heads" aria-hidden="true">
                        <span>Batch</span>
                        <span>Expires</span>
                        <span>Counted</span>
                        <span />
                        <span />
                      </li>
                      {batches.map((b, i) => (
                        <li key={i} className={
                          b.standing === "EXPIRED" ? "is-bad"
                          : b.standing === "short dated" ? "is-warn" : ""}>
                          <input value={b.batch_number} placeholder="Batch number"
                            aria-label={`Batch number, box ${i + 1}`}
                            onChange={(e) => setBatches((rows) => rows.map(
                              (r, j) => j === i
                                ? { ...r, batch_number: e.target.value } : r))} />
                          <DateField value={b.expiry_date}
                            ariaLabel={`Expiry, box ${i + 1}`}
                            onChange={(e) => setBatches((rows) => rows.map(
                              (r, j) => j === i
                                ? { ...r, expiry_date: e.target.value } : r))} />
                          {/* WHAT THE SYSTEM BELIEVES, INSIDE THE BOX IT IS
                              ABOUT. It was a line of text under the row -
                              "55 on the system" - repeating what the
                              placeholder already said, so every row was two
                              rows tall and the column heads stopped lining
                              up with anything. */}
                          <div className="st-suffixed">
                            <input type="number" min={0} step={1}
                              value={b.counted}
                              aria-label={`Units counted, box ${i + 1}`}
                              onChange={(e) => setBatches((rows) => rows.map(
                                (r, j) => j === i
                                  ? { ...r, counted: e.target.value } : r))} />
                            <span className="st-suffix">
                              {b.on_system != null
                                ? `of ${b.on_system}` : "units"}
                            </span>
                          </div>
                          {/* Expired or nearly, said on the row rather than
                              under it, because it is a fact about the box
                              and the row is the box. */}
                          {/* ALWAYS THE SAME ELEMENT, empty or not. A bare
                              <span/> for the rows with nothing to say was a
                              different element, so the rule that collapses
                              this column did not reach it and the hole
                              stayed. Same class, same cell, hidden as one. */}
                          <span className={`st-box-mark${
                            b.standing === "EXPIRED" ? " is-bad" : ""}`}>
                            {b.standing || ""}
                          </span>
                          <button type="button" className="st-box-drop"
                            aria-label={`Remove box ${i + 1}`}
                            title="Take this box off the count"
                            onClick={() => setBatches((rows) =>
                              rows.filter((_, j) => j !== i))}>×</button>
                        </li>
                      ))}
                      {/* SAID WHILE IT CAN STILL BE FIXED. The boxes and the
                          total are two answers to one question, and picking
                          one silently is the wrong thing to do. */}
                      {(() => {
                        const boxed = batches.reduce(
                          (n, b) => n + (Number(b.counted.trim() || 0) || 0), 0);
                        if (!boxed || boxed === countedUnits) return null;
                        return (
                          <li className="st-box-gap">
                            The boxes add up to {boxed} and the count says{" "}
                            {countedUnits}.{" "}
                            {boxed < countedUnits
                              ? "A box has been left off."
                              : "A box has been counted twice, or the total is low."}
                          </li>
                        );
                      })()}
                    </ul>
                  )}
                </div>

                <div className="cu-actions">
                  {/* Nothing to record against until the count is in hand. */}
                  <button className="btn primary" type="submit"
                          disabled={!take || busy === "count"}>
                    {busy === "count" ? "Recording…" : "Record the count"}
                  </button>
                </div>
              </form>
            ) : (
              <>
                {/* A COUNT IS DONE AT THE SHELF, NOT AT THE MACHINE.
                    This box said "or scan the barcode" and nothing behind it
                    could scan anything: a scanner plugged into the counter
                    types into it, which works if you carry every box to the
                    till, and that is not how a stock count is done. The phone
                    goes to the shelf. */}
                <div className="field">
                  <label htmlFor="st-find">Find the product</label>
                  <input
                    id="st-find" value={query} autoFocus
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Name, or scan the barcode"
                  />
                </div>
                {results.length > 0 && (
                  <ul className="st-results">
                    {results.map((p) => (
                      <li key={p.id}>
                        <button type="button" onClick={() => {
                          setPicked(p); setLastCount(null);
                          setTimeout(() => countBox.current?.focus(), 0);
                        }}>
                          <b>{p.name}</b>
                          <span className="muted">
                            {p.strength ? ` ${p.strength}` : ""}
                            {p.pack_size ? ` · ${p.pack_size}` : ""}
                            {p.bin_location ? ` · bin ${p.bin_location}` : ""}
                          </span>
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
                {searchFailed && (
                  <p data-said className="hint is-warn">
                    That search could not be run, so this is not an answer about
                    the catalogue. Type it again, or reload the page.
                  </p>
                )}
                {!searchFailed && answered === query && results.length === 0 && (
                  <p data-said className="hint">
                    Nothing in the catalogue matches that. Try fewer letters, or
                    the brand name.
                  </p>
                )}
              </>
            )}

            {lastCount && (
              <p className={`st-note ${
                lastCount.recount ? "is-bad"
                : lastCount.variance === 0 ? "is-ok" : "is-bad"}`}>
                {/* `says` carries the recount advice and the expiry figure;
                    `message` is the older, shorter wording and is the
                    fallback rather than the preference, so an API that has
                    not been restarted still says something true. */}
                {lastCount.says || lastCount.message}
                {lastCount.variance !== 0
                  && ` ${money(Math.abs(lastCount.value))} at cost.`}
              </p>
            )}
          </div>

          {/* THE LEDGER, UNDER THE WORK, NOT OVER IT.
              This table is 117 rows at this pharmacy and it sat directly
              beneath the progress card, so the shelves to walk and the box
              you type into were both below a screen and a half of it. The
              order a counter needs is: how far am I, which shelf next, type
              the number - and only then, if they want it, the whole sheet.
              Asked for in those words from the counter. */}
          {take && (
            <CountWorksheet
              takeId={take.id} reloadKey={sheetKey}
              onCount={(row: SheetRow) => {
                // Straight into the count box with the product chosen.
                // Searching for a line the screen has just listed is work
                // the screen can do.
                setPicked({
                  id: row.product_id, name: row.name,
                  units_per_pack: row.per_pack, bin_location: row.bin,
                } as unknown as Product);
                setLastCount(null); setCounted(""); setPacks("");
                setNote(""); setExpired(""); setBatches([]);
                setTimeout(() => countBox.current?.focus(), 0);
              }}
              onPrice={(row: SheetRow) => setPricing(row)} />
          )}

          <div className="card">
            <h3>Counted so far</h3>
            {!detail ? (
              <TableSkeleton cols={6}
                headers={["Product", "Counted", "System", "Variance", "At cost", "Note"]}
                widths={["22ch", "10ch", "10ch", "10ch", "12ch", "14ch"]} />
            ) : detail.lines.length === 0 ? (
              <div className="empty">Nothing counted yet.</div>
            ) : (
              <div className="cu-scroll">
                <table>
                  <thead>
                    <tr>
                      <Th>Product</Th>
                      <Th className="num">Counted</Th><Th className="num">System</Th>
                      <Th className="num">Variance</Th><Th className="num">At cost</Th>
                      <Th>Note</Th>
                    </tr>
                  </thead>
                  <tbody>
                    {/* Biggest variance first, from the server. The line worth
                        recounting is the one at the top. */}
                    {detail.lines.map((l, i) => (
                      <tr key={i} className={l.variance !== 0 ? "is-off" : ""}>
                        <td><EntityLink kind="product" id={l.product_id}>{l.product}</EntityLink></td>
                        <td className="num">{l.counted}</td>
                        <td className="num">{l.expected}</td>
                        <td className={`num${l.variance !== 0 ? " cu-diff" : ""}`}>
                          {l.variance > 0 ? `+${l.variance}` : l.variance || "none"}
                        </td>
                        <td className="num">{l.variance ? money(l.value) : "none"}</td>
                        <td className="muted">{l.note}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        </>
      )}

      {/* EVERY COUNT EVER DONE, WHICH WAS UNREACHABLE.
          The screen loaded the count currently open and showed nothing else,
          because no endpoint listed them. So every completed count — the
          variances found, what they were worth, when they closed — sat on the
          database with no way to it. A variance is the start of an insurance
          claim, a write-off, or a conversation with somebody about missing
          stock, and it is the record a pharmacy is most likely to be asked
          for months later. */}
      <div className="card">
        <div className="card-head">
          <div>
            {/* NOT "ALREADY DONE", BECAUSE IT LISTS OPEN ONES TOO.
                The request carries no status filter, so every count this
                shop has ever raised is here - and the empty state under it
                said "No counts have been closed yet", which is a different
                claim from the one the rows make. Seven counts were open at
                one pharmacy and they all sat in a panel announcing finished
                work. */}
            <h3>Every count</h3>
            <span className="muted small">
              What each one found, and what it was worth. One still open is
              worked on from the top of this screen.
            </span>
          </div>
        </div>
        {past === null ? (
          <TableSkeleton cols={7}
            headers={["Reference", "Status", "Closed", "Lines", "Over", "Short", "Worth"]}
            widths={["14ch", "10ch", "18ch", "6ch", "6ch", "6ch", "10ch"]} />
        ) : past.length === 0 ? (
          <div className="empty">
            <b>No counts have been closed yet.</b>
            <p>Once a count is closed it stays here with what it found.</p>
          </div>
        ) : (
          <div className="table-wrap">
            <table className="dt">
              <thead>
                <tr>
                  <Th>Reference</Th><Th>Status</Th><Th>Closed</Th>
                  <Th className="num">Lines</Th>
                  <Th className="num">Over</Th>
                  <Th className="num">Short</Th>
                  <Th className="num">Worth</Th>
                </tr>
              </thead>
              <tbody>
                {past.map((t) => (
                  <tr key={t.id}>
                    <td>
                      {/* AN OPEN COUNT GOES TO THE WORK, NOT TO THE ARCHIVE.
                          `/stock-takes/:id` is the record kept for months
                          afterwards and is read-only, which is right for a
                          closed count and a dead end for one somebody is
                          standing in the middle of. */}
                      {t.status === "open" ? (
                        <EntityLink to="/stock-take">{t.reference}</EntityLink>
                      ) : (
                        <EntityLink to={`/stock-takes/${t.id}`}>{t.reference}</EntityLink>
                      )}
                    </td>
                    <td>
                      <span className={`badge ${t.status === "open" ? "ok" : "muted"}`}>
                        {sentence(t.status)}
                      </span>
                    </td>
                    <td className="small">
                      <span className="clip">
                      {t.closed_at ? fmtDateTime(t.closed_at)
                                   : <span className="muted">Still open</span>}
                    </span></td>
                    <td className="num">{t.counted_lines}</td>
                    {/* Over and short kept apart. A count 40 over and 40 short
                        nets to nothing and is not a clean count, it is two
                        errors. */}
                    <td className="num">{t.over_units || <span className="muted">None</span>}</td>
                    <td className="num">{t.short_units || <span className="muted">None</span>}</td>
                    <td className="num">
                      <span className={t.variance_value < 0 ? "neg" : undefined}>
                        {money(t.variance_value)}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </>
  );
}
