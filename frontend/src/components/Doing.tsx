/** Work the software is doing, while the counter gets on with the next patient.
 *
 *  A dialog that sits on "Cancelling…" is the software making a pharmacist wait
 *  for its own bookkeeping, with a queue behind them. `useOptimisticList`
 *  already argues this for rows in a table; this is the same argument for the
 *  one-off actions that live in a modal — cancel a script, dispense one, put one
 *  on hold. The modal closes on the keystroke. The work carries on here.
 *
 *  WHAT IT GUARANTEES, BECAUSE OPTIMISM WITHOUT THESE IS JUST LYING
 *
 *  It is always visible. Every piece of work in flight is a chip on screen with
 *  a name a person recognises — "Cancelling RX38468" — so nothing is happening
 *  invisibly on somebody's behalf.
 *
 *  It always says what happened. Success and failure both end in a word: the
 *  chip turns and a toast is raised. Silence is never the answer, because the
 *  whole bargain of closing the dialog early is that the answer will find you.
 *
 *  A failure hands the work back. The chip stays, in red, with Try again on it,
 *  and the screen that started the work is told so it can put the script back
 *  where it was. Nothing is retried automatically: a dispensary that quietly
 *  re-sends a dispensing is worse than one that says it did not work.
 *
 *  It does not pretend to be finished. The chip shows real progress — started,
 *  working, done — and the done state lingers for a moment so the eye catches
 *  it, which is the whole of the gamified feel: press, watch it land, carry on.
 */
import { createContext, useCallback, useContext, useMemo, useRef, useState } from "react";
import { ArrowClockwise, Check, Warning, X } from "@phosphor-icons/react";
import { errorText } from "../api";
import { useToast } from "./Toast";
import Orbit from "./Orbit";

type State = "working" | "done" | "failed";

/** Somewhere this piece of work can go, offered rather than taken. */
export interface Offer { label: string; go: () => void }

interface Job {
  id: number;
  /** What a person would call it: "Cancelling RX38468". */
  label: string;
  /** What to say when it lands. Defaults to the label in the past tense. */
  said?: string;
  state: State;
  detail: string;
  run: () => Promise<unknown>;
  /** Put the screen back the way it was, because the work did not happen. */
  undo?: (why: string) => void;
  /** Where this leads, offered rather than taken: a dispensing sent to the till
   *  used to navigate there by itself, which was fine while somebody stood
   *  waiting for it and is theft of the screen once they have moved on. */
  next?: Offer;
  nextOf?: (result: any) => Offer | null;
  /** TAKING IT BACK, FROM WHEREVER THE DISPENSER HAS GOT TO.
   *
   *  Asked for from the counter: "we are having challenges with accessing the
   *  reverse button... the dispense result page just disappears when they
   *  leave that page". A reversal is the one thing a dispenser wants from a
   *  dispensing after they have walked away from it - the medical aid sent a
   *  wrong code, the price was wrong, the patient changed their mind - and
   *  until now the only screen offering it was the one screen that does not
   *  survive a route change.
   *
   *  So it sits on the chip, which does. Red, and it does NOT close the chip
   *  when pressed: the dialog behind it can be cancelled, and a chip that
   *  vanished on the press would take the offer away from somebody who had
   *  not used it. The chip goes when the reversal actually happens - see
   *  `retire`. */
  back?: Offer;
  backOf?: (result: any) => Offer | null;
  /** What this chip is ABOUT, so that undoing the thing somewhere else
   *  retires it. A sale reversed from the claim's own page, from the
   *  dispensing's page or from the console leaves a chip in the corner still
   *  offering to reverse it; `retire` is how those screens say so, and this
   *  is the name they say it by. */
  about?: string;
  aboutOf?: (result: any) => string | null;
  /** WHAT TO SAY WHEN WHAT HAPPENED IS NOT KNOWN UNTIL IT HAS.
   *
   *  `said` is fixed at the press, which is right for work with one
   *  outcome. Pressing Finish on a script opened through Alter has two: the
   *  medicine goes out, or there was nothing left to hand over and only the
   *  correction was written. "Dispensed." is false in the second case, and
   *  a counter told a script was dispensed when it was not is being lied to
   *  about the one fact they will act on.
   *
   *  The same shape as `nextOf`/`backOf`/`aboutOf` beside it: a function of
   *  the result, falling back to `said`. */
  saidOf?: (result: any) => string | null;
}

export interface DoingApi {
  /** Start a piece of work, and get on with the next thing. */
  run: (job: {
    label: string;
    said?: string;
    /** `say` puts a line under the label while the work runs.
     *
     *  A DISPENSING IS FOUR SECONDS AND THREE OF THEM ARE SOMEBODY ELSE'S.
     *  The claim is adjudicated by the funder - measured at 3.2s average,
     *  7.7s at worst - and no amount of engineering here shortens it. What
     *  can change is whether the counter spends those seconds watching a
     *  spinner or bagging the medicine, and that turns on knowing what is
     *  being waited for. "Asking First Mutual Health" is a different
     *  thing to stare at than "Dispensing". */
    run: (say: (what: string) => void) => Promise<unknown>;
    done?: (result: any) => void;
    undo?: (why: string) => void;
    next?: (result: any) => Offer | null;
    back?: (result: any) => Offer | null;
    about?: (result: any) => string | null;
    /** What to say when the outcome decides the word. See `Job.saidOf`. */
    saidOf?: (result: any) => string | null;
  }) => void;
  /** Take the chip away because what it reports has been undone.
   *
   *  "I actually think that each and every time that we reverse a claim, that
   *  toast in the bottom left should disappear. It should retire." A chip
   *  still offering Go to till for a sale that has been withdrawn is an offer
   *  to collect money nobody owes. */
  retire: (about: string) => void;
  /** Whether anything is in flight, for a screen that wants to wait for quiet. */
  busy: boolean;
}

const DoingContext = createContext<DoingApi | null>(null);

let seq = 0;

export function DoingProvider({ children }: { children: React.ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const toast = useToast();
  const timers = useRef<number[]>([]);

  const forget = useCallback((id: number, linger = 2600) => {
    const t = window.setTimeout(
      () => setJobs((all) => all.filter((j) => j.id !== id)), linger);
    timers.current.push(t);
  }, []);

  /** THE CORNER IS NOT A FILING CABINET.
   *
   *  An offer waits until it is taken or put down, which is right - see the
   *  note in `start` - and it means a chip no longer leaves on its own. A
   *  dispensary doing thirty scripts before lunch would stack thirty of them
   *  up the side of the screen, over the very work they were raised from.
   *
   *  So the standing ones are capped, oldest first. Three is how far back a
   *  dispenser plausibly means when they say "the one I just did": the
   *  patient in front of them, the one before, and the one they are still
   *  thinking about. Anything older is reversed from the dispensing's own
   *  page, which is where a reversal lives for the rest of time.
   *
   *  Work still in flight is never trimmed, and nor is a failure: one is
   *  happening and the other is the only record that something did not.
   */
  // ONE. NOT THREE.
  //
  // This held the last three offers, on the reasoning that a dispenser may
  // have two scripts in the air and should be able to reach either. In the
  // room it is a stack of red buttons in the corner, each belonging to a
  // patient who has already left, and the one at the bottom is the one
  // nobody meant: "the only toast that can be at the bottom left corner
  // after dispensary of the recent script ONLY".
  //
  // So the newest offer replaces the one before it. Reaching an older
  // dispensing is what the dispensing history is for, which now carries the
  // same reversal on every claim row - see `DispensingHistory`. A corner of
  // the screen is for the thing just done.
  const STANDING = 1;

  function trim(all: Job[]): Job[] {
    const offered = all.filter((j) => j.state === "done" && (j.next || j.back));
    if (offered.length <= STANDING) return all;
    const dropping = new Set(offered.slice(0, offered.length - STANDING)
                                    .map((j) => j.id));
    return all.filter((j) => !dropping.has(j.id));
  }

  const start = useCallback((job: Job) => {
    setJobs((all) => [...all, job]);
    job.run()
      .then((result: any) => {
        const next = job.nextOf?.(result) ?? null;
        const back = job.backOf?.(result) ?? null;
        const about = job.aboutOf?.(result) ?? null;
        // The word for what actually happened, where the work knows it and
        // the press could not. See `Job.saidOf`.
        const word = job.saidOf?.(result) ?? job.said ?? `${job.label}. Done.`;
        setJobs((all) => trim(all.map((j) => (
          j.id === job.id
            ? { ...j, state: "done" as const, said: word,
                next: next ?? undefined,
                back: back ?? undefined, about: about ?? undefined }
            : j))));
        toast.ok(word);
        // WORK THAT IS FINISHED FADES. AN OFFER WAITS.
        //
        // This used to give somewhere to go nine seconds, on the reasoning
        // that it "stays long enough to be gone to". It is not long enough,
        // and the dispensary is exactly where it is not: the labels are
        // printing, the driver's copy may have opened a print dialog over the
        // whole screen, and the bag is being handed across a counter. By the
        // time the dispenser looks back to press "Nobody at the till? Take it
        // yourself", the button has gone. Pressing where it was does nothing,
        // which reads as the button being broken rather than expired.
        //
        // So an offer stays until it is taken or put down. Nothing else
        // changes: work with nowhere to go still fades on its own, because
        // that is a receipt rather than a question.
        if (!next && !back) forget(job.id, 2600);
        return result;
      })
      .catch((e) => {
        const why = errorText(e);
        setJobs((all) => all.map((j) => (
          j.id === job.id ? { ...j, state: "failed" as const, detail: why } : j)));
        toast.error(why);
        job.undo?.(why);
      });
  }, [forget, toast]);

  /** Named rather than identified by id, because the screen that undoes the
   *  work is not the screen that started it and has never heard of the chip. */
  const retire = useCallback((about: string) => {
    if (!about) return;
    setJobs((all) => all.filter((j) => j.about !== about));
  }, []);

  const api = useMemo<DoingApi>(() => ({
    busy: jobs.some((j) => j.state === "working"),
    retire,
    run: ({ label, said, run, done, undo, next, back, about, saidOf }) => {
      seq += 1;
      start({
        id: seq, label, said, state: "working", detail: "",
        run: () => run((what: string) => setJobs((all) => all.map(
          (j) => (j.id === seq && j.state === "working")
            ? { ...j, detail: what } : j)))
          .then((r) => { done?.(r); return r; }),
        undo, nextOf: next, backOf: back, aboutOf: about, saidOf,
      });
    },
  }), [jobs, start, retire]);

  return (
    <DoingContext.Provider value={api}>
      {children}
      {jobs.length > 0 && (
        <div className="doing" role="status" aria-live="polite">
          {jobs.map((job) => (
            <div key={job.id} className={`doing-chip is-${job.state}`}>
              <span className="doing-icon">
                {/* THE ORB, NOT A SPINNER. A ring turning at a constant
                    rate looks the same at second one and second six, so on a
                    medical aid dispensing - which waits on a switch and then
                    on an administrator - the only thing it can say is "no
                    news". See Orbit.tsx. */}
                {job.state === "working" && <Orbit size={20} title={job.label} />}
                {job.state === "done" && <Check size={13} weight="bold" />}
                {job.state === "failed" && <Warning size={13} weight="fill" />}
              </span>
              <span className="doing-what">
                {/* Past tense once it has landed: a tick beside "Dispensing…"
                    reads as though it were still going. */}
                {job.state === "done" ? (job.said ?? job.label) : job.label}
                {/* WHILE IT WORKS, AND AFTERWARDS IF IT FAILED. The same
                    line serves both: what is being waited for, then why it
                    did not happen. */}
                {job.state === "working" && job.detail && (
                  <span className="doing-why">{job.detail}</span>
                )}
                {job.state === "failed" && job.detail && (
                  <span className="doing-why">{job.detail}</span>
                )}
              </span>
              {job.state === "failed" && (
                <>
                  <button type="button" className="doing-act"
                          onClick={() => {
                            setJobs((all) => all.filter((j) => j.id !== job.id));
                            seq += 1;
                            start({ ...job, id: seq, state: "working", detail: "" });
                          }}>
                    <ArrowClockwise size={12} weight="bold" /> Try again
                  </button>
                  <button type="button" className="doing-act is-quiet"
                          aria-label="Dismiss"
                          onClick={() => setJobs((all) => all.filter((j) => j.id !== job.id))}>
                    <X size={12} weight="bold" />
                  </button>
                </>
              )}
              {job.state === "done" && (job.next || job.back) && (
                <>
                  {job.next && (
                    <button type="button" className="doing-act"
                            onClick={() => {
                              setJobs((all) => all.filter((j) => j.id !== job.id));
                              job.next!.go();
                            }}>
                      {job.next.label}
                    </button>
                  )}
                  {/* THE RED ONE STAYS WHERE IT IS WHEN PRESSED. It opens a
                      dialog that asks for a reason and can be cancelled, so
                      closing the chip here would take the offer away from
                      somebody who then said no. The chip goes when the thing
                      is actually undone, through `retire`. */}
                  {job.back && (
                    <button type="button" className="doing-act is-danger"
                            onClick={() => job.back!.go()}>
                      {job.back.label}
                    </button>
                  )}
                  {/* It waits rather than expiring, so there has to be a way
                      to say no. Without this the tray would carry every offer
                      of the morning. */}
                  <button type="button" className="doing-act is-quiet"
                          aria-label="Dismiss"
                          onClick={() => setJobs((all) => all.filter((j) => j.id !== job.id))}>
                    <X size={12} weight="bold" />
                  </button>
                </>
              )}
              {/* THE LINE GOES ALL THE WAY ROUND NOW, meeting its own tail
                  and starting again, rather than sweeping along the bottom
                  edge and vanishing. A sweep that disappears off one side
                  has a dead moment in it every cycle, and a dead moment in a
                  wait indicator is read as the wait having ended badly. */}
              {job.state === "working" && (
                <span className="doing-trace" aria-hidden="true" />
              )}
            </div>
          ))}
        </div>
      )}
    </DoingContext.Provider>
  );
}

/** The work tray. Outside a provider it runs the work plainly, so a screen
 *  rendered on its own in a test still behaves. */
export function useDoing(): DoingApi {
  const api = useContext(DoingContext);
  const toast = useToast();
  return api ?? {
    busy: false,
    retire: () => undefined,
    run: ({ label, said, run, done, undo, saidOf }) => {
      // THE FALLBACK WITH NO PROVIDER ABOVE IT. There is no chip to write
      // a stage onto, so `say` is a no-op rather than absent - the work
      // must not have to know which of the two it is running under.
      run(() => undefined)
        .then((r) => { done?.(r);
                       toast.ok(saidOf?.(r) ?? said ?? `${label}. Done.`); })
        .catch((e) => { const why = errorText(e); toast.error(why); undo?.(why); });
    },
  };
}
