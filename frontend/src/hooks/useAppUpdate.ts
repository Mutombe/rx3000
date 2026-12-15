/** Is there a newer till application, and does the person want it now?
 *
 *  Until this existed, a pharmacy learned about a new version because somebody
 *  told them, then downloaded an installer and ran it. Six branches and a
 *  release every few weeks is a support call every few weeks.
 *
 *  THREE RULES, AND THEY ARE ALL ABOUT A COUNTER
 *
 *  **Nothing installs by itself IN THE MIDDLE OF A DAY.** A till restarting
 *  on its own during a sale is worse than a till running last month's
 *  version. Mid-session the update is fetched, verified, and then waits —
 *  indefinitely, if that is what the day is like.
 *
 *  **But it installs itself AT LAUNCH**, where that reasoning does not apply:
 *  nothing is on the screen, no bag is on the counter, nobody has even signed
 *  in. The rule above was written about a sale in progress and was then
 *  applied to the one moment there cannot be one.
 *
 *  THAT IS WHY A SHOP RUNS LAST MONTH'S VERSION. Updating took a till
 *  operator noticing a chip, opening it, pressing Download, waiting, and
 *  pressing Install and restart - five acts, mid-shift, for something that
 *  does nothing for the customer in front of them. They did not do it, which
 *  is the correct decision every single time it is put to them. One shop's
 *  tills were several releases behind while another's were current, and
 *  nothing about that was visible to anybody.
 *
 *  **Nothing blocks.** No modal on launch. The offer lives in the top bar
 *  beside the branch, where somebody notices it between customers rather than
 *  being interrupted by it.
 *
 *  **It is silent when there is nothing to say.** No "you are up to date"
 *  toast, no spinner on launch. A notification that appears when nothing has
 *  happened is one people learn to dismiss without reading.
 *
 *  ONLY IN THE DESKTOP SHELL
 *
 *  The browser has no installer to run: it updates by loading the page. Every
 *  call here is behind that check, so nothing is imported or attempted in a
 *  tab.
 */
import { useCallback, useEffect, useRef, useState } from "react";

export type UpdateStage =
  /** Nothing to offer, or not the desktop application. */
  | "none"
  /** A newer version exists and has not been fetched yet. */
  | "available"
  /** Downloading and verifying it. */
  | "fetching"
  /** On disk, verified, waiting for somebody to say when. */
  | "ready"
  /** The install is running; the window is about to close. */
  | "installing"
  /** It did not work, and the message says why. */
  | "failed";

export interface AppUpdate {
  stage: UpdateStage;
  /** The version being offered, once one is known. */
  version: string;
  /** What is in it, as published with the release. */
  notes: string;
  /** Set when `stage` is "failed". */
  error: string;
  /** Bytes fetched so far, for the progress line. */
  progress: number;
  /** Fetch and verify it. Safe to call twice. */
  /** Resolves true when the bytes arrived, false when they did not. */
  download: () => Promise<boolean>;
  /** Install and restart. Only meaningful once ready. */
  install: () => Promise<void>;
  /** Ask again now. */
  check: () => Promise<void>;
  /** Whether the last check could run at all, and what it found. */
  result: CheckResult;
  /** When it last ran. Null before the first attempt. */
  checkedAt: Date | null;
  /** The version installed on this machine, from Tauri. "" in a browser. */
  installed: string;
}

/** Is this the Tauri shell rather than a browser tab? */
/** What the last check actually did.
 *
 *  Separate from `stage`, which is about what the user is offered. This is
 *  about whether the machinery works at all, and it exists because for five
 *  releases those two questions had one answer between them: a check that threw
 *  and a check that found nothing both came out as "none", so a till that could
 *  never update itself was indistinguishable from one that was up to date.
 */
export type CheckResult =
  | "never"        // has not run yet
  | "current"      // ran, nothing newer
  | "offered"      // ran, there is something newer
  | "failed";      // could not run. See `error`

export function inDesktopApp(): boolean {
  return typeof globalThis !== "undefined"
    && "__TAURI_INTERNALS__" in (globalThis as object);
}

/** How often to look. Four hours: often enough that a pharmacy is never more
 *  than half a day behind, rare enough to be invisible. */
const EVERY_MS = 4 * 60 * 60 * 1000;

/** How long after a window opens a restart still costs nobody anything.
 *
 *  Three minutes: long enough for the check and a 6MB download on a Zimbabwean
 *  line, short enough that it cannot reach into somebody's morning. Past it
 *  the update is on disk and waits to be asked for, which is the old
 *  behaviour and the right one once the day has started. */
const QUIET_MS = 3 * 60 * 1000;

export function useAppUpdate(): AppUpdate {
  const [stage, setStage] = useState<UpdateStage>("none");
  const [result, setResult] = useState<CheckResult>("never");
  /** The version of the application actually running on this machine.
   *
   *  Asked of Tauri rather than tracked here, so it is the number the installer
   *  wrote and not a number this code believes. It is what somebody means when
   *  they ask what version they are on, and until now nothing on screen could
   *  tell them. */
  const [installed, setInstalled] = useState("");
  const [checkedAt, setCheckedAt] = useState<Date | null>(null);
  const [version, setVersion] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState(0);
  /** The Update object from the plugin, kept so `download` and `install` act
   *  on the one that was found rather than looking again. */
  const found = useRef<any>(null);

  /** When this window opened. An update that arrives within a few minutes of
   *  that is arriving at a till nobody is using yet. */
  const launched = useRef(Date.now());

  const check = useCallback(async () => {
    if (!inDesktopApp()) return;
    try {
      const { check: ask } = await import("@tauri-apps/plugin-updater");
      const update = await ask();
      setCheckedAt(new Date());
      if (!update) {
        // Nothing newer. Deliberately silent — see the note at the top.
        setStage("none");
        setResult("current");
        return;
      }
      found.current = update;
      setVersion(update.version ?? "");
      setNotes((update.body ?? "").trim());
      setStage("available");
      setResult("offered");
      // FETCHED WITHOUT BEING ASKED. Bytes onto a disk: nothing restarts,
      // nothing is interrupted, and the install - whenever it is - is then
      // instant instead of a wait somebody is standing through.
      const got = await download();
      if (!got) return;
      // AND INSTALLED, IF THIS TILL HAS ONLY JUST OPENED.
      //
      // The window is deliberately short. On a good line the download is
      // seconds and the restart happens before anybody has signed in; on a
      // bad one it is minutes, by which time somebody is working and this
      // must not touch them. Then it waits in the top bar as it always did.
      if (Date.now() - launched.current < QUIET_MS) await install();
    } catch (e: any) {
      // Still silent on screen: a pharmacy on a bad line should not get a
      // banner about something they cannot act on, and the till goes on
      // working and asks again later.
      //
      // But the reason is KEPT. Throwing it away is what let a till that had
      // never been able to update itself look identical to one that was up to
      // date, for five releases — the check was failing on an ACL permission
      // the webview did not have, and `void e` discarded the only evidence.
      setCheckedAt(new Date());
      setStage("none");
      setResult("failed");
      setError(String(e?.message ?? e ?? "The check could not run."));
    }
  }, []);

  /** Whether the bytes actually arrived. Returned rather than inferred from
   *  the stage: an install run after a failed download throws on a file that
   *  is not there, and the till would show "the update could not be
   *  installed" about a download that was what really failed. */
  const download = useCallback(async (): Promise<boolean> => {
    const update = found.current;
    if (!update) return false;
    setStage("fetching");
    setProgress(0);
    try {
      let got = 0;
      await update.download((event: any) => {
        if (event?.event === "Progress") {
          got += event.data?.chunkLength ?? 0;
          setProgress(got);
        }
      });
      setStage("ready");
      return true;
    } catch (e: any) {
      setError(String(e?.message ?? e ?? "The update could not be downloaded."));
      setStage("failed");
      return false;
    }
  }, []);

  const install = useCallback(async () => {
    const update = found.current;
    if (!update) return;
    setStage("installing");
    try {
      await update.install();
      // Windows hands over to the installer and closes this process. On the
      // platforms that do not, the restart has to be asked for.
      const { relaunch } = await import("@tauri-apps/plugin-process");
      await relaunch();
    } catch (e: any) {
      setError(String(e?.message ?? e ?? "The update could not be installed."));
      setStage("failed");
    }
  }, []);

  useEffect(() => {
    if (!inDesktopApp()) return;
    import("@tauri-apps/api/app")
      .then(({ getVersion }) => getVersion())
      .then(setInstalled)
      .catch(() => setInstalled(""));
    check();
    const timer = window.setInterval(check, EVERY_MS);
    return () => window.clearInterval(timer);
  }, [check]);

  return { stage, result, checkedAt, installed, version, notes, error, progress,
           download, install, check };
}
