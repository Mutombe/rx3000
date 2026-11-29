/** Every file the product hands over, and what is happening to it.
 *
 *  WHY THIS IS SHARED RATHER THAN PER BUTTON
 *
 *  Ten places in this product fetch a file and every one of them did it the
 *  same way: `await api.blob(...)`, then build a link and click it. Awaited,
 *  silently. A spreadsheet of fourteen thousand patients takes several seconds
 *  to build on the server, and for those seconds the screen did nothing at all
 *  — so the only reasonable conclusion a person can draw is that the button is
 *  broken, and the reasonable thing to do next is click it again. Which asks
 *  the server to build it twice.
 *
 *  A button that cannot say "working" is a button that gets pressed twice.
 *
 *  WHY A LIST AND NOT A SPINNER
 *
 *  A month end is four or five exports in a row: the claims, the unpaid
 *  scripts, the till readings, one spreadsheet per scheme. A spinner on each
 *  button tells somebody the button they are looking at is busy and nothing
 *  about the other three. The list says what is being built, what arrived, and
 *  what failed, in the order it was asked for — and it is the same list
 *  whoever asked.
 *
 *  WHAT IT DELIBERATELY DOES NOT DO
 *
 *  It does not show a percentage. `fetch` cannot report progress on a response
 *  whose length the server does not declare, and these responses are built as
 *  they are streamed, so there is no length to declare. A bar that moves at a
 *  rate unrelated to the work is worse than no bar: it sets an expectation the
 *  product then misses.
 */
import { createContext, CSSProperties, ReactNode, useCallback, useContext,
         useRef, useState } from "react";
import { CheckCircle, DownloadSimple, Warning, X } from "@phosphor-icons/react";

import * as roll from "./shellPrinter";
import { api, errorText } from "./api";

type State = "working" | "arrived" | "failed";

interface Job {
  id: number;
  /** What is being fetched, in the words of whoever asked for it. */
  what: string;
  state: State;
  /** How far along, 0 to 1, or null where the server did not say how big it
   *  is. Null is shown as the bytes received rather than as a guess. */
  share: number | null;
  /** Bytes received so far, which is what is shown when `share` is null. */
  bytes: number;
  /** The file's name once the server has said what it is. */
  filename?: string;
  /** Where the desktop shell put it, where it was the one that saved it. A
   *  browser tab leaves this empty: the browser has its own downloads list and
   *  this has nothing to add to it. */
  saved?: { path: string; folder: string; filename: string; renamed: boolean };
  said?: string;
  startedAt: number;
}

interface Api {
  /** Fetch a file, telling the list about it the whole way.
   *
   *  Returns true when the file arrived, so a caller that wants to say
   *  something else afterwards can. The list has already said the ordinary
   *  things, so most callers ignore it.
   */
  fetchFile: (path: string, what: string, fallback?: string) => Promise<boolean>;
  /** Save bytes this page already built, by the same route. */
  saveBlob: (body: Blob, named: string, what: string) => Promise<boolean>;
  /** The jobs still worth showing. */
  jobs: Job[];
}

const Ctx = createContext<Api | null>(null);

/** How long an arrived file stays on the list.
 *
 *  Long enough to be read by somebody who looked away as they clicked, short
 *  enough that four exports do not leave four notices behind. A failure is not
 *  removed on a timer at all — it has to be dismissed, because it is the one a
 *  person has to do something about. */
const SETTLE_MS = 6000;

export function DownloadProvider({ children }: { children: ReactNode }) {
  const [jobs, setJobs] = useState<Job[]>([]);
  const seq = useRef(0);

  const forget = useCallback((id: number) => {
    setJobs((all) => all.filter((j) => j.id !== id));
  }, []);

  const fetchFile = useCallback(async (path: string, what: string,
                                       fallback?: string) => {
    const id = ++seq.current;
    setJobs((all) => [...all, { id, what, state: "working", share: null,
                                bytes: 0, startedAt: Date.now() }]);
    try {
      const file = await api.blob(path, (bytes, share) => {
        setJobs((all) => all.map((j) =>
          j.id === id ? { ...j, bytes, share } : j));
      });
      const named = file.filename || fallback
        || what.replace(/[^\w.-]+/g, "-");

      // THE DESKTOP SHELL SAVES IT ITSELF.
      //
      // A WebView has no downloads folder, no shelf and no history, so
      // the anchor below either raises a dialog nobody expected or writes
      // the file somewhere nobody looks — and the report from the counter
      // is "I exported it and I cannot see it", which is the worst kind of
      // fault because nothing failed. The shell writes it to the machine's
      // own Downloads folder and says where, so the toast can name the
      // place and offer to open it.
      const saved = await roll.saveToDownloads(named, file.body)
        .catch(() => null);
      if (saved) {
        setJobs((all) => all.map((j) => j.id === id
          ? { ...j, state: "arrived" as State, share: 1,
              filename: saved.filename, saved } : j));
        setTimeout(() => forget(id), SETTLE_MS);
        return true;
      }

      const url = URL.createObjectURL(file.body);
      const link = document.createElement("a");
      link.href = url;
      // THE SERVER NAMES THE FILE. This is for when it does not, and
      // the name has to carry an extension: a file called
      // "Export-as-XLSX" is one Windows will not open, and that is
      // what deriving it from the label gave. The caller knows what it
      // asked for, so the caller supplies the name.
      link.download = named;
      document.body.appendChild(link);
      link.click();
      link.remove();
      // Revoked on a delay: released at once, Safari cancels the download it
      // has not started yet.
      setTimeout(() => URL.revokeObjectURL(url), 10_000);

      setJobs((all) => all.map((j) => j.id === id
        ? { ...j, state: "arrived" as State, share: 1,
            filename: link.download } : j));
      setTimeout(() => forget(id), SETTLE_MS);
      return true;
    } catch (e) {
      setJobs((all) => all.map((j) => j.id === id
        ? { ...j, state: "failed" as State,
            said: errorText(e, "The server could not build it.") } : j));
      return false;
    }
  }, [forget]);

  /** Save bytes this page already has, by the same route as `fetchFile`.
   *
   *  WHY IT HAS TO EXIST. `fetchFile` takes a server path, so anything built
   *  in the browser - a CSV assembled from the rows on screen, an aging
   *  matrix - could not use it and fell back to the anchor-click trick on its
   *  own. In the desktop shell that trick does nothing at all: a WebView has
   *  no downloads folder and no download manager, so the press lands, the
   *  file is built, and nothing whatever happens. Six places did this.
   *
   *  Same shell save, same job on the list, same toast. The only difference
   *  is where the bytes came from. */
  const saveBlob = useCallback(async (body: Blob, named: string,
                                      what: string) => {
    const id = ++seq.current;
    setJobs((all) => [...all, { id, what, state: "working", share: 1,
                                bytes: body.size, startedAt: Date.now() }]);
    try {
      const saved = await roll.saveToDownloads(named, body).catch(() => null);
      if (saved) {
        setJobs((all) => all.map((j) => j.id === id
          ? { ...j, state: "arrived" as State, share: 1,
              filename: saved.filename, saved } : j));
        setTimeout(() => forget(id), SETTLE_MS);
        return true;
      }
      const url = URL.createObjectURL(body);
      const link = document.createElement("a");
      link.href = url;
      link.download = named;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      setJobs((all) => all.map((j) => j.id === id
        ? { ...j, state: "arrived" as State, share: 1,
            filename: named } : j));
      setTimeout(() => forget(id), SETTLE_MS);
      return true;
    } catch (e) {
      setJobs((all) => all.map((j) => j.id === id
        ? { ...j, state: "failed" as State,
            said: errorText(e, "It could not be saved.") } : j));
      return false;
    }
  }, [forget]);

  return (
    <Ctx.Provider value={{ fetchFile, saveBlob, jobs }}>
      {children}
      {jobs.length > 0 && (
        <div className="dl-stack" role="status" aria-live="polite">
          {jobs.map((job) => (
            <div key={job.id} className={`dl-job is-${job.state}`}>
              <span className="dl-mark">
                {job.state === "working" && (
                  // THE SHARE, DRAWN AS THE MARK ITSELF where the server said
                  // how big the file is — which here it always does. Where it
                  // did not, the same mark turns without claiming a position
                  // it does not know.
                  job.share === null
                    ? <span className="dl-spin" />
                    : <span className="dl-ring"
                            style={{ "--share": job.share } as CSSProperties} />
                )}
                {job.state === "arrived" && (
                  <CheckCircle size={16} weight="fill" />
                )}
                {job.state === "failed" && <Warning size={16} weight="fill" />}
              </span>
              <span className="dl-said">
                <b>{job.what}</b>
                <span className="muted">
                  {job.state === "working" && (
                    job.share !== null
                      ? `${Math.round(job.share * 100)}% of `
                        + `${(job.bytes / Math.max(job.share, 0.0001) / 1024)
                            .toFixed(0)} KB`
                      : job.bytes
                        ? `${(job.bytes / 1024).toFixed(0)} KB so far`
                        : "Building it on the server")}
                  {/* WHERE IT WENT, not just that it went. "Saved" is what
                      the counter was already being told while the file was
                      nowhere they could find it. */}
                  {job.state === "arrived" && (job.saved
                    ? `${job.saved.filename} — in ${job.saved.folder}`
                      + (job.saved.renamed
                        ? ". One of that name was already there."
                        : "")
                    : job.filename
                      ? `Saved as ${job.filename}`
                      : "Saved to your downloads")}
                  {job.state === "failed" && job.said}
                </span>
              </span>
              {job.state === "arrived" && job.saved && (
                <button className="dl-open"
                        title={job.saved.path}
                        onClick={() => roll.revealDownload(job.saved!.path)}>
                  Show me
                </button>
              )}
              {job.state === "failed" && (
                <button className="dl-shut" onClick={() => forget(job.id)}
                        aria-label="Dismiss">
                  <X size={13} weight="bold" />
                </button>
              )}
            </div>
          ))}
        </div>
      )}
    </Ctx.Provider>
  );
}

/**
 * Fetch a file and have the product say so.
 *
 * Falls back to fetching without the notices rather than throwing when no
 * provider is above it — a download that works silently is worse than one that
 * announces itself and better than a page that will not render.
 */
export function useDownloads(): Api {
  const ctx = useContext(Ctx);
  if (ctx) return ctx;
  return {
    jobs: [],
    /* THE SAME FALLBACK AS `fetchFile` BELOW: used when a page calls this
       outside the provider, which should not happen and must not throw. */
    saveBlob: async (body, named) => {
      const url = URL.createObjectURL(body);
      const link = document.createElement("a");
      link.href = url;
      link.download = named;
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      return true;
    },
    fetchFile: async (path, what, fallback) => {
      const file = await api.blob(path);
      const url = URL.createObjectURL(file.body);
      const link = document.createElement("a");
      link.href = url;
      link.download = file.filename || fallback
        || what.replace(/[^\w.-]+/g, "-");
      document.body.appendChild(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 10_000);
      return true;
    },
  };
}

/**
 * A line that traces the edge of whatever it is put inside.
 *
 * WHY AN SVG AND NOT A SPINNING DISC
 *
 * A disc beside the label says "something is happening somewhere". A line
 * travelling the button's own perimeter says "this button is working", because
 * it is drawn on the button. It takes the border radius from the element it is
 * in, so it follows the real shape rather than an approximation of it — a
 * rectangle traced around a pill reads as a mistake.
 *
 * Absolutely positioned and not hit-testable, so it changes nothing about the
 * button underneath it.
 */
export function TracingEdge({ radius = 7 }: { radius?: number }) {
  return (
    <span className="trace" aria-hidden="true">
      {/* `pathLength="100"` is what makes this work at any size. Without it
          the dash lengths are in user units, so the same animation crawls on
          a wide button and races on a narrow one, and every caller has to
          know its own perimeter. Normalised, the dash is a percentage of the
          way round whatever it is tracing. */}
      <svg preserveAspectRatio="none">
        <rect x="1" y="1" rx={radius} ry={radius} pathLength={100} />
      </svg>
    </span>
  );
}
