/* Wandering: which pictures lead on from one, and the walk they make.
 *
 * Everything here is plain values in and plain values out, so it is held under
 * node (`tests/unit/test_the_wander.py`); `screens/discover.js` draws it. Only
 * `keptWalk` and `keepWalk` touch the browser, and only its session storage.
 *
 * **Five doors, each for a different reason**: the same hand, the same time, the
 * same subject or movement, the same colours, and one that is something else
 * entirely. Five by one artist would be a list, and the point of going on from a
 * picture is to arrive somewhere else.
 *
 * **A door never moves once it is hung.** The library answers at once and the
 * registry in seconds, so `hangDoors` is called again as each answer lands and
 * only ever fills a place that is empty: a person's hand may already be on its
 * way to the others. Two places are left for the world outside the collection,
 * and hold the library's own only when it has nothing to say. */

import { factsOf } from "./label.js";
import { reasonWords, TONES } from "./reasons.js";

/* The five, in the order they hang, by the kinds of reason that open each.
 * `outside` are the two kept for works not held, which the registry can only
 * reach by an artist, a movement or a subject. */
const PLACES = [
  { name: "artist", kinds: ["artist"], outside: true },
  { name: "time", kinds: ["year", "decade"], outside: false },
  { name: "kin", kinds: ["subject", "movement"], outside: true },
  { name: "colour", kinds: ["palette"], outside: false },
  { name: "surprise", kinds: ["surprise", "chance"], outside: false },
];

/* How many years apart two works may be and be of the same years, as the server
 * counts it (`library/services/related.py`). */
const SAME_YEARS = 5;

/* And how many apart to be called something else entirely by nothing but their
 * dates: a working life. */
const ANOTHER_AGE = 40;

/* The longest walk kept, and shown: past it the first steps fall off the end. */
const LONGEST_WALK = 60;

/* What a work is called in an address and in a walk: the library's id for one it
 * holds, else Wikidata's. */
export function keyOf(work) {
  return work.artwork_id || (work.held_artwork_ids || [])[0] || work.qid;
}

export const isHeld = (work) => Boolean(work.artwork_id);

/* A number any two texts always give, for choosing without chance: the same
 * picture leads to the same stranger, and another picture to another. */
function placing(text) {
  let mixed = 0x811c9dc5;
  for (const char of text) mixed = Math.imul(mixed ^ char.codePointAt(0), 0x01000193);
  mixed = Math.imul(mixed ^ (mixed >>> 15), 0x2c1b3c6d);
  return (mixed ^ (mixed >>> 13)) >>> 0;
}

const yearOf = (work) => (Number.isInteger(work.year) ? work.year : null);

/* How many years lie between two works, or null where either's is not known. */
function yearsApart(one, other) {
  const [a, b] = [yearOf(one), yearOf(other)];
  return a === null || b === null ? null : Math.abs(a - b);
}

const ofTheSameYears = (one, other) => {
  const apart = yearsApart(one, other);
  return apart !== null && apart <= SAME_YEARS;
};

/* Whether two works are by one hand, by Wikidata's item where both have one. */
function ofOneHand(one, other) {
  const [a, b] = [one, other].map((work) => work.artist_qid || (work.artist && work.artist.wikidata_qid) || null);
  if (a && b) return a === b;
  return Boolean(factsOf(one).artist) && factsOf(one).artist === factsOf(other).artist;
}

/* A held work that nothing chose, as an entry `related` would send, for a centre
 * the library cannot be asked about. Only what both works say of themselves is
 * known, so one of the same hand or years says that, one from another age is
 * something else, and of any other all that is true is that it is theirs. */
function fromThePool(centre, work) {
  const reasons = [
    ofOneHand(centre, work) ? { kind: "artist", value: factsOf(work).artist } : null,
    ofTheSameYears(centre, work) ? { kind: "year", value: String(work.year) } : null,
  ].filter(Boolean);
  if (!reasons.length) reasons.push({ kind: yearsApart(centre, work) > ANOTHER_AGE ? "surprise" : "chance", value: null });
  return { work, reasons };
}

/* A work not held, as an entry like the library's. Its years are compared here,
 * because the registry is asked by artist, movement and subject and never by date.
 * One the household turned down is not offered again by a page it did not ask. */
function fromOutside(centre, offer) {
  const near = ofTheSameYears(centre, offer) ? [{ kind: "year", value: String(offer.year) }] : [];
  return { work: offer, reasons: [...offer.reasons, ...near] };
}

/* Every work that could stand at a door, once each: the library's answer, then
 * the pool where there was no answer to have, then what lies outside. */
function candidates({ centre, related = [], pool = [], offers = [] }) {
  const entries = [
    ...related.map((entry) => ({ ...entry, outside: false })),
    ...[...pool].sort((a, b) => order(centre, a) - order(centre, b)).map((work) => ({ ...fromThePool(centre, work), outside: false })),
    ...offers.filter((offer) => offer.state !== "declined").map((offer) => ({ ...fromOutside(centre, offer), outside: true })),
  ];
  const seen = new Set([keyOf(centre), centre.qid, centre.wikidata_qid].filter(Boolean));
  return entries.filter(({ work, outside }) => {
    const names = [keyOf(work), work.wikidata_qid].filter(Boolean);
    // A door with no picture is no door.
    if (names.some((name) => seen.has(name)) || (!outside && !(work.image && work.image.available))) return false;
    names.forEach((name) => seen.add(name));
    return true;
  });
}

const order = (centre, work) => placing(`${keyOf(centre)} ${keyOf(work)}`);

/* A reason as a door gives it: two colours are one likeness, and said as one. */
function given(entry, reason) {
  if (!reason || reason.kind !== "palette") return reason || null;
  const colours = entry.reasons.filter((each) => each.kind === "palette").map((each) => each.value);
  return { kind: "palette", value: colours.join(" and ") };
}

/* The reason that opens this place, of those an entry has. */
const reasonFor = (entry, place) => given(entry, entry.reasons.find((reason) => place.kinds.includes(reason.kind)));

/* The reasons that say two pictures have nothing in common. */
const STRANGE = new Set(["surprise", "chance"]);

/* The reason to give for an entry at a place it does not fit by kind: the strongest of
 * a kind no door has given yet, else its strongest. */
const freshReason = (entry, said) => given(entry, entry.reasons.find((reason) => !said.get(reason.kind)) || entry.reasons[0]);

/* How well an entry suits a place for this reason, smaller being better, compared in
 * this order: a picture not met on this walk; a kind of reason fewer doors have given,
 * a stranger counting as one more where the place is not a stranger's; one not held,
 * where the place was kept for those; by somebody else, where it is not about the
 * artist; by nobody already at a door; and with this its stronger reason. */
function suits(entry, reason, place, { met, centreArtist, artists, said }) {
  const by = factsOf(entry.work).artist;
  const stranger = place.name !== "surprise" && STRANGE.has(reason.kind) ? 1 : 0;
  return [
    met.has(keyOf(entry.work)) ? 1 : 0,
    (said.get(reason.kind) || 0) + stranger,
    place.outside && !entry.outside ? 1 : 0,
    place.name !== "artist" && by && by === centreArtist ? 1 : 0,
    by && artists.has(by) ? 1 : 0,
    entry.reasons.findIndex((each) => each.kind === reason.kind),
    Math.max(0, place.kinds.indexOf(reason.kind)),
  ];
}

function better(a, b) {
  const at = a.findIndex((value, index) => value !== b[index]);
  return at !== -1 && a[at] < b[at];
}

/* Whether the library alone can fill every place, so the five can stand in their
 * own order from the start. A small one hangs what it has first and the waiting
 * after, so what never comes leaves no gap between two pictures. */
function fillsTheWall(entries) {
  return entries.filter((entry) => !entry.outside).length >= PLACES.length;
}

/* The five places with whatever can stand in them now: `[{ name, door }]`, where a
 * `door` is `{ work, reason }` or null while its place waits.
 *
 * `places` is the last answer, or null the first time; a door in it stays exactly
 * where it is. `expecting` is whether works from outside may still come: until
 * they have, their two places wait for them, and a picture already met waits for a
 * new one. Once nothing more is coming, a place still empty takes any true reason,
 * and one that cannot be filled goes. */
export function hangDoors(places, { centre, related, pool, offers, met = new Set(), expecting = false }) {
  const entries = candidates({ centre, related, pool, offers });
  const next = (places || PLACES.map(({ name }) => ({ name, door: null }))).map((place) => ({ ...place }));
  const used = new Set();
  const so = { met, centreArtist: factsOf(centre).artist, artists: new Set(), said: new Map() };
  const hung = (place, work, reason) => {
    place.door = { work, reason };
    used.add(keyOf(work));
    so.artists.add(factsOf(work).artist);
    so.said.set(reason.kind, (so.said.get(reason.kind) || 0) + 1);
  };
  for (const place of next) if (place.door) hung(place, place.door.work, place.door.reason);

  const left = () => entries.filter((entry) => !used.has(keyOf(entry.work)));
  /* The best of these for a place, each for the reason `say` gives, or null. */
  const best = (place, among, say) =>
    among.reduce((chosen, entry) => {
      const reason = say(entry);
      const each = { work: entry.work, reason, score: suits(entry, reason, place, so) };
      return !chosen || better(each.score, chosen.score) ? each : chosen;
    }, null);
  const fitting = (place) =>
    left().filter((entry) => {
      if (expecting && place.outside && !entry.outside) return false;
      return Boolean(reasonFor(entry, place)) && !met.has(keyOf(entry.work));
    });

  // The place with the fewest to choose from goes first, so a work that is the
  // only one of its colours is not spent on being one of nine from its decade.
  let open = next.filter((place) => !place.door).map((place) => Object.assign(place, PLACES.find(({ name }) => name === place.name)));
  while (open.length) {
    const choices = open.map((place) => ({ place, among: fitting(place) })).filter(({ among }) => among.length);
    if (!choices.length) break;
    const { place, among } = choices.reduce((fewest, each) => (each.among.length < fewest.among.length ? each : fewest));
    const { work, reason } = best(place, among, (entry) => reasonFor(entry, place));
    hung(place, work, reason);
    open = open.filter((each) => each !== place);
  }
  // Another reason, or a picture already met, rather than a place with nothing in it.
  if (!expecting) {
    for (const place of open) {
      const chosen = best(place, left(), (entry) => reasonFor(entry, place) || freshReason(entry, so.said));
      if (chosen) hung(place, chosen.work, chosen.reason);
    }
  }
  const ordered = places || fillsTheWall(entries) ? next : [...next.filter((place) => place.door), ...next.filter((place) => !place.door)];
  return ordered.filter((place) => place.door || expecting).map(({ name, door }) => ({ name, door }));
}

/* A door's reason in words. */
export function doorWords(door) {
  return reasonWords(door.reason);
}

/* -- where it starts ---------------------------------------------------------- */

/* A picture to begin on: one of today's finds or one of the household's own, by
 * `chance` (0 up to 1), and never the one just left while there is another. An
 * entry as `related` sends one, or null when there is nothing to show. */
export function startOn({ finds = [], pool = [], not = null, chance = Math.random() }) {
  const pictured = pool.filter((work) => work.image && work.image.available);
  // As many of theirs as there are finds, so neither crowds out the other.
  const theirs = finds.length ? pictured.slice(0, Math.max(1, finds.length)) : pictured;
  const all = [...finds.map((find) => ({ work: find, reasons: find.reasons })), ...theirs.map((work) => ({ work, reasons: [] }))];
  const others = all.filter(({ work }) => keyOf(work) !== not);
  const from = others.length ? others : all;
  return from[Math.min(from.length - 1, Math.floor(chance * from.length))] || null;
}

/* -- the walk ------------------------------------------------------------------- */

/* The walk with these works on the end of it, each once: going back to a picture
 * is not a second step, so its place in the walk is where it was first met. */
export function walkedOn(steps, ...works) {
  const walk = [...steps];
  for (const work of works) if (!walk.some((step) => keyOf(step) === keyOf(work))) walk.push(work);
  return walk.slice(-LONGEST_WALK);
}

const KEPT = "arrt.walk";

/* The walk so far in this tab, across a reload. A browser that will not store it
 * loses it on a reload and nothing else. */
export function keptWalk() {
  try {
    const steps = JSON.parse(window.sessionStorage.getItem(KEPT) || "[]");
    return Array.isArray(steps) ? steps.filter((step) => step && keyOf(step)) : [];
  } catch { // prawduct:allow prawduct/broad-except -- private windows refuse storage and a hand-edited value will not parse: both are an empty walk
    return [];
  }
}

export function keepWalk(steps) {
  try {
    window.sessionStorage.setItem(KEPT, JSON.stringify(steps));
  } catch { // prawduct:allow prawduct/broad-except -- storage refused or full: the walk on the page is still whole
    // Nothing to undo: what is on the page is the walk.
  }
}

/* What a walk is called until somebody says otherwise: what all of it shares, the
 * artist, then the colour, then the years; or where it went, from one artist to
 * another; or only that it was one. Never a guess: a thing one picture lacks is not
 * shared. */
export function nameFor(steps) {
  const artists = steps.map((step) => factsOf(step).artist);
  if (artists[0] && artists.every((artist) => artist === artists[0])) return artists[0];
  const palettes = steps.map((step) => (step.palette || []).map((colour) => colour.toLowerCase()).filter((colour) => !TONES.has(colour)));
  const colour = palettes.length ? palettes[0].find((each) => palettes.every((palette) => palette.includes(each))) : null;
  if (colour) return `In ${colour}`;
  const years = steps.map(yearOf);
  if (years.length && years.every((year) => year !== null && year > 0)) {
    const [first, last] = [Math.min(...years), Math.max(...years)];
    if (first === last) return String(first);
    if (Math.floor(first / 10) === Math.floor(last / 10)) return `${Math.floor(first / 10) * 10}s`;
    if (last - first <= 40) return `${first} to ${last}`;
  }
  const named = artists.filter(Boolean);
  if (named.length && named[0] !== named.at(-1)) return `From ${named[0]} to ${named.at(-1)}`;
  return "A walk";
}

/* `name`, or the first of "name 2", "name 3" that no theme has: two themes cannot
 * share one, whatever its capitals. */
export function freeName(name, taken) {
  const has = new Set(taken.map((each) => each.trim().toLowerCase()));
  let free = name;
  for (let count = 2; has.has(free.toLowerCase()); count += 1) free = `${name} ${count}`;
  return free;
}
