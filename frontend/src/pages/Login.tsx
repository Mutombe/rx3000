/** The way into the product, for three different people.
 *
 *  It is one screen because they arrive at the same URL, and one screen with
 *  two panels rather than two routes because the person who came to sign in
 *  and could not is the same person who then needs the reset, and a page load
 *  between those two is where somebody gives up and telephones the pharmacy.
 *
 *    - **Staff signing in.** The common case, so it is the panel that opens and
 *      the field that takes focus.
 *    - **Staff who have forgotten a password.** Answered with the till PIN,
 *      which every one of them already has and which is already rate limited.
 *      There is no email address on a user in this product and there should not
 *      be: it runs on a pharmacy own machines, often with no mail server at all.
 *    - **Somebody who landed here by mistake**, who wants the way back out.
 *
 *  THE SELF-SERVICE DEMO USED TO BE THE THIRD PANEL AND IS NOT OFFERED HERE.
 *
 *  A visitor could name themselves and be handed a four hour account in the
 *  demonstration pharmacy, with no password and nothing switched off. It is
 *  tabled rather than deleted: `services/demo` and the banner that counts a
 *  session down are untouched, and `Settings.DEMOS_OPEN` is what puts the
 *  panel back in front of anybody. What is gone from this screen is the offer,
 *  because a button that starts something the server will refuse is worse than
 *  no button, and an evaluation is being arranged by a person for now.
 */
import { FormEvent, useEffect, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { ArrowLeft, Eye, EyeSlash, GraduationCap, Storefront } from "@phosphor-icons/react";
import { landingFor } from "../session";
import { api, errorText, setToken } from "../api";
import PinInput from "../components/PinInput";
import { User } from "../types";
import { inDesktopApp } from "../hooks/useAppUpdate";

type Panel = "signin" | "reset";

interface Auth { access_token: string; user: User }

export default function Login() {
  const [panel, setPanel] = useState<Panel>("signin");
  // Empty, not "admin".
  //
  // It was prefilled to save a developer three keystrokes, and on a production
  // sign-in page it names an account to everybody who opens it — the same
  // thing the seeded credentials below the card were doing, in a field rather
  // than in a footnote. It also puts the cursor in the wrong place: the
  // person signing in has to clear it before they can type their own name.
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  /** Why the last session ended, if it did.
   *
   *  A 401 redirects here, and the redirect is a page load, which destroys any
   *  toast raised alongside it. So the reason is handed over in session storage
   *  and shown on the screen the person actually lands on, rather than flashing
   *  on the one they are leaving. */
  const [signedOut, setSignedOut] = useState("");
  useEffect(() => {
    try {
      const why = sessionStorage.getItem("rx5000_signed_out");
      if (why) {
        setSignedOut(why);
        sessionStorage.removeItem("rx5000_signed_out");
      }
    } catch { /* private mode: nothing to show, which is fine */ }
  }, []);

  // Reset panel
  const [pin, setPin] = useState("");
  const [newPassword, setNewPassword] = useState("");

  const navigate = useNavigate();
  const location = useLocation();

  /* A demo that ran out sends the operator back here. Kept although this
     screen no longer starts one: `DemoBar` still redirects any session that
     reaches its end, and the alternative is that the last thing the product
     does is look like an ordinary sign-in page and appear to have forgotten
     them. */
  const endedDemo = (location.state as { demoEnded?: boolean } | null)?.demoEnded;

  async function land(res: Auth) {
    setToken(res.access_token);

    // Where to send them depends on what they may do, and the session provider
    // has not mounted yet — it lives inside the protected routes, on the other
    // side of this navigation. So the answer is asked for directly, once.
    //
    // A failure here is not worth stopping a sign-in for: the Command Centre
    // is where everybody used to land, and landing there is a worse first
    // screen for a cashier rather than a broken one.
    let where = "/";
    try {
      const me = await api.get<{ can?: Record<string, boolean>; role?: string }>(
        "/api/auth/me");
      where = landingFor((c) => Boolean(me.can?.[c]), me.role ?? "");
    } catch {
      where = "/";
    }
    navigate(where, { replace: true });
  }

  /** This application's version, or "" in a browser.
   *
   *  Never throws: a sign-in must not fail because the shell could not say
   *  what it is. An older till that cannot answer sends nothing and signs in
   *  exactly as before. */
  async function tillVersion(): Promise<string> {
    if (!inDesktopApp()) return "";
    try {
      const { getVersion } = await import("@tauri-apps/api/app");
      return (await getVersion()) || "";
    } catch { return ""; }
  }

  async function submitSignIn(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      land(await api.post<Auth>("/api/auth/login", {
        username, password,
        // WHAT THIS TILL IS RUNNING, so somebody can answer "which of ours
        // are behind". Empty in a browser, which has no installer. Asked for
        // here rather than sent on every call: a version changes when the
        // application is replaced, and signing in is the first thing that
        // happens after that.
        app_version: await tillVersion(),
      }));
    } catch (err) {
      setError(errorText(err, "That username and password were not accepted."));
    } finally { setBusy(false); }
  }

  async function submitReset(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError("");
    try {
      land(await api.post<Auth>("/api/auth/reset-with-pin", {
        username, pin, new_password: newPassword,
      }));
    } catch (err) {
      setError(errorText(err, "That username and PIN were not accepted."));
      setPin("");
    } finally { setBusy(false); }
  }

  function go(next: Panel) {
    setPanel(next); setError(""); setPassword(""); setPin(""); setNewPassword("");
  }

  return (
    <div className="login-wrap">
      <div className="login-card">
        <div className="brand-lg">
          <span className="brand-lockup" role="img"
                aria-label="RX5000, pharmacy operating system" />
        </div>
        <p data-said className="tag">Pharmacy management, dispensing and point of sale</p>

        {/* Everything between the wordmark and the footer lives in here, and it
            is centred in whatever room is left over. All three panels share one
            card height, so the shortest of them has real slack; split evenly
            above and below it that reads as composition, and dumped underneath
            it reads as a rendering fault. */}
        <div className="login-body">
        {endedDemo && (
          <div className="login-note">
            <b>Your demo has ended.</b> Nothing you entered was thrown away. Ask us
            for an account and you carry on from exactly where you stopped.
          </div>
        )}
        {signedOut && !error && <div className="alert">{signedOut}</div>}
        {error && <div className="error-banner">{error}</div>}

        {panel === "signin" && (
          <form onSubmit={submitSignIn}>
            <div className="field">
              <label htmlFor="lg-user">Username</label>
              <input id="lg-user" value={username} autoFocus autoComplete="username"
                     onChange={(e) => setUsername(e.target.value)} />
            </div>
            <div className="field">
              <label htmlFor="lg-pass">Password</label>
              {/* The eye is inside the field rather than beside it, because a
                  password box people cannot read is where most failed sign-ins
                  on a counter keyboard come from. */}
              <div className="pw">
                <input
                  id="lg-pass"
                  type={showPassword ? "text" : "password"}
                  value={password}
                  autoComplete="current-password"
                  onChange={(e) => setPassword(e.target.value)}
                />
                <button
                  type="button"
                  className="pw-eye"
                  onClick={() => setShowPassword((v) => !v)}
                  aria-pressed={showPassword}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  data-tip={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeSlash size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>
            <button className="login-go" disabled={busy}>
              {busy ? "Signing in…" : "Sign in"}
            </button>
            <button type="button" className="link-btn" onClick={() => go("reset")}>
              I have forgotten my password
            </button>
          </form>
        )}

        {panel === "reset" && (
          <form onSubmit={submitReset}>
            <p className="login-lead">
              Your till PIN sets a new password.
            </p>
            <div className="field">
              <label htmlFor="rs-user">Username</label>
              <input id="rs-user" value={username} autoFocus autoComplete="username"
                     onChange={(e) => setUsername(e.target.value)} />
            </div>
            <div className="field">
              <label>Till PIN</label>
              <PinInput value={pin} onChange={(v) => { setPin(v); setError(""); }} disabled={busy} />
            </div>
            <div className="field">
              <label htmlFor="rs-new">New password</label>
              <div className="pw">
                <input
                  id="rs-new"
                  type={showPassword ? "text" : "password"}
                  value={newPassword}
                  autoComplete="new-password"
                  onChange={(e) => setNewPassword(e.target.value)}
                />
                <button type="button" className="pw-eye"
                        onClick={() => setShowPassword((v) => !v)}
                        aria-pressed={showPassword}
                        aria-label={showPassword ? "Hide password" : "Show password"}>
                  {showPassword ? <EyeSlash size={16} /> : <Eye size={16} />}
                </button>
              </div>
            </div>
            <button className="login-go" disabled={busy || pin.length < 4 || !newPassword}>
              {busy ? "Setting it…" : "Set password and sign in"}
            </button>
            <button type="button" className="link-btn" onClick={() => go("signin")}>
              <ArrowLeft size={13} /> Back to sign in
            </button>
          </form>
        )}

        </div>

        <div className="login-foot login-push">
          <Link to="/welcome"><Storefront size={14} /> What RX5000 does</Link>
          <Link to="/training"><GraduationCap size={14} /> Training material</Link>
        </div>

        {/* The three seeded logins used to be printed here. They were a
            development convenience that shipped, which on a production install
            is a published list of working credentials. The administrator's
            among them. Shown to anybody who opens the sign-in page.

            Nothing replaces them. Somebody who works here has their own
            login, and somebody evaluating the product is shown it by a person
            rather than handed a self-service account. */}
      </div>
    </div>
  );
}
