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
import { isMatColour, matLayout, smallOn } from "./mat.js";
import { holdsTo } from "./picture.js";
import { el, fill } from "./render.js";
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
 * television's. `client` is that Player as `/api/clients` lists it, which a wall read
 * with `wallsNow` (`core/hanging.js`) carries. */
export function screenOf(wall, client = wall.client || null) {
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

/* Whether a work is too small for this wall, or null where its size is not known: said
 * before it is hung there, by the line the server judges it by once it is. */
export function tooSmallFor(work, wall) {
  const size = sizeOf(work);
  return size && smallOn(screenOf(wall), size);
}

/* How much of the wall's screen the work would cover, of 1: what the walls of a house are
 * put in order by when one is to be chosen for a picture. */
export function covers(work, wall) {
  const size = sizeOf(work);
  if (!size) return 0;
  const screen = screenOf(wall);
  const { work: drawn } = matLayout({ screen, work: size, mode: wall.mat_mode || LEFT_TO_THE_PLAYER });
  return (drawn.width * drawn.height) / (screen.width * screen.height);
}

/* The work as it would hang on a wall it is not on: a piece of that wall, drawn as Walls
 * draws it, with the work in its frame inside its own mat. A picture and nothing to
 * press, for a caller that puts it in a button or beside one. */
export function hungAs(work, wall) {
  return el("span", { class: "wall-now wall-tried" }, [el("span", { class: "wall-hung" }, [framedWork(work, wall, screenOf(wall), { opens: false })])]);
}

/* The frame alone, for a sheet of many works for one wall. `small` draws the smaller copy. */
export function framedFor(work, wall, attrs = {}) {
  return framedWork(work, wall, screenOf(wall), { opens: false, small: true, attrs });
}

/* The work in the wall's frame, a link to its page unless `opens` is false. `work` is the
 * work as `/api/works/{id}` answers it, with its `original` and `mat_colors` beside it, or
 * as a list does. `small` draws the tile's copy, and `attrs` go on the image. */
export function framedWork(work, wall, screen, { opens = true, small = false, attrs = {} } = {}) {
  const called = calledOf(work);
  const mat = matOf(work);
  const board = el("span", { class: "wall-mat", "aria-hidden": "true", hidden: !mat });
  const image = el("img", {
    // The large copy: a frame is drawn up to a thousand pixels wide, where the
    // tile's 480 are soft. The bare work, since its mat is drawn round it here.
    src: `/api/works/${encodeURIComponent(work.artwork_id)}/thumbnail${small ? "" : "?size=large"}`,
    alt: opens ? called : `${called}, on ${wall.name}`,
    decoding: "async",
    ...attrs,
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
  const shows = el("span", { class: "wall-now-picture" }, [board, image]);
  holdsTo(image, [`/api/works/${encodeURIComponent(work.artwork_id)}/thumbnail`], shows, {
    gone: () => {
      board.hidden = true;
      fill(shows, board, absentImage("Its image could not be loaded just now."));
    },
    back: () => {
      board.hidden = !mat;
      fill(shows, board, image);
    },
  });
  const inside = [shows];
  return shaped(opens ? link({ view: "work", id: work.artwork_id }, { class: "wall-frame", "aria-label": called }, inside) : el("span", { class: "wall-frame" }, inside), screen);
}
