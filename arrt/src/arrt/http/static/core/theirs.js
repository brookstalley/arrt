/* What Wikidata lists of an artist's work, as pictures to look at and to keep.
 *
 * A work with a picture hangs, with *Keep* under it. One nobody has a free picture of is
 * a line in the list below, by name: it can still be opened and got, since a museum may
 * hold a scan Wikidata does not know. A work that is here already carries no *Keep*, and
 * its picture is the library's own.
 *
 * Titles are registry text, set as text (`core/registry.js`). */

import { number } from "./counting.js";
import { hang } from "./hang.js";
import { keepControl } from "./keeping.js";
import { el } from "./render.js";
import { gettable, named, workLink, year } from "./registry.js";

/* The most works with no picture that are listed outright. Past it they wait behind
 * their own heading, so a page of pictures does not end in a page of names. */
const LISTED = 12;

const held = (work) => (work.held_artwork_ids || []).length > 0;

/* A listed work as the hang and the viewer read one: the library's own copy where it
 * holds one, and otherwise Commons'. */
function pictured(work) {
  if (!held(work)) return work;
  return { ...work, artwork_id: work.pictured_artwork_id || work.held_artwork_ids[0], image: { available: Boolean(work.pictured_artwork_id), note: null }, image_doubted: false };
}

/* Where a work stands with you, in words, or null when nothing has happened to it. */
function standing(work) {
  if (held(work)) return "In your collection";
  return work.wanted && !work.in_review ? "On your Wanted list" : null;
}

const keep = (work) =>
  held(work) ? null : keepControl({ qid: work.qid, title: named(work.title, work.qid), state: work.in_review ? "in_review" : "image_found", in_review: work.in_review });

/* The nodes for `works`, in the order they are listed. `name` is what a screen reader
 * calls the hang; `by` whose they are, `{ name, qid }`, which no work here says and the
 * page of each opens on; `selection`, from `core/selecting.js`, ticks the ones to get. */
export function theirWork(works, { name, by = null, selection = null }) {
  const also = by && by.name ? { artist: by.name, artist_qid: by.qid } : null;
  const tick = (work, words = null) => {
    if (!selection || !gettable(work)) return null;
    const box = selection.registryBox(work.qid, named(work.title, work.qid));
    return el("label", { class: "work-tick" }, [box, words ? el("span", { "aria-hidden": "true", text: words }) : null]);
  };
  const shown = works.filter((work) => (held(work) ? work.pictured_artwork_id : work.image));
  const unseen = works.filter((work) => !shown.includes(work));
  return [
    shown.length
      ? hang(shown.map(pictured), { name, height: 14, also, why: standing, act: (work) => {
          const parts = [tick(work, "Select"), keep(work)].filter(Boolean);
          return parts.length ? el("div", { class: "tile-acts" }, parts) : null;
        } })
      : null,
    unseen.length ? unseenList(unseen, { after: shown.length > 0, also, tick }) : null,
  ];
}

function unseenList(works, { after, also, tick }) {
  const heading = el("h3", { text: `${after ? `And ${number(works.length)}` : number(works.length)} with no picture anyone may share` });
  const list = el("ul", {}, works.map((work) => el("li", {}, [
    tick(work),
    workLink({ ...work, ...also }),
    work.year === null || work.year === undefined ? null : el("span", { class: "muted", text: `, ${year(work.year)}` }),
    standing(work) ? el("span", { class: "muted", text: ` · ${standing(work)}` }) : null,
    work.in_review ? keep(work) : null,
  ])));
  // With nothing to look at above it, the list is what the page has, however long.
  if (!after || works.length <= LISTED) return el("div", { class: "unseen" }, [heading, list]);
  return el("details", { class: "unseen" }, [el("summary", {}, [heading]), list]);
}
