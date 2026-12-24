/* A collection by the colour of its pictures: which colour each work goes under, the
 * order the colours come in, and the ground each is hung on.
 *
 * A work's palette (`work.palette`) is words, the commonest colour in the picture
 * first and what kind of colour it is (dark, vivid) after. **It goes under the first
 * that is a colour**, once, and within that beside the works whose second colour is the
 * same, so one colour runs into the next as the page is walked down. */

/* In the order of the page, round the wheel and then out through the colours that have
 * no place on it, each with the ground its works hang on: the colour as a wall is
 * painted in it, deep enough or pale enough to set a picture off.
 * `core/room.js` moves one that its inks could not be read on. */
const COLOURS = [
  ["Red", "#6f2a24"],
  ["Orange", "#8f4c22"],
  ["Yellow", "#c79f45"],
  ["Green", "#46583f"],
  ["Blue", "#2f4a66"],
  ["Purple", "#4c3a5c"],
  ["Pink", "#d3a9a2"],
  ["Brown", "#5a4231"],
  ["White", "#ece8df"],
  ["Grey", "#8b8983"],
  ["Black", "#1b1917"],
];

/* A picture nobody has named a colour in, among only words like "dark". */
const NONE = { words: "No colour noted", ground: null };

const PLACES = new Map(COLOURS.map(([name], at) => [name, at]));

/* The colours in a work's palette as places in the order above, commonest first. */
const placesOf = (work) => (work.palette || []).map((word) => PLACES.get(word)).filter((at) => at !== undefined);

/* The works in the order of the page: `[{ words, ground, works }]`, a colour nobody has
 * a work of left out. The order given is kept among works alike. */
export function byColour(works) {
  const sorted = works
    .map((work) => ({ work, places: placesOf(work) }))
    .sort((a, b) => (a.places[0] ?? COLOURS.length) - (b.places[0] ?? COLOURS.length) || (a.places[1] ?? -1) - (b.places[1] ?? -1));
  const groups = [];
  for (const { work, places } of sorted) {
    const at = places[0] ?? COLOURS.length;
    if (!groups.length || groups.at(-1).at !== at) {
      const [words, ground] = COLOURS[at] || [NONE.words, NONE.ground];
      groups.push({ at, words, ground, works: [] });
    }
    groups.at(-1).works.push(work);
  }
  return groups;
}
