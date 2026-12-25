/* When works were made, as a person says it: decades since 1800, whole centuries before
 * that, and the stretches between two of them that hold nothing.
 *
 * **A work goes where its own date puts it and no closer.** The server gives a year only
 * where the source wrote one (`library/dates.py`); "17th century" is no year, but it is a
 * place among the centuries, and "19th century" one before the decades it could be any
 * of. What is left, "Edo period" and nothing at all, comes after everything.
 *
 * Plain works in and words out, touching no page, so `tests/unit/test_the_years.py` runs
 * it under node over every year there is. */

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

/* A century as a source writes one: "late 17th century", "3rd–4th century", "5th c. BC",
 * "17e siècle"; and "1700s", which is all hundred years as likely as the first ten. */
const ORDINAL = "(\\d{1,2})(?:st|nd|rd|th|er|ème|e)";
const CENTURY = new RegExp(
  `\\b${ORDINAL}(?:\\s*(?:[-–—/]|to|or|and)\\s*(?:the|early|mid|late)?[\\s-]*${ORDINAL})?[\\s-]*(?:century|centuries|cent\\.|c\\.|siècles?)\\s*(b\\.?\\s?c)?`,
  "i",
);
const HUNDREDS = /^\D*(\d{1,2})00s\b/;
const NOW = 21;

/* The centuries a date names, `[first, last]` as places on the line above (0 and under
 * before the common era), or null. */
function centuriesIn(text) {
  const [, hundreds] = HUNDREDS.exec(text || "") || [];
  if (hundreds) return [Number(hundreds) + 1, Number(hundreds) + 1];
  const [, one, other, before] = CENTURY.exec(text || "") || [];
  const places = [one, other || one].map((count) => (before ? 1 - Number(count) : Number(count)));
  return Number(one) && places[0] <= NOW ? places : null;
}

/* The year a date runs to, "1884–86", "between 1870 and 1880", "100 BCE–500 CE", for one
 * that starts in `year`; `year` itself where it says no other. */
const RANGE = /\d+\s*(?:b\.?\s?c\.?(?:\s?e\.?)?|c\.?\s?e\.?)?\s*(?:[-–—/]|\bto\b|\band\b)\s*(?:c(?:a|irca)?\.?\s*)?(\d{1,4})\s*(b\.?\s?c)?/i;

function endOf(text, year) {
  const [, digits, before] = RANGE.exec(text || "") || [];
  if (!digits) return year;
  // "1884–86" says the end in the years that change.
  const whole = !before && year > 0 ? String(year).slice(0, -digits.length) + digits : digits;
  const end = before ? -Number(whole) : Number(whole);
  return end > year && end <= NOW * 100 ? end : year;
}

/* The stretch a work is in: `{ words, from, until, at }`, the places its date covers and
 * where it comes among the others; `from` null and `at` past them all for one with no
 * place. */
export function stretchOf({ year = null, date_created: written = null }) {
  const centuries = centuriesIn(written);
  if (year !== null && !HUNDREDS.test(written || "")) {
    const place = placeOf(year);
    return { words: isCentury(place) ? centuryWords(place) : decadeWords(place), from: place, until: placeOf(endOf(written, year)), at: place };
  }
  if (!centuries) return { words: "Without a year", from: null, until: null, at: Number.MAX_VALUE };
  const [first, last] = centuries;
  const until = isCentury(last) ? last : placeOf(last * 100 - 1);
  if (isCentury(first)) return { words: centuryWords(first), from: first, until, at: first };
  // Before the first of its own decades: it may be from any of them.
  const from = placeOf((first - 1) * 100);
  return { words: centuryWords(first), from, until, at: from - 0.5 };
}

/* Works in the order their dates put them; those of one century that say no more than that
 * come before the ones with a year in it. Works alike keep the order given. */
export function chronological(works) {
  return works
    .map((work) => ({ work, at: stretchOf(work).at, year: work.year ?? Number.NEGATIVE_INFINITY }))
    .sort((a, b) => a.at - b.at || (a.year === b.year ? 0 : a.year - b.year))
    .map(({ work }) => work);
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

/* What is missing between the place works before reach to and the stretch that comes next,
 * "Nothing from the 1940s", or null where nothing is. */
export function nothingBetween(until, after) {
  if (until === null || after.from === null) return null;
  const first = until + 1;
  const last = after.from - 1;
  if (last < first) return null;
  if (isCentury(first) && !isCentury(last)) return `Nothing from the ${centuryWords(first)} to ${decadeAt(last) + 9}`;
  return `Nothing from ${isCentury(last) ? centuriesBetween(first, last) : decadesBetween(first, last)}`;
}
