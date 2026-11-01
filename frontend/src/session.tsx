/**
 * Who is signed in, what they may do, and which shop they are standing in.
 *
 * One fetch of `/api/auth/me`, held once, read everywhere. Layout was fetching
 * it for the avatar in the corner and nothing else knew it existed, so every
 * screen showed every button to everybody and the server refused the ones it
 * had to.
 *
 * THE CLIENT NEVER WORKS OUT AN ANSWER
 *
 * `can` reads a boolean the server resolved. It does not know that a manager
 * may void a sale, and it must not learn: the rule has role defaults, grants by
 * name, denials that beat grants, ceilings, hours, days and expiry, and a
 * second implementation of that in TypeScript would drift from the first
 * within a month.
 *
 * The way that drift presents is specific and bad. A button that is visible,
 * enabled, and then refused teaches people the software is unreliable rather
 * than that they lack the authority — and the fix they reach for is somebody
 * else's password.
 *
 * So: hiding is a courtesy, the server is the rule. A screen that hides a
 * button it should have shown is a bug report. A screen that shows one the
 * server will refuse is an argument at a counter.
 */
import {
  createContext, useCallback, useContext, useEffect, useMemo, useState,
  type ReactNode,
} from "react";
import { api } from "./api";

export interface BranchBrief {
  id: number;
  name: string;
  code: string;
}

export interface Me {
  id: number;
  username: string;
  full_name: string;
  role: string;
  /** The seed their drawn avatar comes from. Empty means they have not
   *  chosen, and the face falls back to their name. */
  avatar_seed?: string;
  is_demo?: boolean;
  demo_expires_at?: string | null;
  /** Whoever operates RX5000, as against a pharmacy's own administrator.
   *
   *  Not in `can`, and it cannot be: `can` is resolved from roles and `admin`
   *  passes every role check, which is right inside a pharmacy and exactly
   *  wrong for the part of the system that crosses tenants. The server guards
   *  that part on this flag, so this is the same fact rather than a second
   *  opinion about it. */
  is_platform_admin?: boolean;
  /** capability key -> may they. Resolved by the server. */
  can: Record<string, boolean>;
  /** The shops this person may see. */
  branches: BranchBrief[];
  /** Where they work, of those. Null for head office and the unplaced. */
  branch: BranchBrief | null;
  /** True for the owner, head office, and anybody nobody has placed yet. */
  all_branches: boolean;
  /** Every branch this person could switch to. Empty where they have no say,
   *  which is almost everybody and is the correct answer for them. */
  may_switch?: BranchBrief[];
}

interface SessionValue {
  me: Me | null;
  /** Still fetching. Distinct from "fetched, and they may do nothing". */
  loading: boolean;
  /**
   * Has the server actually told us what this person may do?
   *
   * The distinction that matters, and the one whose absence was a bug. Three
   * different states arrive as "can() is false":
   *
   *   still fetching       — on a cold server this is tens of seconds
   *   the fetch failed     — offline, or a 500
   *   an older server      — no `can` field in the response at all, which is
   *                          exactly the window where the app has deployed and
   *                          the api has not
   *
   * None of those is "this person may do nothing", and treating them as if it
   * were took the Control Panel, Analytics and Stock performance out of an
   * administrator's sidebar and left them out. Read this before hiding
   * anything whose absence would look like a missing feature.
   */
  known: boolean;
  /** May they do this? False while unknown, which hides rather than flashes. */
  can: (capability: string) => boolean;
  /** Their role, or "" before the fetch lands. */
  role: string;
  /** Re-read after something changes what they may do. */
  refresh: () => void;
}

const Ctx = createContext<SessionValue>({
  me: null, loading: true, known: false, can: () => false, role: "",
  refresh: () => {},
});

export function SessionProvider({ children }: { children: ReactNode }) {
  const [me, setMe] = useState<Me | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(() => {
    api.get<Me>("/api/auth/me")
      .then((data) => setMe(data))
      // A failed read leaves `me` null, which reads as "may do nothing" and
      // hides the controls. Deliberate: the alternative is showing everything
      // to somebody whose session we could not confirm.
      .catch(() => setMe(null))
      .finally(() => setLoading(false));
  }, []);

  useEffect(load, [load]);

  const value = useMemo<SessionValue>(() => {
    // A response that carries no `can` map is an older server, not a person
    // with no authority. Checked by shape rather than by a version number,
    // because the field either arrived or it did not.
    const known = Boolean(me && me.can && Object.keys(me.can).length > 0);
    return {
      me,
      loading,
      known,
      can: (capability: string) => Boolean(me?.can?.[capability]),
      role: me?.role ?? "",
      refresh: load,
    };
  }, [me, loading, load]);

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useSession(): SessionValue {
  return useContext(Ctx);
}

/** WHERE EACH JOB ACTUALLY WORKS: the section of the rail, and the screen.
 *
 *  One table, read by two things that were deciding it separately and could
 *  therefore disagree — the sidebar, which drew the sections in a fixed order
 *  for everybody, and the sign-in, which sent everybody to one of two places.
 *
 *  THE ORDER OF THE RAIL IS NOT COSMETIC. The sections descend by how often a
 *  pharmacy touches them, which is the right ordering for the pharmacy as a
 *  whole and the wrong one for every individual in it: it put the dispensary,
 *  fourteen screens of it, above the till for the person whose entire job is
 *  the till. A cashier scrolled past somebody else's work to reach their own,
 *  every time, all day.
 *
 *  So the section somebody works in is lifted to the top of their rail and
 *  everything else keeps its existing order underneath. Lifted, not filtered:
 *  what they may reach is decided by capability, as it always was, and this
 *  changes nothing about that. It decides what is nearest.
 *
 *  `at` is the screen they land on when they sign in, and it is the first
 *  screen of that same section rather than a separately chosen favourite, so
 *  the two cannot drift. A role absent from this table gets the fallback
 *  below, which is the behaviour everybody had before.
 */
export const WORKS_IN: Record<string, { section: string; at: string }> = {
  // The counter. Front Shop first, and the till itself — they sign in with
  // somebody already standing in front of them.
  cashier: { section: "Front Shop", at: "/pos" },
  // The books. Reconciliation first because that is the daily act; the
  // ledger and the creditors are what it is done against.
  accountant: { section: "Accounts", at: "/reconciliation" },
  // Selling. The pipeline is the morning's work and the list it is worked
  // from is the leads.
  sales: { section: "Business", at: "/leads" },
  // The dispensary, which is where a pharmacist already landed.
  pharmacist: { section: "Dispensary", at: "/dispense" },
  // The shelf. Both of these are stock jobs; the supervisor's half is
  // signing off what the assistant counted, and both start at the same
  // screen.
  assistant: { section: "Stock", at: "/stock" },
  supervisor: { section: "Stock", at: "/stock" },
  // Whoever runs the shop, and whoever runs the group. The Command Centre
  // is a wall of figures about the business, which is exactly their job and
  // nobody else's.
  manager: { section: "Insight", at: "/" },
  admin: { section: "Insight", at: "/" },
};

/** The screen this person should land on when they sign in.
 *
 *  Everybody used to arrive at the Command Centre, which is a wall of figures
 *  about the business. That is the right first screen for whoever runs the
 *  pharmacy and the wrong one for everybody else: a cashier signs in to serve
 *  somebody at the counter and a dispenser signs in to dispense, and both were
 *  shown a dashboard they cannot act on and then navigated away from it every
 *  morning.
 *
 *  It was then decided on `reports.money` alone, which is one bit of
 *  information and had to answer a question with seven answers: everybody
 *  without it — the cashier, the assistant, the salesperson — was sent to the
 *  dispensary, which for most of them is a screen the server refuses.
 *
 *  So the role answers it, and the capability is kept as the guard rather
 *  than the rule: a landing screen this person may not open is worse than a
 *  dull one, so an answer that would refuse falls through. `reports.money`
 *  stands in for the Command Centre because that is what the dashboard shows,
 *  which keeps the pharmacy that grants a senior dispenser sight of the money
 *  behaving as it did.
 */
export function landingFor(can: (capability: string) => boolean,
                           role = ""): string {
  const home = WORKS_IN[role]?.at;
  if (home === "/") return can("reports.money") ? "/" : "/dispense";
  if (home) return home;
  return can("reports.money") ? "/" : "/dispense";
}

/** `useCan("sale.void")` — may the signed-in person void a sale? */
export function useCan(capability: string): boolean {
  return useContext(Ctx).can(capability);
}

/**
 * Render children only if the person may do the thing.
 *
 *   <Can do="sale.void"><button>Void</button></Can>
 *
 * `otherwise` puts something in its place where the gap would be confusing —
 * a disabled control with a title saying who to ask is often kinder than a
 * button that was never there, because somebody who has used the software
 * elsewhere will look for it.
 */
export function Can({ do: capability, children, otherwise = null }: {
  do: string;
  children: ReactNode;
  otherwise?: ReactNode;
}) {
  return useCan(capability) ? <>{children}</> : <>{otherwise}</>;
}
