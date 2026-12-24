/* Why a picture is offered, in words.
 *
 * The server sends a reason as a kind and what it names (`ReasonKind`,
 * `library/reasons.py`), and this is the one place that says it. A reason is a few plain
 * words that are true (`experience-vision.md`, rule 3), so a kind this does not know says
 * nothing, and `test_client_vocabulary.py` holds that there is none.
 *
 * Two works can share an artist, and a work can share one with the whole
 * collection. The first is read beside a picture ("Also by Paul Klee") and the
 * second beside something not yet yours ("You have work by Paul Klee"), so
 * `against` says which: "work", or "collection". */

import { day } from "./dates.js";

/* The palette's words for a picture as a whole rather than a colour in it
 * (`CHARACTER_NAMES`, `library/acquisition/palette.py`). */
export const CHARACTERS = new Set(["Dark", "Light", "Muted", "Vivid"]);

export const OFFERED_BECAUSE = {
  artist: (name) => `Also by ${name}`,
  movement: (name) => `Also ${name}`,
  subject: (name) => `Same subject: ${name}`,
  palette: (word) => (CHARACTERS.has(word) ? `Also ${lowered(word)}` : `In the same ${lowered(word)}`),
  year: (year) => `From the same few years: ${year}`,
  medium: (medium) => `Also ${lowered(medium)}`,
  decade: (decade) => `Also from the ${decade}`,
  surprise: () => "Something else entirely",
  on_wall: (wall) => `On ${wall} now`,
  anniversary: (years) => `${years} years old this year`,
  oldest: () => "Nothing you have is older",
  largest: (size) => `Nothing you have is larger: ${size}`,
  smallest: (size) => `Nothing you have is smaller: ${size}`,
  only_decade: (decade) => `Your only work from the ${decade}`,
  only_medium: (medium) => `Your only work in ${lowered(medium)}`,
  only_by: (name) => `Your only work by ${name}`,
  one_of: (count) => `One of ${count} you have by this artist`,
  taste: (name) => `You like ${name}`,
  new: (date) => `It came on ${day(date)}`,
  never_hung: () => "It has never been on a wall",
  unseen: (date) => `Last on a wall on ${day(date)}`,
  chosen: () => "Chosen for today",
};

/* The kinds that read differently beside something you do not have. */
const AGAINST_THE_COLLECTION = {
  artist: (name) => `You have work by ${name}`,
  movement: (name) => `You have some ${name}`,
  subject: (name) => `You have others of this subject: ${name}`,
  medium: (medium) => `You have others in ${lowered(medium)}`,
  decade: (decade) => `You have others from the ${decade}`,
};

/* A medium or a colour as it reads inside a sentence: both are sent with a capital. */
function lowered(text) {
  return text ? text.charAt(0).toLowerCase() + text.slice(1) : text;
}

/* One reason in words, or null for a kind with none. */
export function reasonWords(reason, { against = "work" } = {}) {
  if (!reason) return null;
  const words = (against === "collection" && AGAINST_THE_COLLECTION[reason.kind]) || OFFERED_BECAUSE[reason.kind];
  return words ? words(reason.value) : null;
}

/* The first reason that has words: the strongest, since the server sends them in that order. */
export function firstReason(reasons, options) {
  for (const reason of reasons || []) {
    const words = reasonWords(reason, options);
    if (words) return words;
  }
  return null;
}
