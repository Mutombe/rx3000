/** Where the API lives.
 *
 *  Empty in development, where Vite proxies /api to the backend on the same
 *  origin. In a hosted deployment the static site and the API are two different
 *  services on two different hostnames, so a relative path would 404 on every
 *  request: the site would build, deploy, and be completely dead.
 *
 *  Trailing slash stripped, because `${BASE}/api/x` with a trailing slash gives
 *  a double slash that some proxies redirect and others reject.
 */
const BASE = resolveBase();

function resolveBase(): string {
  // The desktop shell injects the pharmacy's own server before any page script
  // runs. It wins over the build-time value, because a till on the premises
  // talks to the box in the back office, not to whatever host this bundle was
  // built against.
  // Either spelling: the Rust shell and this bundle ship together in an
  // installer, but a desktop build from before the RX5000 rename still injects
  // the old global, and reading only the new name would drop that machine back
  // to a localhost default it was explicitly configured away from.
  const shell = globalThis as any;
  const fromShell = shell.__RX5000_SERVER__ ?? shell.__RX3000_SERVER__;
  if (typeof fromShell === "string" && fromShell.trim()) {
    return fromShell.trim().replace(/\/$/, "");
  }
  // OPTIONAL CHAINING BECAUSE NOT EVERY CALLER IS VITE. `import.meta.env`
  // is undefined under a plain node import, and reading a key off it
  // throws before this module has done anything - which took down a
  // measurement script that only wanted the label layout. The value is
  // the same under Vite; this only stops the crash outside it.
  return (import.meta.env?.VITE_API_BASE ?? "").replace(/\/$/, "");
}

/** True when running inside the desktop shell rather than a browser tab. */
/** The branch being looked at, for somebody who may see more than one.
 *
 *  Session storage rather than local: a branch switched to in order to answer
 *  one question must not still be in force next Monday, quietly scoping a
 *  morning's work to a shop nobody is standing in. Closing the tab forgets it.
 *
 *  One value, which may name SEVERAL branches as `3,7`. See `viewingBranches`
 *  below for why the comma-separated string is the stored form rather than
 *  something parsed into a list and re-joined on every request.
 */
const VIEWING = "viewing_branch";

export function viewingBranch(): string {
  try {
    return sessionStorage.getItem(VIEWING) ?? "";
  } catch {
    // A browser with storage blocked still has to work; it simply cannot
    // remember the choice between page loads.
    return "";
  }
}

/** Look at one branch, or "" for everything this person may see.
 *
 *  Kept because it is the single-branch case said plainly, and because the
 *  stored value has always been the header's own string. `viewBranches` is
 *  the general form.
 */
export function viewBranch(id: string) {
  try {
    if (id) sessionStorage.setItem(VIEWING, id);
    else sessionStorage.removeItem(VIEWING);
  } catch { /* see above */ }
}

/** The branches being looked at, as ids. An empty list is the whole group.
 *
 *  THE STORED VALUE IS THE HEADER, which is why there is no parsing to keep
 *  in step with the server: what is in session storage is exactly what goes
 *  out as `X-Branch`, and the server intersects it with what the token
 *  allows. A list here can therefore never widen anybody's reach - the worst
 *  a hand-edited value does is show its author what they already had.
 */
export function viewingBranches(): string[] {
  return viewingBranch().split(",").map((x) => x.trim()).filter(Boolean);
}

/** Look at these branches, or none of them for the whole group. */
export function viewBranches(ids: string[]) {
  viewBranch(ids.filter(Boolean).join(","));
}

/** Who is standing at this keyboard, signed by the server.
 *
 *  A till is signed in when the shop opens and used by whoever is free, so the
 *  session says which machine and the actor says which person. See
 *  `backend/app/services/at_the_counter.py` for the whole reasoning.
 *
 *  SESSION storage, not local, and for exactly the reason `VIEWING` above is:
 *  a person who stood at this till on Friday must not still be the recorded
 *  actor when the machine is opened on Monday. A closed tab forgets, which is
 *  the honest default for "who is here now".
 *
 *  Never a credential. It names somebody; it opens nothing. The session token
 *  is untouched by a hand-over, which is what stops four digits becoming a
 *  twelve-hour login.
 */
const ACTOR = "actor";
/** The same person's id, in the clear, beside the signed token.
 *
 *  The token is opaque on purpose - it is signed, not encoded - so a screen
 *  that needs to say WHO cannot read it. The id is kept alongside it for the
 *  one thing a screen genuinely needs it for: a sale held on the till while
 *  the line is down, which has to carry the name in its own payload because
 *  a header minted now would have expired by the time it is flushed.
 *
 *  Not a credential and not trusted as one. The server never reads this; it
 *  reads the signed token, and the one place a bare id is accepted in a body
 *  is a replayed offline sale, where it is recorded as `named` rather than
 *  `confirmed` precisely because nothing has verified it. */
const ACTOR_ID = "actor_id";

export function actingToken(): string {
  return readSession(ACTOR) ?? "";
}

/** The named person's id, or 0 when nobody has named themselves. */
export function actingPersonId(): number {
  return Number(readSession(ACTOR_ID) ?? "") || 0;
}

/** Name somebody, or clear the name.
 *
 *  `id` is omitted when the server merely renews a token it already issued,
 *  because the subject has not changed and overwriting it with nothing would
 *  lose the name a held sale needs. */
export function setActing(token: string | null, id?: number | null) {
  writeSession(ACTOR, token || null);
  if (!token) writeSession(ACTOR_ID, null);
  else if (id != null) writeSession(ACTOR_ID, String(id));
  for (const l of actorWatchers) l();
}

const actorWatchers = new Set<() => void>();

/* A till that locks has nobody standing at it. Registered here rather than
   imported by the gate, because the gate is imported BY this module and the
   other direction would be a cycle. */
clearTheActorOnLock(() => setActing(null));

/** Told when the named person changes, so a name on screen cannot go stale. */
export function watchActing(listener: () => void) {
  actorWatchers.add(listener);
  return () => { actorWatchers.delete(listener); };
}

export const isDesktop =
  typeof (globalThis as any).__RX5000_SERVER__ === "string" ||
  typeof (globalThis as any).__RX3000_SERVER__ === "string";

/** This machine's enrolment, where the pharmacy has vouched for it.
 *
 *  Injected by the desktop shell from `terminal.txt` before any page script
 *  runs, exactly as the server address is, so the first request of the session
 *  already carries it rather than acquiring it a moment later.
 *
 *  A BROWSER HAS NO TERMINAL, AND THAT IS THE RULE RATHER THAN A GAP.
 *
 *  A four-digit code is only defensible because it is worth nothing away from
 *  the counter it belongs to, and nothing in a request says where the counter
 *  is - so the shop says it once, per machine, and only the shell can hold the
 *  answer. There is deliberately no browser fallback and nothing in local
 *  storage: a token a page could write is a token anybody could write, which
 *  would make the whole claim decorative. A browser therefore asks for a
 *  username and a password, which is what it did before any of this existed.
 */
export function terminalToken(): string {
  const held = (globalThis as any).__RX5000_TERMINAL__;
  return typeof held === "string" ? held.trim() : "";
}

/** Told the shell has just been enrolled, so the next request carries it.
 *
 *  The shell writes the file and this sets the same global the shell would
 *  have injected at startup, so a machine enrolled at 9am does not have to be
 *  restarted before codes work on it. The file is what survives the restart;
 *  this is only so the running window agrees with it. */
export function rememberTerminal(token: string) {
  (globalThis as any).__RX5000_TERMINAL__ = token;
}

/** Take the shop's own session on a machine the pharmacy has vouched for.
 *
 *  WHAT THIS IS FOR
 *
 *  A till does not belong to a person. The machine is enrolled once, by
 *  somebody who could already sign in, and from then on it holds a session
 *  belonging to the shop: it can read, it holds no capability at all, and
 *  every write asks for a four-digit code. See `services/the_shop` on the
 *  server for why the parent is the shop and not the administrator who
 *  enrolled it.
 *
 *  So a till never shows a login page. It is called in three places:
 *
 *   * signing out, where the next person should find a working counter
 *     rather than a password box;
 *   * a 401, which on a till means a person's session ran out underneath the
 *     machine - the till drops back to the shop rather than to the door;
 *   * startup, if the stored session has gone.
 *
 *  Returns false on a browser, on a machine that was never enrolled, and on
 *  one whose enrolment has been withdrawn from head office. All three should
 *  end at a username and a password, which is what the caller does next.
 *
 *  Bare `fetch` rather than `request`, because `request` is what calls this
 *  on a 401 and a 401 inside the 401 handler is a loop.
 */
export async function takeTheShopSession(): Promise<boolean> {
  const machine = terminalToken();
  if (!machine) return false;
  try {
    const res = await fetch(`${BASE}/api/terminals/session`, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Terminal": machine },
      body: "{}",
    });
    if (!res.ok) return false;
    const got = await res.json();
    if (typeof got?.session !== "string" || !got.session) return false;
    // `setToken` clears the named person as part of its job, which is right
    // here: the shop's session has nobody standing at it until somebody
    // enters a code.
    setToken(got.session);
    return true;
  } catch {
    // Offline. A till with no session and no line cannot be helped from here;
    // the caller sends it to the door, where the stored sentence explains.
    return false;
  }
}

/** The same base, for code that does not go through `request` — the portals
 *  deliberately use bare fetch so they carry none of the staff session logic. */
export const apiBase = BASE;

import { readSession, readStored, writeSession, writeStored } from "./storage";
import { clearTheActorOnLock, lockGate } from "./lockGate";

let token: string | null = readStored("token");

export function setToken(t: string | null) {
  token = t;
  writeStored("token", t);
  if (t === null) {
    // The session is over, by logging out or by the token expiring, so the
    // per-session layout goes with it. A shared till must not hand the next
    // person a sidebar the last one dragged, and "until the tab closes" is not
    // the same thing as "until this session ends".
    try { sessionStorage.removeItem("rx5000_rail_width"); } catch { /* private mode */ }
    document.documentElement.style.removeProperty("--rail-user");
    // And nobody is standing here any more. A named person outliving the
    // session they were named in would attribute the next sign-in's first
    // action to whoever was last at the counter.
    setActing(null);
  }
}

export function getToken() {
  return token;
}

/** Turn whatever the server put in `detail` into a sentence a person can act on.
 *
 *  FastAPI reports validation failures as an array of objects, one per field.
 *  Stringifying that put raw JSON on screen — the reader saw
 *  `[{"type":"missing","loc":["body","quantity"],...}]` and learned nothing from
 *  it except that something had gone wrong. The field name and the reason are
 *  the only parts that help, so those are what is shown.
 */
function readableDetail(detail: unknown): string | null {
  if (detail == null) return null;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    // A validation error about a *path* segment is not something the reader can
    // fix: they did not type the URL, the application built it. Showing them
    // "Path → authorisation should be a valid integer" hands a pharmacist a
    // developer's sentence about a value they never chose. It is almost always a
    // route the server does not have — most often because the server is running
    // older code than the screen calling it.
    if (detail.some((d: any) => Array.isArray(d?.loc) && d.loc[0] === "path")) {
      return "That address was not understood by the server. If this has just "
        + "started happening, the server may be running an older version than "
        + "this screen.";
    }
    const parts = detail.map((d: any) => {
      if (typeof d === "string") return d;
      // `loc` is ["body", "field", ...]; the last segment names the field, and
      // the "body"/"query" prefix is plumbing the reader did not ask about.
      const loc = Array.isArray(d?.loc)
        ? d.loc.filter((x: unknown) => x !== "body" && x !== "query").join(" → ")
        : "";
      const raw = typeof d?.msg === "string" ? d.msg : "is not valid";
      // Pydantic writes for a developer: "Field required", "Input should be a
      // valid integer". A person filling in a form needs the field named the
      // way it is labelled on screen, and the requirement in plain words.
      const msg = raw
        .replace(/^Field required$/i, "is required")
        .replace(/^Input should be /i, "should be ")
        .replace(/^Value error, /i, "")
        .replace(/^String should have at least (\d+) characters?$/i, "cannot be empty")
        .replace(/^ensure this value /i, "must ");
      const field = loc
        .replace(/_/g, " ")
        .replace(/\bid\b/gi, "")
        .trim();
      const label = field ? field.charAt(0).toUpperCase() + field.slice(1) : "";
      return label ? `${label} ${msg}`.replace(/\s+/g, " ").trim() : msg;
    });
    // More than a couple of field errors at once is a form problem, not a
    // sentence — name the first and say how many others there are.
    return parts.length <= 2
      ? parts.join("; ")
      : `${parts[0]} (and ${parts.length - 1} other fields)`;
  }
  if (typeof detail === "object") {
    const d = detail as any;
    if (typeof d.message === "string") return d.message;
    if (typeof d.msg === "string") return d.msg;
  }
  return null;
}

/** Details that a framework produced rather than a person.
 *
 *  FastAPI answers an unknown address with `{"detail": "Not Found"}`. That is
 *  technically a message and practically none: it beat the carefully worded
 *  fallback simply by existing, so a missing endpoint told a pharmacist "Not
 *  Found" and left them looking for a record that was never the problem.
 *  Anything on this list is treated as though the server said nothing.
 */
const EMPTY_DETAILS = new Set([
  "not found", "method not allowed", "internal server error",
  "unprocessable entity", "bad request", "forbidden", "unauthorized",
  "conflict", "error", "failed",
]);

function isUseless(detail: string): boolean {
  return EMPTY_DETAILS.has(detail.trim().toLowerCase().replace(/[.!]$/, ""));
}

/** A sentence for a response that did not explain itself.
 *
 *  `path` matters more than it looks. A 404 means two completely different
 *  things: a record that has been deleted, and an address that does not exist
 *  because the front end is asking for the wrong one. Telling a pharmacist
 *  "that record no longer exists" when the truth is that we shipped a typo
 *  sends them looking for a data problem they will never find, which is
 *  exactly what happened with the switch log, where the URL was missing its
 *  /api prefix and the screen blamed the data.
 *
 *  The heuristic is deliberately simple: an address ending in a collection
 *  (no trailing identifier) cannot have had "the record" deleted, so a 404
 *  there is a fault in the software rather than in the data.
 */
function statusWording(status: number, path = ""): string {
  if (status === 400) return "That request was not valid. Check the values and try again.";
  if (status === 403) return "You do not have permission to do that.";
  if (status === 404) {
    const tail = path.split("?")[0].replace(/\/+$/, "").split("/").pop() ?? "";
    const looksLikeARecord = /^\d+$/.test(tail);
    return looksLikeARecord
      ? "That record no longer exists."
      : "That part of the system could not be reached. This is a fault on our "
        + "side rather than anything you did, so please report it.";
  }
  if (status === 405) {
    return "That action is not allowed here. This is a fault on our side; please report it.";
  }
  if (status === 409) return "Someone else changed this first. Reload and try again.";
  if (status === 413) return "That file is too large to upload.";
  if (status === 422) return "Some of the details were not accepted. Check the highlighted fields.";
  if (status === 429) return "Too many requests just now. Wait a moment and retry.";
  if (status === 502 || status === 503 || status === 504)
    return "The server is not responding. It may be starting up, so try again shortly.";
  if (status >= 500) return "Something went wrong at the server. Please try again.";
  return `The request was refused (${status}).`;
}

/** Put the technical detail where a developer will find it, and nowhere else.
 *
 *  The person at the counter needs one sentence they can act on. Everything
 *  that helps diagnose the fault — the method, the address, the status, the
 *  raw body — belongs in the console, where it is available when someone goes
 *  looking and invisible when they are serving a customer. Putting either one
 *  in the other's place is how you end up with a stack trace in a toast, or a
 *  bug report that says only "it did not work".
 */
function logFailure(
  method: string, path: string, status: number, raw: unknown, shown: string,
) {
  // One console.error, not a group. A collapsed group is not reliably captured
  // by tooling that watches the console, and a diagnostic nobody can capture is
  // only half a diagnostic.
  //
  // The same reasoning applies to the payload, which is why what the server said
  // is now in the message itself. Passing it only as an object argument reads
  // perfectly in DevTools and captures as the literal text "[object Object]" —
  // so the log line that exists to carry technical detail carried none. The
  // object is still passed for interactive inspection.
  const detail = typeof raw === "string"
    ? raw
    : (() => { try { return JSON.stringify(raw); } catch { return String(raw); } })();
  console.error(
    `[RX5000] ${method} ${path} -> ${status}`
    + ` | server said: ${(detail ?? "").slice(0, 300) || "(nothing)"}`
    + ` | user saw: ${shown}`,
    { status, method, path, serverSaid: raw, shownToUser: shown },
  );
}

export class ApiError extends Error {
  status: number;
  /** The server's own name for this refusal, where it sent one.
   *
   *  A refusal used to arrive as a sentence and nothing else, so the only
   *  thing a screen could do with it was print it. A dispenser standing in
   *  front of a patient was shown "it cannot be revised as a whole. Correct
   *  the line itself, or reverse the dispensing first" - two ways out, named
   *  and neither offered.
   *
   *  A handler that wants to ACT on a particular refusal had the choice of
   *  matching the sentence, which breaks the first time somebody improves
   *  the wording, or doing nothing. `code` is the stable half: FastAPI's
   *  `detail` may be an object, and when it carries a `code` it lands here
   *  while `message` goes on being the words a person reads.
   *
   *  Empty for every refusal that does not name itself, which is most. */
  code: string;
  /** The rest of a named refusal, for a handler that needs the particulars.
   *
   *  `code` says which refusal this is; this is what it was about. Kept as
   *  the server's own object rather than unpacked into fields, because
   *  every refusal that names itself carries something different and this
   *  class should not have to know them all. */
  detail: Record<string, unknown>;
  constructor(status: number, message: string, code = "",
              detail: Record<string, unknown> = {}) {
    super(message);
    this.status = status;
    this.code = code;
    this.detail = detail;
  }
}

/** How long to keep trying a read while the server is coming up.
 *
 *  The host takes the better part of a minute to start a stopped service.
 *  Five attempts over roughly forty seconds covers that; past it, something
 *  else is wrong and saying so is more use than waiting longer. */
const WAKE_ATTEMPTS = 5;
const WAKE_BACKOFF_MS = [1_000, 3_000, 6_000, 12_000];

/** The shapes a proxy makes when nothing is listening behind it yet.
 *
 *  Not 500: that is the application answering, badly, and it will answer badly
 *  again. Retrying it only delays the message. */
function stillWaking(status: number): boolean {
  return status === 0 || status === 502 || status === 503 || status === 504;
}

const napTime = (ms: number) => new Promise((go) => setTimeout(go, ms));

/** Who is asking, from where, as whom, on what — on EVERY call that leaves here.
 *
 *  WHY THIS IS A FUNCTION AND NOT FIVE LINES INSIDE `request`.
 *
 *  It was five lines inside `request`, and `request` is not the only thing
 *  that calls `fetch`. `blob` — which every export, every printed report and
 *  every downloaded document goes through — built its own header object
 *  carrying the Authorization and nothing else, and `prefetch` did the same.
 *
 *  So the branch picker worked on every screen and stopped at the moment
 *  somebody pressed Export. The server saw no `X-Branch`, found no single
 *  shop in force, and fell back to the business's own details — which at a
 *  group whose head office IS one of the shops reads as that shop. Standing
 *  in Chinamano, every spreadsheet and every PDF came out headed Central
 *  Avenue, and nothing anywhere said why.
 *
 *  The comment on `X-Branch` below had already said what would happen: "a
 *  branch that applies to the dashboard but not to the report opened from it
 *  gives two different answers and explains neither." It was right, and the
 *  reason it happened anyway is that there were two copies of the header
 *  list. There is one now.
 */
function sessionHeaders(stepUp?: string): Record<string, string> {
  return {
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...(stepUp ? { "X-Step-Up": stepUp } : {}),
      /* Which branch this person is looking at, where they have a choice.
         On every request rather than the screens that appear to need it: a
         branch that applies to the dashboard but not to the report opened from
         it gives two different answers and explains neither.

         The server intersects this with what the token allows, so it can only
         ever narrow — sending it by hand cannot reach a branch somebody does
         not already hold. */
      ...(viewingBranch() ? { "X-Branch": viewingBranch() } : {}),
      /* Who is standing at the keyboard, where somebody has said.
         On reads as well as writes, deliberately: the name on screen and the
         roster behind the prompt are both reads, and a header that appeared
         only on writes would mean the till could not show whose name it is
         about to record. The server treats an actor as naming, never as
         granting - it can only ever narrow what is permitted, because
         authority follows the named person and not the session. */
      ...(actingToken() ? { "X-Actor": actingToken() } : {}),
      /* Which machine this is, where the pharmacy has vouched for it.
         Sent on every request rather than only where a code is offered: the
         server decides whether a name already confirmed is still good here,
         and a header that appeared only on the unlock call would let a
         confirmation minted at the till be carried off the shop floor for the
         twenty minutes it lives. It grants nothing on its own - see
         services/terminals.py - so there is nothing to withhold. */
      ...(terminalToken() ? { "X-Terminal": terminalToken() } : {}),
  };
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  stepUp?: string,
  /** Which go this is. See WAKE_ATTEMPTS. */
  attempt = 0,
): Promise<T> {
  /* A locked till may be read from but not written to.
     Held here rather than at each call site, because there are hundreds of call
     sites and one of them would always be the one that forgot. The request is
     paused, not refused: when the PIN lands it continues, so nobody loses the
     basket they were halfway through. */
  if (method !== "GET" && !path.startsWith("/api/auth/")) {
    // "abandoned" means the operator pushed the prompt aside. The request is
    // dropped without an error: they chose this, and telling them off for it is
    // how a lock becomes something staff disable.
    if ((await lockGate.ensureUnlocked()) === "abandoned") {
      throw new Abandoned();
    }
  }

  let res: Response;
  try {
    res = await fetch(BASE + path, {
    method,
    headers: {
      /* A file upload must NOT carry a Content-Type we chose. Multipart needs
         a boundary token, the browser generates it while serialising the body,
         and stating "multipart/form-data" without one produces a request the
         server cannot split back apart. Letting fetch fill it in is the only
         correct thing to do here. */
      ...(body instanceof FormData ? {} : { "Content-Type": "application/json" }),
      ...sessionHeaders(stepUp),
    },
    body: body === undefined ? undefined
      : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch (cause) {
    // fetch rejects for exactly one class of reason: the request never got an
    // answer. "TypeError: Failed to fetch" is what the browser calls that, and
    // it is meaningless to anybody standing at a till.
    //
    // A read gets another go, because the commonest cause of this is a server
    // that stopped after fifteen minutes of quiet and is starting up. A write
    // does not: the till cannot tell "never arrived" from "arrived, was
    // processed, and the answer was lost coming back", and only one of those
    // is safe to repeat. A second payment is a worse outcome than any message.
    if (method === "GET" && attempt < WAKE_ATTEMPTS - 1) {
      await napTime(WAKE_BACKOFF_MS[attempt] ?? 12_000);
      return request<T>(method, path, body, stepUp, attempt + 1);
    }
    logFailure(method, path, 0, String(cause), "Could not reach the server.");
    throw new ApiError(
      0,
      "Could not reach the server. Check the connection, or the server may be down.",
    );
  }

  /* WHOEVER IS STANDING HERE IS STILL STANDING HERE.
     The server re-signs the name on every answered request, so a confirmation
     lapses from the till going quiet rather than from a clock running out
     while somebody serves a queue. Read before any of the branches below,
     because a renewal is worth keeping even on a response that then fails for
     some unrelated reason.

     Silent when the header is absent, which is every request on a machine
     where nobody has named themselves — and a header the server did send but
     CORS did not expose, which is why `expose_headers` in main.py is not
     optional. */
  const renewed = res.headers.get("X-Actor");
  if (renewed) setActing(renewed);
  /* The twenty minutes ran out while somebody was still here. Not an error to
     put in front of them: drop the name and lock the till, which brings the
     prompt back and lets them carry on with the basket intact. */
  if (res.headers.get("X-Actor-Stale")) {
    setActing(null);
    lockGate.lock();
  }
  /* A name this machine will not honour again, however often it is offered:
     the shop has started vouching for its machines and has not vouched for
     this one. Deliberately NOT a lock. Locking would raise the code prompt,
     the code would be refused for the same reason, and the till would sit in
     a loop at the one moment somebody needs to be told something specific.
     So the name is dropped and the refusal's own sentence - which says to
     sign in, or to have the machine enrolled - is what reaches the screen. */
  if (res.headers.get("X-Actor-Void")) {
    setActing(null);
  }

  // The same judgement for a proxy that answered on the server's behalf.
  if (method === "GET" && stillWaking(res.status)
      && attempt < WAKE_ATTEMPTS - 1) {
    await napTime(WAKE_BACKOFF_MS[attempt] ?? 12_000);
    return request<T>(method, path, body, stepUp, attempt + 1);
  }
  if (res.status === 401) {
    // Two things were wrong here, and both landed on somebody trying to sign in.
    //
    // It said "your session has ended" whether or not there had been one. A
    // stale token in an old desktop install fires a background request on the
    // very first load; that 401s, and the person reading it is at the login
    // screen typing a password, so it reads as "your login failed" for a login
    // that has not been attempted yet. If there was no token, no session ended.
    //
    // And `window.location.href` reloads the page, which destroys the toast
    // that was just raised. The message looked like it "disappeared fast" —
    // it was not short-lived, it was killed by the navigation underneath it.
    // Already being on the login screen means there is nowhere to send anybody.

    /* AND A THIRD, WHICH IS THE ONE PEOPLE ACTUALLY MET.
     *
     * This branch threw its own sentence away over the server's and never read
     * the body at all. So somebody typing the wrong password was told "Please
     * sign in." — which is not an answer to anything they did. They were
     * signing in. That is what they were doing when it said that.
     *
     * A 401 answers two completely different questions and they must not share
     * a sentence:
     *
     *   asking to be let in   the server is telling you about the credentials
     *                         you just offered. That sentence is the whole
     *                         value of the response, and there is no session
     *                         to end and nowhere to redirect to.
     *
     *   already inside        the token is dead. The person is somewhere in
     *                         the product, and needs the session explained and
     *                         a way back to the login screen.
     *
     * The path is what tells them apart: only the sign-in routes carry
     * credentials, so only they can be the first kind.
     */
    const askingToBeLetIn = /^\/api\/auth\/(login|pin|demo|refresh)\b/.test(path);

    let said = "";
    try {
      said = readableDetail((await res.json())?.detail) ?? "";
    } catch {
      /* not JSON — the wording below carries it instead */
    }

    if (askingToBeLetIn) {
      // No session to clear and nowhere to send them: they are at the door.
      // The server's own sentence, because it is the answer to the question
      // they just asked.
      throw new ApiError(401, said || "That username and password were not accepted.");
    }

    const hadSession = !!getToken();

    /* ON A TILL, A 401 IS NOT THE DOOR.
     *
     * A person's session ran out underneath a machine that belongs to the
     * shop. Sending the counter to a login page for that is the friction this
     * whole mechanism exists to remove: the machine is still vouched for, it
     * can still read, and the next write will ask for a code anyway.
     *
     * Guarded against a loop with a short stamp, because the failure mode if
     * the minted session were itself refused would be reload, 401, re-mint,
     * reload - a till spinning rather than a till saying something. Twice in
     * ten seconds gives up and goes to the door.
     */
    const RECENTLY = "rx5000_shop_session_taken";
    let lastTried = 0;
    try { lastTried = Number(sessionStorage.getItem(RECENTLY) || 0); } catch { /* private mode */ }
    /* Signing out is excluded. `logout` calls `stand-down` first and takes the
     * shop's session itself straight afterwards; if that call 401s because the
     * session had already run out, falling back HERE would reload the page in
     * the middle of somebody signing out. The destination would be right and
     * the road to it would be a page flash nobody asked for. */
    const signingOut = path.startsWith("/api/auth/stand-down");
    if (!signingOut && terminalToken() && Date.now() - lastTried > 10_000) {
      try { sessionStorage.setItem(RECENTLY, String(Date.now())); } catch { /* private mode */ }
      if (await takeTheShopSession()) {
        if (hadSession) {
          try {
            sessionStorage.setItem(
              "rx5000_signed_out",
              "That session has ended. The till is still ready to use, and "
              + "will ask for a code at the next change.");
          } catch { /* private mode */ }
        }
        window.location.reload();
        throw new ApiError(401, "Taking the till's own session.");
      }
    }

    setToken(null);
    const onLogin = window.location.pathname.startsWith("/login");
    /* THE SERVER'S WORDING IS NOT USED HERE, DELIBERATELY.
     *
     * It was, and a till opened on "Invalid or expired token" across its
     * sign-in card: the first sentence a pharmacy read in the morning, about
     * a token they had never heard of, in answer to a question they had not
     * asked. They asked for the dispensary. What happened is that the
     * session they had ran out.
     *
     * Every 401 detail the server can send is machine wording of that kind
     * ("Invalid or expired token", "Not authenticated", "User not found"),
     * so there is nothing to lose by preferring our own sentence, and a
     * fourth one added later would be machine wording too. The credential
     * branch above is the opposite case and still uses `said`: there the
     * server IS answering the question that was just asked.
     */
    const ended = hadSession
      ? "Your session has ended. Please sign in again."
      : "Please sign in.";
    if (!onLogin) {
      // Carried across the reload, since the toast cannot survive it.
      if (hadSession) {
        try {
          sessionStorage.setItem("rx5000_signed_out", ended);
        } catch { /* private mode: the redirect still happens */ }
      }
      window.location.href = "/login";
    }
    throw new ApiError(401, ended);
  }
  if (!res.ok) {
    let detail = "";
    let raw: unknown;
    try {
      raw = await res.json();
      detail = readableDetail((raw as any)?.detail) ?? "";
    } catch {
      /* body was not JSON — the status-based wording carries it instead */
    }
    // Never throw a blank message. HTTP/2 carries no status text, so
    // `res.statusText` is an empty string on any modern host, which produced a
    // toast with a count badge and no words at all. An error nobody can read is
    // worse than no error: it says something is wrong and refuses to say what.
    const clean = detail.trim();
    const shown = clean && !isUseless(clean) ? clean : statusWording(res.status, path);
    logFailure(method, path, res.status, raw, shown);
    const body = (raw as any)?.detail;
    const named = body?.code;
    throw new ApiError(
      res.status, shown,
      typeof named === "string" ? named : "",
      body && typeof body === "object" && !Array.isArray(body) ? body : {});
  }

  // A 204, or any empty body, is a success with nothing to parse. Calling
  // res.json() on it throws, and the caller then reports a working request as
  // a failure.
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  if (!text) return undefined as T;
  try {
    return JSON.parse(text) as T;
  } catch {
    logFailure(method, path, res.status, text.slice(0, 400),
               "The server sent something we could not read.");
    throw new ApiError(res.status, "The server sent something we could not read.");
  }
}

/** The sentence to show a person for any thrown thing.
 *
 *  Requests already fail with a message written for a human. This exists for
 *  everything else: a bug in our own code throws a TypeError whose message is
 *  written for a compiler, and "Cannot read properties of undefined" in a toast
 *  tells a pharmacist nothing except that we are not in control of the
 *  software. Those go to the console, where they are useful, and the screen
 *  gets one honest sentence.
 */
/** A request the operator chose not to complete.
 *
 *  Not a failure, and deliberately its own type so callers can tell it apart
 *  from a server that refused. Screens show nothing for it. */
export class Abandoned extends Error {
  constructor() {
    super("The till is locked and the prompt was set aside.");
    this.name = "Abandoned";
  }
}

/** Something the person at the till needs to read, not a defect.
 *
 *  A declined card, a confirmation code nobody typed, a wallet payment the
 *  customer never approved. These are ordinary outcomes of taking money and
 *  the operator has to act on them, so the message must survive.
 *
 *  Without this every one of them was thrown as a plain `Error`, and the line
 *  below treated it as a bug: it logged "unhandled failure" to the console and
 *  replaced the message with "That did not work. Please try again." So a
 *  cashier holding a declined card was told nothing useful, and the till
 *  looked broken while behaving correctly.
 */
export class Refused extends Error {
  constructor(message: string) {
    super(message);
    this.name = "Refused";
  }
}

/** An error whose message was written FOR the person who will read it.
 *
 *  WHY THIS TYPE HAD TO EXIST.
 *
 *  `errorText` below recognised two kinds of failure and replaced everything
 *  else with a generic sentence. That was right for a `TypeError` — nobody
 *  should be shown "Cannot read properties of undefined" — and wrong for the
 *  several places in this product that raise a plain `Error` carrying a
 *  sentence somebody had carefully written.
 *
 *  The clearest casualty: `shellPrinter.noPrinter()` says "No printer is set
 *  for the claim copy on this till. Choose one under Settings, Printers." It
 *  names the document, it names the setting, and it names the screen. Nobody
 *  has ever seen it. It was replaced, every time, by "The label printer did
 *  not take it" — which blames hardware for a setting that was never chosen,
 *  and sends a pharmacist to look behind the printer.
 *
 *  A subclass rather than a guess at which strings look like prose: whether a
 *  message is meant for a reader is something the thrower knows and a regular
 *  expression does not.
 */
export class Said extends Error {
  constructor(message: string) {
    super(message);
    this.name = "Said";
  }
}

export function errorText(cause: unknown, fallback = "That did not work. Please try again."): string {
  if (cause instanceof ApiError) return cause.message;
  if (cause instanceof Said) return cause.message;
  if (cause instanceof Refused) return cause.message;
  if (typeof cause === "string" && cause.trim()) return cause;
  // Anything else is ours, and is a defect rather than a condition.
  console.error("[RX5000] unhandled failure:", cause);
  return fallback;
}

/* ---------------------------------------------------------------------------
   PRIORITY, AND NOT ASKING THE SAME QUESTION TWICE

   Measured on a preview of a real build, because vite's dev server doubles
   every call through React StrictMode and would have sent this chasing ghosts.

   A COLD START fires eighteen requests at once. Navigation afterwards is two
   to six, so this is a start-up problem and nothing else. Among those eighteen
   are the dispensary worklist, which is the screen, and the offline
   catalogue's first page, which is a convenience for a day the line drops.
   They were competing on equal terms, and the worklist came back LAST, at 4.3
   seconds, having queued behind seventeen calls nobody was waiting for.

   Three of those eighteen were also the same question asked twice within ten
   milliseconds: `/api/dispensing/policy`, `/api/jurisdiction` and
   `/api/health`, each requested by two components that both need the answer
   and neither of which knows about the other.

   So: identical GETs already in flight share one answer, and work nobody is
   looking at goes in a lane behind the work they are. Nothing is delayed that
   somebody is waiting for, which is the line between this and theatre. */

/** GETs in flight, by path. */
const inFlight = new Map<string, Promise<unknown>>();

/** How many foreground requests are outstanding. Background work waits for
 *  this to reach nought, so the screen's own data is never queued behind a
 *  catalogue sync. */
let foreground = 0;
let drained: (() => void)[] = [];

function foregroundDone() {
  foreground -= 1;
  if (foreground === 0) {
    const waiting = drained;
    drained = [];
    for (const go of waiting) go();
  }
}

/** Resolves once nothing in the foreground is outstanding and the browser has
 *  a quiet moment. `requestIdleCallback` is absent on Safari, so a timeout
 *  stands in: the point is to be after the screen, not to be precise. */
function whenQuiet(): Promise<void> {
  return new Promise((resolve) => {
    const then = () => {
      const idle = (window as unknown as {
        requestIdleCallback?: (cb: () => void, o?: { timeout: number }) => void;
      }).requestIdleCallback;
      if (idle) idle(() => resolve(), { timeout: 3000 });
      else window.setTimeout(resolve, 200);
    };
    if (foreground === 0) then();
    else drained.push(then);
  });
}

export const api = {
  /** A read.
   *
   *  `stepUp` is for the handful of reads that are themselves a protected
   *  act - taking the controlled-substances register out as a document is
   *  the one. It also opts the call out of the in-flight share below: a
   *  grant is single-use, so handing a second caller the promise from a
   *  request made under somebody's code would serve them a read they did not
   *  authorise, and would then mean the grant was spent on two acts.
   */
  get: <T>(path: string, stepUp?: string) => {
    if (stepUp) {
      foreground += 1;
      return request<T>("GET", path, undefined, stepUp)
        .finally(() => foregroundDone());
    }
    const running = inFlight.get(path);
    if (running) return running as Promise<T>;
    foreground += 1;
    const p = request<T>("GET", path)
      .finally(() => { inFlight.delete(path); foregroundDone(); });
    inFlight.set(path, p);
    return p;
  },

  /** A read nobody is waiting for.
   *
   *  The offline catalogue, a health check, a count on a tab that is not open.
   *  It goes out once the screen's own requests are done and the browser is
   *  quiet, so it cannot delay the thing somebody is actually looking at. It
   *  is otherwise an ordinary GET: same errors, same retries, same session
   *  handling.
   */
  quiet: async <T>(path: string): Promise<T> => {
    const running = inFlight.get(path);
    if (running) return running as Promise<T>;
    await whenQuiet();
    const again = inFlight.get(path);
    if (again) return again as Promise<T>;
    const p = request<T>("GET", path).finally(() => inFlight.delete(path));
    inFlight.set(path, p);
    return p as Promise<T>;
  },

  /** `stepUp` carries a single-use authorisation token for protected actions. */
  post: <T>(path: string, body?: unknown, stepUp?: string) =>
    request<T>("POST", path, body, stepUp),
  put: <T>(path: string, body?: unknown, stepUp?: string) =>
    request<T>("PUT", path, body, stepUp),
  /** A partial change. Used where sending a whole object back would let a stale
   *  screen overwrite a field it was not editing. */
  patch: <T>(path: string, body?: unknown, stepUp?: string) =>
    request<T>("PATCH", path, body, stepUp),
  delete: <T>(path: string, stepUp?: string) =>
    request<T>("DELETE", path, undefined, stepUp),
  /** Fetch a file, with the session's credentials attached.
   *
   *  A plain `<a href>` or a `window.location` cannot carry the Authorization
   *  header, and the usual workaround — putting the token in the query string —
   *  writes it into every access log, proxy log and browser history it passes
   *  through. So a download is a normal authenticated fetch that happens to
   *  return bytes, and the filename is read back off the response rather than
   *  guessed at.
   */
  /** Fetch a file. `onProgress` is called with the bytes received and the
   *  share of the whole, or null where the server did not say how big it is. */
  blob: async (path: string,
               onProgress?: (bytes: number, share: number | null) => void,
             ): Promise<{ body: Blob; filename: string }> => {
    //: THE BRANCH COMES TOO. This carried the Authorization alone, so every
    //: export and every printed report was the one request in the product
    //: that did not say which shop it came from.
    const res = await fetch(BASE + path, { headers: sessionHeaders() });
    if (!res.ok) {
      /* THREE FAULTS IN FIVE LINES, AND ALL THREE LOSE THE SENTENCE.
       *
       * The comment below was right about what matters — the body carries the
       * one sentence explaining what was wrong — and the code then threw it
       * away three separate ways.
       *
       *   `readableDetail(await res.json())` passed the WHOLE body where the
       *   function expects `.detail`. Handed `{detail: "…"}` it looks for a
       *   `.message` or a `.msg`, finds neither, and returns null. So the
       *   sentence was read out of the response and dropped on the floor.
       *
       *   `statusWording(res.status)` was called without the path, and the
       *   path is what tells that helper whether a 404 means "that record is
       *   gone" or "this is a fault on our side". An export URL is not a
       *   record, so every failed download said the record no longer exists.
       *
       *   `throw new Error(...)` rather than `ApiError`, and `errorText`
       *   unwraps only `ApiError` and `Refused`. So even a detail that HAD
       *   been read correctly was discarded at the call site, replaced by the
       *   caller's generic fallback, and logged to the console as an
       *   "unhandled failure" — a server condition reported as a defect.
       *
       * Every export, statement, certificate and label download in the product
       * goes through here.
       */
      let detail = statusWording(res.status, path);
      try {
        detail = readableDetail((await res.json())?.detail) || detail;
      } catch {
        /* not JSON; the status wording stands */
      }
      throw new ApiError(res.status, detail);
    }
    const disposition = res.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename\*?=(?:UTF-8'')?"?([^";]+)"?/i);
    const filename = match ? decodeURIComponent(match[1]) : "";

    // HOW FAR ALONG, WHERE THE SERVER SAYS HOW BIG IT IS.
    //
    // I said this was not possible and was wrong: every export here is built
    // in memory and handed over whole, so FastAPI sets `Content-Length` on all
    // of them — 27KB for the patients sheet, 203KB for the claims PDF. With a
    // length the percentage is real, and reading the body in chunks is what
    // makes it observable.
    //
    // Without a length — a streamed response, or a proxy that strips it —
    // `onProgress` is called with the bytes so far and a null share, and the
    // caller says "2.4 MB so far" rather than inventing a percentage. A bar
    // moving at a rate unrelated to the work is worse than no bar.
    const declared = Number(res.headers.get("Content-Length") || 0);
    if (!onProgress || !res.body) {
      return { body: await res.blob(), filename };
    }

    const reader = res.body.getReader();
    const chunks: Uint8Array[] = [];
    let had = 0;
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      if (value) {
        chunks.push(value);
        had += value.length;
        onProgress(had, declared > 0 ? had / declared : null);
      }
    }
    // The type matters: a Blob built without it downloads as a file Windows
    // cannot open by double-clicking, whatever the extension says.
    const type = res.headers.get("Content-Type") || "application/octet-stream";
    return { body: new Blob(chunks as BlobPart[], { type }), filename };
  },
};

/** Currency and locale come from the jurisdiction pack, not from a hard-coded
 *  country. `configureLocale` is called once on sign-in; until it runs these
 *  defaults keep formatting sane rather than throwing. */
let locale = "en-ZW";
let currencySymbol = "$";
let currencyDecimals = 2;

export function configureLocale(opts: { locale?: string; symbol?: string; decimals?: number }) {
  if (opts.locale) locale = opts.locale;
  if (opts.symbol) currencySymbol = opts.symbol;
  if (opts.decimals !== undefined) currencyDecimals = opts.decimals;
}

export function currentCurrency() {
  return { locale, symbol: currencySymbol, decimals: currencyDecimals };
}

/** A stored word, as a person reads it.
 *
 *  Statuses are stored the way a database wants them: lowercase, and joined
 *  with underscores. Printed straight into a badge they arrive as "draft",
 *  "part_paid", "write_off" — the column's own spelling, in the middle of a
 *  screen where everything else is written in sentences.
 *
 *  Sentence case, not title case. "No date" rather than "No Date": capitalising
 *  every word is how a form reads when it was built from field names, and the
 *  one thing a capital is doing here is saying this is the start of something.
 */
export function sentence(text?: string | null): string {
  const said = (text ?? "").replace(/_/g, " ").trim();
  if (!said) return "";
  return said[0].toUpperCase() + said.slice(1);
}

/** A float, or what its absence means, in words.
 *
 *  `money(null)` is "$0.00", which on this one figure is not a formatting
 *  convenience but a claim: that the drawer started empty. Most pharmacies
 *  this runs in open the drawer by hand and the cashier is not always in a
 *  position to count it first, so "nobody counted it" is a common and
 *  perfectly honest answer — and it has to read as that answer rather than as
 *  a number the shop would reconcile against. Never a dash either: a dash is
 *  the same silence with fewer letters.
 */
export function floatSaid(n: number | undefined | null): string {
  return n === null || n === undefined ? "not counted" : money(n);
}

/** What should be in the drawer, in the two cases where that cannot be said.
 *
 *  A missing expected figure means one of two different things and they must
 *  not read alike. If the float was never counted there is no opening balance
 *  to add the takings to, so the drawer can never be checked, whatever happens
 *  next. If the float WAS counted and the figure is still missing, the drawer
 *  simply has not been counted yet, and it will answer at the end of the run.
 *  Both used to print as $0.00, which says the drawer should be empty. */
export function expectedSaid(expected: number | undefined | null,
                             openingFloat: number | undefined | null): string {
  if (expected !== null && expected !== undefined) return money(expected);
  return openingFloat === null || openingFloat === undefined
    ? "cannot be checked" : "not counted yet";
}

/** What was in the drawer, where somebody looked. */
export function countedSaid(counted: number | undefined | null): string {
  return counted === null || counted === undefined ? "not counted yet"
                                                   : money(counted);
}

/** Over or short, where there is a verdict at all. */
export function varianceSaid(variance: number | undefined | null): string {
  if (variance === null || variance === undefined) return "cannot be checked";
  if (Math.abs(variance) < 0.005) return "balanced";
  return `${variance > 0 ? "+" : ""}${money(variance)}`;
}

export function money(n: number | undefined | null, currency?: string) {
  const symbol = currency ?? currencySymbol;
  // THE SIGN GOES IN FRONT OF THE SYMBOL, NOT BETWEEN IT AND THE FIGURE.
  //
  // This wrote "$-6,560.92" on a trial balance, which is how no ledger, bank
  // statement or spreadsheet in the world writes a credit balance, and on a
  // page of thirteen accounts the minus hides inside the column of dollar
  // signs exactly where it most needs to be seen.
  const value = n ?? 0;
  const sign = value < 0 ? "-" : "";
  const size = Math.abs(value);
  // Some locales are not present in every browser's ICU data; fall back rather
  // than let a formatting error take the page down.
  try {
    return `${sign}${symbol}${size.toLocaleString(locale, {
      minimumFractionDigits: currencyDecimals,
      maximumFractionDigits: currencyDecimals,
    })}`;
  } catch {
    return `${sign}${symbol}${size.toFixed(currencyDecimals)}`;
  }
}

/** The instant a timestamp from this API names.
 *
 *  EVERY TIME IN THIS PRODUCT WAS TWO HOURS EARLY, AND HAD BEEN FOR EVER.
 *
 *  The server writes `datetime.utcnow()` everywhere and records no timezone,
 *  so a sale rung up at 08:17 in Harare is stored as 06:17. Pydantic
 *  serialises a naive datetime with no `Z` and no offset - the wire carries
 *  `"2026-12-16T06:17:00"` - and `new Date()` reads a string with no offset
 *  as LOCAL time. So the till showed 06:17 for a bag it had taken ninety
 *  seconds ago, and the cashier reported, correctly, that the times "are
 *  really incorrectly timed".
 *
 *  It was never a formatting fault. Both ends were self-consistent and the
 *  wire between them did not say which zone it meant.
 *
 *  SO A TIMESTAMP THAT NAMES NO ZONE IS READ AS UTC, which is what it is.
 *  One helper, because every formatter below went through `new Date(s)` and
 *  fixing them one at a time is how one of them stays wrong.
 *
 *  AN OFFSET THAT IS STATED IS BELIEVED. `/api/health` already sends a `Z`,
 *  the server is being changed to send one everywhere, and a second
 *  correction applied on top of a correct string would put every time two
 *  hours the OTHER way. This only supplies what is missing.
 *
 *  A date with no time at all - "2026-12-16", a `date` column - is left
 *  exactly as it was. It names a day, not an instant, and shifting it by a
 *  zone is how a date of birth moves to the day before.
 */
export function instant(s: string): Date {
  const text = String(s);
  const naive = /^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}/.test(text)
    && !/(?:Z|[+-]\d{2}:?\d{2})$/.test(text);
  return new Date(naive ? `${text.replace(" ", "T")}Z` : text);
}

function safeFormat(d: Date, opts: Intl.DateTimeFormatOptions, time = false) {
  try {
    return time ? d.toLocaleString(locale, opts) : d.toLocaleDateString(locale, opts);
  } catch {
    return time ? d.toISOString().slice(0, 16).replace("T", " ") : d.toISOString().slice(0, 10);
  }
}

/** THE DEFAULT WORDS FOR A DATE NOBODY RECORDED.
 *
 *  These three formatters print very nearly every date in the product, and all
 *  three returned an em dash when handed nothing. So the commonest missing
 *  value in the software was also the one place the rule against dashes was
 *  broken, on every table with an unfilled date column, for as long as they
 *  have existed. `qa/a-blank-cell-says-what-is-missing.py` said there were
 *  none, because it looked for the shapes somebody remembered writing and not
 *  for `if (!s) return "-"`.
 *
 *  "Not recorded" is the default rather than the answer. A date column knows
 *  what its own absence means and should say so: a collection date that never
 *  came is "Not collected", a filing date is "Not filed". Pass `absent` and
 *  say it. The default is only there so that no caller can go back to nothing.
 */
const NO_DATE = "Not recorded";

export function fmtDate(s?: string | null, absent = NO_DATE) {
  if (!s) return absent;
  return safeFormat(instant(s), { year: "numeric", month: "short", day: "numeric" });
}

/** A date and time for a dense table: no year, because a register showing the
 *  last thirty days is not ambiguous about the year, and the year is four
 *  characters on every row of a column that has to fit.
 *
 *  Falls back to the full form once the date is not in the current year, since
 *  at that point the year is the thing you need. */
export function fmtWhen(s?: string | null, absent = NO_DATE) {
  if (!s) return absent;
  const d = instant(s);
  if (d.getFullYear() !== new Date().getFullYear()) return fmtDateTime(s);
  return safeFormat(d, {
    month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  }, true);
}

/** WHEN SOMETHING HAPPENED, IN THE WORDS SOMEBODY WOULD SAY OUT LOUD.
 *
 *  A register sorted newest-first is read for one thing before anything else:
 *  is this row today's trading or an earlier day's. `fmtDateTime` answers that
 *  with "1 Nov 2026, 09:46", which is correct, is the same nineteen characters
 *  on every row, and makes the reader do the subtraction. Twenty rows of it is
 *  twenty subtractions to find the gap between Friday and Monday.
 *
 *  So the near past is named and the far past is dated:
 *
 *      Today 09:46        Yesterday 16:02       Tue 11:04
 *      Last week, 25 Oct  25 Oct                25 Oct 2025
 *
 *  The clock survives for today and yesterday because that is the span where
 *  the time of day is the thing being asked about — which shift, before or
 *  after the float was counted, whether this is the sale the customer is
 *  standing there about. Beyond that the date is what gets quoted down a
 *  telephone and the minute is noise.
 *
 *  THE WHOLE TIMESTAMP IS STILL ONE HOVER AWAY. Pair this with
 *  `title={fmtDateTime(s)}` wherever it is used: a word is better to read and
 *  worse to copy into an email, so the cell shows the word and holds the
 *  figure. This is also why the relative form is not a second line underneath
 *  the absolute one — a cell says one thing.
 *
 *  Computed against the BROWSER'S clock, deliberately. Every timestamp this
 *  product stores is naive UTC and nothing records where the pharmacy stands,
 *  so the only clock that knows when the operator's day began is the one in
 *  front of them. The till's date filter reads `dayStart` below for the same
 *  reason, so the filter and these words always agree about "today".
 */
export function whenWords(s?: string | null, absent = NO_DATE) {
  if (!s) return absent;
  const d = instant(s);
  if (Number.isNaN(d.getTime())) return absent;
  const clock = safeFormat(d, { hour: "2-digit", minute: "2-digit" }, true);
  const days = Math.round(
    (dayStart(new Date()).getTime() - dayStart(d).getTime()) / 86_400_000);

  if (days === 0) return `Today ${clock}`;
  if (days === 1) return `Yesterday ${clock}`;
  // The future happens: a post-dated sale, a clock two minutes out, a laptop
  // whose battery died. Said plainly rather than rendered as "-1 days".
  if (days === -1) return `Tomorrow ${clock}`;
  if (days < -1) return fmtDate(s);
  // Within the working week, the weekday IS the answer — people say "Tuesday",
  // never "four days ago".
  if (days < 7) return `${safeFormat(d, { weekday: "short" })} ${clock}`;
  if (days < 14) return `Last week, ${safeFormat(d, { month: "short", day: "numeric" })}`;
  if (d.getFullYear() !== new Date().getFullYear()) return fmtDate(s);
  return safeFormat(d, { month: "short", day: "numeric" });
}

/** Midnight at the start of that date, on this machine's clock.
 *
 *  What makes a date filter mean the same thing as the words above. A "today"
 *  that the server works out for itself is two hours wrong in Harare, because
 *  the stored instants are UTC and the trading day is not. See `whenWords`.
 */
export function dayStart(d: Date): Date {
  const copy = new Date(d.getTime());
  copy.setHours(0, 0, 0, 0);
  return copy;
}

export function fmtDateTime(s?: string | null, absent = NO_DATE) {
  if (!s) return absent;
  return safeFormat(instant(s), {
    year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
  }, true);
}

/** Hover-to-prefetch.
 *
 *  Two things make a click feel free, and both have to happen before it lands:
 *  the route's code chunk, and the data that page will ask for. Hovering a row
 *  starts both, so by the time the pointer arrives the work is usually done.
 *
 *  Deliberately fire-and-forget and deliberately capped. A prefetch that fails
 *  must be silent — the user has not asked for anything yet, and an error toast
 *  for a page somebody merely glanced at would be nonsense. The cache is a
 *  short-lived hint, not a store: stale data on a page somebody actually opens
 *  is worse than a fast one, so entries expire quickly and the real request
 *  still runs.
 */
const prefetched = new Map<string, number>();
const PREFETCH_TTL = 30_000;

export function prefetch(path: string) {
  const now = Date.now();
  const seen = prefetched.get(path);
  if (seen && now - seen < PREFETCH_TTL) return;
  prefetched.set(path, now);
  // Warm the HTTP cache. The page's own request will hit it - which is
  // exactly why this has to be the SAME request. Warmed without the branch
  // header, the entry sitting in the cache is another shop's answer under the
  // same URL, and the page that asked properly is handed it.
  fetch(BASE + path, { headers: sessionHeaders() }).catch(() => {
    // Silent by design: nobody asked for this yet.
    prefetched.delete(path);
  });
}

/** Warm the data a detail route will need, from the row that links to it. */
export function prefetchRoute(to: string) {
  const map: [RegExp, (id: string) => string][] = [
    [/^\/patients\/(\d+)$/, (id) => `/api/patients/${id}`],
    [/^\/products\/(\d+)$/, (id) => `/api/products/${id}`],
    [/^\/sales\/(\d+)$/, (id) => `/api/pos/sales/${id}`],
    [/^\/orders\/(\d+)$/, (id) => `/api/orders/${id}`],
  ];
  for (const [pattern, build] of map) {
    const hit = to.match(pattern);
    if (hit) {
      prefetch(build(hit[1]));
      return;
    }
  }
}
