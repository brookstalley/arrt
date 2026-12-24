/* The mat: which colours are one, and where a wall puts it.
 *
 * The server composes no canvas: each Player draws a work inside its mat, by
 * the rule in `player-contract.md` § Layout. `matLayout` is that
 * rule, ported line for line from the Player's `layout` (`src/arrt_player/
 * compose.py` in brookstalley/arrt-player), and the browser suite runs every
 * vector in `contract/vectors/mat-geometry.json` through it, so the two cannot
 * drift without a test saying so.
 *
 * **The page is a screen with no known density**, as an HDMI monitor is: it
 * cannot know its physical size, so the mat takes the contract's relative
 * width, a share of the shorter side, and the Player's default bottom weight. */

/* The contract's share of the screen's shorter side, for a screen of unknown
 * density. Checked against the vectors file's `relative_width`. */
export const RELATIVE_MAT_WIDTH = 0.06;

/* The bottom margin over the side margin: a true-centred picture reads as
 * sitting low. The Player's default, which the no-density vectors carry. */
export const BOTTOM_WEIGHT = 1.15;

export const MAT_MODES = ["none", "proportional", "full"];

/* A mat colour the catalogue would hold: `#rrggbb`. Anything else draws no mat,
 * as a Player does, because inventing a colour would put up a mat the Library
 * never chose. Checked here as well as by the catalogue because the colour
 * becomes a style value. */
const HEX = /^#[0-9a-fA-F]{6}$/;

export function isMatColour(value) {
  return typeof value === "string" && HEX.test(value);
}

/* The contract's rounding: half up, as the Player's `floor(x + 0.5)`. */
function roundHalfUp(value) {
  return Math.floor(value + 0.5);
}

/* The side-and-top margin and the bottom margin, in whole pixels. */
function margins({ screen, pixelsPerInch, matWidthInches, bottomWeight, mode }) {
  if (mode === "none") return [0, 0];
  const side =
    pixelsPerInch === null || pixelsPerInch === undefined
      ? roundHalfUp(RELATIVE_MAT_WIDTH * Math.min(screen.width, screen.height))
      : roundHalfUp(matWidthInches * pixelsPerInch);
  return [side, roundHalfUp(side * bottomWeight)];
}

/* Below this share of the space inside the mat, along its longer reach, a work is small
 * for a wall. The server's line (`TOO_SMALL_SHARE`, `programming/adequacy.py`), which
 * judges a work once it hangs; here it is asked before, of a wall the work is not on. */
export const SMALL_SHARE = 0.5;

/* Whether a work of these pixels fills less than half of a screen, judged as the server
 * judges it: inside the contract's own mat, whatever mat the wall draws. */
export function smallOn(screen, work) {
  const [side, bottom] = margins({ screen, pixelsPerInch: null, matWidthInches: null, bottomWeight: BOTTOM_WEIGHT, mode: "proportional" });
  const boxW = Math.max(1, screen.width - 2 * side);
  const boxH = Math.max(1, screen.height - side - bottom);
  return Math.max(work.width / boxW, work.height / boxH) < SMALL_SHARE;
}

/* Where the work and its mat go on one screen, in whole pixels from its top
 * left: `{ work, mat }`, each `{ left, top, width, height }`, `mat` null in
 * mode `none`.
 *
 * **The work is centred in the box, not on the screen.** The box sits higher
 * than centre because its bottom margin is the deeper one, and centring on the
 * screen would undo the bottom weighting while every size stayed right. A work
 * smaller than the box is not enlarged. */
export function matLayout({ screen, work, mode = "proportional", pixelsPerInch = null, matWidthInches = null, bottomWeight = BOTTOM_WEIGHT }) {
  const [side, bottom] = margins({ screen, pixelsPerInch, matWidthInches, bottomWeight, mode });
  const boxW = Math.max(1, screen.width - 2 * side);
  const boxH = Math.max(1, screen.height - side - bottom);
  const scale = Math.min(boxW / work.width, boxH / work.height, 1.0);
  const width = Math.max(1, roundHalfUp(work.width * scale));
  const height = Math.max(1, roundHalfUp(work.height * scale));
  const placed = { left: side + Math.floor((boxW - width) / 2), top: side + Math.floor((boxH - height) / 2), width, height };
  let mat;
  if (mode === "none") mat = null;
  else if (mode === "full") mat = { left: 0, top: 0, width: screen.width, height: screen.height };
  else mat = { left: placed.left - side, top: placed.top - side, width: width + 2 * side, height: height + side + bottom };
  return { work: placed, mat };
}
