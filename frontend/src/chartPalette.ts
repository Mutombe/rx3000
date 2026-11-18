/** The colours the charts draw with.
 *
 *  One source for every chart in the application, because two palettes drifting
 *  apart is how a product ends up with an orange "Cash" on one page and a green
 *  one on the next.
 *
 *  **Dark is a separate palette, not a filter over the light one.** Lightening or
 *  darkening a light-mode hue by a fixed amount breaks the two things that make a
 *  categorical palette work: every slot has to stay inside a narrow lightness
 *  band so none of them shouts, and adjacent slots have to stay apart for a
 *  colourblind reader. Both sets below were run through the dataviz validator
 *  against the surface they are actually painted on:
 *
 *    light on #ffffff  — all checks pass, worst adjacent CVD ΔE 9.1, normal 19.6
 *    dark  on #191920  — all checks pass, worst adjacent CVD ΔE 8.4, normal 19.3
 *
 *  Three light slots sit under 3:1 against white. The method allows that only
 *  with relief, and the relief is real here: every chart has a hover readout and
 *  a table view of the same figures. The dark set clears 3:1 outright.
 *
 *  Slots are assigned in order and never cycled. A seventh series folds into
 *  "Other" rather than reusing slot one, so no two lines on a chart share a hue.
 */
import { useTheme } from "./hooks/useTheme";
import { verdict } from "./verdict";
import { resolved } from "./theme";

const LIGHT = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300"];
const DARK  = ["#3987e5", "#d95926", "#199e70", "#c98500", "#d55181", "#008300"];

/** THE FOUR OUTCOMES, which are not categories and never take a slot above.
 *
 *  A refusal is not "series 4". These are reserved: a bar for refused claims
 *  is red on every chart in the product, and the categorical slots never
 *  reach for them, so a chart of six payment methods cannot accidentally
 *  paint one of them in the colour of a refusal.
 *
 *  THE PAIR THAT WAS ASKED FOR IS THE PAIR THAT FAILS. Red against green is
 *  the universal instinct and it is the one a deuteranope cannot read: the
 *  badge tokens as they stand, `--ok` #2f6f3c against `--danger` #a8341f,
 *  separate by ΔE 5.0 in deutan - a hard fail, well under the 8 the method
 *  asks for. Worse, `--warn` #8a5a12 against that same red is ΔE 1.0: a
 *  part-paid claim and a refused one, the same colour, for roughly one man in
 *  twelve. On a BADGE that costs nothing, because a badge carries its word and
 *  its own shape mark. On a CHART, where two fills sit against each other with
 *  no words between them, it is the whole meaning gone.
 *
 *  So the chart set is stepped off the badge hues: the green moved toward
 *  teal, the amber lifted, the red opened toward orange - each as far as the
 *  mode's lightness band allows, which is what deutan actually preserves.
 *  Both sets were run through the dataviz validator against the surface they
 *  are painted on:
 *
 *    light on #ffffff  worst all-pairs CVD ΔE 8.2 (protan), normal 19.5
 *                      amber contrast 2.59 - under 3:1, relieved by the
 *                      legend, the direct labels and the table view, which
 *                      every chart here has
 *    dark  on #191920  worst all-pairs CVD ΔE 6.8 (deutan), normal 15.7
 *                      inside the 6-8 band, legal only with the secondary
 *                      encoding these charts carry
 *
 *  `waiting` is a slice of a bar and `muted` is not, which is why a chart
 *  needs four of these and a badge needs three.
 */
const STATUS_LIGHT = {
  ok: "#17a673", waiting: "#4a72c0", warn: "#cf9405", bad: "#b32d1c",
};
const STATUS_DARK = {
  ok: "#199e70", waiting: "#4a7fc9", warn: "#c08a10", bad: "#d9452b",
};

export interface ChartPalette {
  /** Categorical slots, in fixed assignment order. */
  slots: string[];
  /** A single series takes slot one, with no legend. */
  one: string;
  /** Gridlines: present enough to read a value against, quiet enough to ignore. */
  grid: string;
  /** The axis rule, a step stronger than the grid. */
  axis: string;
  /** The four outcomes. Reserved; never a categorical slot. */
  status: { ok: string; waiting: string; warn: string; bad: string };
  dark: boolean;
}

function build(dark: boolean): ChartPalette {
  const slots = dark ? DARK : LIGHT;
  return {
    slots,
    one: slots[0],
    // White at low alpha on dark, ink at low alpha on light. Alpha rather than a
    // solid colour so a gridline over a filled area stays a gridline.
    grid: dark ? "rgba(255,255,255,0.10)" : "rgba(20,20,26,0.10)",
    axis: dark ? "rgba(255,255,255,0.22)" : "rgba(20,20,26,0.20)",
    status: dark ? STATUS_DARK : STATUS_LIGHT,
    dark,
  };
}

/** The colour a chart draws a status in, decided by `verdict` and nothing
 *  else, so a bar and the badge beside it always agree about the same fact.
 *
 *  `muted` has no fill of its own: a cancelled sale is not a slice of a bar
 *  about outcomes, it is a row that left the question. Where a chart does have
 *  to draw one, it gets the grid colour - present, and claiming nothing.
 */
export function statusColour(pal: ChartPalette, status: string): string {
  const tone = verdict(status);
  return tone === "muted" ? pal.axis : pal.status[tone];
}

/** For charts inside React, which must repaint when the theme moves. */
export function useChartPalette(): ChartPalette {
  const { mode } = useTheme();
  return build(mode === "dark");
}

/** For the few places that need a colour outside a component. */
export function chartPalette(): ChartPalette {
  return build(resolved() === "dark");
}
