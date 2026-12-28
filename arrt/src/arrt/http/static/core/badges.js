/* The pieces more than one screen draws: badges, fact lists, tables, notes.
 *
 * The rule for what belongs here is exactly "two screens use it". A presenter
 * with one caller stays in that caller's module, because a `core/` that collects
 * everything shared-looking becomes the single file the split exists to end.
 *
 * **A badge always carries a glyph and a word beside its colour**, so every
 * state survives greyscale, colour blindness, and a dimmed room —
 * `accessibility-spec.md`'s rule that colour is never the sole carrier.
 */

import { agree, number } from "./counting.js";
import { DEBUG } from "./debug.js";
import { GLYPHS } from "./glyphs.js";
import { el } from "./render.js";

const FIT_GLYPHS = {
  below_minimum: GLYPHS.problem,
};

const FIT_WORDS = {
  below_minimum: "below minimum",
};

/* A picture's own size, in pixels, as the curator judges it: a scan on a
 * review card, a registry work's picture on its page.
 *
 * **Pixels, and no inches** (the owner's ruling, 2026-10-02). The size on the
 * wall depends on which panel the work hangs on, and the one figure this server
 * could give — the long edge on the single panel it is configured for, after
 * the mat — read as a fact about the picture to somebody who did not know that.
 * A per-wall fit comes back with per-wall geometry, from a Player.
 * `null` when either dimension is unknown. */

export function pixelSize(width, height) {
  if (width === null || width === undefined || height === null || height === undefined) return null;
  return `${number(width)} × ${number(height)} px`;
}

/* Whether a picture falls short of the quality minimum, or why that cannot be said — and nothing
 * when it meets the minimum (the owner's ruling, 2026-10-08): the badge is news, and a mark on
 * every picture that is fine hides the one that is not. A picture's size on a particular wall is
 * not the Library's to say; it holds no screen.
 *
 * One function for a held work, a candidate scan and a registry work's picture. Both carry the same
 * `fit`/`fit_note` pair and the same rule — a thing whose dimensions nobody
 * recorded must not read like a thing known to be small — so the only real
 * difference is what to call the absence, and that is the argument. Two copies
 * were written first, and their comment claimed "same rule, different shape"
 * when the shapes were identical; the size wording then lived in two places on
 * the one surface whose whole justification is stating it. */
export function fitBadge(sized, absentWord = "no size known") {
  if (!sized.fit) {
    return el("span", { class: "badge badge-unknown", title: sized.fit_note || "" }, [
      el("span", { class: "glyph", text: GLYPHS.cannot, "aria-hidden": true }),
      el("span", { text: absentWord }),
    ]);
  }
  const verdict = sized.fit.verdict;
  if (verdict === "meets_minimum") return null;
  return el("span", { class: `badge badge-${verdict}` }, [
    el("span", { class: "glyph", text: FIT_GLYPHS[verdict] || GLYPHS.unknown, "aria-hidden": true }),
    // The verdict word alone. It carried "would show at 28.2″" until the owner
    // ruled it out (2026-10-02): that is the long edge on the one panel this
    // server is configured for, after the mat, and read beside a picture it
    // looked like a fact about the picture. Where a size is wanted it is the
    // scan's own pixels, which the review card states; a size on a wall comes
    // back with per-wall geometry, from a Player.
    el("span", { text: FIT_WORDS[verdict] || verdict }),
  ]);
}

/* What is said of a scan that does not surely show the picture its work's page shows: a
 * detail, somebody standing before it, a book's cover, another work. Which of them it is
 * nobody has looked. */
export const ANOTHER_PICTURE = "Not surely this picture";

/* That, for a scan the server says it of. Nothing for one that shows the picture, and
 * nothing for one that was not compared, since nobody can say either of it. */
export function anotherPictureBadge(scan) {
  if (scan.shows_picture !== false) return null;
  return el("span", { class: "badge badge-unknown" }, [
    el("span", { class: "glyph", text: GLYPHS.unknown, "aria-hidden": true }),
    el("span", { text: ANOTHER_PICTURE }),
  ]);
}

/* Shown only when a work is out of circulation. An archived work is still
 * listed — the catalogue lists accepted and archived together, because that is
 * what "everything we hold" means — and with no badge it looks exactly like a
 * work that is on the wall. */
export function statusBadge(work) {
  if (work.status === "accepted") return null;
  // Its own class, not `below_minimum`'s: catalogue status and size are
  // unrelated axes, and sharing a class would make an archived work and a
  // too-small work paint identically.
  return el("span", { class: "badge badge-archived" }, [
    el("span", { class: "glyph", text: GLYPHS.refused, "aria-hidden": true }),
    el("span", { text: work.status }),
  ]);
}

/* A held work's accessible name where several works are listed: its title, and
 * who made it and when, so two works sharing a title ("Untitled", "Water
 * Lilies") are two different things to somebody moving through the links one at
 * a time. It starts with the visible title, so a voice command that says what
 * it sees still finds the control. */
export function workName(work) {
  const artist = work.artist ? work.artist.name : null;
  return [work.title, artist, work.date_created].filter(Boolean).join(", ");
}

/* A held work with no master image, the same on every screen that pictures one
 * (Works, Artists, a topic, the Work page): one sentence in the picture's
 * place. The server's note says why in its own words, an exception's as often
 * as not, and three wordings of it across four screens was the plumbing showing; the why is the Work page's *Picture*
 * panel's to say. With `?debug` the note is shown beneath, for whoever asked. */
export function noPicture(note = null) {
  return el("div", { class: "card-image-absent no-picture" }, [
    el("span", { text: "No picture" }),
    DEBUG && note ? el("span", { class: "muted no-picture-note", text: note }) : null,
  ]);
}

export function absentImage(note) {
  return el("div", { class: "card-image-absent", text: note || "No image held." });
}

export function facts(pairs) {
  const list = el("dl", { class: "facts" });
  for (const [term, value] of pairs) {
    if (value === null || value === undefined || value === "") continue;
    // A node is placed as it is, so a value can be a link; anything else is text.
    list.append(el("dt", { text: term }), value instanceof Node ? el("dd", {}, [value]) : el("dd", {}, breakableAtSlashes(String(value))));
  }
  return list;
}

/* Text with a line-break opportunity after every slash. A file path or URL
 * has none of its own: CSS does not break after "/" before a letter, so on a
 * phone the stylesheet's `overflow-wrap: anywhere` broke it wherever the
 * column's edge fell, mid-word as often as not. `<wbr>` adds no text, so the
 * value reads and copies the same. */
function breakableAtSlashes(text) {
  if (!text.includes("/")) return [document.createTextNode(text)];
  const parts = [];
  for (const [index, piece] of text.split("/").entries()) {
    if (index > 0) parts.push(document.createTextNode("/"), document.createElement("wbr"));
    if (piece) parts.push(document.createTextNode(piece));
  }
  return parts;
}

/* A table that scrolls sideways inside its panel rather than widening the page.
 * Its cells hold file paths and museum URLs with no break in them, which on a
 * phone made the whole Work page wider than the screen.
 *
 * `stacked`: below 40rem each row becomes a card of its own, every cell under
 * its column's heading (`data-label`), for a list a phone reads one row at a
 * time rather than scans across — Activity's. A cell link marked `row-link` then covers its whole card, so the row is
 * the link (`app.css`). */
export function table(caption, headers, rows, { stacked = false } = {}) {
  const numeric = headers.map((_, index) => isNumberColumn(rows.map((cells) => cells[index])));
  const cell = (c, index) => {
    const attrs = { ...(headers[index] ? { "data-label": headers[index] } : {}), class: numeric[index] ? "num" : null };
    return c instanceof Node ? el("td", attrs, [c]) : el("td", { ...attrs, text: c === null || c === undefined ? "—" : String(c) });
  };
  return el("div", { class: "table-scroll" }, [el("table", { class: stacked ? "stacked" : null }, [
    el("caption", { text: caption }),
    el("thead", {}, [el("tr", {}, headers.map((h, index) => el("th", { scope: "col", class: numeric[index] ? "num" : null, text: h })))]),
    el("tbody", {}, rows.map((cells) => el("tr", {}, cells.map(cell)))),
  ])]);
}

/* A figure, with at most a unit after it: "12", "1,110 px", "7.5 MB", "40%". */
const FIGURE = /^-?[\d][\d,.]*(\s?(px|KB|MB|GB|%))?$/;

/* A column is one of numbers when every cell that holds anything holds a figure
 * (a dash for "none" is not a figure, and does not count against it), so its
 * cells and its heading are set right-aligned (`app.css`, `.num`). Decided from
 * the values rather than declared by each caller, so a table gains it the day a
 * column of counts is added to it. */
function isNumberColumn(cells) {
  if (cells.some((c) => c instanceof Node)) return false;
  const filled = cells.map((c) => (c === null || c === undefined ? "" : String(c).trim())).filter((text) => text && text !== "—");
  return filled.length > 0 && filled.every((text) => FIGURE.test(text));
}

/* Only ever shown when a list stopped short of its own total: the runaway guard
 * bit (`PAGE_CEILING`), or on Works, which pages as it scrolls, the server
 * stopped sending works before its total said it would. Named rather than
 * silent: a list that stops short without saying so is indistinguishable from a
 * catalogue that holds no more. */
export function shortfallNote(page) {
  if (page.works.length >= page.total) return null;
  // A sixth surface of the same count wording, on a page nobody named: a shortfall of
  // exactly one read "1 more are held". Only the two verbs move — "more" is
  // already count-neutral, so there is no noun here to pluralise and the
  // sentence a curator sees above one is byte-identical to what it was.
  //
  // Both verbs, because "1 more is held and are not on this page" is what
  // fixing the first one alone produces, and it is the shape this defect has
  // survived twice: the second agreement is further from the number and reads
  // as belonging to a different clause.
  const withheld = page.total - page.works.length;
  return el("p", {
    class: "note",
    text: `Showing ${number(page.works.length)} of ${number(page.total)}; ${number(withheld)} more ${agree(withheld, "is", "are")} held and ${agree(withheld, "is", "are")} not on this page.`,
  });
}

/* Which kind of nothing an unresolved work came back with, in words a curator
 * acts on. The enum values are diagnostic labels; only one of them ("not held")
 * suggests the work may not exist, and a screen showing the raw value leaves
 * that distinction to be guessed.
 *
 * Every member of UnresolvedReason must appear here — a test reads this map and
 * the enum and fails when they disagree, so a sixth reason arrives as a failure
 * rather than as a raw token on a card. */
export const REASON_SENTENCES = {
  not_held: "No wired collection holds it — this is the one reason that suggests the work may not exist.",
  identity_refused: "Something was found under this title, but its artist did not match, so it was refused.",
  size_unknown: "A scan was found, but nothing said how large it is, so it could not be judged.",
  below_floor: "Every scan found is below the quality minimum, so none was chosen without you.",
  all_rejected: "You have turned down everything that was found for it.",
};

const REASON_WORDS = {
  // Not "not held", which elsewhere means the library does not hold a work
  // (the owner's ruling). This reason is about the museums.
  not_held: "in no collection",
  identity_refused: "wrong artist",
  size_unknown: "size unknown",
  below_floor: "too small",
  all_rejected: "all turned down",
};

export function reasonBadge(work) {
  if (!work.unresolved_reason) return null;
  const value = work.unresolved_reason;
  return el("span", { class: "badge badge-unknown", title: REASON_SENTENCES[value] || "" }, [
    el("span", { class: "glyph", text: GLYPHS.problem, "aria-hidden": true }),
    el("span", { text: REASON_WORDS[value] || value }),
  ]);
}

const RESOLUTION_GLYPHS = { resolved: GLYPHS.good, unresolved: GLYPHS.problem, pending: GLYPHS.waiting };

/* What `resolution_status` says, in the tense it actually holds.
 *
 * **The column describes the RUN's outcome, not the card's current state**, and
 * these words now say so. That is the answer to "does this badge describe the run
 * or the card", and it is written here rather than only in a decision record
 * because the words are the whole of the fix.
 *
 * They used to read "has an image" — present tense, a claim about the work right
 * now — beside a card that could also read "You have turned down everything that
 * was found for it." Each true, together contradictory: only a resolution
 * *attempt* recomputes this column, so turning down the last surviving instance
 * leaves it reading `resolved` until the next re-search.
 *
 * The rejection model is deliberate and settled — `discovery.reject_image` does
 * not rewrite `resolution_status`, and `_accept` asks the images rather than this
 * column for exactly that reason. So the column was right and the wording was
 * wrong, and rewording is what makes the two parts of that card consistent.
 *
 * **Chosen over deriving the badge from surviving instances**, which was the
 * other real option. That would have made the badge mean *the card's* state on
 * the review grid while the run table — whose rows carry no instance data — went
 * on meaning the run's, so one badge would have said two things on two screens.
 * These words mean the same on the grid, in the run table, and beside the raw
 * `resolution_status` an agent reads over MCP. */
const RESOLUTION_WORDS = {
  resolved: "the Get found an image",
  unresolved: "the Get found none",
  pending: "not looked up",
};

export function resolutionBadge(work) {
  const status = work.resolution_status;
  return el("span", { class: `badge badge-${status}` }, [
    el("span", { class: "glyph", text: RESOLUTION_GLYPHS[status] || GLYPHS.unknown, "aria-hidden": true }),
    el("span", { text: RESOLUTION_WORDS[status] || status }),
  ]);
}
