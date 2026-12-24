/* The room a work hangs in: a full-width area set on the work's own mat colour,
 * and the two inks that can be read there.
 *
 * `roomFor(mat)` is the rule, and pure: any colour in, a ground and its inks
 * out. **The ground is the work's own colour, moved only as far as reading
 * needs.** Whichever of paper and ink stands out more against it is chosen, and
 * the ground's lightness then moves away from that ink until the contrast is
 * 4.5:1, WCAG AA for text; most colours need no move at all, and only a band of
 * middling ones needs any. It is held over the whole colour cube by
 * `tests/unit/test_the_room.py`, because the colour is whatever the picture is
 * and no palette was ever checked for it.
 *
 * `room(mat, children)` is the element. It carries `--ground`, `--ink` and
 * `--ink-muted`, which every shared piece reads before the page's own text
 * colours, so a label or a hang needs no variant for standing in one
 * (`styles/pieces.css`). **A page whose first element is a room opens on it**,
 * and the masthead over it takes the same ground and ink (`core/masthead.js`). */

import { isMatColour } from "./mat.js";
import { el } from "./render.js";

/* The two inks: the label's paper and its print. Not tokens, because they do not
 * change with the scheme: the room's colour is the work's, by day and by night. */
const PAPER = "#fbf8f1";
const PRINT = "#17130e";

/* The ground for a work no mat has been chosen for, and for one not held until its own
 * is read off its picture (`core/unheld.js`): the brown of a frame, dark enough to set
 * any picture off and close to none. */
const NO_MAT = "#3a332b";

/* WCAG 2.1 AA for text. */
const READABLE = 4.5;

/* How much of the ink the quieter text keeps, at best. Raised step by step to
 * the whole ink where the room is too close to it for less to be read. */
const MUTED = 0.78;
const MUTED_STEP = 0.02;

const channels = (hex) => [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16));
const hex = (rgb) => `#${rgb.map((value) => value.toString(16).padStart(2, "0")).join("")}`;

/* sRGB to linear light and back, as WCAG 2.1 defines relative luminance. */
const toLinear = (value) => (value / 255 <= 0.04045 ? value / 255 / 12.92 : ((value / 255 + 0.055) / 1.055) ** 2.4);
const fromLinear = (light) => 255 * (light <= 0.0031308 ? light * 12.92 : 1.055 * light ** (1 / 2.4) - 0.055);
const luminance = (rgb) => {
  const [r, g, b] = rgb.map(toLinear);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};

function contrast(a, b) {
  const [light, dark] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (light + 0.05) / (dark + 0.05);
}

/* The ground taken just far enough from the ink: scaled down in linear light
 * under paper, mixed toward white under print, both of which keep the colour's
 * hue. Rounded away from the ink, so the eight-bit answer is past the line the
 * exact one is on. */
function readableUnder(ground, ink) {
  const light = luminance(ground);
  const under = luminance(ink);
  if (under > light) {
    const share = ((under + 0.05) / READABLE - 0.05) / light;
    return ground.map((value) => Math.max(0, Math.floor(fromLinear(toLinear(value) * share))));
  }
  const share = ((under + 0.05) * READABLE - 0.05 - light) / (1 - light);
  return ground.map((value) => {
    const from = toLinear(value);
    return Math.min(255, Math.ceil(fromLinear(from + (1 - from) * share)));
  });
}

/* The ground and inks for a work's mat, `#rrggbb` or null: `{ ground, ink, muted }`. */
export function roomFor(mat) {
  let ground = channels(isMatColour(mat) ? mat : NO_MAT);
  const [paper, print] = [channels(PAPER), channels(PRINT)];
  const ink = contrast(ground, paper) >= contrast(ground, print) ? paper : print;
  if (contrast(ground, ink) < READABLE) ground = readableUnder(ground, ink);
  let muted = ink;
  for (let share = MUTED; share < 1; share += MUTED_STEP) {
    const mixed = ink.map((value, at) => Math.round(value * share + ground[at] * (1 - share)));
    if (contrast(mixed, ground) >= READABLE) {
      muted = mixed;
      break;
    }
  }
  return { ground: hex(ground), ink: hex(ink), muted: hex(muted) };
}

/* What a room's custom properties are called, and what the masthead copies. */
const PROPERTIES = ["--ground", "--ink", "--ink-muted"];

/* Fired on a room whose colour changed after it was drawn. */
export const ROOM_CHANGED = "roomchange";

function colour(node, mat) {
  const { ground, ink, muted } = roomFor(mat);
  node.style.setProperty("--ground", ground);
  node.style.setProperty("--ink", ink);
  node.style.setProperty("--ink-muted", muted);
  // The browser's own controls and scrollbars inside it, drawn for its ground
  // and not for the scheme the rest of the page is in.
  node.style.colorScheme = ink === PAPER ? "dark" : "light";
}

/* A room on a work's mat (`work.mat`, which may be missing), holding `children`. */
export function room(mat, children = [], attrs = {}) {
  const node = el("section", { ...attrs, class: ["room", attrs.class].filter(Boolean).join(" ") }, children);
  colour(node, mat);
  return node;
}

/* Turn a room that is on the page to another work's colour. The one place the
 * colour moves rather than cuts (`design-direction.md` § Motion): two works in
 * turn stand in one room, and the mat of one not held comes after its picture. */
export function setRoom(node, mat) {
  node.dataset.eases = "";
  colour(node, mat);
  node.dispatchEvent(new CustomEvent(ROOM_CHANGED, { bubbles: true }));
}

/* Dress the masthead in a room's colours, or in the page's own when there is none. */
export function wearRoom(node, from) {
  node.classList.toggle("in-room", Boolean(from));
  node.toggleAttribute("data-eases", Boolean(from) && "eases" in from.dataset);
  for (const name of PROPERTIES) {
    if (from) node.style.setProperty(name, from.style.getPropertyValue(name));
    else node.style.removeProperty(name);
  }
  node.style.colorScheme = from ? from.style.colorScheme : "";
}
