/* What Wikidata lists, of an artist's work or for a few words, as pictures to look at and
 * to keep.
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
import { factsOf } from "./label.js";
import { el } from "./render.js";
import { gettable, named, workLink } from "./registry.js";

/* The most works with no picture that are listed outright. Past it they wait behind
 * their own heading, so a page of pictures does not end in a page of names. */
const LISTED = 12;

export const isHeld = (work) => (work.held_artwork_ids || []).length > 0;

/* Whether there is a picture to hang: the library's own of what it holds, else Commons'. */
export const isPictured = (work) => Boolean(isHeld(work) ? work.pictured_artwork_id : work.image);

/* A listed work as the hang and the viewer read one: the library's own copy where it
 * holds one, and otherwise Commons'. */
export function asHung(work) {
  if (!isHeld(work)) return work;
  return { ...work, artwork_id: work.pictured_artwork_id || work.held_artwork_ids[0], image: { available: Boolean(work.pictured_artwork_id), note: null }, image_doubted: false };
}

/* Where a work stands with you, in words, or null when nothing has happened to it. */
export function standing(work) {
  if (isHeld(work)) return "In your collection";
  return work.wanted && !work.in_review ? "On your Wanted list" : null;
}

export const keep = (work, options) =>
  isHeld(work) ? null : keepControl({ qid: work.qid, title: named(work.title, work.qid), state: work.in_review ? "in_review" : "image_found", in_review: work.in_review }, options);

/* A work's box in `selection`, from `core/selecting.js`: to get one that is not yours, and,
 * on a page that says `held`, to hang or archive one that is. Null where there is none. */
export function tick(work, selection, { words = null, held = false } = {}) {
  const box = !selection ? null : isHeld(work) ? held && selection.heldBox(asHung(work)) : gettable(work) && selection.registryBox(work.qid, named(work.title, work.qid));
  return box ? el("label", { class: "work-tick" }, [box, words ? el("span", { "aria-hidden": "true", text: words }) : null]) : null;
}

/* The wall and the list for `works`, in the order they are listed, each null when there is
 * nothing for it. `name` is what a screen reader calls the hang; `by` whose they are,
 * `{ name, qid }`, which no work here says and the page of each opens on; `selection` ticks
 * them, the held ones too with `ticksHeld`; `why` is the line under each; `height` as `hang`
 * takes it. */
export function theirWork(works, { name, by = null, selection = null, ticksHeld = false, why = standing, height = 14 }) {
  const also = by && by.name ? { artist: by.name, artist_qid: by.qid } : null;
  const shown = works.filter(isPictured);
  const unseen = works.filter((work) => !isPictured(work));
  return [
    shown.length
      ? hang(shown.map(asHung), { name, height, also, why, act: (work) => {
          const parts = [tick(work, selection, { words: "Select", held: ticksHeld }), keep(work)].filter(Boolean);
          return parts.length ? el("div", { class: "tile-acts" }, parts) : null;
        } })
      : null,
    unseen.length ? unseenList(unseen, { after: shown.length > 0, also, selection, ticksHeld, why }) : null,
  ];
}

/* The works nobody has a picture of, by name: `after` that pictures hang above it. Whose
 * each is is said where `also` does not say it of them all. */
export function unseenList(works, { after = false, also = null, selection = null, ticksHeld = false, why = standing, words = "with no picture anyone may share" } = {}) {
  const heading = el("h3", { text: `${after ? `And ${number(works.length)}` : number(works.length)} ${words}` });
  const list = el("ul", {}, works.map((work) => {
    const { artist, date } = factsOf(work);
    const line = why(work);
    return el("li", { "data-artwork": isHeld(work) ? work.held_artwork_ids[0] : null }, [
      tick(work, selection, { held: ticksHeld }),
      workLink({ ...work, ...also }),
      [also ? null : artist, date].filter(Boolean).map((fact) => el("span", { class: "muted", text: `, ${fact}` })),
      line ? el("span", { class: "muted", text: ` · ${line}` }) : null,
      work.in_review ? keep(work) : null,
    ].flat());
  }));
  // With nothing to look at above it, the list is what the page has, however long.
  if (!after || works.length <= LISTED) return el("div", { class: "unseen" }, [heading, list]);
  return el("details", { class: "unseen" }, [el("summary", {}, [heading]), list]);
}
