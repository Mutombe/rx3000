/** A short sound, for the one thing a cashier is not looking at.
 *
 *  WHY A SOUND AT ALL
 *
 *  The till's "Awaiting payment" list is filled by somebody in another room.
 *  A dispenser hands over medicine, the scheme leaves a shortfall, and the
 *  sale is on the cashier's list from that moment — but the cashier is facing
 *  a customer, not a tab. Until they happen to look, the patient walks to the
 *  front shop and waits at a till that does not know they are coming.
 *
 *  So the list says so out loud. Two notes, a fifth apart, about a third of a
 *  second: long enough to notice across a counter and short enough not to be
 *  the thing anybody remembers about this software.
 *
 *  WHY IT IS SYNTHESISED RATHER THAN A FILE
 *
 *  No asset to ship, nothing to fetch, and it works with no connection — which
 *  matters, because the till is the screen that has to keep working when the
 *  line is down. A sound file would be one more request on a page that already
 *  has to survive without the network.
 *
 *  WHO HEARS IT
 *
 *  Only whoever has the till open. This is the desktop application, one
 *  machine per counter, and nothing is broadcast: the sound is made by the
 *  page that noticed the change.
 *
 *  AND IT IS NOT AN ALARM. It plays when something ARRIVES, once per arrival.
 *  A sound that repeats until acknowledged is one somebody turns the speakers
 *  off to escape, and then they hear nothing at all for the rest of the day.
 */

let context: AudioContext | null = null;

/** The audio context, made on first use.
 *
 *  Browsers refuse one created before the page has been interacted with, and
 *  a till has been clicked on by definition before anything arrives. Made
 *  lazily so a page nobody has touched never asks.
 */
function audio(): AudioContext | null {
  if (context) return context;
  try {
    const Ctor = window.AudioContext
      || (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!Ctor) return null;
    context = new Ctor();
    return context;
  } catch {
    // No audio on this machine, or the browser refused. The list still
    // updates; the sound was the courtesy, not the mechanism.
    return null;
  }
}

/** One note. */
function note(ctx: AudioContext, hz: number, at: number, seconds: number) {
  const osc = ctx.createOscillator();
  const gain = ctx.createGain();
  // A sine, because a square or a saw at till volume is a buzzer, and this is
  // not an emergency.
  osc.type = "sine";
  osc.frequency.value = hz;
  // Shaped rather than switched: a note that starts and stops instantly
  // clicks, and the click is the part that sounds cheap.
  gain.gain.setValueAtTime(0, at);
  gain.gain.linearRampToValueAtTime(0.08, at + 0.02);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + seconds);
  osc.connect(gain).connect(ctx.destination);
  osc.start(at);
  osc.stop(at + seconds + 0.02);
}

/**
 * Something new is waiting to be paid for.
 *
 * Deliberately quiet and deliberately two notes rising: a pharmacy counter
 * already beeps for a barcode, and this has to be distinguishable from that
 * without being louder than it.
 */
export function somethingArrived(): void {
  const ctx = audio();
  if (!ctx) return;
  try {
    // A context can be suspended by the browser between uses; resuming is a
    // promise nobody needs to wait for, because the notes are scheduled
    // against the clock rather than played immediately.
    if (ctx.state === "suspended") void ctx.resume();
    const now = ctx.currentTime + 0.01;
    note(ctx, 740, now, 0.12);          // F#5
    note(ctx, 1109, now + 0.1, 0.18);   // C#6, a fifth above
  } catch {
    // Same reasoning as above: this is the courtesy.
  }
}
