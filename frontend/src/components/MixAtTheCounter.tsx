/** Something made up at the counter, while the patient waits.
 *
 *  The incumbent called this a free-type label: type a name, print a sticker,
 *  and nothing else in the system ever heard of it. That is fast, and it is how
 *  a recall on the menthol cannot reach the patient who was given it.
 *
 *  So this asks for the ingredients. Stock comes off each one, the preparation
 *  gets a batch number and an expiry of its own, and it takes the schedule of
 *  its strongest ingredient — a cream with tramadol in it is a schedule 5
 *  preparation, and the dispenser is told so before they make it up rather than
 *  after they have handed it over.
 *
 *  What it costs and what schedule it will be are shown while the ingredients
 *  are still being typed, because both change the decision and neither is worth
 *  discovering afterwards.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { useScheduleCodes } from "../schedules";
import { useOptimistic } from "../hooks/useOptimistic";
import ModalClose from "./ModalClose";
import { MagnifyingGlass, Trash, Warning, X } from "@phosphor-icons/react";
import { api, errorText, money } from "../api";
import BusyButton from "./BusyButton";
import Checkbox from "./Checkbox";
import SigInput from "./SigInput";
import { useToast } from "./Toast";
import { Product } from "../types";
import InfoHint from "./InfoHint";
import { Combination, because, guessPreparation, settles }
  from "../preparationName";
import { BASES, Ingredient, countedOut, countedUnit, overridden,
  strengthOf, workOut } from "../formulation";
import Select from "./Select";

interface Line {
  product: Product;
  /** What will actually be weighed. Typed, or filled in from the strength. */
  quantity: string;
  /** The prescribed strength, which is what a compound is actually written as:
   *  "hydrocortisone 1% cream, make 50g" is the instruction and 0.5g is what
   *  somebody works out from it. */
  percent: string;
  /** This line is the base, taking up whatever the actives leave. */
  qs: boolean;
  /** Counted out whole rather than weighed. Filled in from the product when
   *  the line is added, and left alone afterwards so a pharmacist who turns
   *  it off for an unusual preparation keeps their answer. */
  counted: boolean;
}

/** A dosage form: what it is, and therefore how its strengths are read. */
interface Shape {
  name: string;
  state: string;
  basis: string;
  unit: string;
  /** Where it can go. The first is the usual one. */
  routes: string[];
  usual_route: string;
  note: string;
}

/** Where a preparation goes, and what the destination demands. */
interface Way {
  name: string;
  says: string;
  /** Anything reaching an eye or a vein must be, and a bench cannot do it. */
  sterile: boolean;
}

interface Quote {
  total_cost: number; effective_schedule: number; can_prepare: boolean;
  short_of: string[];
}

export interface MadeUp {
  product_id: number; name: string; reference: string; batch_number: string;
  expiry_date: string; schedule: number; quantity: number; unit_price: number;
  directions: string; warning: string;
}

export default function MixAtTheCounter(
  { open, onClose, onMade }: {
    open: boolean;
    onClose: () => void;
    /** The preparation, ready to go on the script as a line. */
    onMade: (made: MadeUp) => void;
  },
) {
  const sched = useScheduleCodes();
  const toast = useToast();
  const run = useOptimistic();
  const [name, setName] = useState("");
  const [lines, setLines] = useState<Line[]>([]);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<Product[]>([]);
  const [makes, setMakes] = useState("1");
  const [unit, setUnit] = useState("bottle");
  const [shelfLife, setShelfLife] = useState("30");
  const [directions, setDirections] = useState("");
  const [price, setPrice] = useState("");
  const [keep, setKeep] = useState(false);
  /** How much is being made up, and in what. This is the figure every
   *  percentage is a percentage OF, so nothing can be worked out without it. */
  const [target, setTarget] = useState("");
  /** w/w, w/v or v/v. One per cent is 1g in 100g of a cream and 1g in 100ml of
   *  a solution, so this is asked rather than assumed. */
  const [basis, setBasis] = useState("");
  /** What is being made. Choosing it settles the basis, the unit, the route
   *  and whether a bench can make it at all, so it is one question instead of
   *  four that could disagree with each other. */
  const [form, setForm] = useState("");
  const [forms, setForms] = useState<Shape[]>([]);
  /** Where it goes. A separate question from what it is: the same solution is
   *  a bench job for the mouth and a licensed-unit job for the eye. */
  const [route, setRoute] = useState("");
  const [ways, setWays] = useState<Way[]>([]);
  /** Every form-and-route pair, for reading the name against. */
  const [combos, setCombos] = useState<Combination[]>([]);
  /** Whether a pharmacist has corrected what we read. Once they have, the
   *  reading stops moving under them: a name still being typed would
   *  otherwise re-categorise the preparation they have just put right. */
  const [touched, setTouched] = useState(false);
  /** The correction panel, which is only on screen while it is wanted. */
  const [fixing, setFixing] = useState(false);
  const [quote, setQuote] = useState<Quote | null>(null);
  const first = useRef<HTMLInputElement | null>(null);

  /** THE SUM, RE-RUN AS THEY TYPE. No Calculate button: a button is a thing
   *  somebody forgets to press while a queue waits, and the whole value of
   *  this is that the weight is already there when they look down. The server
   *  works it out again on save and that is what is recorded. */
  const formula = useMemo(() => workOut(
    Number(target) || 0,
    BASES[basis]?.[1] ?? "",
    basis,
    lines.map((l): Ingredient => ({
      name: `${l.product.name} ${l.product.strength ?? ""}`.trim(),
      percent: l.percent.trim() === "" ? null : Number(l.percent),
      qs: l.qs,
      // WITHOUT THIS THE SUM NEVER HEARS ABOUT IT. The row rendered as
      // counted, the box stepped in ones and said "tablets" - and ten tablets
      // still went into the arithmetic as ten millilitres, so a 100ml
      // preparation reported "comes to 10ml" and complained that it did not
      // reconcile. The flag has to reach the function that does the sum, not
      // only the markup that draws the row.
      counted: l.counted,
      calculated: null,
      // A quantity typed by hand is authoritative; one left blank is for the
      // sum to fill in.
      final: l.quantity.trim() === "" ? null : Number(l.quantity),
      unit: "",
      productId: l.product.id,
    }))), [target, basis, lines]);

  /** Whether anybody has said a strength yet. Until somebody does, this is the
   *  old straightforward "so much of this, so much of that" dialog and none of
   *  the percentage machinery should be in their way. */
  /** THE VEHICLE: the ingredient making the rest of the preparation up.
   *
   *  It is the one marked q.s., and it is named for the form far more often
   *  than not -- Aqueous Cream BP, White Soft Paraffin, Syrup BP -- so it
   *  answers when the title has not. */
  const vehicle = lines.find((l) => l.qs)?.product.name ?? "";

  /** WHAT IS BEING MADE, READ RATHER THAN ASKED.
   *
   *  This used to be a select of twenty-five forms, sitting directly under a
   *  Name field into which the pharmacist had just typed "Calamine lotion".
   *  The answer was already on the screen in their own words and we made them
   *  give it again from a list. Every form is a word that goes in the name,
   *  and the pairs are too: "eye drops" names the form and the destination at
   *  once, and the destination is the half that decides whether a counter may
   *  make it at all. */
  const guessed = useMemo(
    () => guessPreparation(name, combos, vehicle),
    [name, combos, vehicle]);

  /** Follow the reading until somebody corrects it, then leave it alone.
   *
   *  The basis comes with it, because the basis is what a percentage means and
   *  a cream measured by volume is not an unusual preparation, it is a
   *  mistake. */
  useEffect(() => {
    if (touched) return;
    // Including the case where there is nothing to read, which is the one
    // that matters: nothing read means nothing known, and `settles` is where
    // that is stated so a guard can hold it.
    const next = settles(guessed);
    setForm(next.form);
    setRoute(next.route);
    setBasis(next.basis);
  }, [guessed, touched]);


  /** The form that was chosen, where one was. */
  const chosen = forms.find((f) => f.name === form);
  /** Where it is going: what was chosen, or the form's usual destination. */
  const going = route || chosen?.usual_route || "";
  const wayObj = ways.find((w) => w.name === going);
  /** What a pharmacist calls this pair.
   *
   *  "Eye drops", not "ophthalmic drops" — the table already holds the spoken
   *  name for every combination that has one, and the heading is read by
   *  somebody checking we understood them, so it has to be in their words.
   *
   *  Declared AFTER `going`, which it reads. Placed before it, this threw on
   *  every render — and did not look like it, because `combos` is empty until
   *  the forms arrive and `find` on an empty array never runs its callback. So
   *  the dialog opened perfectly and fell over the moment the API answered. */
  const saidAs = combos.find(
    (c) => c.form === form && c.route === going)?.called;
  /** A BENCH CANNOT DO STERILE WORK, and the route is what decides it. */
  const refused = wayObj?.sterile
    ? `A ${form} going ${wayObj.says} has to be prepared sterile, under `
      + `conditions a dispensary bench does not have. It can be recorded `
      + `here, but it cannot be made here.`
    : "";

  const byStrength = basis !== "" || lines.some((l) => l.percent.trim() !== "");

  useEffect(() => {
    if (!open || forms.length) return;
    api.get<{ forms: Shape[]; routes: Way[]; combinations: Combination[] }>(
      "/api/compounding/forms")
      .then((r) => {
        setForms(r.forms); setWays(r.routes);
        setCombos(r.combinations ?? []);
      })
      .catch(() => { /* the basis can still be chosen by hand */ });
  }, [open, forms.length]);

  useEffect(() => {
    if (!open) return;
    setName(""); setLines([]); setQuery(""); setHits([]); setMakes("1");
    setUnit("bottle"); setShelfLife("30"); setDirections(""); setPrice("");
    setKeep(false); setQuote(null); setTarget(""); setBasis("");
    setForm(""); setRoute("");
    window.setTimeout(() => first.current?.focus(), 60);
  }, [open]);

  // The ingredients come from stock, so the search is the dispensary's own.
  //
  // THE WHOLE CATALOGUE, NOT THE OVER-THE-COUNTER PART OF IT. This asked for
  // `route=otc`, which is what the dispensary's quick-sale search uses, and the
  // effect was that most of what a pharmacist actually compounds with could not
  // be found at all: hydrocortisone, the textbook example of a compounded
  // active, returned nothing, and a search for "amo" offered two products out
  // of nineteen. Nothing was broken on screen — the list was simply short, which
  // is indistinguishable from a pharmacy that does not stock the thing.
  //
  // There is no safety argument for the filter here. A preparation takes the
  // schedule of its strongest ingredient, which is the rule this dialog exists
  // to apply and which means nothing if a scheduled ingredient cannot be
  // reached; and the endpoint behind it already requires a pharmacist.
  //
  // DROPPING THE ROUTE WAS NOT ENOUGH, AND FOR TWO MONTHS NOBODY COULD SEE IT.
  // This endpoint also narrows to the shop's dispensable departments, so a
  // search here still could not reach a raw material: all three aqueous creams,
  // every glycerine and the whole of MISC and COSMETICS - 8,197 active lines -
  // were unreachable from the bench, aqueous cream being the vehicle most q.s.
  // lines in this pharmacy are made up to. The symptom was the same shortness
  // as before and so read as the same already-fixed bug. `ingredients=1` is
  // the bench saying what it is asking for; see the comment on that filter.
  useEffect(() => {
    const term = query.trim();
    if (term.length < 2) { setHits([]); return; }
    let live = true;
    const t = window.setTimeout(() => {
      api.get<Product[]>(
        `/api/dispensing/products?q=${encodeURIComponent(term)}&limit=8&ingredients=1`)
        .then((r) => { if (live) setHits(r); })
        .catch(() => { if (live) setHits([]); });
    }, 180);
    return () => { live = false; window.clearTimeout(t); };
  }, [query]);

  /** WHAT GOES TO THE SERVER. The weight is what gets drawn out of stock, so
   *  it is taken from the worked-out formula rather than from the box — a line
   *  filled in by the sum has an empty box and would otherwise be sent as
   *  nothing. The strength goes with it, because that is what makes the
   *  formula worth keeping: "1%, and base to make up" can be made at any size,
   *  "0.5g and 49.5g" can only ever be made at fifty grams. */
  const ingredients = useMemo(
    () => lines
      .map((l, i) => {
        const got = formula.ingredients[i];
        const weight = got?.final ?? Number(l.quantity);
        return {
          product_id: l.product.id,
          quantity: Number(weight) || 0,
          percent: l.percent.trim() === "" ? null : Number(l.percent),
          qs: l.qs,
          counted: l.counted,
          calculated: got?.calculated ?? null,
        };
      })
      .filter((l) => l.quantity > 0),
    [lines, formula]);

  // Costed while it is still being typed: the price and the schedule both
  // change what the dispenser decides to do.
  const key = JSON.stringify(ingredients);
  useEffect(() => {
    if (!ingredients.length) { setQuote(null); return; }
    let live = true;
    api.post<Quote>("/api/compounding/at-the-counter/quote", { ingredients })
      .then((q) => { if (live) setQuote(q); })
      .catch(() => { if (live) setQuote(null); });
    return () => { live = false; };
  }, [key]);

  if (!open) return null;

  /** What stops this being made up, in the order somebody would hit it.
   *
   *  THE FORMULA'S OWN BLOCKING FAULTS BELONG HERE. They were shown in the
   *  list of notes and nowhere else, so a preparation whose basis had not been
   *  said — where one per cent could mean 1g in 100g or 1g in 100ml and the
   *  software had been given no way to tell — could still be made up and
   *  labelled. A note is not a stop. */
  const stopped = formula.notes.find((n) => n.level === "blocking");
  const why =
    name.trim().length < 3 ? "Give it a name the patient will read."
      // A STERILE PREPARATION IS NOT A BENCH JOB, and saying so when the form
      // is chosen is worth more than saying it after everything is weighed.
      : refused ? refused
      : !ingredients.length ? "Add what goes into it."
        : stopped ? stopped.says
          : quote && !quote.can_prepare
            ? `Not enough stock: short of ${quote.short_of.join(", ")}.`
            : Number(makes) < 1 ? "Say how many it makes."
              : "";

  async function makeItUp() {
    run({
      shut: onClose,
      work: async () => {

        const made = await api.post<MadeUp>("/api/compounding/at-the-counter", {
          name: name.trim(),
          ingredients,
          makes: Number(makes) || 1,
          unit: unit.trim(),
          shelf_life_days: Number(shelfLife) || 30,
          directions: directions.trim(),
          price: Number(price) || 0,
          keep_formula: keep,
          // The formula itself, so a kept one can be made up at another size
          // without anybody working backwards from the weights first.
          target: Number(target) || null,
          target_unit: BASES[basis]?.[1] ?? "",
          basis,
          form,
          route: going,
        });
        toast.ok(`${made.name} made up as ${made.reference}.`);
        onMade(made);
      },
    });
  }

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true"
         aria-labelledby="mix-title" onClick={onClose}>
      <div className="modal mix-modal" onClick={(e) => e.stopPropagation()}>
        <ModalClose onClose={onClose} />
        {/* WHAT IT IS, TOP FAR RIGHT, worked out rather than asked for.
            It sits in the header because it is the heading of the thing:
            somebody reads it to check we understood them, and does not fill
            it in. That keeps four controls out of the body, which is where
            the ingredients want the room. */}
        <div className="mix-top">
          <div className="mix-titles">
            <h2 id="mix-title">Mix at the counter
              <InfoHint>
                Made up now, from stock. It takes a batch number and an expiry
                of its own, and the schedule of its strongest ingredient. So
                it is dispensed, labelled and recalled like anything else on
                the shelf.
              </InfoHint>
            </h2>
          </div>

          <button type="button"
                  className={`mix-what-chip${chosen ? " is-known" : ""}`
                    + `${refused ? " is-refused" : ""}`}
                  aria-expanded={fixing || !chosen}
                  onClick={() => setFixing(!fixing)}
                  title={chosen
                    ? "What this appears to be. Press to correct it."
                    : "Say what is being made"}>
            {chosen ? (
              <>
                <span className="mix-what-name">
                  {saidAs ?? (wayObj && wayObj.name !== chosen.usual_route
                    ? `${wayObj.name} ${chosen.name}` : chosen.name)}
                </span>
                <span className="mix-what-why">
                  {/* The words that settled it. An assumption nobody can see
                      is one nobody can correct, and this one decides every
                      weight on the bench. */}
                  {touched ? "set by hand"
                    : guessed ? `read from ${because(guessed)}` : "assumed"}
                  {basis ? ` · ${basis}` : ""}
                </span>
              </>
            ) : (
              <>
                <span className="mix-what-name">What is this?</span>
                <span className="mix-what-why">
                  name it, or press to say
                </span>
              </>
            )}
          </button>
        </div>

        {/* The three things the heading stands for, on screen only while
            somebody is putting them right. */}
        {/* ASKED WHILE THE ANSWER IS NOT KNOWN, collapsed once it is.
            WHY THIS IS NOT JUST `fixing`.

            Reported from the counter: "I was not seeing the Q.S. features in
            the UI in the mix modal." They were there, three disclosures down.
            The q.s. button renders only under `byStrength`; `byStrength` is
            true only once a `basis` is set; the basis is set by choosing what
            is being made - and that field lived in here, behind a chip
            reading "What is this?".

            The chip is the right idea and the default was the wrong way
            round. The reading comes from the NAME - type "Calamine lotion"
            and the form, the route and the basis all follow, which is the
            whole point of `guessPreparation`. But a name it cannot read, or
            ingredients added before a name is typed, leaves nothing known,
            and then the one thing on screen about it is a chip that does not
            say it is standing in front of the strengths. Somebody weighing a
            cream never learns the bench can work the vehicle out for them.

            So: while nothing is known the question is on screen, because
            that is when it needs asking. The moment it IS known - read or
            said - this collapses back to the chip and the ingredients get
            the room, which is what the comment above asked for.

            Guarded by `a-mixing-bench-asks-what-it-is-making`. */}
        {(fixing || !chosen) && (
          <div className="mix-fix">
            <div className="field">
              <label htmlFor="mix-form">What is being made</label>
              <Select id="mix-form" value={form} searchable
                      placeholder="not said"
                      options={[
                        { value: "", label: "not said" },
                        ...forms.map((f) => ({ value: f.name, label: f.name })),
                      ]}
                      onChange={(v) => {
                        const picked = forms.find((f) => f.name === v);
                        setTouched(true);
                        setForm(v);
                        // The basis follows the form, and stays changeable for
                        // the preparation that is genuinely unusual.
                        if (picked) setBasis(picked.basis);
                        // AND THE ROUTE GOES BACK TO THIS FORM'S USUAL ONE.
                        // Left alone it carried over: choosing drops, setting
                        // the route to the eye, then changing the form to
                        // cream left an ophthalmic cream nobody asked for —
                        // and that route is the one that refuses the whole
                        // preparation, so the stale half decided the answer.
                        setRoute(picked?.usual_route ?? "");
                      }} />
            </div>
            <div className="field">
              <label htmlFor="mix-route">Goes</label>
              <Select id="mix-route" value={going} disabled={!chosen}
                      placeholder={chosen ? "Select…" : "say what it is first"}
                      onChange={(v) => {
                        setTouched(true);
                        setRoute(v);
                      }}
                      options={(chosen?.routes ?? []).map((r) => {
                        const w = ways.find((x) => x.name === r);
                        return {
                          value: r,
                          label: w ? w.says : r,
                          hint: w?.sterile ? "must be sterile" : undefined,
                        };
                      })} />
            </div>
            <div className="field">
              <label htmlFor="mix-basis">Strengths are</label>
              <Select id="mix-basis" value={basis}
                      placeholder="by weight or volume, not said"
                      onChange={(v) => {
                        setTouched(true);
                        setBasis(v);
                      }}
                      options={[
                        { value: "", label: "by weight or volume, not said" },
                        ...Object.entries(BASES).map(([key, [, , what]]) => ({
                          value: key, label: key, hint: what })),
                      ]} />
            </div>
            {touched && guessed && (
              <button type="button" className="btn ghost small mix-reread"
                      onClick={() => setTouched(false)}
                      title={`Go back to reading it from the name`}>
                Read it from the name again
              </button>
            )}
          </div>
        )}

        {/* TWO COLUMNS, SO NOTHING HAS TO BE SCROLLED TO.
            Stacked, this dialog was seven sections tall and ran past the
            bottom of a laptop screen, so making something up meant scrolling
            down to the price and back up to the quantities. The ingredients
            are the work and take the room; everything that describes the
            finished article stands beside them. */}
        <div className="mix-body">
        <div className="mix-left">
        <div className="field">
          <label htmlFor="mix-name">Name</label>
          <input data-caps id="mix-name" ref={first} value={name} maxLength={200}
                 placeholder="What the label will call it"
                 onChange={(e) => setName(e.target.value)} />
        </div>

        <div className="mix-ingredients">
          {/* INGREDIENTS, AND THE FIGURE EVERY PERCENTAGE IS A PERCENTAGE OF.
              The target sits in this heading rather than in a row of its own
              because it belongs to the arithmetic underneath it, and because
              a row of its own is a row of height the ingredients wanted. */}
          <div className="mix-head">
            <span>Ingredients</span>
            <label className="mix-target-inline" htmlFor="mix-target">
              <span className="muted">Makes up to</span>
              {/* "e.g." on the placeholder because a bare right-aligned 50
                  in a narrow box reads as a figure somebody has already
                  entered, and this is the figure every percentage below is a
                  percentage of. */}
              <input id="mix-target" type="number" min="0" step="0.01"
                     value={target}
                     placeholder="e.g. 50"
                     onChange={(e) => setTarget(e.target.value)} />
              <span className="muted">{chosen?.unit ?? ""}</span>
            </label>
            <span className="muted">From stock</span>
          </div>
          {/* WHAT THE CHOICE ASSUMED, in a sentence a pharmacist can check
              against. An assumption nobody can see is one nobody can correct. */}
          {chosen && (
            <p className={`mix-implies${refused ? " is-refused" : ""}`}>
              {refused || (
                <>
                  A {chosen.name} is {chosen.state}
                  {wayObj ? `, goes ${wayObj.says},` : ","} and is made up{" "}
                  {chosen.basis === "w/w" ? "by weight"
                    : chosen.basis === "v/v" ? "by volume"
                      : "as a weight made up to a volume"}
                  {" — so a strength written as a percentage is "}
                  {chosen.basis}, and it is made up to {chosen.unit}.
                  {chosen.note ? ` ${chosen.note}` : ""}
                </>
              )}
            </p>
          )}

          {byStrength && (
            <div className="mix-cols">
              <span>Ingredient</span>
              <span className="num">Strength</span>
              <span className="num">Worked out</span>
              {/* "Weighing" over a column that may hold a number of tablets
                  is the wrong word for half the rows, and it was the word in
                  the complaint. Each row still says its own unit beside the
                  figure, so the heading only has to cover both. */}
              <span className="num">Quantity</span>
              <span />
            </div>
          )}

          {/* The rows, which take the room the four removed controls were
              using and scroll only once there are more than fit. */}
          <div className="mix-list">
          {lines.map((l, i) => {
            const got = formula.ingredients[i];
            const own = got ? overridden(got) : false;
            const change = (patch: Partial<Line>) => setLines(
              lines.map((x, n) => (n === i ? { ...x, ...patch } : x)));
            return (
              <div className={`mix-line${byStrength ? " by-strength" : ""}`}
                   key={l.product.id}>
                <span className="mix-what">
                  {l.product.name} {l.product.strength}
                  {l.qs && <span className="muted"> · makes up the rest</span>}
                </span>

                {byStrength && (
                  <span className="mix-pc">
                    {/* A BASE HAS NO STRENGTH. It is the remainder, not a
                        proportion, so the field would be a lie. */}
                    {l.qs ? <span className="muted">q.s.</span>
                      : l.counted ? (
                        /* A PERCENTAGE OF A TABLET MEANS NOTHING. It is
                           counted out whole, so the cell says how it is
                           measured instead of offering a field that cannot
                           be answered. */
                        <span className="muted">counted</span>
                      ) : (
                      <input type="number" min="0" step="0.001" value={l.percent}
                             aria-label={`Strength of ${l.product.name} per cent`}
                             placeholder="%"
                             onChange={(e) => change({ percent: e.target.value,
                                                       quantity: "" })} />
                    )}
                  </span>
                )}

                {byStrength && (
                  /* WHAT THE SUM MADE IT, kept visible beside what is being
                     weighed. A quantity somebody chose and a quantity a machine
                     worked out look identical on a shelf, and only one of them
                     is a decision. */
                  <span className="mix-calc num">
                    {l.counted
                      /* SAID, NOT DASHED. There is no sum to show for a
                         tablet counted out whole - which is a reason, and a
                         dash is a mark standing in for a sentence nobody
                         wrote. Its own sibling two cells back already says
                         "counted" in words for the same case; this one did
                         not, and the cell read as a figure withheld rather
                         than as a measurement taken another way. */
                      ? <span className="muted">counted out whole</span>
                      : got?.calculated === null || got?.calculated === undefined
                      ? <span className="muted">nothing yet</span>
                      : <>{got.calculated}<span className="muted">{got.unit}</span></>}
                  </span>
                )}

                {/* HOW MANY, OR HOW MUCH. A tablet goes in whole, so its
                    box steps in ones and is named in tablets - "0.001 of a
                    tablet" is not something a bench can produce. */}
                <span className={`mix-qty-cell${l.counted ? " is-counted" : ""}`}>
                  <input className={`mix-qty${own ? " is-own" : ""}`} type="number"
                         min="0" step={l.counted ? "1" : "0.001"}
                         value={l.qs
                           ? (got?.final ?? "")
                           : (l.quantity !== "" ? l.quantity
                              : (got?.final ?? ""))}
                         readOnly={l.qs}
                         title={own
                           ? `Worked out as ${got?.calculated}${got?.unit}, set `
                             + `to this by hand`
                           : l.counted
                           ? `Counted out whole. These do not come off the `
                             + `q.s. base, so the preparation is still made up `
                             + `to its full size.`
                           : undefined}
                         aria-label={l.counted
                           ? `How many ${l.product.name}`
                           : `How much ${l.product.name}`}
                         onChange={(e) => change({ quantity: e.target.value })} />
                  {l.counted && (
                    <span className="mix-qty-unit">
                      {countedUnit(l.product)}
                    </span>
                  )}
                </span>

                {byStrength && l.counted && (
                  /* The column still exists, because a column that is only
                     sometimes there moves every column after it. */
                  <span />
                )}
                {byStrength && !l.counted && (
                  <button type="button"
                          className={`btn ghost small${l.qs ? " is-on" : ""}`}
                          title={l.qs
                            ? `${l.product.name} is making up the rest`
                            : `Make ${l.product.name} up the rest of the `
                              + `preparation`}
                          aria-pressed={l.qs}
                          onClick={() => change({ qs: !l.qs, percent: "",
                                                  quantity: "" })}>
                    q.s.
                  </button>
                )}

                <button type="button" className="btn ghost small"
                        aria-label={`Take ${l.product.name} out`}
                        onClick={() => setLines(lines.filter((_, n) => n !== i))}>
                  <Trash size={13} />
                </button>
              </div>
            );
          })}
          </div>

          {/* WHAT DOES NOT ADD UP, said as it happens rather than on save.
              Blocking, warning and information are three different things and
              a dialog that renders them alike teaches people to ignore all
              three. */}
          {byStrength && formula.notes.length > 0 && (
            <div className="mix-notes">
              {formula.notes.map((n, k) => (
                <p key={k} className={`mix-note is-${n.level}`}>{n.says}</p>
              ))}
            </div>
          )}

          {byStrength && formula.ingredients.length > 0 && !formula.blocked && (
            <p className="mix-total">
              Comes to <b>{formula.weighed}{BASES[basis]?.[1]}</b>
              {Number(target) > 0 && (
                <span className="muted"> of a {target}{BASES[basis]?.[1]} preparation</span>
              )}
            </p>
          )}
          <div className="mix-find">
            <MagnifyingGlass size={14} />
            <input value={query} placeholder="Add an ingredient…"
                   aria-label="Find an ingredient"
                   onChange={(e) => setQuery(e.target.value)} />
          </div>
          {hits.length > 0 && (
            <div className="mix-hits">
              {hits.filter((h) => !lines.some((l) => l.product.id === h.id)).map((h) => (
                <button key={h.id} type="button" className="product-pick"
                        onClick={() => {
                          setLines([...lines, { product: h, quantity: "",
                                        percent: "", qs: false,
                                        counted: countedOut(h) }]);
                          setQuery(""); setHits([]);
                        }}>
                  <span><b>{h.name}</b> {h.strength}</span>
                  <span className="muted">
                    {h.here ?? h.quantity_on_hand ?? 0} in stock
                    {h.schedule ? ` · ${sched(h.schedule)}` : ""}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        </div>{/* mix-left */}

        <div className="mix-side">
        <div className="mix-row">
          <div className="field">
            <label htmlFor="mix-makes">Makes</label>
            <input id="mix-makes" type="number" min="1" value={makes}
                   onChange={(e) => setMakes(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="mix-unit">Of what</label>
            <input id="mix-unit" value={unit} maxLength={40} placeholder="bottle, pot, sachet"
                   onChange={(e) => setUnit(e.target.value)} />
          </div>
          <div className="field">
            <label htmlFor="mix-shelf">Shelf life</label>
            <input id="mix-shelf" type="number" min="1" value={shelfLife}
                   onChange={(e) => setShelfLife(e.target.value)} />
          </div>
        </div>

        <div className="field">
          <label htmlFor="mix-directions">Directions</label>
          <SigInput id="mix-directions" value={directions} onChange={setDirections}
                    placeholder="What the label tells the patient, e.g. apply bd prn" />
        </div>

        {/* What it costs and what it will be, while it is still being typed. */}
        <div className="mix-sum">
          {/* "Ingredients cost" over a column this width wrapped onto two
              lines while Schedule and Price stayed on one, which pushed this
              figure off the line its neighbours sit on. The panel it is in is
              about the ingredients, so the long version is the title. */}
          <div>
            <span className="mix-sum-label" title="What the ingredients cost">
              Cost
            </span>
            <b>{quote ? money(quote.total_cost) : "none"}</b>
          </div>
          <div>
            <span className="mix-sum-label">Schedule</span>
            <b>{quote ? (quote.effective_schedule
              ? sched(quote.effective_schedule) : "unscheduled") : "none"}</b>
          </div>
          <div className="field">
            <label htmlFor="mix-price">Price</label>
            <input id="mix-price" type="number" min="0" step="0.01" value={price}
                   placeholder={quote ? (quote.total_cost * 2).toFixed(2) : "0.00"}
                   onChange={(e) => setPrice(e.target.value)} />
          </div>
        </div>
        {quote && quote.effective_schedule >= 5 && (
          <p className="fin-note is-warn">
            <Warning size={13} weight="fill" />
            <span>
              A schedule {quote.effective_schedule} ingredient makes this a schedule{" "}
              {quote.effective_schedule} preparation: it is dispensed under those rules,
              and the register records what went into it.
            </span>
          </p>
        )}

        <Checkbox checked={keep} onChange={setKeep}>
          Keep the formula, for the next time it is asked for
        </Checkbox>

        </div>{/* mix-side */}
        </div>{/* mix-body */}

        {why && (
          <p className="disp-blocked"><Warning size={14} weight="fill" /><span>{why}</span></p>
        )}
        <div className="modal-actions">
          <BusyButton className="btn primary" busyLabel="Making it up…"
                      disabled={!!why} onClick={makeItUp}>
            Make it up
          </BusyButton>
        </div>
      </div>
    </div>
  );
}
