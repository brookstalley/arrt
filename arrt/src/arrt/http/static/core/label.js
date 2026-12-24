/* The wall label: who, life, title, when, what of, how big, and a few words.
 *
 * `label(work, options)` draws one from any work the client is handed: the
 * library's own, one only Wikidata knows, or one offered from beyond the
 * collection. **A missing fact leaves no trace**: no dash, no "unknown", no gap.
 *
 * `factsOf(work)` is what it reads, one shape from the three, and is what the
 * hang's captions and a picture's name read too, so a work is called the same
 * thing wherever it is seen. */

import { named, year } from "./registry.js";
import { el, emphasised } from "./render.js";
import { link } from "./router.js";
import { sizeWords } from "./units.js";

/* Who made it, whichever way the answer spells them: a library artist, a list of
 * Wikidata's creators, or a bare name. `id` opens their page here. */
function maker(work) {
  if (work.artist && typeof work.artist === "object") return { name: work.artist.name, id: work.artist.artist_id, person: work.artist };
  if (typeof work.artist === "string") return { name: work.artist, id: work.artist_id || work.artist_qid || null, person: null };
  const makers = (work.creators || []).filter((creator) => creator.name);
  if (!makers.length) return { name: null, id: null, person: null };
  const only = makers.length === 1 ? makers[0] : null;
  return { name: makers.map((creator) => creator.name).join(", "), id: only && (only.artist_id || only.qid), person: null };
}

/* Where they were from and when they lived: "American, 1882–1967". Half a life is
 * said as the half it is, "born 1937", not as a range with an end missing. */
function lifeOf(person) {
  if (!person) return null;
  const { born, died } = person;
  const years = born && died ? `${born}–${died}` : born ? `born ${born}` : died ? `died ${died}` : person.lifespan_text;
  return [person.display_nationality || person.nationality, years].filter(Boolean).join(", ") || null;
}

/* Its size in the household's units, or as the museum wrote it, without what a museum
 * repeats in brackets in the other ones. */
function sizeOf(work) {
  if (work.height_cm && work.width_cm) return sizeWords(work.height_cm, work.width_cm);
  return (work.dimensions || "").split("(")[0].trim() || null;
}

/* As a label sets it: Wikidata's words for a material begin small. */
const capital = (words) => words.charAt(0).toLocaleUpperCase("en") + words.slice(1);

/* A work's facts in the label's order, each a string or null. `words` is the
 * line written for its label, or the opening of the museum's own account of it. */
export function factsOf(work) {
  const by = maker(work);
  const dated = work.date_created || (work.year === null || work.year === undefined ? null : year(work.year));
  return {
    // Wikidata's item for a title it has none for, which is no name for anything.
    title: work.qid ? named(work.title, work.qid) : work.title || "Untitled",
    artist: by.name || null,
    artistId: by.id || null,
    life: lifeOf(by.person),
    date: dated,
    medium: work.medium || capital((work.media || []).join(", ")) || null,
    size: sizeOf(work),
    words: work.commentary || work.description || null,
  };
}

/* What a picture of it is called: its title and who made it. */
export function calledOf(work) {
  const { title, artist } = factsOf(work);
  return [title, artist].filter(Boolean).join(", ");
}

/* Said beside a picture Commons files as a photograph of something else: a copy in a
 * street, the artist, a stamp (`image_doubted`, `api-contract.md`). */
export const NOT_SURE_OF_IT = "This may not be a picture of the work itself.";

/* The wall label. `heading` is the title's level (`h1` on a page about the work,
 * `h2` among others); `kicker` a line over it, words or a node; `acts` the
 * controls under it, the first drawn as the main one; `sentences` how much of the
 * museum's account to quote, 0 for none; `links` whether the artist's name opens
 * their page, on what the label says of them. */
export function label(work, { heading = "h2", kicker = null, acts = [], sentences = 2, links = true } = {}) {
  const facts = factsOf(work);
  const plain = [facts.date, facts.medium, facts.size].filter(Boolean);
  // A line written for the label is quoted whole; it was written to be.
  const words = !facts.words || !sentences ? null : work.commentary || opening(emphasised(facts.words).textContent, sentences);
  const who = facts.artist && (links && facts.artistId ? link({ view: "artist", id: facts.artistId, known: () => ({ name: facts.artist, life: facts.life }) }, { text: facts.artist }) : facts.artist);
  return el("div", { class: "wall-label" }, [
    kicker ? el("p", { class: "label-kicker" }, [kicker]) : null,
    who ? el("p", { class: "label-artist" }, [who]) : null,
    facts.life ? el("p", { class: "label-life", text: facts.life }) : null,
    el(heading, { class: "label-title", text: facts.title }),
    plain.length ? el("p", { class: "label-facts" }, plain.map((fact) => el("span", { text: fact }))) : null,
    work.image_doubted ? el("p", { class: "label-doubt", text: NOT_SURE_OF_IT }) : null,
    words ? el("p", { class: "label-words", text: words }) : null,
    acts.filter(Boolean).length ? el("div", { class: "label-acts" }, acts) : null,
  ]);
}

/* What a label says, in its order, each by its class. */
const LINES = ["label-kicker", "label-artist", "label-life", "label-title", "label-facts", "label-doubt", "label-words"];

/* Say on a label already drawn what has come to be known of its work since: `options` as
 * `label` takes them. A line that has not changed is not touched and its acts never are,
 * since somebody may be in the middle of one. */
export function relabel(node, work, options) {
  const next = label(work, options);
  let after = null;
  for (const name of LINES) {
    const line = next.querySelector(`.${name}`);
    const now = node.querySelector(`.${name}`);
    if (now && line && now.isEqualNode(line)) {
      after = now;
      continue;
    }
    const within = now && now.contains(document.activeElement);
    if (now) now.remove();
    if (!line) continue;
    if (after) after.after(line);
    else node.prepend(line);
    if (within && line.querySelector("a")) line.querySelector("a").focus({ preventScroll: true });
    after = line;
  }
}

/* Words that end in a full stop without ending a sentence, as a museum writes
 * them: places and people ("St. Louis", "Mrs."), dates ("c. 1910", "Feb."), and a
 * catalogue's own ("no. 5", "fig. 2", "cat."). Compared in lower case. */
const ABBREVIATIONS = new Set(
  (
    "st ste mt ft mr mrs ms mme mlle dr prof rev hon sr jr sir capt col gen lt sgt maj " +
    "c ca circa b d fl r est approx attr " +
    "no nos fig figs cat inv acc vol vols ed eds pl pls p pp ch ill illus cf vs viz etc eg ie al " +
    "jan feb mar apr jun jul aug sep sept oct nov dec " +
    "co inc ltd bros corp dept univ mus coll ave blvd"
  ).split(" "),
);

/* The longest a quotation from the museum runs, in characters, before it is one
 * sentence instead of two, and the longest one sentence runs before it is cut. */
const COMFORTABLE = 260;
const LONGEST = 420;

/* Whether a sentence really ends at `end`, the place just past its stop and any
 * closing quote. `before` is the text up to the stop, `after` the text from `end`. */
function closes(before, stop, after) {
  if (!after) return true;
  const next = after.trimStart();
  // Nothing follows a full stop in lower case: the stop was an abbreviation's, or
  // the sentence goes on after a quotation.
  if (/^[\p{Ll},;:]/u.test(next)) return false;
  if (stop !== ".") return true;
  const word = (before.match(/[\p{L}\p{M}.]+$/u) || [""])[0];
  // An initial ("J. M. W. Turner") or initials ("U.S.").
  if (/^(\p{Lu}\.)*\p{Lu}$/u.test(word)) return false;
  // Inches, which a museum abbreviates after a figure: "36 in. (91 cm)".
  if (/\d\s*(in|cm|mm|ft)$/u.test(before) && /^[\d(×x]/u.test(next)) return false;
  return !ABBREVIATIONS.has(word.replaceAll(".", "").toLowerCase());
}

/* Whether a passage stops inside something it opened: a bracket or a quotation. */
function leavesOpen(passage) {
  const count = (pattern) => (passage.match(pattern) || []).length;
  if (count(/\(/g) > count(/\)/g) || count(/“/g) > count(/”/g)) return true;
  // A straight quote after a figure is an inch mark.
  return count(/(?<!\d)"/g) % 2 === 1;
}

/* The first `most` sentences of a passage, on one line: two only while they are
 * short together. Cut where a sentence really ends, so never mid-thought at "St."
 * A passage with no such end in a reasonable length is cut at a word, and shows
 * that it was. */
export function opening(text, most = 2) {
  const paragraphs = String(text || "").split(/\n\s*\n/).map((paragraph) => paragraph.replace(/\s+/g, " ").trim());
  // The first that says something: a heading over the account has no sentence in it.
  const passage = paragraphs.find((paragraph) => endsIn(paragraph, 1).length) || paragraphs.find(Boolean) || "";
  const chosen = endsIn(passage, most).filter((end, at) => at === 0 || end <= COMFORTABLE).at(-1) || passage.length;
  if (chosen <= LONGEST) return passage.slice(0, chosen);
  return `${passage.slice(0, LONGEST).replace(/[\s,;:–—-]*\s\S*$/u, "")}…`;
}

/* Where the first `most` sentences of a passage end. */
function endsIn(passage, most) {
  const ends = [];
  for (const match of passage.matchAll(/([.!?…]+)["'”’»)\]]*(?=\s|$)|[。！？]/gu)) {
    const end = match.index + match[0].length;
    const stop = match[1] ? match[1].at(-1) : match[0];
    if (closes(passage.slice(0, match.index), stop, passage.slice(end)) && !leavesOpen(passage.slice(0, end))) ends.push(end);
    if (ends.length === most) break;
  }
  return ends;
}
