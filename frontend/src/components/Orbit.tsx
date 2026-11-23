/** A dotted orb that keeps changing what it is doing, while the work is out.
 *
 *  WHY NOT A SPINNER
 *
 *  A dispensing takes a few seconds, and on a medical aid it takes longer: the
 *  claim goes to a switch, the switch goes to an administrator, and the
 *  administrator answers when it answers. A ring turning at a constant rate
 *  for six seconds reads as a stall. It is the same picture at second one and
 *  second six, so the only thing it can tell a dispenser is "no news", and the
 *  longer it turns the more it looks like nothing is happening at all.
 *
 *  So the orb changes what it is doing every second and a half. Nothing about
 *  the change is a claim of progress - it does not know how far along the work
 *  is and must not pretend to - but a picture that is visibly different from
 *  the one two seconds ago is a picture that is visibly alive. That is the
 *  honest thing a wait indicator can offer.
 *
 *  THE FIVE MOTIONS
 *
 *  Named after the ones asked for, out of the nine in the orb library this
 *  follows: shaping, solving, working, connecting, weaving. They are written
 *  here rather than taken from it - that library is Kotlin for Android and
 *  iOS, and this is a dot's position in an SVG - but the idea is its idea: an
 *  orb of dots whose motion has a character, rather than a ring with a gap in
 *  it.
 *
 *    shaping     the ring pulls itself into a rounded square and back out
 *    solving     the dots step round in discrete hops, pausing between them
 *    working     a steady turn with a wave of size travelling through it
 *    connecting  the ring parts into two arcs that drift away and rejoin
 *    weaving     two interleaved sets of dots cross over one another
 *
 *  ONE ANIMATION FRAME, AND ONLY WHILE WORK IS OUT. The maths is a sine and a
 *  cosine per dot and there are ten dots; the loop is started by mounting and
 *  stopped by unmounting, and this only exists on screen while something is
 *  actually in flight. A till is not asked to animate anything in the time
 *  nobody is waiting.
 *
 *  AND IT HOLDS STILL IF THE MACHINE ASKS IT TO. `prefers-reduced-motion`
 *  gets the orb at rest rather than no orb: the dots are the thing that says
 *  work is out, and taking them away would say the opposite.
 */
import { useEffect, useRef, useState } from "react";

/** The motions, in the order they are gone through. */
export const MOTIONS = ["shaping", "solving", "working", "connecting",
                        "weaving"] as const;
export type Motion = (typeof MOTIONS)[number];

/** How long each motion is held. Long enough to be read as a shape, short
 *  enough that a six-second wait is four different pictures. */
const HOLD_MS = 1500;

const DOTS = 10;
const TAU = Math.PI * 2;

/** Where one dot is, and how big, for a given motion at a given moment.
 *
 *  `turn` is seconds since the orb appeared, `slot` is which dot (0..DOTS-1),
 *  and the answer is in a space of radius 1 about the origin, so the caller
 *  decides the size.
 */
function place(motion: Motion, turn: number, slot: number) {
  const angle = (slot / DOTS) * TAU;
  let radius = 0.78;
  let size = 1;
  let along = angle;

  if (motion === "shaping") {
    // A ROUNDED SQUARE AND BACK. A superellipse of exponent `n`: at n = 2 it
    // is the circle it started as, and as n rises the ring squares off. The
    // exponent breathes rather than jumping, so the shape arrives and leaves
    // rather than snapping between two states.
    const n = 2 + 2.6 * (0.5 - 0.5 * Math.cos(turn * 1.9));
    const c = Math.abs(Math.cos(angle)), s = Math.abs(Math.sin(angle));
    radius = 0.80 / Math.pow(Math.pow(c, n) + Math.pow(s, n), 1 / n);
    size = 1;
  } else if (motion === "solving") {
    // DISCRETE HOPS WITH A PAUSE IN THEM. The whole ring steps a tenth of a
    // turn, waits, and steps again - the gait of something trying one
    // candidate at a time. `ease` is 0 while it waits and runs 0 to 1 over
    // the last third of each step, so the pause is real and not just slow.
    const step = turn * 2.4;
    const whole = Math.floor(step);
    const part = step - whole;
    const ease = part < 0.62 ? 0 : (part - 0.62) / 0.38;
    along = angle + ((whole + ease * ease * (3 - 2 * ease)) / DOTS) * TAU;
    radius = 0.78;
    // The dot that has just landed is briefly the brightest thing in the orb.
    const landed = ((slot - whole) % DOTS + DOTS) % DOTS;
    size = landed === 0 ? 1.45 - 0.45 * ease : 0.85;
  } else if (motion === "working") {
    // A STEADY TURN WITH A WAVE OF SIZE THROUGH IT. The ring itself barely
    // moves; what travels is which dots are large, which is the picture of
    // something being got on with.
    along = angle + turn * 1.15;
    const phase = angle - turn * 3.1;
    size = 0.72 + 0.62 * (0.5 + 0.5 * Math.sin(phase));
    radius = 0.78 + 0.05 * Math.sin(phase);
  } else if (motion === "connecting") {
    // TWO ARCS THAT PART AND REJOIN. The dots either side of the vertical
    // split away from each other and come back together; the moment they
    // meet is the point of the motion, so the gap closes to nothing rather
    // than to a smaller gap.
    const open = 0.5 - 0.5 * Math.cos(turn * 1.55);
    const side = Math.cos(angle) >= 0 ? 1 : -1;
    along = angle + side * open * 0.42;
    radius = 0.78;
    // Brightest when they are touching, which is when there is something to
    // notice.
    size = 0.8 + 0.5 * (1 - open);
  } else {
    // WEAVING. Two interleaved sets on sine paths of opposite phase, so odd
    // and even dots cross through one another twice a cycle. The crossing is
    // the whole figure and it only reads if the two sets are the same size,
    // which is why nothing here changes `size`.
    const set = slot % 2 === 0 ? 1 : -1;
    along = angle + turn * 0.85;
    radius = 0.78 + set * 0.2 * Math.sin(turn * 2.3 + angle * 2);
    size = 0.95;
  }
  return {
    x: Math.cos(along) * radius,
    y: Math.sin(along) * radius,
    size,
  };
}

export default function Orbit({ size = 20, title = "Working" }: {
  size?: number; title?: string;
}) {
  const [, tick] = useState(0);
  const began = useRef(performance.now());
  const still = useRef(false);

  useEffect(() => {
    still.current = window.matchMedia?.(
      "(prefers-reduced-motion: reduce)").matches ?? false;
    if (still.current) return;
    let alive = true;
    let frame = 0;
    const loop = () => {
      if (!alive) return;
      tick((n) => n + 1);
      frame = window.requestAnimationFrame(loop);
    };
    frame = window.requestAnimationFrame(loop);
    // STOPPED BY UNMOUNTING, which is the only reason it is safe for this to
    // be a frame loop at all: the chip is removed when the work lands.
    return () => { alive = false; window.cancelAnimationFrame(frame); };
  }, []);

  const elapsed = still.current ? 0 : (performance.now() - began.current) / 1000;
  const motion = MOTIONS[Math.floor((elapsed * 1000) / HOLD_MS) % MOTIONS.length];
  const half = size / 2;
  // The dots have to fit inside the box at their largest, and the largest a
  // dot gets is 1.45 of the base. Worked out rather than guessed, because a
  // dot clipped by the viewBox is the one thing that would look like a bug.
  const dot = size * 0.082;
  const reach = half - dot * 1.5;

  return (
    <svg className="orbit" width={size} height={size}
         viewBox={`0 0 ${size} ${size}`} role="img" aria-label={title}
         data-motion={motion}>
      {Array.from({ length: DOTS }, (_, slot) => {
        const at = place(motion, elapsed, slot);
        return (
          <circle key={slot}
                  cx={half + at.x * reach} cy={half + at.y * reach}
                  r={dot * at.size}
                  // The faintest dots are not invisible: a dot that fades out
                  // entirely leaves a hole in the ring, and a ring with a
                  // hole in it is a spinner again.
                  opacity={0.45 + 0.55 * Math.min(1, at.size)} />
        );
      })}
    </svg>
  );
}
