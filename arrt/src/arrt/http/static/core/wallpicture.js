/* A wall's screen, drawn as it hangs in the room: its frame, its own shape, and
 * the work on it inside its mat.
 *
 * **The layout is the Player's own** (`core/mat.js`, held to the contract's
 * vectors), worked out in the pixels of the screen the Player reports and drawn
 * as shares of the frame, so the page needs no size of its own to draw it and
 * nothing is laid out again when the window changes. The server's
 * `/wall-preview` is not that picture: it answers the bare work, since the mat
 * is each Player's to draw.
 *
 * What the drawing cannot know is said here once. A wall that leaves its mat to
 * its Player is drawn with the Player's own default. A Player told its screen's
 * density in inches draws a mat of so many inches, and no report carries that,
 * so the page draws the contract's share of the screen instead. */

import { absentImage } from "./badges.js";
import { calledOf } from "./label.js";
import { isMatColour, matLayout } from "./mat.js";
import { el } from "./render.js";
import { link } from "./router.js";

/* What a Player draws where the wall leaves the mat to it. */
const LEFT_TO_THE_PLAYER = "proportional";

/* The shape of a screen nobody has reported: a television's. */
const TELEVISION = { width: 3840, height: 2160 };

/* The longest edge of the master a Player is handed, in pixels. A larger scan
 * reaches a wall no larger than this. */
const MASTER = 7680;

/* The wall's screen in pixels, the way up it hangs: the size its works are
 * judged against, else what its Player last reported of the output, else a
 * television's. */
export function screenOf(wall, client = null) {
  const judged = wall.sizes_judged_against;
  if (judged && judged.width_px > 0 && judged.height_px > 0) return { width: judged.width_px, height: judged.height_px };
  const outputs = (client && client.heartbeat && client.heartbeat.outputs) || [];
  const [width, height] = (outputs.find((output) => output.name === wall.output) || {}).screen || [];
  return width > 0 && height > 0 ? { width, height } : TELEVISION;
}

/* The colour the work's mat is, or null where none has been chosen. */
function matOf(work) {
  const chosen = work.mat || ((work.mat_colors || []).find((colour) => colour.is_current) || {}).hex_rgb;
  return isMatColour(chosen) ? chosen : null;
}

/* The work's size as its Player is handed it, or null where nobody has said. */
function sizeOf(work) {
  const size = work.original || work.picture;
  if (!size || !(size.width > 0) || !(size.height > 0)) return null;
  const scale = Math.min(1, MASTER / Math.max(size.width, size.height));
  return { width: size.width * scale, height: size.height * scale };
}

function place(node, box, screen) {
  Object.assign(node.style, {
    left: `${(100 * box.left) / screen.width}%`,
    top: `${(100 * box.top) / screen.height}%`,
    width: `${(100 * box.width) / screen.width}%`,
    height: `${(100 * box.height) / screen.height}%`,
  });
}

/* A frame takes its screen's shape, which the stylesheet sizes it by. */
function shaped(node, screen) {
  node.style.setProperty("--screen", String(screen.width / screen.height));
  return node;
}

/* The frame with nothing on its screen. */
export function blankFrame(screen) {
  return shaped(el("div", { class: "wall-frame" }, [el("span", { class: "wall-now-picture" })]), screen);
}

/* Where a screen would hang, in pencil, holding `children`: what to do about it. */
export function pencilled(screen, children) {
  return shaped(el("div", { class: "wall-pencilled" }, children), screen);
}

/* A work small, beside words that name it, so it has no name of its own. One that
 * does not come keeps its space and shows nothing. */
export function smallPicture(workId, attrs = {}) {
  const image = el("img", { src: `/api/works/${encodeURIComponent(workId)}/thumbnail`, alt: "", decoding: "async", ...attrs });
  image.addEventListener("error", () => image.classList.add("small-picture-gone"));
  return image;
}

/* The work in the wall's frame, a link to its page. `work` is the work as
 * `/api/works/{id}` answers it, with its `original` and `mat_colors` beside it. */
export function framedWork(work, wall, screen) {
  const called = calledOf(work);
  const mat = matOf(work);
  const board = el("span", { class: "wall-mat", "aria-hidden": "true", hidden: !mat });
  const image = el("img", {
    // The large copy: a frame is drawn up to a thousand pixels wide, where the
    // tile's 480 are soft. The bare work, since its mat is drawn round it here.
    src: `/api/works/${encodeURIComponent(work.artwork_id)}/thumbnail?size=large`,
    alt: called,
    decoding: "async",
  });
  const lay = (size) => {
    const drawn = matLayout({ screen, work: size, mode: mat ? wall.mat_mode || LEFT_TO_THE_PLAYER : "none" });
    place(image, drawn.work, screen);
    board.hidden = !drawn.mat;
    if (drawn.mat) {
      place(board, drawn.mat, screen);
      board.style.setProperty("--mat", mat);
    }
  };
  const said = sizeOf(work);
  if (said) lay(said);
  image.addEventListener("load", () => {
    const natural = { width: image.naturalWidth, height: image.naturalHeight };
    // A master stored on its side is said sideways, and drawn the right way up.
    if (!said) lay(natural);
    else if (natural.height > natural.width !== said.height > said.width) lay({ width: said.height, height: said.width });
  });
  // A file can go away between the wall's report and this fetch, and a blank
  // frame would read as a wall with nothing on it.
  image.addEventListener("error", () => {
    board.hidden = true;
    image.replaceWith(absentImage("Its image could not be loaded just now."));
  });
  return shaped(
    link({ view: "work", id: work.artwork_id }, { class: "wall-frame", "aria-label": called }, [el("span", { class: "wall-now-picture" }, [board, image])]),
    screen,
  );
}
