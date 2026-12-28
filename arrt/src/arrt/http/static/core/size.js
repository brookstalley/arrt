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
 * `sizeFigure(work)` is that and the size in words under it (`core/units.js`). */

import { copiesOf } from "./picture.js";
import { el } from "./render.js";
import { CENTRE, SKIRTING } from "./sizes.js";
import { sizeWords, visitorWords } from "./units.js";
import { VISITOR } from "./visitor.js";

/* The drawing's own size, in its own units: the wall's width and the floor's line. */
const WIDE = 460;
const FLOOR = 312;
const DEEP = 330;

/* Drawing units to a centimetre, at most: the visitor stands about two thirds of the
 * wall tall beside a work of ordinary size. */
const SCALE = 1.15;

/* Between the visitor, at the left, and the work, in centimetres. */
const STEP = 25;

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
  const foot = Math.max(SKIRTING, CENTRE - height / 2);
  const tallest = Math.max(VISITOR.tall, foot + height);
  const scale = Math.min(SCALE, (FLOOR - 8) / tallest, (WIDE - 12) / (VISITOR.wide + STEP + width));
  // In the middle of what is left of the wall, so a small work is not hung in a corner.
  const free = WIDE / scale - (VISITOR.wide + STEP) - width;
  return { scale, foot, left: VISITOR.wide + STEP + free / 2 };
}

export function sizeDrawing(work) {
  const { height_cm: height, width_cm: width } = work;
  if (!height || !width) return null;
  const { scale, foot, left } = hungAt(height, width);
  const at = { x: left * scale, y: FLOOR - (foot + height) * scale, width: width * scale, height: height * scale };
  const copies = copiesOf(work);
  return drawn("svg", { class: "size-drawing", viewBox: `0 0 ${WIDE} ${DEEP}`, "aria-hidden": "true", focusable: "false" }, [
    drawn("path", { class: "size-floor", d: `M0 ${FLOOR}H${WIDE}` }),
    drawn("path", {
      class: "size-person",
      d: VISITOR.outline,
      "fill-rule": "evenodd",
      transform: `translate(0 ${FLOOR - VISITOR.tall * scale}) scale(${scale})`,
    }),
    drawn("rect", { class: "size-work", ...at }),
    copies ? drawn("image", { ...at, href: copies.src, preserveAspectRatio: "xMidYMid slice" }) : null,
  ].filter(Boolean));
}

/* The section's one figure: the drawing, and under it the size in words. The drawing
 * is for the eye, and the words say all of it. Null when neither side is known. */
export function sizeFigure(work) {
  const words = sizeWords(work.height_cm, work.width_cm);
  if (!words) return null;
  const drawing = sizeDrawing(work);
  return el("figure", { class: "size" }, [
    drawing,
    el("figcaption", {}, [
      el("span", { class: "size-words", text: words }),
      drawing ? el("span", { class: "size-visitor", text: `Beside a visitor ${visitorWords()} tall.` }) : null,
    ]),
  ]);
}
