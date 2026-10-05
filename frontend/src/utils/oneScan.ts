/**
 * One box, moved past the lens, is one scan.
 *
 * WHAT WAS WRONG, AND IT WAS WRONG IN BOTH SCANNERS
 *
 * A camera reports a barcode it can see on EVERY FRAME, which is twenty or
 * thirty times a second for as long as you hold it there. Both scanners dealt
 * with that by remembering when each code was last sent and ignoring it for
 * a fixed window. That is not a rule about boxes, it is a rule about clocks, and
 * it gets the common case wrong in both directions:
 *
 *   HOLD ONE BOX STILL and it is sent again every 2.5 seconds. The operator
 *   scanned one tin; the counter counted four. Nobody saw it on the phone,
 *   because the phone is told only that each one arrived.
 *
 *   SCAN TWO IDENTICAL BOXES in quick succession, which is what receiving a
 *   delivery IS, and the second is silently dropped.
 *
 * The real rule is physical. A code is spent while it is still in front of the
 * camera, and it is a new scan when it has GONE and come back. So this tracks
 * the last frame each code appeared in, and lets it through only when there is
 * a gap: the box left the lens, or a different box arrived.
 *
 * AND A REFUSED CODE IS NEVER RETRIED. A pairing code the server rejected is
 * single use or expired; offering it again every 2.5 seconds for as long as it
 * sits in frame is a request storm and, with haptics on the failure, a phone
 * that vibrates without stopping. Which is exactly what was reported.
 * THIS FILE HAS A TWIN. `mobile/apps/rx5000/lib/oneScan.ts` is the same rule
 * for the app's camera, character for character below the header, because the
 * two scanners are the same product and a counter cannot be told that one of
 * them counts boxes differently. qa/one-box-is-one-scan.mjs runs this logic
 * and checks the two copies have not drifted.
 */

/** How long a code must be out of frame before it counts as a new box.
 *
 *  Long enough that a flicker, a hand shadow or a frame the decoder missed is
 *  not a second scan; short enough that pulling one tin away and presenting
 *  the next of the same kind is. */
export const GONE_MS = 900;

type Memory = {
  /** The last frame this code was seen in. */
  seen: number;
  /** Set once it has been acted on, so a code in continuous view is spent. */
  spent: boolean;
  /** Why it was refused, if it was. A refused code is never offered again. */
  refused?: string;
};

export class OneScan {
  private memory = new Map<string, Memory>();

  /**
   * Offer a code the camera just read. True means act on it.
   *
   * Called on every frame, so it does the cheapest thing possible and never
   * allocates on the common path, which is "this is the same box as last
   * frame".
   */
  offer(code: string, now: number = Date.now()): boolean {
    const had = this.memory.get(code);
    if (!had) {
      this.memory.set(code, { seen: now, spent: true });
      return true;
    }

    const gone = now - had.seen >= GONE_MS;
    had.seen = now;

    // Refused once is refused. It is not going to start working because it
    // is still in shot, and retrying it is what made the phone buzz without
    // stopping.
    if (had.refused) return false;

    if (!gone) return false;        // the same box, still there
    had.spent = true;
    return true;                    // it went away and came back: a new box
  }

  /** This code was refused, and must not be offered again. */
  refuse(code: string, why: string): void {
    const had = this.memory.get(code);
    if (had) had.refused = why;
    else this.memory.set(code, { seen: Date.now(), spent: true, refused: why });
  }

  /** Whether this code has already been refused, and what was said. */
  refusedFor(code: string): string | undefined {
    return this.memory.get(code)?.refused;
  }

  /** Start again: a new pairing, or the operator asking for one. */
  clear(): void {
    this.memory.clear();
  }

  /** How many distinct codes are being remembered, for the guard. */
  get size(): number {
    return this.memory.size;
  }
}

/**
 * What a pairing code looks like: six characters of the server's alphabet.
 *
 * Kept in step with `ALPHABET` in `services/scanner_link.py`, which leaves out
 * O, 0, I, 1, B, S and Z because somebody has to read this aloud across a
 * counter. The web scanner has carried this test for a while and the app never
 * got it, which is why pointing the app at a product barcode before pairing
 * posted a tin of beans to the pairing endpoint, thirty times a second, and
 * buzzed an error for each one.
 *
 * Checked here only to tell a pairing code apart from the other things a
 * camera can see. The server still decides whether it is a real one.
 */
export const PAIRING_SHAPE = /^[ACDEFGHJKLMNPQRTUVWXY2345679]{6}$/;

/** What to say when somebody scans the wrong thing at the door. */
export function notAPairingCode(code: string): string {
  return code.trim().length > 8
    ? "That is a product label, not a pairing code. Pair with a counter first."
    : "That is not a pairing code. The counter shows six characters.";
}
