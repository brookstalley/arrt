/* How big a work really is: drawn to scale beside a standing visitor.
 *
 * A picture on a screen has no size, and a miniature and a mural arrive as the same
 * rectangle. The drawing hangs the work on a wall at the height a gallery would, its
 * middle at a visitor's eye, with somebody standing next to it. **Everything in it is
 * at one scale**, chosen so the larger of the two fits; a work too tall to be hung
 * that way starts just above the floor.
 *
 * `sizeDrawing(work)` answers the figure, or null for a work whose height and width
 * are not both known: a guess would be the one thing here a person could not check.
 * `sizeWords(height, width, units)` is the size in words, in the household's units
 * (`label_units`, which a wall's label is set in too). */

import { copiesOf } from "./picture.js";
import { el } from "./render.js";

/* The visitor, and the height at which a gallery centres a picture, in centimetres. */
const PERSON = 170;
const EYE = 150;

/* The least wall left under a work too tall to be centred at the eye, in centimetres. */
const SKIRTING = 20;

/* The drawing's own size, in its own units: the wall's width and the floor's line. */
const WIDE = 460;
const FLOOR = 312;
const DEEP = 330;

/* Drawing units to a centimetre, at most: the visitor stands about two thirds of the
 * wall tall beside a work of ordinary size. */
const SCALE = 1.15;

/* The visitor's place at the left, in centimetres: their shoulders, and the step
 * between them and the work. */
const SHOULDERS = 40;
const STEP = 35;

const SVG = "http://www.w3.org/2000/svg";

function drawn(tag, attrs, children = []) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attrs)) if (value !== null) node.setAttribute(name, String(value));
  node.append(...children);
  return node;
}

/* Where everything stands, in centimetres from the floor and the wall's left end, and
 * the scale they are all drawn at. */
export function hungAt(height, width) {
  const foot = Math.max(SKIRTING, EYE - height / 2);
  const tallest = Math.max(PERSON, foot + height);
  const scale = Math.min(SCALE, (FLOOR - 8) / tallest, (WIDE - 12) / (SHOULDERS + STEP + width));
  // In the middle of what is left of the wall, so a small work is not hung in a corner.
  const free = WIDE / scale - (SHOULDERS + STEP) - width;
  return { scale, foot, left: SHOULDERS + STEP + free / 2 };
}

export function sizeDrawing(work) {
  const { height_cm: height, width_cm: width } = work;
  if (!height || !width) return null;
  const { scale, foot, left } = hungAt(height, width);
  const at = { x: left * scale, y: FLOOR - (foot + height) * scale, width: width * scale, height: height * scale };
  const copies = copiesOf(work);
  // The visitor is drawn 200 units tall and stood on the floor at the drawing's scale.
  const tall = (PERSON * scale) / 200;
  return drawn("svg", { class: "size-drawing", viewBox: `0 0 ${WIDE} ${DEEP}`, "aria-hidden": "true", focusable: "false" }, [
    drawn("path", { class: "size-floor", d: `M0 ${FLOOR}H${WIDE}` }),
    drawn("g", { class: "size-person", transform: `translate(0 ${FLOOR - PERSON * scale}) scale(${tall})` }, [
      drawn("circle", { cx: 24, cy: 12, r: 12 }),
      drawn("path", { d: "M24 27C10 27 4 35 4 48v46c0 6 8 6 8 0V57h2v136c0 9 9 9 9 0v-72h2v72c0 9 9 9 9 0V57h2v37c0 6 8 6 8 0V48c0-13-6-21-20-21z" }),
    ]),
    drawn("rect", { class: "size-work", ...at }),
    copies ? drawn("image", { ...at, href: copies.src, preserveAspectRatio: "xMidYMid slice" }) : null,
  ].filter(Boolean));
}

const ONE_PLACE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const CM_PER_INCH = 2.54;

/* The size as a museum gives it, height before width, or whichever half is known. */
export function sizeWords(height, width, units) {
  const metric = units === "metric";
  const [unit, value] = metric ? ["cm", (cm) => ONE_PLACE.format(cm)] : ["in", (cm) => ONE_PLACE.format(cm / CM_PER_INCH)];
  if (height && width) return `${value(height)} × ${value(width)} ${unit}`;
  if (height) return `${value(height)} ${unit} high`;
  if (width) return `${value(width)} ${unit} wide`;
  return null;
}

/* The section's one figure: the drawing, and under it the size in words. The drawing
 * is for the eye, and the words say all of it. Null when neither side is known. */
export function sizeFigure(work, units) {
  const words = sizeWords(work.height_cm, work.width_cm, units);
  if (!words) return null;
  const drawing = sizeDrawing(work);
  const visitor = units === "metric" ? "1.7 m" : "5 ft 7 in";
  return el("figure", { class: "size" }, [
    drawing,
    el("figcaption", {}, [el("span", { class: "size-words", text: words }), drawing ? el("span", { class: "size-visitor", text: `Beside a visitor ${visitor} tall.` }) : null]),
  ]);
}
