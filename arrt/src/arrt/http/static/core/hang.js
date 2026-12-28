/* The hang: pictures close together on a wall, as a salon hangs them.
 *
 * `hang(works, options)` answers one element. **Every row but the last fills the
 * width exactly**, its pictures one height and each at its own shape, because a
 * wall with holes in it reads as something missing (`core/rows.js` breaks them, and
 * keeps a row of narrow ones from being blown up to fill). The order on the page is the
 * order given, which is the order a keyboard and a screen reader take it in.
 *
 * `line: true` hangs a few works on one centre line instead, each given the same
 * area of wall, as a gallery hangs works meant to be compared.
 *
 * `hangMore(node, works)` adds to the end, for a list that arrives in pages: rows
 * already hung stay where they are, except the last, which was waiting for them.
 * `hangLess(node, ids)` takes works down, by the library's ids, and closes the rows up
 * from the first of them. `hangNow(node)` hangs a wall just put on the page without
 * waiting for the browser to say how wide it is, for a page gone back to: it is as tall
 * as it will be before it is scrolled to where it was left.
 *
 * Laid out in script rather than by the stylesheet, which can grow a row's
 * pictures to its width but cannot choose where to break it. Laid out again when
 * the width changes, by setting widths and never by rebuilding, so whatever has
 * the focus keeps it and the picture being looked at stays under the eye. */

import { number } from "./counting.js";
import { factsOf, NOT_SURE_OF_IT } from "./label.js";
import { asShown } from "./met.js";
import { copiesOf, picture, shapeOf } from "./picture.js";
import { el } from "./render.js";
import { laysOut } from "./returning.js";
import { link } from "./router.js";
import { lineOf, rowsOf } from "./rows.js";

/* The height asked for when a caller names none, in rem. */
const HEIGHT = 17;

/* The narrowest a tile gets, in rem: room for a caption. A picture narrower than
 * that at its row's height hangs in the middle of its tile, on its mat. One whose
 * caption has a longer word gets the room for it, up to `WIDEST_WORD`, past which the
 * word is broken: a name cut in two is read twice, and a tile of mat is not a picture. */
const NARROWEST = 5.5;
const WIDEST_WORD = 9;

/* No row asks for more height than this share of the width, so a phone shows two
 * or three to a row where a desk shows five. */
const SHARE = 0.42;

/* A picture whose shape nobody has said, until it loads and shows it. */
const ASSUMED = 1;

/* On one line: the width each work is given at least before the line is broken
 * into two, and the tallest any of them stands, in rem. */
const LINE_EACH = 15;
const LINE_TALLEST = 24;

/* Above this many tiles the browser may leave the ones off the screen undrawn. */
const MANY = 300;

/* What each hang on the page is made of, by its element. */
const hangs = new WeakMap();

const widths = new ResizeObserver((entries) => {
  for (const { target } of entries) lay(target);
});

/* Where a picture opens, when the caller has not said: the work's own page. */
function opensOn(work) {
  const held = work.artwork_id || (work.held_artwork_ids || [])[0];
  return { view: "work", id: held || work.qid };
}

/* `height` is how tall the rows should stand, in rem; `opens(work)` the address a
 * picture opens (`{ view, id, params }`), the work's page by default, which opens on
 * what its tile was showing (`core/met.js`), and on `also`, what is so of every work here
 * and no tile says; `why(work)` a
 * line saying why it is here; `act(work)` a control under it, outside its link;
 * `name` what a screen reader calls the list; `numbered` that the order means
 * something, so each says its place in it. */
export function hang(works, { height = HEIGHT, line = false, opens = opensOn, why = null, act = null, also = null, name = null, numbered = false } = {}) {
  const list = el(numbered ? "ol" : "ul", { "aria-label": name });
  const node = el("div", { class: line ? "hang hang-line" : "hang" }, [list]);
  hangs.set(node, { list, height, line, opens, why, act, also, numbered, tiles: [], rows: [], width: 0 });
  hangMore(node, works);
  widths.observe(node);
  return node;
}

export function hangMore(node, works) {
  const own = hangs.get(node);
  const from = own.tiles.length;
  own.tiles.push(...works.map((work, at) => tileOf(work, node, own, from + at + 1)));
  own.list.append(...own.tiles.slice(from).map((tile) => tile.item));
  own.list.classList.toggle("hang-many", own.tiles.length > MANY);
  if (own.width) lay(node, from);
}

export function hangLess(node, ids) {
  const own = hangs.get(node);
  const gone = new Set(ids);
  const from = own.tiles.findIndex((tile) => gone.has(tile.item.dataset.artwork));
  if (from < 0) return;
  for (const tile of own.tiles.filter(({ item }) => gone.has(item.dataset.artwork))) {
    tile.item.remove();
    if (tile.beneath) tile.beneath.remove();
  }
  own.tiles = own.tiles.filter((tile) => !gone.has(tile.item.dataset.artwork));
  if (own.numbered) own.tiles.slice(from).forEach((tile, at) => (tile.item.querySelector(".hang-place").textContent = number(from + at + 1)));
  own.list.classList.toggle("hang-many", own.tiles.length > MANY);
  if (own.width) lay(node, from);
}

/* Stand `child` under the row of the tile that holds `within`, as wide as the hang, and
 * answer what takes it away again; null when `within` is in no hang. It comes next after
 * its tile for a keyboard and a screen reader, and keeps to its row when the rows are
 * broken again. The picture being looked at stays where it is in the window. */
export function hangBeneath(within, child) {
  const node = within.closest(".hang");
  const own = node && hangs.get(node);
  const tile = own && own.tiles.find(({ item }) => item.contains(within));
  if (!tile) return null;
  const beneath = el("li", { class: "hang-beneath" }, [child]);
  steady(node, own, () => {
    if (tile.beneath) tile.beneath.remove();
    tile.beneath = beneath;
    tile.item.after(beneath);
    inRows(own);
  });
  return () =>
    steady(node, own, () => {
      beneath.remove();
      if (tile.beneath === beneath) tile.beneath = null;
      inRows(own);
    });
}

/* Where each tile is told its row, so that what stands beneath one follows all of it:
 * only while something does, since the rows break themselves otherwise. */
function inRows(own) {
  const any = own.tiles.some((tile) => tile.beneath);
  const rowOf = (at) => Math.max(0, own.rows.findLastIndex((row) => row.from <= at));
  own.tiles.forEach((tile, at) => {
    tile.item.style.order = any ? String(2 * rowOf(at)) : "";
    if (tile.beneath) tile.beneath.style.order = String(2 * rowOf(at) + 1);
  });
}

export function hangNow(node) {
  lay(node);
}

laysOut(() => document.querySelectorAll("#view .hang").forEach((node) => hangs.has(node) && lay(node)));

/* The works of the hang on the page that holds one, in their order: the list a person
 * was in when they opened it. The hang the focus is in, where several hold it; empty
 * when none does. `id` is the library's id for the work or Wikidata's. */
export function hungWith(id) {
  const holding = [...document.querySelectorAll("#view .hang")]
    .filter((node) => hangs.has(node))
    .map((node) => ({ node, works: hangs.get(node).tiles.map((tile) => tile.work) }))
    .filter(({ works }) => works.some((work) => [work.artwork_id, work.qid, ...(work.held_artwork_ids || [])].includes(id)));
  const focused = holding.find(({ node }) => node.contains(document.activeElement));
  const found = focused || holding[0];
  return found ? found.works : [];
}

function tileOf(work, node, own, place) {
  const { title, artist, date } = factsOf(work);
  // Named by the words under it, in the same link.
  const frame = picture(work, { alt: "" });
  const image = frame.querySelector("img");
  const byline = [artist, date].filter(Boolean).join(", ");
  const why = own.why && own.why(work);
  const act = own.act && own.act(work);
  const to = own.opens(work);
  const known = to.view === "work" && to.id === work.qid ? () => asShown({ ...work, ...own.also }, tile.image, tile.shape) : null;
  const tile = {
    work,
    item: el("li", { "data-artwork": work.artwork_id }, [
      link({ known, ...to }, { class: "hang-link" }, [
        frame,
        // Seen, and not read out: an ordered list says each one's place already.
        own.numbered ? el("span", { class: "hang-place", "aria-hidden": true, text: number(place) }) : null,
        el("span", { class: "hang-title", text: title }),
        byline ? el("span", { class: "hang-byline", text: byline }) : null,
        why ? el("span", { class: "hang-why", text: why }) : null,
        work.image_doubted ? el("span", { class: "hang-why", text: NOT_SURE_OF_IT }) : null,
      ]),
      act ? el("div", { class: "hang-act" }, [act]) : null,
    ]),
    image,
    shape: shapeOf(work),
  };
  if (work.mat) frame.style.setProperty("--behind", work.mat);
  if (!tile.shape && copiesOf(work)) {
    image.addEventListener("load", () => {
      tile.shape = image.naturalWidth / image.naturalHeight;
      reshaped(node, own, own.tiles.indexOf(tile));
    });
  }
  return tile;
}

/* A picture has shown its shape: hang again from its row on, once for all that
 * arrive together, so a page of them settles in one move and not in forty. */
function reshaped(node, own, at) {
  own.earliest = Math.min(own.earliest ?? at, at);
  if (own.settling) return;
  own.settling = setTimeout(() => {
    own.settling = null;
    const from = own.earliest;
    own.earliest = null;
    if (node.isConnected) lay(node, from);
  }, 80);
}

/* Hang everything that a change from tile `from` can move, holding still whatever
 * the reader is on. `from` null is a change of width, which moves it all. */
function lay(node, from = null) {
  const own = hangs.get(node);
  const width = Math.floor(node.clientWidth);
  if (!width || (from === null && width === own.width)) return;
  const all = from === null || width !== own.width;
  own.width = width;
  steady(node, own, () => {
    const styles = getComputedStyle(own.list);
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const gap = parseFloat(styles.columnGap) || 0;
    // The list keeps the width it was laid out for until it is laid out again, so
    // a window being dragged never breaks its rows in the wrong places first.
    own.list.style.width = `${width}px`;
    if (own.line) {
      const shapes = own.tiles.map((tile) => tile.shape || ASSUMED);
      lineOf(shapes, width, { gap, each: LINE_EACH * rem, tallest: LINE_TALLEST * rem }).forEach((place, at) => set(own.tiles[at], place));
      return;
    }
    const height = Math.min(own.height * rem, width * SHARE);
    const needs = own.tiles.map((tile) => Math.min(Math.max(NARROWEST * rem, longestWord(tile)), WIDEST_WORD * rem));
    const shapes = own.tiles.map((tile, at) => Math.max(tile.shape || ASSUMED, needs[at] / height));
    // The first row that can change: the one the change is in, or every row.
    const first = all ? 0 : Math.max(0, own.rows.findLastIndex((row) => row.from <= from));
    const start = first ? own.rows[first].from : 0;
    const broken = () => rowsOf(shapes.slice(start), width, { gap, height }).map((row) => ({ ...row, from: row.from + start, to: row.to + start }));
    let rows = broken();
    // A row that came out lower than was asked for has narrower tiles than was reckoned
    // on: the ones short of room are given it, and the rows broken again.
    for (let again = 0; again < 4 && rows.map((row) => widened(row, shapes, needs, width - gap * (row.to - row.from - 1))).some(Boolean); again += 1) {
      rows = broken();
    }
    own.rows = [...own.rows.slice(0, first), ...rows];
    for (const row of rows) {
      for (let at = row.from; at < row.to; at += 1) set(own.tiles[at], { width: shapes[at] * row.height, height: row.height });
    }
    if (own.tiles.some((tile) => tile.beneath)) inRows(own);
  });
}

/* Give the tiles of a row that are narrower than they need the shape that makes them as
 * wide, the rest standing as low as that leaves them. Answers whether any was. */
function widened(row, shapes, needs, room) {
  const ats = Array.from({ length: row.to - row.from }, (_, at) => row.from + at);
  const held = new Set();
  let { height } = row;
  for (;;) {
    const short = ats.filter((at) => !held.has(at) && shapes[at] * height < needs[at] - 0.5);
    if (!short.length) break;
    for (const at of short) held.add(at);
    const free = ats.filter((at) => !held.has(at)).reduce((sum, at) => sum + shapes[at], 0);
    const left = room - [...held].reduce((sum, at) => sum + needs[at], 0);
    // Every one of them held, or no room for the rest: the rows are broken shorter.
    if (!free || left <= 0) break;
    height = Math.min(height, left / free);
  }
  for (const at of held) shapes[at] = needs[at] / height;
  return held.size > 0;
}

/* The widest word under a tile, in pixels, measured once in the face it is set in, and
 * again when the page's own faces have come: until then it is set in the browser's. */
const ruler = document.createElement("canvas").getContext("2d");
let faces = 0;

document.fonts.addEventListener("loadingdone", () => {
  faces += 1;
  for (const node of document.querySelectorAll("#view .hang")) if (hangs.has(node) && hangs.get(node).width) lay(node, 0);
});

function longestWord(tile) {
  if (tile.faces !== faces) {
    tile.faces = faces;
    tile.word = 0;
    for (const line of tile.item.querySelectorAll(".hang-title, .hang-byline, .hang-why")) {
      ruler.font = getComputedStyle(line).font;
      // Where a line may be broken: at a space, and after a hyphen or a dash.
      for (const word of line.textContent.split(/\s+|(?<=[-–—])/)) tile.word = Math.max(tile.word, Math.ceil(ruler.measureText(word).width) + 2);
    }
  }
  return tile.word;
}

/* Rounded down, so a row's rounding never adds up to one picture too many. */
const px = (value) => `${Math.floor(value * 100) / 100}px`;

function set(tile, { width, height, drop = 0, before = 0, after = 0 }) {
  const { style } = tile.item;
  style.width = px(width);
  style.setProperty("--stands", px(height));
  style.setProperty("--drop", px(drop));
  style.marginLeft = px(before);
  style.marginRight = px(after);
  // Narrower than its tile, it is shown whole on its mat; otherwise it is the tile.
  tile.item.toggleAttribute("data-matted", Boolean(tile.shape) && width / height > tile.shape * 1.01);
  if (tile.image) tile.image.sizes = `${Math.ceil(width)}px`;
}

/* Move the pictures and keep the reader's place: the tile with the focus if it is
 * on the screen, else the first that is, stays where it was in the window. A hang
 * wholly above the window is held by its foot, so the page below does not jump. */
function steady(node, own, move) {
  const seen = (rect) => rect.bottom > 0 && rect.top < window.innerHeight;
  const focused = own.tiles.find((tile) => tile.item.contains(document.activeElement));
  const bounds = node.getBoundingClientRect();
  let anchor = null;
  if (bounds.bottom <= 0) anchor = () => node.getBoundingClientRect().bottom;
  else if (seen(bounds)) {
    const held = [focused, ...own.tiles].find((tile) => tile && tile.item.style.width && seen(tile.item.getBoundingClientRect()));
    if (held) anchor = () => held.item.getBoundingClientRect().top;
  }
  const before = anchor && anchor();
  move();
  const moved = anchor ? anchor() - before : 0;
  if (Math.abs(moved) >= 1) window.scrollBy(0, moved);
}
