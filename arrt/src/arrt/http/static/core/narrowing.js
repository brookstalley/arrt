/* What a set of works is narrowed to, and the panel and the words that say so.
 *
 * **The address is the only place a narrowing is kept**, so a reload, a shared
 * link and Back all land on it. `narrowingIn(params)` reads it, in the shape
 * `core/api.js` asks the server for works in; every control here writes it and
 * nothing else.
 *
 * `narrowGroups(page, narrowing)` is what can be chosen: the theme, the clean-up
 * facets and the vocabulary, each choice with the count it would select, as the
 * server worked it out for exactly this set. **A choice never leads to nothing**:
 * one that would is disabled rather than left out, because a vocabulary that
 * shrinks as it is used reads as works lost.
 *
 * `narrowedBy(narrowing, theme)` is what is on, one removable word each.
 *
 * `narrowPanel(groups, options)` is where the choices stand: beside the works on a
 * desk, over them from the foot of the window on a phone, and shut until it is
 * asked for. */

import { counted, number } from "./counting.js";
import { el, fill } from "./render.js";
import { goWithParams, link } from "./router.js";
import { state } from "./state.js";

/* The typed vocabulary a work is filed under, in the words a label uses and the
 * server's order (`VocabularyKind`, which `Affinity.kind` shares): one set of terms for
 * what a work *is*, what the curator likes, and what discovery weights. A unit test reads
 * this against the enum, so a seventh kind arrives as a failing test and not as
 * `date_range` on a museum label. */
export const FACET_KIND_WORDS = {
  artist: "Artist",
  movement: "Movement",
  era: "Era",
  subject: "Subject",
  medium: "Medium",
  palette: "Palette",
};

/* Whether a work's picture is large enough, in the words its badge uses
 * (`core/badges.js`), and `unknown` for a work with no master yet. */
const FITS = {
  meets_minimum: "Meets minimum",
  below_minimum: "Below minimum",
  unknown: "No size known",
};

/* How long since a wall showed a work. One at a time, since each counts what the
 * next does and more. */
const SHOWN = {
  never: "Never shown",
  month: "Not in the last month",
  quarter: "Not in 3 months",
  year: "Not in a year",
};

/* Several values of one kind travel in the address separated by this. **Each is
 * escaped before they are joined**, so the separator is the only bare pipe the
 * string can hold: a value may contain a comma, or a pipe. */
const SEPARATOR = "|";

/* A piece that will not decode is used as it stands: a hand-cut address is wrong
 * in a way that can be seen, rather than an error (`core/route.js`). */
function decoded(piece) {
  try {
    return decodeURIComponent(piece);
  } catch (failure) {
    if (!(failure instanceof URIError)) throw failure;
    return piece;
  }
}

const splitValues = (raw) => (raw || "").split(SEPARATOR).filter(Boolean).map(decoded);
const joinValues = (values) => values.map((value) => encodeURIComponent(value)).join(SEPARATOR);

/* `{ query, chosen, theme, notOnWall, shown }`: the words searched for, the values
 * chosen by kind, one theme's id, and the two clean-up choices. */
export function narrowingIn(params) {
  const chosen = {};
  for (const kind of [...Object.keys(FACET_KIND_WORDS), "fit"]) chosen[kind] = splitValues(params[kind]);
  return {
    query: (params.q || "").trim(),
    chosen,
    theme: params.theme || null,
    notOnWall: params.wall === "none",
    shown: Object.hasOwn(SHOWN, params.shown) ? params.shown : null,
  };
}

/* Every key a narrowing is kept under, cleared. */
const EVERYTHING = Object.fromEntries(["q", "theme", "wall", "shown", "fit", ...Object.keys(FACET_KIND_WORDS)].map((key) => [key, ""]));

/* Turn one value on or off. Read from the address as it is when pressed and not as
 * it was when drawn: two choices made before the first has answered are both kept. */
function toggle(kind, value) {
  const held = splitValues(state.params[kind]);
  goWithParams({ [kind]: joinValues(held.includes(value) ? held.filter((one) => one !== value) : [...held, value]) });
}

/* -- what is on --------------------------------------------------------------- */

/* `[{ words, off }]`: each thing narrowing the works, and what takes it off.
 * `theme` is the theme's own `{ name }`, which the address has only the id of. */
function whatIsOn({ query, chosen, notOnWall, shown }, theme) {
  return [
    query && { words: `“${query}”`, off: () => goWithParams({ q: "" }) },
    theme && { words: theme.name, off: () => goWithParams({ theme: "" }) },
    ...Object.keys(FACET_KIND_WORDS).flatMap((kind) => chosen[kind].map((value) => ({ words: value, off: () => toggle(kind, value) }))),
    ...chosen.fit.map((value) => ({ words: `Size: ${(FITS[value] || value).toLowerCase()}`, off: () => toggle("fit", value) })),
    notOnWall && { words: "Not on any wall", off: () => goWithParams({ wall: "" }) },
    shown && { words: SHOWN[shown], off: () => goWithParams({ shown: "" }) },
  ].filter(Boolean);
}

/* Whether anything is on. */
export function isNarrowed(narrowing, theme = null) {
  return whatIsOn(narrowing, theme).length > 0;
}

/* Everything that is on, in one line, for what the whole set is called. */
export function narrowedWords(narrowing, theme = null) {
  return whatIsOn(narrowing, theme)
    .map((one) => one.words)
    .join(", ");
}

/* What the keyboard is on when the word it pressed has gone: the word that took its
 * place, and *Narrow* itself after the last (`core/router.js` finds it by this). */
const placed = (at) => `narrowed:${at}`;

/* The words that are on, each a button that takes itself off, and the way to every
 * work. `everything: false` leaves that out, for a page that offers it elsewhere. */
export function narrowedBy(narrowing, theme = null, { everything = true } = {}) {
  const on = whatIsOn(narrowing, theme);
  if (!on.length) return null;
  return el("div", { class: "narrowed-by", role: "group", "aria-label": "Narrowed to" }, [
    ...on.map(({ words, off }, at) =>
      el("button", { class: "narrowed-word", type: "button", "aria-label": `Stop narrowing to ${words}`, "data-focus-key": placed(at), text: words, onclick: off }),
    ),
    everything ? everythingLink({ class: "link" }) : null,
  ]);
}

/* The way to every work, seen the way these are. */
export function everythingLink(attrs) {
  const params = Object.fromEntries(Object.entries({ ...state.params, ...EVERYTHING }).filter(([, value]) => value));
  return link({ view: state.view, params }, { ...attrs, text: "Show everything" });
}

/* -- what can be chosen --------------------------------------------------------- */

/* One choice. The count is in its own words and not beside them: a disabled button
 * is passed over by the keyboard, and the count is the difference between a filter
 * and a guess. */
function choice(option, words, key, choose) {
  return el("button", {
    class: "facet-option",
    type: "button",
    "aria-pressed": option.selected ? "true" : "false",
    disabled: option.disabled,
    text: `${words} (${number(option.count)})`,
    "data-focus-key": key,
    onclick: choose,
  });
}

function group(heading, choices, note = null) {
  return el("div", { class: "rail" }, [
    el("h2", { text: heading }),
    el("ul", { class: "rail-options" }, choices.map((button) => el("li", {}, [button]))),
    note ? el("p", { class: "rail-note", text: note }) : null,
  ]);
}

/* A group whose every choice counts nothing in the whole collection is a heading
 * over dead buttons, and is left out. Only while nothing is narrowed: under a
 * theme or a search, nothing means none of these, and it stays. */
const offersNothing = (options, narrowed) => !narrowed && options.every((option) => !option.count && !option.selected);

function themeGroup(themes, narrowed) {
  if (!themes.length || offersNothing(themes, narrowed)) return null;
  return group(
    "Theme",
    themes.map((theme) => {
      // One theme at a time: another replaces it, and the same one again clears it.
      const button = choice(theme, theme.name, `theme:${theme.theme_id}`, () => goWithParams({ theme: theme.selected ? "" : theme.theme_id }));
      button.dataset.theme = theme.theme_id;
      button.dataset.count = String(theme.count);
      return button;
    }),
  );
}

/* Drawn once it can narrow: works of two sizes, or one chosen. */
function fitGroup(fits) {
  if (fits.filter((option) => option.count > 0).length < 2 && !fits.some((option) => option.selected)) return null;
  return group("Size", fits.map((option) => choice(option, FITS[option.value] || option.value, `facet:fit:${option.value}`, () => toggle("fit", option.value))));
}

/* Drawn once some work hangs somewhere: before that every work is on no wall. */
function wallGroup(option, total, narrowed) {
  if (!option || (option.count >= total && !option.selected) || offersNothing([option], narrowed)) return null;
  return group("Walls", [choice(option, "Not on any wall", "wall:none", () => goWithParams({ wall: option.selected ? "" : "none" }))]);
}

/* Drawn once some wall has shown a work: before that each would select them all. */
function shownGroup(options, total, narrowed) {
  if (!options.some((option) => option.count < total || option.selected) || offersNothing(options, narrowed)) return null;
  return group(
    "Last shown",
    options.map((option) =>
      choice(option, SHOWN[option.value] || option.value, `shown:${option.value}`, () => goWithParams({ shown: option.selected ? "" : option.value })),
    ),
  );
}

function facetGroup(kind, facet, narrowed) {
  if (!facet || !facet.options.length || offersNothing(facet.options, narrowed)) return null;
  return group(
    FACET_KIND_WORDS[kind],
    facet.options.map((option) => choice(option, option.value, `facet:${kind}:${option.value}`, () => toggle(kind, option.value))),
    // How much the server left out, so a long list does not seem to end where it stops.
    facet.truncated
      ? `Showing ${number(facet.options.length)} of ${number(facet.total_values)}. Search for a value the list does not reach.`
      : null,
  );
}

/* The groups for one answer from the server (`GET /api/works`), or none. */
export function narrowGroups(page, narrowing) {
  const narrowed = isNarrowed(narrowing, page.themes.find((theme) => theme.selected));
  return [
    themeGroup(page.themes, narrowed),
    fitGroup(page.fits || []),
    wallGroup(page.not_on_wall, page.total, narrowed),
    shownGroup(page.shown || [], page.total, narrowed),
    ...Object.keys(FACET_KIND_WORDS).map((kind) => facetGroup(kind, page.facets.find((facet) => facet.kind === kind), narrowed)),
  ].filter(Boolean);
}

/* A theme's count after works on the page joined it: every other choice selects
 * those works, so it moves by exactly how many went. */
export function moveThemeCount(theme, by) {
  const button = document.querySelector(`.facet-option[data-theme="${CSS.escape(theme.theme_id)}"]`);
  if (!button || !by) return;
  const count = Number(button.dataset.count) + by;
  button.dataset.count = String(count);
  button.textContent = `${theme.name} (${number(count)})`;
  button.disabled = count === 0 && button.getAttribute("aria-pressed") !== "true";
}

/* -- where they stand ------------------------------------------------------------ */

/* Where the page is one column (`styles/collection.css`). */
const PHONE = "(max-width: 52rem)";

/* The panel and the button that opens it: `{ button, node, open(), refill(groups) }`.
 *
 * `total` is how many works there are now, which a phone says on the way out of it;
 * `on` how many things are narrowing them; `skipTo()` the element the keyboard goes
 * to past the choices; `onToggle(open)` is told each time it opens or shuts.
 *
 * **On a desk it is not modal**: the works stay beside it and change as choices are
 * made. On a phone there is no beside, so it is a sheet over them, a native
 * `<dialog>` for the reasons `core/confirm.js` gives. */
export function narrowPanel(groups, { total, on, skipTo, onToggle }) {
  const aside = el("aside", { class: "rails", id: "narrow-panel", "aria-label": "Narrow" });
  const button = el("button", {
    class: "action quiet narrow-toggle",
    type: "button",
    text: "Narrow",
    "aria-expanded": "false",
    "aria-controls": "narrow-panel",
    "data-focus-key": placed(on),
  });
  const node = el("div", { class: "narrow", hidden: true }, [aside]);
  let sheet = null;

  /* The way past the choices for a keyboard: there may be eighty before the first
   * work. It leaves the address alone, which the router would read as a page. */
  const skip = el("a", {
    class: "skip-filters",
    href: "#collection-works",
    text: "Skip to the works",
    onclick: (event) => {
      event.preventDefault();
      const target = skipTo();
      target.setAttribute("tabindex", "-1");
      target.focus();
    },
  });

  function refill(now) {
    fill(
      aside,
      ...(now.length
        ? [skip, ...now]
        : [el("p", { class: "rail-note", text: "Nothing to narrow by yet. Themes, artists and subjects appear here as your works gain them." })]),
    );
  }

  function shut() {
    if (node.hidden) return;
    if (sheet) sheet.close();
    sheet = null;
    fill(node, aside);
    node.hidden = true;
    button.setAttribute("aria-expanded", "false");
    onToggle(false);
    button.focus();
  }

  function open() {
    node.hidden = false;
    button.setAttribute("aria-expanded", "true");
    if (window.matchMedia(PHONE).matches) {
      const done = el("button", { class: "action", type: "button", text: `Show ${counted(total, "work")}`, onclick: shut });
      sheet = el("dialog", { class: "narrow-sheet", "aria-label": "Narrow" }, [aside, el("div", { class: "narrow-done" }, [done])]);
      // Escape, and a press on the page above the sheet.
      sheet.addEventListener("cancel", (event) => {
        event.preventDefault();
        shut();
      });
      sheet.addEventListener("click", (event) => {
        if (event.target === sheet) shut();
      });
      fill(node, sheet);
      sheet.showModal();
    }
    onToggle(true);
  }

  button.addEventListener("click", () => {
    if (!node.hidden) {
      shut();
      return;
    }
    open();
    const first = node.querySelector(".facet-option:enabled");
    if (first) first.focus();
  });
  node.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !sheet) shut();
  });
  refill(groups);
  return { button, node, open, refill };
}
