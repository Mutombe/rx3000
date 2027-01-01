/**
 * Raising a transfer note: many products, one document, one reference.
 *
 * WHY THIS EXISTS BESIDE THE QUICK FORM
 *
 * The modal on the branches page sends one product, and that is genuinely
 * what most transfers are - somebody runs a box across town. But `despatch`
 * minted a fresh reference per call, so a van carrying fourteen products was
 * fourteen unrelated transfers with fourteen references and fourteen pieces
 * of paper, and the receiving branch had to confirm each of them separately.
 * That is the shape the pharmacies were working around with their own form.
 *
 * So this is the van. The quick modal stays for the box.
 *
 * THE GUARD, AND WHY IT BENDS
 *
 * A branch's stock is that branch's to send, so despatching from a shop you
 * are not placed at comes back 428 and opens the step-up prompt rather than
 * refusing flat. A control that stops a real van being unloaded is a control
 * that gets worked around with a borrowed login - which moves the stock
 * anyway and makes the trail wrong too. Somebody senior authorises it with
 * their own code, and the note records them.
 */
import {
  ArrowLeft, ArrowRight, HandArrowDown, MagnifyingGlass, Plus, Trash, Truck,
} from "@phosphor-icons/react";
import React, { useEffect, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";

import BulkBar, { SelectAll, SelectRow } from "../components/BulkBar";
import Choice from "../components/Choice";
import Select from "../components/Select";
import { CANCELLED, useStepUp } from "../components/StepUp";
import { useToast } from "../components/Toast";
import { api, errorText } from "../api";
import { useCan, useSession } from "../session";
import InfoHint from "../components/InfoHint";

type Branch = { id: number; name: string; active: boolean };
/** `units_per_pack` is on `ProductOut` and was simply not declared here, so
 *  this screen could not say what a quantity was in boxes. Optional because
 *  most of this catalogue has never been told - 84% of it - and one means
 *  the pack IS the unit. */
/** `here` is DISPENSABLE UNITS ON THE SHELF AT THE BRANCH THIS IS LEAVING,
 *  which the server counts for us - see `at_branch` on `GET /api/products`.
 *  Null where nobody has said which branch yet, and that is a different
 *  statement from zero: one is "we have not counted", the other is "there
 *  are none". The screen says which. */
type Product = { id: number; name: string; stock_code?: string;
                 units_per_pack?: number; here?: number | null };

/** The most results worth putting on a screen at once, and one more asked
 *  for so the screen can tell "exactly fifty" from "fifty of hundreds".
 *
 *  IT WAS EIGHT, AND IT SAID NOTHING. Typing `amo` at Care Xpress matches
 *  248 products in the catalogue; the picker showed eight of them and gave
 *  no sign the other 240 existed, which is what "I can only get four
 *  products into a transfer" turned out to be. Eight was not a cap anybody
 *  chose for this screen - it is the shortlist length a typeahead wants,
 *  and this is not a typeahead, it is somebody loading a van. */
const SHOW = 50;

/** What a unit count comes to in whole packs and loose units. */
function packsAndLoose(units: number, perPack: number) {
  const each = Math.max(1, Math.floor(perPack || 1));
  return { packs: Math.floor(units / each), loose: units % each, each };
}
/** `quantity` is LOOSE UNITS and `packs` is whole boxes. What is sent is
 *  always units - `unitsOn` multiplies the boxes out - because branch stock
 *  is summed from `StockBatch.quantity_remaining` and that is units.
 *
 *  TWO BOXES AND NOT A DECIMAL. "Two packs and two units" cannot be written
 *  as 2.2: on a pack of 30 it is 62 units and 2.2 packs is 66, and two packs
 *  and twelve units would be "2.12", which as a number is 63.6. The same
 *  string means 62 on a pack of 30 and 202 on a pack of 100. */
type Line = { product: Product; quantity: string; packs: string };

/** What a line actually moves, in units. */
function unitsOn(l: Line): number {
  const each = Math.max(1, Math.floor(Number(l.product.units_per_pack) || 1));
  return (Number(l.packs || 0) || 0) * each + (Number(l.quantity || 0) || 0);
}

function saidOn(l: Line): boolean {
  return l.quantity.trim() !== "" || l.packs.trim() !== "";
}

export default function RaiseTransferNote() {
  const toast = useToast();
  const navigate = useNavigate();
  const { guarded, prompt } = useStepUp();

  /* SENDING AND ASKING ARE TWO ACTS, AND THE PERSON SAYS WHICH.
   *
   * This was inferred from a capability and the inference could never fire.
   * `mayOnlyAsk` below is `!maySend && mayAsk`, and `permissions.py` grants
   * `stock.transfer` to every role in the product - admin, manager,
   * supervisor, pharmacist, assistant AND cashier. So `maySend` is true for
   * everybody, `mayOnlyAsk` is false for everybody, and the asking path
   * written for the till was unreachable code on a screen that also would
   * not show it: the Branches feed labelled its own button the same way,
   * off the same always-true test. The capability was not the question. A
   * shop manager who can send stock still needs to ask the next branch for
   * amoxil, and only they know which of the two they are doing.
   *
   * `?ask=1` so the feed can link straight into the right one. */
  const [params] = useSearchParams();
  const [act, setAct] = useState<"send" | "ask">(
    params.get("ask") ? "ask" : "send");
  const asking = act === "ask";

  const [branches, setBranches] = useState<Branch[] | null>(null);
  const [fromId, setFromId] = useState<number | "">("");
  const [toId, setToId] = useState<number | "">("");

  const [lines, setLines] = useState<Line[]>([]);
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Product[]>([]);
  /* Still waiting on the server, as distinct from "asked and the answer was
     nothing". Without it the panel reads "Nothing matches" for the 220ms of
     the debounce on every keystroke, which is a screen telling somebody
     their medicine does not exist while they are still typing its name. */
  const [looking, setLooking] = useState(false);
  /* TICKED, AND IT SURVIVES THE NEXT SEARCH.
     A van manifest is not one search: it is amoxil, then paracetamol, then
     whatever else is on the list in somebody's hand. Clearing the ticks when
     the query changes would make multi-select useful only inside a single
     word. The bar at the foot of the screen carries the count the whole
     time, so nothing is ticked out of sight without being said. The product
     itself is kept, not just its id, because the row it came from is gone
     from the screen by the time Add is pressed. */
  const [picked, setPicked] = useState<Map<number, Product>>(new Map());
  /* The keyboard's place in the list. Type, look down, Enter - the same
     three movements as the receiving screen, because a hand reaching for
     the next carton does not change between the two. */
  const [cursor, setCursor] = useState(0);

  /* `orderNo` STOOD HERE AND HAS GONE. The server generates it - see
     `transfer_notes._next_order_no` - and whatever a client sends is
     ignored, so a box asking for one was asking the person loading a van to
     invent a number that would then be overwritten. */
  const [stationNo, setStationNo] = useState("");
  const [driver, setDriver] = useState("");
  const [vehicle, setVehicle] = useState("");
  const [notes, setNotes] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api.get<Branch[]>("/api/branches").then(setBranches).catch(() => setBranches([]));
  }, []);

  /* WHERE THE STOCK IS LEAVING FROM IS NOT A QUESTION, FOR ALMOST EVERYBODY.
   *
   * Asked for: "when creating IBT the person sending should not be able to
   * fill the 'from' field, it should be autofilled, unless they are admin,
   * the from field is just their branch".
   *
   * And it was never really a choice. `transfer_notes.refuse_unless_theirs`
   * already turns down a despatch from a shop the caller is not placed at,
   * so the dropdown was offering every branch in the group and all but one
   * of them could only produce a refusal after the note had been filled in,
   * the products found and the quantities typed. That is the same fault as
   * drawing a button that can only 403.
   *
   * `all_branches` is the exception and it is the server's own word for it -
   * true for the owner, head office, and anybody nobody has placed yet. They
   * genuinely do send from shops they are not standing in: the picker at a
   * distribution hub is one of them. They keep the dropdown.
   */
  const { me } = useSession();
  const myBranch = me?.branch ?? null;
  /* WHICHEVER END IS MINE IS THE ONE THAT IS SETTLED, and which end that is
     depends on the act. Sending, the stock leaves MY shelf, so From is
     mine. Asking, it arrives at MY shelf, so To is mine - and the server
     says the same thing from its side: `request_note` refuses unless the
     caller is placed at the branch the stock is coming TO, because a
     request addressed anywhere else puts stock on a third party's shelf in
     their name. With From pinned to the asker's own shop, as it was, every
     request this screen could have raised would have been refused. */
  const freeHand = !!me?.all_branches || !myBranch;
  const mayChooseFrom = freeHand || asking;
  const mayChooseTo = freeHand || !asking;
  useEffect(() => {
    // Only ever FILLS it, never moves it: somebody who may choose and has
    // chosen must not have the choice taken back on the next render.
    if (!mayChooseFrom && myBranch && fromId === "") setFromId(myBranch.id);
    if (!mayChooseTo && myBranch && toId === "") setToId(myBranch.id);
  }, [mayChooseFrom, mayChooseTo, myBranch, fromId, toId]);

  /** Changing the act reverses the note, because the words have reversed.
   *
   *  Somebody who has picked both shops and then realises they meant to ASK
   *  means the same two shops the other way round - they do not mean to ask
   *  the shop they were about to send to. Leaving the ids where they sat
   *  would quietly address the request to the wrong branch. */
  function changeAct(next: "send" | "ask") {
    if (next === act) return;
    setAct(next);
    setFromId(toId);
    setToId(fromId);
  }

  /* THE SEARCH FOLLOWS THE BRANCH IT IS LEAVING FROM.
     `at_branch` is what makes the stock figures the shelf this van is being
     loaded off, rather than the shelf the person pressing the keys happens
     to stand at - which for head office is a different city. So the query
     re-runs when From moves, or the numbers beside each medicine would be
     the last branch's. */
  useEffect(() => {
    const q = query.trim();
    if (q.length < 2) { setFound([]); setLooking(false); return; }
    let alive = true;
    setLooking(true);
    const t = window.setTimeout(() => {
      const at = fromId === "" ? "" : `&at_branch=${fromId}`;
      api.get<Product[]>(
        `/api/products?q=${encodeURIComponent(q)}&limit=${SHOW + 1}${at}`)
        .then((rows) => {
          if (alive) { setFound(rows ?? []); setCursor(0); setLooking(false); }
        })
        .catch(() => { if (alive) { setFound([]); setLooking(false); } });
    }, 220);
    return () => { alive = false; window.clearTimeout(t); };
  }, [query, fromId]);

  function add(p: Product) {
    // A product already on the note is not added twice. Two lines of the
    // same thing make a manifest somebody has to add up by hand, and give
    // the counter two boxes to put one number in.
    if (lines.some((l) => l.product.id === p.id)) {
      toast.error(`${p.name} is already on this note.`);
      return;
    }
    setLines((was) => [...was, { product: p, quantity: "", packs: "" }]);
    setQuery("");
    setFound([]);
    setCursor(0);
    setPicked(new Map());
  }

  /** Everything ticked, onto the note in one movement.
   *
   *  SILENT ABOUT THE ONES ALREADY THERE, where `add` complains. One product
   *  picked twice is somebody's slip and worth saying; a batch of twelve that
   *  includes one already on the note is not a mistake, it is a list, and a
   *  toast per duplicate would bury the eleven that landed. The count says
   *  what happened. */
  function addPicked() {
    const already = new Set(lines.map((l) => l.product.id));
    const fresh = [...picked.values()].filter((p) => !already.has(p.id));
    if (fresh.length === 0) {
      toast.error(picked.size === 1
        ? "That one is already on this note."
        : "All of those are already on this note.");
      setPicked(new Map());
      return;
    }
    setLines((was) => [...was,
      ...fresh.map((p) => ({ product: p, quantity: "", packs: "" }))]);
    const skipped = picked.size - fresh.length;
    toast.ok(`${fresh.length} product${fresh.length === 1 ? "" : "s"} added`
      + (skipped ? `, ${skipped} already on the note.` : "."));
    setPicked(new Map());
    setQuery("");
    setFound([]);
    setCursor(0);
  }

  function tick(p: Product) {
    setPicked((was) => {
      const next = new Map(was);
      if (next.has(p.id)) next.delete(p.id); else next.set(p.id, p);
      return next;
    });
  }

  function setQty(id: number, value: string) {
    const cleaned = value.replace(/[^0-9]/g, "");
    setLines((was) => was.map(
      (l) => (l.product.id === id ? { ...l, quantity: cleaned } : l)));
  }

  function setPacks(id: number, value: string) {
    const cleaned = value.replace(/[^0-9]/g, "");
    setLines((was) => was.map(
      (l) => (l.product.id === id ? { ...l, packs: cleaned } : l)));
  }

  // Which of the two acts this person is here to perform. `stock.transfer`
  // sends; without it, `stock.request_transfer` asks. Both are checked again
  // on the server - this only decides what the screen says and where it posts.
  const maySend = useCan("stock.transfer");
  const mayAsk = useCan("stock.request_transfer");
  /* The act is what decides where this posts, and the capability only
     decides whether that act is OFFERED. Somebody who holds one of the two
     never sees the other, so `act` can never name something they may not
     do - and the server checks both again regardless. */
  const asks = asking || !maySend;

  /* WHAT THE PANEL IS ACTUALLY SHOWING. One more than SHOW is asked for, so
     the extra row is evidence that there are more rather than a row to
     draw. */
  const shown = found.slice(0, SHOW);
  const more = found.length > SHOW;
  const onNote = new Set(lines.map((l) => l.product.id));
  const fromName = branches?.find((b) => b.id === fromId)?.name ?? "";
  const tickable = shown.filter((p) => !onNote.has(p.id));
  const allShownTicked =
    tickable.length > 0 && tickable.every((p) => picked.has(p.id));

  /** The header tick: everything on screen that is not already on the note. */
  function tickAllShown() {
    setPicked((was) => {
      const next = new Map(was);
      if (allShownTicked) tickable.forEach((p) => next.delete(p.id));
      else tickable.forEach((p) => next.set(p.id, p));
      return next;
    });
  }

  const ready =
    fromId !== "" && toId !== "" && lines.length > 0
    && lines.every((l) => saidOn(l) && unitsOn(l) > 0);

  async function send() {
    if (!ready || busy) return;
    setBusy(true);
    try {
      const where = branches?.find((b) => b.id === fromId)?.name ?? "that branch";
      // ASKING POSTS SOMEWHERE ELSE, AND MOVES NOTHING.
      //
      // Sending stock draws it off a shelf and claims what left, which is the
      // holding shop's act. Rather than a second screen that would be this
      // one with the custody block hidden, the same screen posts to the
      // request route, where nothing moves until the shop holding the stock
      // agrees. No step-up either: there is nothing to authorise.
      if (asks) {
        const asked = await api.post<{ reference: string; message: string;
                                       id: number }>(
          "/api/transfers/notes/requests",
          {
            from_branch_id: fromId,
            to_branch_id: toId,
            lines: lines.map((l) => ({
              product_id: l.product.id, quantity: unitsOn(l),
            })),
            notes,
          });
        toast.ok(asked.message || `${asked.reference} asked.`);
        /* THE FEED, NOT THE NOTE. This read `/transfers/notes/<id>`, which
           is not a route in this application and never has been - the only
           note route is `/branches/transfers/:id`, and React Router sent
           the whole thing to the Command Centre. Nobody saw it because
           nobody could reach this branch of the code.
           And the note page is the wrong destination anyway: it is
           `CountTransferIn`, and there is nothing to count in - nothing has
           left anybody's shelf. The feed is where a request lives until the
           other shop answers it, under "Going out" for them and "Coming to
           us" here, so it is the page that can act on what was just
           raised. */
        navigate("/branches/transfers");
        return;
      }
      const got = await guarded(
        "transfer.other_branch",
        (token?: string) => api.post<{ reference: string; message: string;
                                       id: number }>(
          "/api/transfers/notes",
          {
            from_branch_id: fromId,
            to_branch_id: toId,
            lines: lines.map((l) => ({
              product_id: l.product.id, quantity: unitsOn(l),
            })),
            station_no: stationNo,
            driver_name: driver,
            vehicle_registration: vehicle,
            notes,
          },
          token),
        `${lines.length} line(s) out of ${where}`);
      if (got === CANCELLED) return;
      const said = got as { reference: string; message: string; id: number };
      toast.ok(said.message || `${said.reference} raised.`);
      navigate(`/branches/transfers/${said.id}`);
    } catch (e) {
      toast.error(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const live = (branches ?? []).filter((b) => b.active);

  return (
    <div className="page">
      {prompt}

      {/* Labels and headings are drawn at once; only the branch lists below
          wait on the server. */}
      <div className="page-head">
        <div>
          <h1>
            {asks ? <HandArrowDown size={22} /> : <Truck size={22} />}
            {asks ? " Ask another branch for stock"
                  : " Send stock to another branch"}
            <InfoHint label="What this page is">
              {asks
                ? <>One note, however many products you need. Nothing leaves
                    anybody&rsquo;s shelf until the shop you are asking
                    agrees - and they can agree to part of it, line by line,
                    if they only have some. What they agree to becomes the
                    transfer, carrying this request with it.</>
                : <>One note, however many products are going. It leaves the
                    sending shelf now and arrives when somebody at the other
                    end counts it in.</>}
            </InfoHint>
          </h1>
        </div>
        <button className="btn ghost" onClick={() => navigate("/branches")}>
          <ArrowLeft size={15} /> Branches
        </button>
      </div>

      <div className="card tn-form">
        {/* OFFERED ONLY WHERE THERE IS A CHOICE. Somebody who holds just one
            of the two capabilities is not being asked a question they
            cannot answer; the heading above already says which act they are
            performing. */}
        {/* THE LABELS ARE GONE AND THE CONTROLS SAY THEIR OWN NAMES.
            Asked for: "i think you can design this component better ...
            field names can always go inside the field as the placeholders".
            Four stacked label-over-control blocks is a form; what this
            screen actually is is a ROUTE and a basket, and it now reads as
            one - the two ends on one line with the direction drawn between
            them, and the search under it saying what it is for.
            Nothing is lost to a screen reader: every control that gave up
            a visible label carries the same words as `ariaLabel`. */}
        {maySend && mayAsk && (
          <Choice
            className="tn-act"
            value={act}
            onChange={(v) => changeAct(v as "send" | "ask")}
            options={[
              { value: "send", label: "I am sending stock" },
              { value: "ask", label: "I am asking for stock" },
            ]}
          />
        )}
        {/* THE ROUTE, DRAWN AS A ROUTE. `From [x] -> To [y]` on one line is
            the whole of what a transfer note says, and the arrow between
            them carries the direction that two stacked dropdowns only
            implied. It flips with the act, so asking reads the way asking
            happens: the stock comes FROM them TO here. */}
        {/* THE ROUTE, AND IT IS THE WHOLE OF WHAT THIS NOTE SAYS.
            `From [x] \u2192 To [y]` on one line, the direction drawn rather
            than implied, and it flips with the act so asking reads the way
            asking happens.

            BOTH ENDS ARE THE SAME SHAPE, which is what symmetry means here.
            One end is usually a choice and the other usually is not - you
            work where you work - and the settled one used to be bare text
            beside a dropdown, so the row had a control on one side and a
            sentence on the other. It is a field now too: the same box, the
            same height, quietly filled and marked as not yours to change.

            AND THE TWO ENDS ARE COLOURED BY WHAT THEY ARE, not decorated.
            Stock leaving is spent and stock arriving is gained, which is
            the one distinction a person has to get right on this screen,
            and it is the distinction the product already draws in money's
            own colours. The arrow takes the destination's colour, so the
            direction and the gain are the same mark.

            The sentence that used to hang off the settled end - "where you
            work, so it is where the stock leaves from" - is gone. It
            explained the obvious to somebody who had already read the word
            in front of it. */}
        <div className="tn-route">
          <div className="tn-end is-out">
            {mayChooseFrom ? (
              <Select
                value={String(fromId ?? "")}
                onChange={(v) => setFromId(v === "" ? "" : Number(v))}
                ariaLabel={asks ? "Ask this branch" : "The branch it leaves"}
                options={[{ value: "",
                            label: branches === null ? "Loading\u2026"
                              : asks ? "Which branch has it"
                                     : "Which branch it leaves" },
                          ...live.map((b) => ({ value: String(b.id), label: b.name }))]}
              />
            ) : (
              /* A FACT IN THE SHAPE OF THE FIELD IT REPLACES. Not a
                 disabled dropdown - a greyed-out control sends somebody
                 looking for the permission that opens it, and there is
                 none. It simply states where they work. */
              <p className="tn-is" title="Where you work">{myBranch?.name}</p>
            )}
          </div>
          <ArrowRight className="tn-arrow" size={18} weight="bold"
                      aria-hidden="true" />
          <div className="tn-end is-in">
            {mayChooseTo ? (
              <Select
                value={String(toId ?? "")}
                onChange={(v) => setToId(v === "" ? "" : Number(v))}
                ariaLabel={asks ? "Bring it to" : "The branch it goes to"}
                options={[{ value: "",
                            label: branches === null ? "Loading\u2026"
                              : asks ? "Which branch it comes to"
                                     : "Which branch it goes to" },
                          ...live.filter((b) => b.id !== fromId)
                            .map((b) => ({ value: String(b.id), label: b.name }))]}
              />
            ) : (
              <p className="tn-is" title="Where you work">{myBranch?.name}</p>
            )}
          </div>
        </div>

        <div className="field tn-search">
          {/* DOWN GOES INTO THE RESULTS, exactly as on the receiving
              screen: type, look down, Enter. The keys are answered here
              and marked used, so the product-wide field flow stands aside
              rather than reading Down as "the field below this one" and
              leaving the list behind. */}
          <input
            value={query}
            onChange={(e) => { setQuery(e.target.value); setCursor(0); }}
            onKeyDown={(e) => {
              if (found.length === 0) return;
              if (e.key === "ArrowDown") {
                e.preventDefault();
                setCursor((c) => Math.min(c + 1, found.length - 1));
              } else if (e.key === "ArrowUp") {
                e.preventDefault();
                setCursor((c) => Math.max(c - 1, 0));
              } else if (e.key === "Enter") {
                e.preventDefault();
                add(found[Math.min(cursor, found.length - 1)]);
              } else if (e.key === "Escape") {
                e.preventDefault(); setQuery(""); setCursor(0);
              }
            }}
            aria-label="Add a product to this note"
            placeholder={asks
              ? "Add a product \u2014 search by name or stock code"
              : "Add a product \u2014 search by name or stock code"}
          />
          {/* The mark sits in the field rather than a word above it, which
              is what the rest of this screen now does too. */}
          <MagnifyingGlass className="tn-search-mark" size={16}
                           aria-hidden="true" />
        </div>
      </div>

      {(looking || query.trim().length >= 2) && (
        <div className="card tn-hits">
          {/* WHAT THE LIST IS, BEFORE THE LIST. How many matched, whether
              this is all of them, and - the question somebody picking stock
              to send actually has - which shelf the figures beside each
              medicine are counted on. */}
          <div className="tn-hits-head">
            <span className="tn-hits-count">
              {looking ? "Looking…"
                : found.length === 0
                  ? <>Nothing in the catalogue matches
                      {" "}<b>{query.trim()}</b>.</>
                  : more
                    ? <>More than <b>{SHOW}</b> match. These are the first{" "}
                        {SHOW} by name — type a little more to narrow it.</>
                    : <><b>{found.length}</b>{" "}
                        {found.length === 1 ? "match" : "matches"}.</>}
            </span>
            {shown.length > 0 && (
              <span className="tn-hits-at">
                {fromName
                  ? `In stock at ${fromName}`
                  : "Choose where it is leaving from to see what is in stock"}
              </span>
            )}
          </div>
          {shown.length > 0 && (
          <div className="tn-hits-scroll">
          <table className="dt">
            <thead>
              <tr>
                <SelectAll checked={allShownTicked} onChange={tickAllShown}
                           width={44} />
                <th className="col-code">Stock code</th>
                <th>Medicine</th>
                {/* THE SAME TWO COLUMNS AS THE NOTE BELOW, in the same
                    order, because they are the same question asked twice:
                    what is on the shelf, then what is going on the van.
                    Reading "4 packs and 11" above a box you then type 2
                    into is the whole point of showing it here at all. */}
                <th className="num col-packs">Packs</th>
                <th className="num col-count">Units</th>
                <th className="col-bin"><span className="sr-only">Add</span></th>
              </tr>
            </thead>
            <tbody>
              {shown.map((p, i) => {
                const on = onNote.has(p.id);
                const { packs, loose, each } =
                  packsAndLoose(Math.max(0, Number(p.here) || 0),
                                Number(p.units_per_pack) || 1);
                const counted = p.here !== null && p.here !== undefined;
                return (
                /* THE WHOLE ROW IS STILL THE BUTTON, as it is on the
                   receiving screen: a small target at one end of a line
                   somebody is already reading is the slowest way to pick
                   from a list. The tick beside it does NOT add - `SelectRow`
                   stops the click for the whole cell, not just the 14px box,
                   so reaching for the tick and missing it by a few pixels
                   cannot put a product on the note instead. */
                <tr key={p.id}
                    className={`rcv-hit${i === cursor ? " on" : ""}`
                               + (on ? " tn-on-note" : "")}
                    tabIndex={0} role="button"
                    aria-label={on ? `${p.name} is already on this note`
                                   : `Put ${p.name} on this note`}
                    onMouseEnter={() => setCursor(i)}
                    onClick={() => add(p)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault(); add(p);
                      }
                    }}>
                  <SelectRow checked={picked.has(p.id)}
                             onChange={() => tick(p)} />
                  <td className="mono">
                    {p.stock_code || "no code on file"}
                  </td>
                  <td><span className="tone-medicine">{p.name}</span></td>
                  {/* A PACK FIGURE IS ONLY PRINTED WHERE THERE IS A PACK.
                      84% of this catalogue has never been told its pack size
                      - 14,728 of 17,507 lines at one pharmacy - and for all
                      of those the pack IS the unit. Dividing by one and
                      printing the same number in both columns would be a
                      made-up fact in the column somebody reads first. */}
                  <td className="num">
                    {!counted ? <span className="tn-soft">not counted</span>
                      : each > 1 ? <span className="tn-have">{packs}</span>
                        : <span className="tn-soft"
                                title="No pack size on file, so this counts in single units">
                            single units
                          </span>}
                  </td>
                  <td className="num">
                    {counted
                      ? <span className={loose || packs ? "tn-have" : "tn-dry"}>
                          {each > 1 ? loose : Number(p.here) || 0}
                        </span>
                      : <span className="tn-soft">not counted</span>}
                  </td>
                  <td className="num">
                    {on ? (
                      <span className="tn-soft">on the note</span>
                    ) : (
                      <button
                        className="icon-btn tn-add"
                        aria-label={`Put ${p.name} on this note`}
                        title="Put this on the note"
                        onClick={(e) => { e.stopPropagation(); add(p); }}
                      >
                        <Plus size={15} weight="bold" />
                      </button>
                    )}
                  </td>
                </tr>
                );
              })}
            </tbody>
          </table>
          </div>
          )}
        </div>
      )}

      {/* EVERYTHING TICKED, WHEREVER IT WAS TICKED. The bar is the house
          one, fixed to the foot of the window, so a manifest built out of
          four different searches is never a count somebody has lost sight
          of. */}
      <BulkBar count={picked.size} noun="product"
               onClear={() => setPicked(new Map())}>
        <button className="btn primary sm" onClick={addPicked}>
          Add to the note
        </button>
      </BulkBar>

      {lines.length > 0 && (
        <div className="card">
          {/* COLUMN WIDTHS, BECAUSE THE LAST ONE WAS 270px OF NOTHING.
              Rendered and measured: the code, the description and the
              quantity were each given a quarter of the table and the
              fourth quarter held one X. The two short columns are now the
              width of what goes in them and the description takes the rest,
              which is the column that actually needs the room. */}
          <table className="dt tn-lines">
            <thead>
              <tr>
                <th className="col-code">Stock code</th>
                <th>Description</th>
                {/* WHAT THE NUMBER COUNTS, SAID. It read "Quantity" and
                    nothing else, and a transfer quantity is DISPENSABLE
                    UNITS - branch stock is summed from
                    `StockBatch.quantity_remaining` and this moves that.
                    Asked from the counter: "the quantity to be transferred
                    is not a whole pack but a few loose units, say 0.5 packs
                    - we are unable to capture fractionated decimals."
                    Nothing fractional is needed: fifteen tablets out of a
                    pack of thirty is 15. 102 of this pharmacy's 2,806
                    transfer lines on packed products are already part-pack
                    and went through fine. The field simply never said so. */}
                {/* A COLUMN EACH, BECAUSE A TABLE'S LABELS ARE ITS HEADERS.
                    Both boxes in one cell read "[2] [2]" the moment somebody
                    typed - the placeholders saying which was which are gone
                    by then, and two bare numbers side by side on a document
                    two shops argue about later is the ambiguity this was
                    meant to remove.

                    WHAT TRAVELS IS UNITS: branch stock is summed from
                    `StockBatch.quantity_remaining`. The total is a column
                    because it is the figure that moves, and nobody should
                    work it out in their head. */}
                <th className="num col-packs">Packs</th>
                <th className="num col-count">Units</th>
                <th className="num col-count">Total</th>
                <th className="col-bin"><span className="sr-only">Remove</span></th>
              </tr>
            </thead>
            <tbody>
              {lines.map((l) => (
                <tr key={l.product.id}>
                  <td className="mono">
                    {l.product.stock_code || "no code on file"}
                  </td>
                  <td><span className="tone-medicine">{l.product.name}</span></td>
                  <td className="num">
                    {/* EMPTY, NOT ABSENT, where a pack is one unit: the cell
                        holds the column open so the Units box stays under
                        Units on every row of the table. */}
                    {Number(l.product.units_per_pack || 1) > 1 ? (
                      <input
                        className="count-input"
                        inputMode="numeric"
                        aria-label={`Whole packs of ${l.product.units_per_pack} of ${l.product.name}`}
                        value={l.packs}
                        onChange={(e) => setPacks(l.product.id, e.target.value)}
                      />
                    ) : (
                      /* IT WAS AN EM DASH with the explanation hidden in a
                         tooltip nobody hovers. The column beside it in the
                         search panel above says "single units" in words, and
                         two different marks for one fact on one screen is
                         the reader's problem, not the writer's. */
                      <span className="tn-no-packs"
                            title="This comes as single units, so there are no packs to count">
                        single units
                      </span>
                    )}
                  </td>
                  <td className="num">
                    <input
                      className="count-input"
                      inputMode="numeric"
                      aria-label={`Units of ${l.product.name}`}
                      value={l.quantity}
                      onChange={(e) => setQty(l.product.id, e.target.value)}
                    />
                  </td>
                  <td className="num">
                    {/* THE FIGURE THAT TRAVELS. Two boxes of twenty and two
                        loose is forty-two, and forty-two is what moves - so
                        it is never worked out in somebody's head, and the
                        answer to "what about half a pack" is on the screen
                        rather than in a decimal point. */}
                    <span className="tn-total">
                      {saidOn(l) ? unitsOn(l) : ""}
                    </span>
                  </td>
                  <td className="num">
                    <button
                      className="icon-btn is-danger"
                      aria-label={`Take ${l.product.name} off this note`}
                      title="Take this off the note"
                      onClick={() => setLines(
                        (was) => was.filter((r) => r.product.id !== l.product.id))}
                    >
                      <Trash size={15} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {/* NOTHING IS BEING CARRIED YET, SO NOBODY IS CARRYING IT.
          A request names no driver and no vehicle because no van has been
          loaded - the shop being asked decides what goes, and they fill
          this in when they agree. Asking somebody for a vehicle
          registration for a journey that may never happen is a form
          collecting a fact that does not exist. */}
      {!asks && (
      <>
      {/* The custody details, off their own form. Optional, every one of
          them: a note raised at a counter with no van involved should not be
          blocked on a vehicle registration that does not exist. */}
      <div className="card tn-form">
        <h2>Who is carrying it
          <InfoHint>
            All optional. These print on the note for the gate and the driver
            to sign.
          </InfoHint>
        </h2>
        {/* THREE ACROSS, NOT ONE THEN TWO. Station no sat alone on a row
            built for two, so it drew as a half-width box with a half-width
            hole beside it, and the row below it had two. They are one
            question - who is carrying this - and they now read as one. */}
        <div className="form-row three">
          <div className="field">
            <label>Station no</label>
            <input value={stationNo} onChange={(e) => setStationNo(e.target.value)} />
          </div>
          <div className="field">
            <label>Driver name</label>
            <input value={driver} onChange={(e) => setDriver(e.target.value)} />
          </div>
          <div className="field">
            <label>Vehicle registration</label>
            <input value={vehicle} onChange={(e) => setVehicle(e.target.value)} />
          </div>
        </div>
        <div className="field">
          <label>Anything to note</label>
          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="e.g. sent with the Friday driver"
          />
        </div>
      </div>
      </>
      )}

      {/* A REQUEST STILL GETS TO SAY WHY, which is the one part of the
          block above that means something before anything has moved: "for
          a patient waiting at the counter" is what decides whether the
          other shop goes and looks now or on Friday. */}
      {asks && (
        <div className="card tn-form">
          <div className="field">
            <label>Anything to say about it</label>
            <input
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
              placeholder="e.g. a patient is waiting for this"
            />
          </div>
        </div>
      )}

      <div className="card sheet-foot">
        <p className="muted">
          {lines.length === 0
            ? "Add at least one product."
            : !ready
              ? "Every line needs a quantity, and both branches have to be "
                + "chosen."
              : asks
                ? `${lines.length} line${lines.length === 1 ? "" : "s"} to ask `
                  + `for. Nothing leaves their shelf until they agree, and `
                  + `they can agree to part of it.`
                : `${lines.length} line${lines.length === 1 ? "" : "s"} leaving `
                  + `now. Nobody can count it in until it has been sent.`}
        </p>
        <button className="btn primary" disabled={!ready || busy} onClick={send}>
          {busy ? (asks ? "Asking\u2026" : "Sending\u2026")
                : (asks ? "Ask for it" : "Send it")}
        </button>
      </div>
    </div>
  );
}
