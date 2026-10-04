/**
 * Who this phone is signed in as, which is not one answer.
 *
 * ONE APP, SEVERAL DOORS, AND THEY DO NOT SHARE A KEY
 *
 * A patient proves a mobile number with the four digits their pharmacy gave
 * them. A driver proves the same way and gets a shift. A counter scanner
 * claims a pairing code off a screen and has no account at all. A member of
 * staff signs in with the username and password they already use on the
 * dispensary's own screens. Four credentials, four lifetimes, four things they
 * are allowed to do, and nothing in common.
 *
 * So they are held SEPARATELY rather than as one "session". The reasons are
 * not tidiness:
 *
 *   ONE PERSON IS OFTEN SEVERAL THINGS. A pharmacy assistant collects their
 *   own repeats. Pairing the counter scanner must not sign them out of their
 *   own medical record, and signing out of their record must not drop the
 *   pairing the counter is relying on.
 *
 *   A COMPARTMENT IS A COMPARTMENT. A scanner pairing can post a string to one
 *   counter and read nothing. If it lived in the same slot as a patient
 *   session, the only thing keeping those apart would be a `kind` field that
 *   somebody could get wrong once.
 *
 * Each is stored under its own key, so losing or revoking one leaves the
 * others exactly as they were.
 */
import React, { createContext, useContext, useEffect, useState } from "react";
import * as SecureStore from "expo-secure-store";

/** The four ways in. */
export type Door = "patient" | "driver" | "scanner" | "staff";

const KEY: Record<Door, string> = {
  patient: "rx5000.patient",
  driver: "rx5000.driver",
  scanner: "rx5000.scanner",
  staff: "rx5000.staff",
};

type Held = Record<Door, string | null>;

type Who = {
  held: Held;
  /** False until the keystore has been read once. */
  ready: boolean;
  signIn: (door: Door, token: string) => Promise<void>;
  signOut: (door: Door) => Promise<void>;
  /** Whether anybody at all is signed in, for the front door to decide. */
  anybody: boolean;
};

const Nobody: Held = {
  patient: null,
  driver: null,
  scanner: null,
  staff: null,
};

const Context = createContext<Who>({
  held: Nobody,
  ready: false,
  signIn: async () => {},
  signOut: async () => {},
  anybody: false,
});

export const useWho = () => useContext(Context);

/** The patient's token, for the screens that only ever want that one. */
export function usePatient() {
  const { held, ready, signOut } = useWho();
  return {
    token: held.patient,
    ready,
    signOut: () => signOut("patient"),
  };
}

async function recall(door: Door): Promise<string | null> {
  try {
    return await SecureStore.getItemAsync(KEY[door]);
  } catch {
    // A handset with no keystore, or one restored from a backup the keys did
    // not come with. Signing in again is the right answer and is not an error
    // worth showing anybody.
    return null;
  }
}

export function WhoProvider({ children }: { children: React.ReactNode }) {
  const [held, setHeld] = useState<Held>(Nobody);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    let alive = true;
    Promise.all([
      recall("patient"),
      recall("driver"),
      recall("scanner"),
      recall("staff"),
    ]).then(([patient, driver, scanner, staff]) => {
      if (!alive) return;
      setHeld({ patient, driver, scanner, staff });
      setReady(true);
    });
    return () => {
      alive = false;
    };
  }, []);

  return (
    <Context.Provider
      value={{
        held,
        ready,
        anybody: Boolean(
          held.patient || held.driver || held.scanner || held.staff,
        ),
        signIn: async (door, token) => {
          await SecureStore.setItemAsync(KEY[door], token).catch(() => {});
          setHeld((was) => ({ ...was, [door]: token }));
        },
        signOut: async (door) => {
          await SecureStore.deleteItemAsync(KEY[door]).catch(() => {});
          setHeld((was) => ({ ...was, [door]: null }));
        },
      }}
    >
      {children}
    </Context.Provider>
  );
}

/**
 * A driver holds TWO strings, and they are stored as one.
 *
 * The round's token says which driver, and the pass says the four digits were
 * typed on this handset. The portal asks for them separately because a link
 * can be forwarded without its code; at this app's door typing the code IS
 * that proof, so both arrive together and are kept together. One keystore
 * entry rather than two, because a handset holding one half of a credential
 * is a state nothing can do anything with and everything has to check for.
 */
export type DriverKeys = { token: string; pass: string; pharmacy: string };

export function useDriver() {
  const { held, ready, signIn, signOut } = useWho();
  let keys: DriverKeys | null = null;
  if (held.driver) {
    try {
      const read = JSON.parse(held.driver);
      if (read && typeof read.token === "string") keys = read as DriverKeys;
    } catch {
      // Written by an older build, when this slot held a bare token. Treated
      // as signed out rather than repaired: a shift link lasts sixteen hours,
      // so the worst case is one sign in, and guessing at half a credential
      // is how a screen ends up 401ing in a loop.
      keys = null;
    }
  }
  return {
    keys,
    ready,
    signIn: (k: DriverKeys) => signIn("driver", JSON.stringify(k)),
    signOut: () => signOut("driver"),
  };
}
