/**
 * What an RX5000 screen is made of: one palette, one scale, one typeface.
 *
 * THE PALETTE IS THE SAME ONE THE PAPER USES
 *
 * These are `backend/app/services/brand.py`'s colours, to the digit. #032153
 * is the ink the wordmark sets "RX" in and #12306b is the lighter navy beside
 * it, both sampled from the artwork rather than chosen to go with it. A claim
 * form, a statement and this screen are then the same product rather than
 * three things made by the same company.
 *
 * A FILL NAMES ITS OWN INK, WHICH IS THE BUG THIS PALETTE SHIPPED WITH
 *
 * `ink` is the wordmark's navy, and on a light page it is both the heading
 * colour and a good button. In DARK mode `ink` becomes a pale blue, because a
 * heading on a near black page has to be light. A button that filled itself
 * with `ink` and wrote white on it was therefore white on pale blue: the text
 * all but disappeared, which is exactly what was reported from a handset in
 * dark mode.
 *
 * So anything filled uses `action` and writes in `onAction`, and those two are
 * defined TOGETHER in each scheme. A colour that something sits on top of and
 * a colour that sits on top of something are different jobs, and one token
 * cannot do both across two schemes.
 *
 * THE RED IN THE LOGO IS HERE NOW, AND IT IS NOT THE RED THAT MEANS STOP
 *
 * It was kept out, on the argument that red in this product means stop: an
 * expired batch, a refused claim, a schedule 5 badge. That argument was about
 * TEXT AND STATE, and it was applied to the whole colour, which left the app
 * entirely navy and looking like somebody else's product. The mark is navy
 * AND red; half a mark is not the brand.
 *
 * So both are here, and they are kept apart by JOB rather than by hue:
 *
 *   `brand` (#ed3d30, sampled from the artwork) is DECORATION. A rule beside
 *   a heading, the rail under the bar, a rating. It is never the only thing
 *   saying something, so it cannot be misread as an alarm: nothing anywhere
 *   is in trouble because a 3pt rule is red.
 *
 *   `stop` (#9e3226) is STATE, and it is a darker, browner red that never
 *   appears without an icon and a sentence beside it. A person reads the
 *   words; the colour only has to agree with them.
 *
 * The two are far enough apart to tell at a glance and are never adjacent,
 * which is checked: see qa/a-filled-control-can-be-read.py.
 *
 * THE TYPEFACE
 *
 * Manrope, which until now was used only by the documents this system prints.
 * The staff web app set Inter, the public portals set whatever the handset
 * happened to have, and the paper set Manrope: three answers to one question.
 * Bundled rather than fetched, because these are phones on Zimbabwean mobile
 * data and a typeface that needs a round trip is a screen that flashes.
 */

/** Light and dark, because a pharmacy at six in the morning is a dark room. */
type Scheme = "light" | "dark";

const ink = {
  /** The wordmark's own ink. Headings, and anything carrying the identity. */
  ink: "#032153",
  /** The lighter navy beside it. Section headings and accents. */
  navy: "#12306b",
  /** Body text. Near black rather than brand navy: a screen set entirely in
   *  the brand colour reads as a brochure, and these are worked from. */
  body: "#16161d",
  soft: "#4a4956",
  faint: "#8a8a99",
  rule: "#d5dae6",
  tint: "#f2f4f9",
  page: "#ffffff",
  /** What a filled control is filled with, and what is written on it.
   *  Always as a pair. See the note above. */
  action: "#032153",
  onAction: "#ffffff",
  /** The navigation bar, which carries the identity at the top of every
   *  screen. Named here rather than typed into the layout as a literal, so
   *  there is one place the brand's navy lives. */
  bar: "#032153",
  onBar: "#ffffff",
  /** The logo's red, sampled from the artwork. DECORATION ONLY: see above. */
  brand: "#ed3d30",
  /** State, and a different red on purpose. See the note above. */
  stop: "#9e3226",
  /** What is drawn ON THE CAMERA FEED, which is not a themed surface.
   *  The viewfinder is whatever the lens is pointing at, so it is dark at a
   *  counter and bright outdoors and it has no idea which scheme the handset
   *  is in. White therefore does NOT vary here, and that is the point of
   *  naming it: the four whites in scanner.tsx read as literals somebody had
   *  forgotten to tokenise, and a later pass at dark mode would have "fixed"
   *  them into grey on a dark picture. It is the same in both schemes
   *  deliberately. See qa/a-filled-control-can-be-read.py.
   */
  onLens: "#ffffff",
  go: "#1f6b4f",
} as const;

const night = {
  ink: "#c8d8f5",
  navy: "#8fb0e8",
  body: "#e8e9ef",
  soft: "#a9abbb",
  faint: "#73748a",
  rule: "#2a2d3d",
  tint: "#181b26",
  page: "#0f1118",
  // Lifted off the wordmark's navy rather than picked: #032153 on a near
  // black page is a button you cannot see, and the pale `ink` above is a
  // button you cannot read white on. This is the same hue, carried up to
  // where it holds white text at arm's length in a dark room.
  action: "#2f62c4",
  onAction: "#ffffff",
  // The bar stays the wordmark's own navy in both schemes. It is the one
  // place the brand is stated outright, and it is dark enough for white in a
  // dark room and in sunlight both.
  bar: "#032153",
  onBar: "#ffffff",
  // THE SAME RED, UNCHANGED. A brand's red is not a theme setting: #ed3d30
  // is 4.77 against this page, which clears the graphic floor comfortably, so
  // there is nothing to fix and lifting it would have made the mark on the
  // phone a different red from the mark on the paper.
  //
  // It was lifted to #ff6a5c first, and the guard caught what that did: it
  // landed on top of the stop red, 1.00 apart, two corals nobody could tell
  // apart. So the STOP red moved instead, which is the one with no identity
  // to protect, and it is now a paler pink that reads as text rather than as
  // a mark.
  brand: "#ed3d30",
  stop: "#ef9a8a",
  // The same white, for the same reason: a camera feed is not a surface this
  // palette controls. See the light scheme's note.
  onLens: "#ffffff",
  go: "#6fc39d",
} as const;

export const colours = (scheme: Scheme = "light") =>
  scheme === "dark" ? night : ink;

export type Colours = ReturnType<typeof colours>;

/**
 * Spacing, on a four point grid.
 *
 * Named for what they are rather than numbered, so a gap is chosen by what it
 * separates. `gutter` is the one that matters: it is the page's own side
 * padding and nothing inside the page adds its own.
 */
export const space = {
  hair: 2,
  tight: 4,
  snug: 8,
  step: 12,
  gap: 16,
  gutter: 20,
  wide: 28,
  room: 40,
} as const;

export const radius = { snug: 8, card: 14, pill: 999 } as const;

/**
 * The type scale, and the only place a font family is named.
 *
 * `label` is the small letterspaced caps the forms are built from: a grey
 * label above a value rather than a caption the same size beside it, which is
 * what makes a screen scannable at arm's length.
 */
export const type = {
  display: { fontFamily: "Manrope-Extrabold", fontSize: 28, lineHeight: 34 },
  title: { fontFamily: "Manrope-Extrabold", fontSize: 21, lineHeight: 27 },
  section: { fontFamily: "Manrope-Bold", fontSize: 15, lineHeight: 20 },
  body: { fontFamily: "Manrope-Regular", fontSize: 16, lineHeight: 23 },
  strong: { fontFamily: "Manrope-Semibold", fontSize: 16, lineHeight: 23 },
  small: { fontFamily: "Manrope-Regular", fontSize: 13.5, lineHeight: 19 },
  label: {
    fontFamily: "Manrope-Semibold",
    fontSize: 11,
    lineHeight: 14,
    letterSpacing: 0.9,
  },
  figure: { fontFamily: "Manrope-Extrabold", fontSize: 32, lineHeight: 38 },
} as const;

/** The faces to load before the first screen draws. */
export const fonts = {
  "Manrope-Regular": require("../fonts/Manrope-Regular.ttf"),
  "Manrope-Semibold": require("../fonts/Manrope-Semibold.ttf"),
  "Manrope-Bold": require("../fonts/Manrope-Bold.ttf"),
  "Manrope-Extrabold": require("../fonts/Manrope-Extrabold.ttf"),
};

/**
 * The smallest thing a finger can be asked to hit.
 *
 * Not a style, a rule. Forty four points is the figure both platforms publish
 * and it is the one number that decides whether somebody standing at a bus
 * stop in the rain can use this.
 */
export const TAP = 44;
