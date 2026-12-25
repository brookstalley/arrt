/* The scans the image sources hold of a work the library does not, before any Get.
 *
 * Asked of `GET /api/registry/works/{qid}/look`, which answers at once with each
 * source's state and keeps asking behind it; the page polls every two seconds
 * while any source is still being asked, and repaints only this section.
 *
 * **How it stands is one sentence**, "Found at 3 of 11 museums. Still asking 4.", and the
 * rows behind it, one for each source with what it said, open for whoever wants them. A
 * column of museums that hold nothing is no answer to somebody looking for a picture.
 *
 * **Nothing a curator is standing on is replaced.** The status line is one node
 * whose text changes only when the summary does, so a screen reader hears each
 * change once and never the same sentence twice; a picture, once drawn, is never
 * redrawn or moved, and a better one arriving later is put in before it; the
 * *Show N more* button keeps its node and changes its words. The rows hold
 * nothing that takes focus, so they are redrawn whole. A poll never moves focus
 * (`accessibility-spec.md`).
 *
 * Every source string — titles, artists, the rationale — is text, set as text. */

import { api } from "./api.js";
import { absentImage, anotherPictureBadge, fitBadge, pixelSize } from "./badges.js";
import { counted } from "./counting.js";
import { enlarge } from "./enlarge.js";
import { GLYPHS } from "./glyphs.js";
import { museumName } from "./providers.js";
import { namedOne } from "./registry.js";
import { el, fill } from "./render.js";
import { redirect } from "./router.js";

const LOOK_POLL_MS = 2000;

/* How many pictures are shown before *Show N more*. */
const LOOK_SHOWN = 6;

/* A source's row: a glyph and a word, so the state survives greyscale. Keyed by
 * the server's `SourceState`, which `test_client_vocabulary.py` holds them to. */
const LOOK_SOURCE_GLYPHS = {
  asking: GLYPHS.waiting,
  found: GLYPHS.good,
  holds_none: GLYPHS.none,
  refused: GLYPHS.refused,
  unreachable: GLYPHS.problem,
  cannot: GLYPHS.cannot,
};

const LOOK_SOURCE_WORDS = {
  asking: "Asking…",
  // Preceded by how many, as in "2 found".
  found: "found",
  holds_none: "Holds none",
  refused: "Holds a work by this title by another artist; not shown",
  unreachable: "Could not be asked; trying again in 10 minutes",
  cannot: "Can't look this work up",
};

/* A source that holds a record of the work and gives no size for it. Phase 2
 * refuses such a find, since one with no size cannot be judged against the wall,
 * so "Holds none" would say the source has no such work, which it does. */
const LOOK_UNSIZED_WORDS = "Holds this work but gives no size for it; not shown";

function lookSourceWords(source) {
  if (source.state === "found") return `${source.found} ${LOOK_SOURCE_WORDS.found}`;
  if (source.state === "holds_none" && source.refusals.includes("size_unknown")) return LOOK_UNSIZED_WORDS;
  return LOOK_SOURCE_WORDS[source.state] || source.state;
}

/* Fill `section` with what the sources hold of `qid`, polling until no source is still
 * being asked, or the page is gone. `lead` is what stands under its heading; `first(picture)`,
 * when the page has no picture of the work, is given the first one a source answers with. */
export async function watchLook(section, qid, { lead = [], first = null } = {}) {
  const shown = { pictures: new Map(), limit: LOOK_SHOWN, first };
  const status = el("p", { class: "look-summary", role: "status" });
  const rows = el("ul", { class: "look-sources" });
  const each = el("details", { class: "look-each", hidden: true }, [el("summary", { text: "See what each one said" }), rows]);
  const grid = el("ul", { class: "grid look-pictures" });
  const more = el("button", { class: "action quiet", type: "button", hidden: true });
  more.addEventListener("click", () => {
    shown.limit = Infinity;
    const next = [...grid.children].find((node) => node.hidden);
    for (const node of grid.children) node.hidden = false;
    more.hidden = true;
    // The curator asked for these, so the keyboard goes to the first of them.
    const target = next && next.querySelector("button, [tabindex]");
    if (target) target.focus();
  });
  fill(section, el("h2", { id: "look-heading", text: "Where a copy might be found" }), status, each, ...lead, grid, more);
  say(status, "Asking the museums…");
  for (;;) {
    let look;
    try {
      look = await api(`/api/registry/works/${encodeURIComponent(qid)}/look`);
    } catch (failure) {
      look = null;
    }
    if (!section.isConnected) return;
    if (look === null) {
      say(status, "The museums could not be asked just now. Reload the page to ask again.");
      return;
    }
    if (look.state === "held" && look.held_artwork_ids.length) {
      redirect("work", look.held_artwork_ids[0]);
      return;
    }
    each.hidden = !look.sources.length;
    paintLook({ look, qid, status, rows, grid, more, shown });
    if (look.state !== "asking") return;
    await new Promise((resolve) => window.setTimeout(resolve, LOOK_POLL_MS));
    if (!section.isConnected) return;
  }
}

/* Set the status line's words, unless they are already its words. */
function say(status, text) {
  if (status.textContent !== text) status.textContent = text;
}

function lookSummary(look) {
  if (look.state !== "asking" && look.state !== "answered") return look.note || "Nothing is being asked.";
  const all = counted(look.sources.length, "museum");
  const asking = look.sources.filter((source) => source.state === "asking").length;
  const holding = look.sources.filter((source) => source.state === "found").length;
  if (look.state === "asking" && !holding) return asking === look.sources.length ? `Asking ${all}.` : `Not found yet. Still asking ${asking} of ${all}.`;
  if (look.state === "asking") return `Found at ${holding} of ${all}. Still asking ${asking}.`;
  // Said, or "none" would be claimed of a museum nobody could ask.
  const unasked = look.sources.filter((source) => source.state === "unreachable").length;
  const rest = unasked ? ` ${unasked} could not be asked.` : "";
  if (!look.pictures.length) return look.note || `Not found.${rest}`;
  return `Found at ${holding} of ${all}.${rest}`;
}

function paintLook({ look, qid, status, rows, grid, more, shown }) {
  say(status, lookSummary(look));
  fill(rows, ...look.sources.map((source) => el("li", { class: "look-source" }, [
    el("span", { class: "look-provider", text: museumName(source.provider) }),
    el("span", { class: `badge badge-look-${source.state}` }, [
      el("span", { class: "glyph", text: LOOK_SOURCE_GLYPHS[source.state] || "·", "aria-hidden": true }),
      el("span", { text: lookSourceWords(source) }),
    ]),
  ])));
  // Best first, as the server orders them. A picture already drawn keeps its
  // node and its place; a new one goes in before the first drawn picture that
  // ranks below it, so nothing a curator may be standing on moves.
  look.pictures.forEach((picture, at) => {
    const id = lookPictureId(picture);
    if (shown.pictures.has(id)) return;
    const node = lookPicture(picture, qid);
    // Shown while fewer than the limit are; else it waits behind *Show N more*.
    // A picture once shown is never hidden again.
    node.hidden = [...grid.children].filter((child) => !child.hidden).length >= shown.limit;
    const after = look.pictures.slice(at + 1).map((later) => shown.pictures.get(lookPictureId(later))).find(Boolean);
    grid.insertBefore(node, after || null);
    shown.pictures.set(id, node);
  });
  const waiting = [...grid.children].filter((child) => child.hidden).length;
  more.hidden = waiting === 0;
  if (waiting) {
    const words = `Show ${waiting} more`;
    if (more.textContent !== words) more.textContent = words;
  }
  const best = shown.first && look.pictures.find((picture) => picture.key);
  if (best) {
    shown.first(best);
    shown.first = null;
  }
}

/* Which find a card is, across polls: its key, or for a find with no picture, its source and address. */
function lookPictureId(picture) {
  return picture.key || `${picture.provider} ${picture.url}`;
}

/* The picture's address on Arrt's own route, by the key the server minted. */
function lookPictureSrc(qid, key, large = false) {
  const src = `/api/registry/works/${encodeURIComponent(qid)}/look/pictures/${encodeURIComponent(key)}`;
  return large ? `${src}?size=large` : src;
}

/* What a source calls the work, by whom, where from and how big: the picture's name. */
function lookPictureName(picture) {
  const who = picture.artist ? `${picture.title}, by ${picture.artist}` : picture.title;
  const size = pixelSize(picture.width, picture.height);
  return `${who}, from ${museumName(picture.provider)}${size ? `, ${size}` : ""}`;
}

/* One find as a card: the picture, enlargeable in place as a review card's is,
 * then its pixels and fit, its source, and why a Get would keep it. */
function lookPicture(picture, qid) {
  const name = lookPictureName(picture);
  let frame;
  if (picture.key) {
    const image = el("img", { src: lookPictureSrc(qid, picture.key), alt: name, loading: "lazy" });
    frame = el("button", {
      class: "card-image enlargeable",
      type: "button",
      "aria-label": `Enlarge ${name}`,
      onclick: () => enlarge({ src: lookPictureSrc(qid, picture.key, true), alt: name, trigger: frame }),
    }, [image]);
    image.addEventListener("error", () => {
      frame.replaceWith(el("div", { class: "card-image" }, [absentImage("Its picture could not be loaded just now.")]));
    });
  } else {
    frame = el("div", { class: "card-image" }, [absentImage("This source gave no picture to show.")]);
  }
  return el("li", { class: "card look-picture" }, [
    frame,
    el("div", { class: "card-body" }, [
      el("div", { class: "row card-meta" }, [el("span", { text: pixelSize(picture.width, picture.height) }), fitBadge(picture), anotherPictureBadge(picture)]),
      el("p", { class: "card-meta", text: `From ${museumName(picture.provider)}` }),
      el("p", { class: "card-meta", text: picture.selection_rationale }),
    ]),
  ]);
}

/* A find in the place of the picture the page did not have, `{ frame, words, open(trigger) }`:
 * the picture, how big it is and whose, and the act of enlarging it. Kept there, however
 * many better ones come after it. */
export function scanAsPicture(picture, qid, { title, maker }) {
  const name = maker ? `${title}, by ${namedOne(maker.name, maker.qid)}` : title;
  const alt = `${name}, as ${museumName(picture.provider)} holds it`;
  const src = lookPictureSrc(qid, picture.key, true);
  const image = el("img", { src, alt });
  const frame = el("span", { class: "picture" }, [image]);
  if (picture.width && picture.height) frame.style.setProperty("--shape", String(picture.width / picture.height));
  image.addEventListener("load", () => frame.style.setProperty("--shape", String(image.naturalWidth / image.naturalHeight)));
  image.addEventListener("error", () => {
    frame.classList.add("picture-absent");
    fill(frame, el("span", { class: "no-picture", text: "The picture a source found could not be loaded just now." }));
  });
  return {
    frame,
    words: `${pixelSize(picture.width, picture.height)}, from ${museumName(picture.provider)}`,
    open: (trigger) => enlarge({ src, alt, trigger }),
  };
}
