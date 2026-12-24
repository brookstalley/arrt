/* Every date and age the client shows, in one place: a readable date and how
 * long ago it was.
 *
 * **One formatter, because a timestamp reaching the page as the server spells
 * it is the failure this exists to end**: `2026-10-05T14:46:52.225416+00:00`
 * wrapping every row of New arrivals and History. A screen showing a moment shows `dated` (or `stamp`, for a `<time>`);
 * the instant itself goes only into the element's `datetime`, or inside a
 * Details disclosure where raw fields are the point.
 * `tests/unit/test_one_date_formatter.py` refuses a date formatted anywhere
 * else in the client.
 *
 * **The ages are the server's `observations.in_words` and `ago`, written again
 * here**, because Walls states the age of a client's report beside a line it
 * composes itself, while Players prints the server's own sentence ("It last
 * reported 4 minutes ago."). One report must read the same on both pages, so
 * the units, the boundaries and the rounding are the server's exactly: Python's
 * `round` sends a half to the even neighbour, and `Math.round` would not.
 * `arrt/tests/unit/test_ages.py` runs both over the same ages and fails on any
 * that differ.
 *
 * Imports nothing and touches no DOM, so `node` can run it without a browser.
 */

/* Where each unit gives way to the next, and what to divide by once it does:
 * the server's `_UNITS`, read in order. */
const UNITS = [
  [90, 1, "second"],
  [90 * 60, 60, "minute"],
  [48 * 3600, 3600, "hour"],
  [Infinity, 86400, "day"],
];

/* Python's `round` on a float: a half goes to the even neighbour. */
function roundHalfEven(value) {
  const floor = Math.floor(value);
  const fraction = value - floor;
  if (fraction > 0.5) return floor + 1;
  if (fraction < 0.5) return floor;
  return floor % 2 === 0 ? floor : floor + 1;
}

/* An age in the unit a person reads it in, with its direction: "4 minutes", or
 * "4 minutes in the future" for a report stamped ahead of this server's clock,
 * which is said as itself rather than folded into zero. */
export function inWords(seconds) {
  const magnitude = Math.abs(seconds);
  const [, divisor, unit] = UNITS.find(([limit]) => magnitude < limit);
  const count = roundHalfEven(magnitude / divisor);
  const phrase = `${count} ${unit}${count === 1 ? "" : "s"}`;
  return seconds >= 0 ? phrase : `${phrase} in the future`;
}

/* `inWords` as the tail of a sentence about when something happened. */
export function ago(seconds) {
  return seconds >= 0 ? `${inWords(seconds)} ago` : inWords(seconds);
}

/* How long ago an instant the server wrote was, from this browser's clock, in
 * the same words. For a record that carries no age of its own (a history
 * event); a heartbeat carries `age_seconds`, from the server's clock, and that
 * is the one to read for it. */
export function agoFrom(iso, now = Date.now()) {
  return ago((now - Date.parse(iso)) / 1000);
}

/* A moment as a person reads it, in this browser's language and time zone:
 * "5 Oct 2026, 14:46". An instant that will not parse is said to be unknown
 * rather than shown as the string it arrived as. */
export function readable(iso) {
  const at = new Date(iso);
  if (iso === null || iso === undefined || Number.isNaN(at.getTime())) return "an unknown time";
  return at.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

/* The time of day alone, "14:20", for an instant within the next hours: a
 * scene's end. In this browser's time zone, or in `timeZone` (an IANA name)
 * where the time is one a setting is read in, as a wall's dark hours are in the
 * household's. An instant that will not parse is said to be unknown. */
export function clockTime(iso, timeZone = undefined) {
  const at = new Date(iso);
  if (iso === null || iso === undefined || Number.isNaN(at.getTime())) return "an unknown time";
  return at.toLocaleTimeString(undefined, { timeStyle: "short", ...(timeZone ? { timeZone } : {}) });
}

/* How many minutes until a clock in `timeZone` (an IANA name) next reads `time`,
 * a setting's "22:00"; 0 while it reads it. For saying which of two things comes
 * first, today or tonight: on the two nights a year the clocks change it can be
 * an hour out. */
export function minutesUntil(time, timeZone, now = Date.now()) {
  const minutes = (clock) => clock.split(":").reduce((total, part) => total * 60 + Number(part), 0);
  const reads = new Date(now).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone });
  return (minutes(time) - minutes(reads) + 1440) % 1440;
}

/* A day without its time, "23 December" and with its year when that is not this
 * one: for a sentence where the hour would be noise ("Last on a wall on …").
 * Takes a calendar date ("2026-12-23"), which is that day wherever it is read,
 * or an instant, which is the day it falls on in this browser's time zone. */
export function day(value, now = Date.now()) {
  const date = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || "");
  const at = date ? new Date(Number(date[1]), Number(date[2]) - 1, Number(date[3])) : new Date(value);
  if (value === null || value === undefined || Number.isNaN(at.getTime())) return "an unknown day";
  const thisYear = at.getFullYear() === new Date(now).getFullYear();
  return at.toLocaleDateString(undefined, { day: "numeric", month: "long", ...(thisYear ? {} : { year: "numeric" }) });
}

/* Whether a day, as `day` takes one, is the one this browser is in. */
export function isToday(value, now = Date.now()) {
  return day(value, now) === day(new Date(now).toISOString(), now);
}

/* When something began, for "since …": the hour of one that began today, "14:20",
 * and the day of one that began before it, "20 December". */
export function sinceWhen(iso, now = Date.now()) {
  return isToday(iso, now) ? clockTime(iso) : day(iso, now);
}

/* A calendar date with the day of the week it falls on, "Thursday, December 24": the
 * date at the head of a day's page. */
export function weekday(date) {
  const [year, month, dayOfMonth] = String(date).split("-").map(Number);
  const at = new Date(year, month - 1, dayOfMonth);
  if (Number.isNaN(at.getTime())) return "Today";
  return at.toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
}

/* The readable date and how long ago it was, together: "5 Oct 2026, 14:46
 * (3 days ago)". The one way a moment is written on a screen. */
export function dated(iso, now = Date.now()) {
  const date = readable(iso);
  if (date === "an unknown time") return date;
  return `${date} (${agoFrom(iso, now)})`;
}

/* `dated` as a `<time>` element's attributes, for `el("time", stamp(iso))`:
 * the words as its text, and the instant where a machine reads it. */
export function stamp(iso, now = Date.now()) {
  return { datetime: iso, text: dated(iso, now) };
}
