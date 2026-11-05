/** Setting one machine up, so four-digit codes work on it and nowhere else.
 *
 *  REACHABLE WITHOUT SIGNING IN, ON PURPOSE.
 *
 *  A fresh install has to be enrolled BEFORE anybody can sign in on it - or
 *  the only machine able to vouch for a new till would be one that had already
 *  been vouched for, and the first till in a shop could never be set up at
 *  all. So the code typed here is the credential: single use, five minutes,
 *  and worth nothing once used. See services/terminals.py.
 *
 *  A BROWSER CANNOT BE ENROLLED, AND THIS SCREEN SAYS SO RATHER THAN FAILING.
 *
 *  The enrolment is written to a file beside the application by the desktop
 *  shell. A web page has nowhere to put it that anybody else could not also
 *  write, and a token a page can forge makes the whole claim decorative. So a
 *  browser is told what it is and what to do instead, which is the one case
 *  where somebody would otherwise sit here typing a code that can never work.
 */
import { useEffect, useState } from "react";
import { CheckCircle, Desktop, Warning } from "@phosphor-icons/react";
import { api, errorText, isDesktop, rememberTerminal, setToken,
         terminalToken } from "../api";
import { invokeShell } from "../shellPrinter";
import InfoHint from "../components/InfoHint";

interface Mine {
  enrolled: boolean;
  message: string;
  name?: string;
  till_no?: string;
  machine?: string;
}

export default function EnrolThisMachine() {
  const [mine, setMine] = useState<Mine | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState("");
  const [wrong, setWrong] = useState("");

  /* What this machine already is, asked before anything is typed. "Already
     set up" and "not set up" are different answers and somebody should not
     have to try a code to find out which one they are looking at. */
  useEffect(() => {
    api.get<Mine>("/api/terminals/me")
      .then(setMine)
      // A server that cannot be reached is not an answer about enrolment, and
      // saying "not enrolled" here would be a guess about the wrong thing.
      .catch((e) => setMine({ enrolled: false, message: errorText(e) }));
  }, []);

  async function enrol() {
    setBusy(true);
    setWrong("");
    try {
      const got = await api.post<{ token: string; message: string;
                                   session?: string }>(
        "/api/terminals/claim",
        { code: code.trim().toUpperCase(), machine: navigator.userAgent.slice(0, 120) },
      );
      /* The file is what survives a restart; the global is so the window that
         is already open agrees with it, and the very next request carries the
         enrolment rather than waiting for somebody to reopen the app. */
      const where = await invokeShell<string>("rx5000_enrol", { token: got.token });
      rememberTerminal(got.token);
      /* AND THE MACHINE IS NOW WORKING, not merely enrolled.
       *
       * The enrolment answers with the shop's own session, and taking it here
       * is what means nobody types a password on this counter. Without it the
       * screen would say "this machine is now Till 2" and then send whoever
       * set it up to a login page, which is the thing being removed.
       *
       * The session holds no capability at all and names this terminal, so it
       * is worth exactly what the enrolment is worth - see `the_shop` on the
       * server. Nobody is named at the till until somebody enters a code. */
      if (got.session) setToken(got.session);
      setSaid(`${got.message} Kept in ${where}.`);
      setCode("");
      api.get<Mine>("/api/terminals/me").then(setMine).catch(() => {});
    } catch (e: any) {
      setWrong(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  const ready = code.trim().length >= 6 && !busy;

  return (
    <div className="page enrol-page">
      <header className="page-head">
        <div>
          {/* The explanation hung in a card of its own, under a heading that
              said "Why this exists" and nothing else. A card whose entire
              content is a paragraph about the page is the page explaining
              itself out loud; it belongs on the title, one press away. */}
          <h1>
            Set this machine up
            <InfoHint label="Why this exists">
              A counter is signed in when the shop opens and worked by whoever
              is free, and a four-digit code is what says who is standing at
              it. Four digits are only safe because they are worth nothing away
              from the counter they belong to &mdash; so the pharmacy vouches
              for each machine once, here, and the same four digits typed
              anywhere else are refused. This grants nothing on its own:
              somebody&rsquo;s own code is still needed, and so are their own
              permissions.
            </InfoHint>
          </h1>
          <div className="sub">
            So a four-digit code works here, and only here.
          </div>
        </div>
      </header>

      {!isDesktop ? (
        <section className="card">
          <h3><Warning size={18} /> A browser cannot be set up this way
            <InfoHint label="Why a browser cannot">
              The enrolment is kept in a file beside the installed
              application, and a web page has nowhere to keep it that could
              not also be written by anything else. That is deliberate rather
              than a limitation: if a page could write it, the claim would be
              worth nothing.
            </InfoHint>
          </h3>
          <p className="muted" data-said>
            Sign in with a username and a password here. Codes are for the
            tills in the shop, and each of those is set up from the
            installed application on the machine itself.
          </p>
        </section>
      ) : mine?.enrolled ? (
        <section className="card">
          <h3><CheckCircle size={18} /> Already set up
            <InfoHint label="How to move this machine">
              To move this machine to a different shop or till, an
              administrator withdraws it on the This Till screen and sets it
              up again.
            </InfoHint>
          </h3>
          <p>{mine.message}</p>
        </section>
      ) : (
        <section className="card">
          <h3><Desktop size={18} /> Type the code from the other screen
            <InfoHint>
              An administrator asks for a code on the This Till screen of a
              machine that is already signed in. It changes every few seconds,
              so read it as you type.
            </InfoHint>
          </h3>
          <div className="field-row on-one-line">
            <label className="field">
              <span>Code</span>
              <input
                className="enrol-code"
                value={code}
                autoFocus
                spellCheck={false}
                maxLength={8}
                onChange={(e) => setCode(e.target.value.toUpperCase())}
                onKeyDown={(e) => { if (e.key === "Enter" && ready) enrol(); }}
                placeholder="ABC234"
              />
            </label>
            <button className="btn primary" disabled={!ready} onClick={enrol}>
              {busy ? "Setting up…" : "Set this machine up"}
            </button>
          </div>
          {/* The server's own sentence, shown as written: it distinguishes a
              code that was never offered from one already used and one that
              expired, and each of those has a different next step. */}
          {wrong && <p className="error-banner">{wrong}</p>}
          {said && <p className="enrol-said">{said}</p>}
          {!terminalToken() && mine && !mine.enrolled && !wrong && !said && (
            <p className="muted">{mine.message}</p>
          )}
        </section>
      )}
    </div>
  );
}
