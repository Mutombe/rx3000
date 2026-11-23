/** Looking up a credit account by name, beside the patient search.
 *
 *  WHY THIS IS NOT PART OF `usePatientSearch`.
 *
 *  That hook serves seven screens — Reminders, Reports, HelpDesk, LayBys,
 *  Authorisations, Dispense and the till. Six of them have no business
 *  showing a debtor, and folding accounts into it would put a hospital's
 *  balance in front of somebody writing a refill reminder. The till asks both
 *  questions of one box because a cashier has one box; the hook that answers
 *  them stays two, so the other six do not change at all.
 *
 *  It keeps the same two cares the patient hook was written for, because they
 *  are the same two failures:
 *
 *    * A lookup that could not run is not an empty answer. `failed` is the
 *      difference between "this pharmacy has no such account" and "nobody
 *      asked", and a cashier who reads the first when the second is true
 *      takes cash from somebody who is meant to be billed.
 *    * An answer that arrives out of order is dropped, so the list can never
 *      name an account that does not match what is in the box.
 */
import { useCallback, useEffect, useState } from "react";
import { api } from "../api";

/** What the counter needs to know about an account before charging it. */
export interface CreditAccount {
  id: number;
  name: string;
  account_number: string;
  holder_patient_id: number | null;
  holder: string;
  credit_limit: number | null;
  terms_days: number;
  /** Who to ask for payment. Read by the screen that opens accounts rather
   *  than by the till, which only needs to know the balance. */
  contact_name: string;
  contact_phone: string;
  contact_email: string;
  address: string;
  notes: string;
  active: boolean;
  closed_at: string | null;
  /** Whether anything may be charged to it today. */
  usable: boolean;
  /** What is owed on it right now. */
  balance: number;
  /** Whether the balance has passed the limit. A fact, not a refusal. */
  over_limit: boolean;
  /** What is left before the limit, or null where there is no limit. */
  headroom: number | null;
  /** How old the oldest money on this account is.
   *
   *  Null means NOTHING IS OWED, which is a different answer from nought
   *  days and must never be drawn as "brand new". Where the balance was
   *  carried in from the old system and has no bill behind it, this is the
   *  age the bucket it arrived in gives it - see `_oldest_of`. */
  oldest_days?: number | null;
  /** Whether that oldest money has passed the account's own terms. */
  past_terms?: boolean;
}

export interface AccountSearch {
  q: string;
  setQ: (value: string) => void;
  /** Which accounts matched. Empty while the box holds fewer than two
   *  characters, exactly as the patient search behaves. */
  hits: CreditAccount[];
  /** The lookup could not be run, so `hits` is not an answer about anybody. */
  failed: boolean;
  clear: () => void;
}

export function useAccountSearch(limit = 6): AccountSearch {
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<CreditAccount[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (q.trim().length < 2) { setHits([]); setFailed(false); return; }
    // `stale` closes over this run of the effect; the cleanup sets it before
    // the next run, so a late answer is dropped rather than rendered.
    let stale = false;
    api.get<{ items: CreditAccount[] }>(
      `/api/accounts?q=${encodeURIComponent(q)}`)
      .then((found) => {
        if (stale) return;
        setHits((found?.items || []).slice(0, limit));
        setFailed(false);
      })
      .catch(() => { if (!stale) { setHits([]); setFailed(true); } });
    return () => { stale = true; };
  }, [q, limit]);

  const clear = useCallback(() => {
    setQ(""); setHits([]); setFailed(false);
  }, []);

  return { q, setQ, hits, failed, clear };
}
