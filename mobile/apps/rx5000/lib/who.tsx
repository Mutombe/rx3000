/**
 * Who this phone is signed in as, which is not one answer.
 *
 * ONE APP, SEVERAL DOORS, AND THEY DO NOT SHARE A KEY
 *
 * A patient proves a mobile number with a texted code. A driver arrives by a
 * signed shift link the pharmacy sent them. A counter scanner claims a pairing
 * code off a screen and has no account at all. Three credentials, three
 * lifetimes, three things they are allowed to do, and nothing in common.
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

/** The three ways in. `staff` is next and is deliberately not faked here. */
export type Door = "patient" | "driver" | "scanner";

const KEY: Record<Door, string> = {
  patient: "rx5000.patient",
  driver: "rx5000.driver",
  scanner: "rx5000.scanner",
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

const Nobody: Held = { patient: null, driver: null, scanner: null };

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
    Promise.all([recall("patient"), recall("driver"), recall("scanner")]).then(
      ([patient, driver, scanner]) => {
        if (!alive) return;
        setHeld({ patient, driver, scanner });
        setReady(true);
      },
    );
    return () => {
      alive = false;
    };
  }, []);

  return (
    <Context.Provider
      value={{
        held,
        ready,
        anybody: Boolean(held.patient || held.driver || held.scanner),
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
