/* When works were made, as a person says it: decades since 1800, whole centuries before
 * that, and the stretches between two of them that hold nothing.
 *
 * Plain numbers in and words out, touching no page, so `tests/unit/test_the_years.py`
 * runs it under node over every year there is. */

/* From here on a decade is worth a heading of its own. */
const DECADES_FROM = 1800;
/* The century before the first decade, by its number. */
const LAST_CENTURY = 18;

/* 1st, 2nd, 3rd, 4th, 11th, 21st. */
function ordinal(count) {
  const teen = count % 100 >= 11 && count % 100 <= 13;
  return `${count}${teen ? "th" : { 1: "st", 2: "nd", 3: "rd" }[count % 10] || "th"}`;
}

/* A stretch of time by where it comes: 18 is the 18th century, 19 the 1800s, 20 the
 * 1810s; 1 is the 1st century and 0 the one before it. One number line, so "is there
 * anything between these two" is a subtraction. */
const decadeAt = (place) => DECADES_FROM + (place - LAST_CENTURY - 1) * 10;
const isCentury = (place) => place <= LAST_CENTURY;

function placeOf(year) {
  if (year >= DECADES_FROM) return LAST_CENTURY + 1 + Math.floor((year - DECADES_FROM) / 10);
  // There is no year 0, and one that says so is the end of the era before.
  if (year <= 0) return 1 - Math.max(1, Math.ceil(-year / 100));
  return Math.ceil(year / 100);
}

/* "1930s"; the first ten years of a century are not called by its name, which means all
 * hundred of them. */
function decadeWords(place) {
  const start = decadeAt(place);
  return start % 100 ? `${start}s` : `${start} to ${start + 9}`;
}

const centuryWords = (place) => (place > 0 ? `${ordinal(place)} century` : `${ordinal(1 - place)} century BCE`);

/* The stretch a year is in: `{ place, words }`, `place` null for a work with no date. */
export function stretchOf(year) {
  if (year === null || year === undefined) return { place: null, words: "Undated" };
  const place = placeOf(year);
  return { place, words: isCentury(place) ? centuryWords(place) : decadeWords(place) };
}

function centuriesBetween(first, last) {
  if (first === last) return `the ${centuryWords(first)}`;
  const [one, other] = [centuryWords(first), centuryWords(last)];
  if (last > first + 1) return `the ${one} to the ${other}`;
  // Two of one era share the word: "the 15th or 16th century".
  return first > 0 || last <= 0 ? `the ${one.replace(/ century.*/, "")} or ${other}` : `the ${one} or the ${other} CE`;
}

function decadesBetween(first, last) {
  const from = decadeAt(first);
  const to = decadeAt(last);
  if (first === last && from % 100) return `the ${from}s`;
  if (last === first + 1 && from % 100 && to % 100) return `the ${from}s or ${to}s`;
  return `${from} to ${to + 9}`;
}

/* What is missing between two stretches, "Nothing from the 1940s", or null where one
 * follows the other. */
export function nothingBetween(before, after) {
  if (before === null || after === null) return null;
  const first = before + 1;
  const last = after - 1;
  if (last < first) return null;
  if (isCentury(first) && !isCentury(last)) return `Nothing from the ${centuryWords(first)} to ${decadeAt(last) + 9}`;
  return `Nothing from ${isCentury(last) ? centuriesBetween(first, last) : decadesBetween(first, last)}`;
}
