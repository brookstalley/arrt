/* Works: everything in the collection, seen one of five ways.
 *
 * Each view answers a question a person has of their own collection, and each is an
 * address (`?view=`), so Back, a reload and a shared link land on it:
 *
 *   - **Hung**, the one it opens on: what do I have? Pictures at their own shapes in
 *     full rows (`core/hang.js`).
 *   - **True scale**: how big are they? One long wall, a person in front of it
 *     (`core/scale.js`).
 *   - **By year**: when is it from? Decades, and what is missing between them
 *     (`core/years.js`).
 *   - **By colour**: the same works by the colour of the picture, the page changing
 *     colour with them (`core/colours.js`).
 *   - **List**: a table, for putting things in order.
 *
 * What narrows them is `core/narrowing.js`, behind one button; what is on is said in
 * words that take themselves off. *Select* (`core/selecting.js`) is the one selection
 * model every list has, and works in every view but True scale, where a work may be a
 * few pixels wide and the wall draws only what is near.
 *
 * **Hung, By year and List page from the server as they are read**, so the first
 * pictures come in one answer however many there are. True scale and By colour cannot
 * begin until they have every work, to know the largest and the reddest, so they ask
 * for all of them at once (`gather`). */

import { attempt } from "../core/acting.js";
import { api, fetchFilterCounts, fetchWorksFrom, fetchWorksPage, worksFilterBody } from "../core/api.js";
import { fitBadge, shortfallNote, statusBadge, workName } from "../core/badges.js";
import { byColour } from "../core/colours.js";
import { counted, number } from "../core/counting.js";
import { hang, hangLess, hangMore, hangNow } from "../core/hang.js";
import { look } from "../core/looking.js";
import { everythingLink, isNarrowed, moveThemeCount, narrowedBy, narrowedWords, narrowGroups, narrowingIn, narrowPanel } from "../core/narrowing.js";
import { copiesOf } from "../core/picture.js";
import { el, emptyState, fill, guard, render } from "../core/render.js";
import { room } from "../core/room.js";
import { go, goWithParams, link } from "../core/router.js";
import { wallAtScale } from "../core/scale.js";
import { clearSearchLink } from "../core/search.js";
import { selectionMode } from "../core/selecting.js";
import { state } from "../core/state.js";
import { menuButton, toolbar } from "../core/toolbar.js";
import { chronological, nothingBetween, stretchOf } from "../core/years.js";

/* -- the ways of seeing them ---------------------------------------------------- */

/* `sort` is the order a view is always in, `whole` whether it needs every work before
 * it can draw any, `selects` whether works can be ticked in it. */
const VIEWS = [
  { key: "hung", label: "Hung", selects: true },
  { key: "scale", label: "True scale", whole: true },
  { key: "years", label: "By year", sort: "year", selects: true },
  { key: "colours", label: "By colour", sort: "title", whole: true, selects: true },
  { key: "list", label: "List", selects: true },
];

/* The views on offer: all of them, and only the ones a work can be ticked in while works
 * are being chosen for somewhere. */
const offered = (params) => VIEWS.filter((view) => view.selects || !(params[HANG_ON] || params[ADD_TO]));

/* The view the address names, or Hung. An older address calls the list a density. */
function viewOf(params) {
  const key = params.view || (params.density === "table" ? "list" : "hung");
  return offered(params).find((view) => view.key === key) || VIEWS[0];
}

/* The same works another way: the narrowing and the order stay. */
function viewLinks(current) {
  const { view: _view, density: _density, filters: _filters, ...kept } = state.params;
  return el(
    "nav",
    { class: "views", "aria-label": "Ways to see your works" },
    offered(state.params).map((view) =>
      link(
        { view: "collection", params: view === VIEWS[0] ? kept : { ...kept, view: view.key } },
        { class: "view-link", "aria-current": view === current ? "true" : null, "data-focus-key": `view:${view.key}`, text: view.label },
      ),
    ),
  );
}

/* The orders Hung and List can be in (`WorkOrder` on the server). Title is the one an
 * address without an order means. */
const SORTS = [
  { value: "title", label: "Title" },
  { value: "artist", label: "Artist" },
  { value: "year", label: "Year" },
  { value: "newest", label: "Recently added" },
  { value: "size", label: "Largest" },
  { value: "unseen", label: "Longest unseen" },
];

/* The order in the address if this page offers it: one it does not, from another
 * version or typed, is the usual order rather than an error in place of the page. */
const sortIn = (params) => (SORTS.some((sort) => sort.value === params.sort) ? params.sort : null);

/* -- choosing works for one wall, or for one theme ----------------------------------- */

/* *Choose works* on a wall's card (`screens/walls.js`) opens this page as
 * `#collection?hang_on=<wall id>`: selecting, for that wall, until the works are hung
 * there or the page is left.
 *
 * **The state is the address and nothing else.** It is on the page exactly while the
 * page says so: a reload or Back shows it again, note and all, and any other way off
 * the address drops it. A flag kept in a module would outlive the page that said it,
 * and hang a later selection on a wall nobody named. */
const HANG_ON = "hang_on";

/* *Add works* on a theme's page opens this one as `#collection?add_to=<theme id>`, the
 * same way: selecting, that theme the first *Add to theme…* offers. */
const ADD_TO = "add_to";

/* `{ wall }` when the wall is there, `{ gone: true }` when the address names one that
 * is not, `{}` without one. */
async function chosenFor() {
  const wallId = state.params[HANG_ON];
  if (!wallId) return {};
  const wall = (await api("/api/walls")).walls.find((each) => each.wall_id === wallId);
  return wall ? { wall: { wall_id: wall.wall_id, name: wall.name } } : { gone: true };
}

/* It takes the keyboard as the page arrives (`data-arrive`, `core/router.js`), so a
 * screen reader says which wall this is for as the selecting starts. */
function forWallNote(wall) {
  return el("p", { class: "note hang-for-wall", tabindex: "-1", "data-arrive": true }, [
    el("span", { text: `Choosing works to hang on ${wall.name}. Tick them and press Hang; until then ${wall.name} stays as it is. ` }),
    leaveFor(wall),
  ]);
}

function forThemeNote(theme) {
  return el("p", { class: "note add-to-theme-note", tabindex: "-1", "data-arrive": true }, [
    el("span", { text: `Choosing works for ${theme.name}. Tick them and press Add to theme. ` }),
    link({ view: "theme", id: theme.theme_id }, { class: "action quiet", text: `Back to ${theme.name}` }),
  ]);
}

/* The way out, which changes nothing. When Walls is the entry behind this one it is the
 * browser's Back, so Walls returns as it was left; otherwise it opens Walls at the wall. */
function leaveFor(wall) {
  const node = link({ view: "walls", params: { wall: wall.wall_id } }, { class: "action quiet hang-for-wall-leave", text: `Leave ${wall.name} as it is` });
  node.addEventListener(
    "click",
    (event) => {
      if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      const came = window.history.state && window.history.state.came;
      if (!came || !(came === "#walls" || came.startsWith("#walls?"))) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      window.history.back();
    },
    { capture: true },
  );
  return node;
}

function wallGoneNote() {
  return el("p", {
    class: "note hang-for-wall-gone",
    text: "The wall this address was choosing works for is not recorded — it may have been deleted — so Hang asks which wall.",
  });
}

/* -- the page's head ------------------------------------------------------------------ */

function head(view, count) {
  return el("div", { class: "page-head" }, [
    el("h1", { text: "Works" }),
    count ? el("p", { class: "page-facts", text: count }) : null,
    viewLinks(view),
  ]);
}

/* "40 works by 31 artists", and once something narrows them how many are left. The
 * artists are counted over everything and not over what is left, so they are only said
 * of everything. "By" is not true of a collection with works nobody is recorded as
 * having made, where every artist's count is here to be added up. */
function howMany(total, page, narrowed) {
  const works = counted(total, "work");
  const artists = page.facets.find((facet) => facet.kind === "artist");
  if (narrowed || !artists || !artists.total_values || total !== page.total) return works;
  const known = artists.options.reduce((sum, option) => sum + option.count, 0);
  const joined = artists.truncated || known >= total ? " by " : ", ";
  return `${works}${joined}${counted(artists.total_values, "artist")}`;
}

/* -- nothing to show ---------------------------------------------------------------------- */

/* Three different facts with three different next moves: nothing here at all, nothing by
 * one artist, and nothing that is everything asked for. */
function nothingShown(narrowing, theme) {
  if (!isNarrowed(narrowing, theme)) {
    return emptyState("Nothing here yet.", "Whatever you get hangs here. Ask for something you would like to look at, or see what Discover has found.", [
      link({ view: "ask" }, { class: "action", text: "Go to Ask" }),
      link({ view: "discover" }, { class: "action quiet", text: "Open Discover" }),
    ]);
  }
  const { query, chosen, notOnWall, shown } = narrowing;
  const [artist, ...others] = Object.values(chosen).flat();
  if (chosen.artist.length && !others.length && !query && !theme && !notOnWall && !shown) {
    return emptyState(`Nothing by ${artist} yet.`, "Your collection has none of their work so far.", [
      link({ view: "ask" }, { class: "action", text: "Ask for some" }),
      everythingLink({ class: "action quiet" }),
    ]);
  }
  return emptyState("Nothing you have matches.", "Take something off above, or see everything.", [
    everythingLink({ class: "action" }),
    query ? clearSearchLink("Clear only the search") : null,
  ]);
}

/* Said where the works are, so it is seen with the narrowing shut. */
function staleThemeNote() {
  return el("p", {
    class: "note stale-theme-note",
    text: "The theme this address names is not in the Library — it may have been deleted — so it is not narrowing these works.",
  });
}

/* -- each view's works on the page ----------------------------------------------------------

   One shape for all of them, so paging, selecting and leaving are written once:
   `node`, `add(works)`, `less(ids)` for works that left, `mark(work)` for one whose
   standing changed. Every work's element carries `data-artwork`. */

/* What is laid over a work's picture: its tick, seen while selecting, and the badge of
 * one kept off every wall, which without it looks like any other. */
function marker(selection) {
  const marks = new Map();
  const draw = (work) => {
    const status = statusBadge(work);
    return [selection ? selection.heldBox(work, { className: "tile-select" }) : null, status ? el("span", { class: "tile-status" }, [status]) : null];
  };
  return {
    act(work) {
      const node = el("div", { class: "tile-marks" }, draw(work));
      marks.set(work.artwork_id, node);
      return node;
    },
    mark(work) {
      const node = marks.get(work.artwork_id);
      if (node) fill(node, ...draw(work));
    },
  };
}

/* How tall the rows of the wall a person opens the page on are, in rem. */
const GENEROUS = 24;

function hungView({ act, mark }) {
  const node = hang([], { act, height: GENEROUS, name: "Works" });
  return { node, mark, add: (works) => hangMore(node, works), less: (ids) => hangLess(node, ids) };
}

/* Sections, each a heading over a hang, that grow at the end as works arrive and go when
 * they are empty. `settled()` is told whenever which sections there are has changed. */
function sectioned(node, { act, mark, draw, settled }) {
  let sections = [];
  return {
    node,
    mark,
    add(groups) {
      for (const group of groups) {
        const last = sections.at(-1);
        if (last && last.group.words === group.words) {
          hangMore(last.wall, group.works);
          continue;
        }
        const wall = hang(group.works, { act, name: group.words });
        const section = { group, wall, node: draw(group, wall) };
        sections.push(section);
        node.append(section.node);
      }
      settled(sections);
    },
    less(ids) {
      for (const { wall } of sections) hangLess(wall, ids);
      const emptied = sections.filter(({ wall }) => !wall.querySelector("li"));
      for (const section of emptied) section.node.remove();
      sections = sections.filter((section) => !emptied.includes(section));
      settled(sections);
    },
  };
}

/* `loose` is the works with no year, which the server puts after all the others and
 * whose dates may still name a century. A work is hung once the server's own order has
 * reached the stretch it is in, so no stretch is ever added to above the last. */
function yearsView(marks, loose) {
  const node = el("div", { class: "years" });
  const reaches = new Map();
  const view = sectioned(node, {
    ...marks,
    draw: ({ words }, wall) => el("section", { class: "stretch" }, [el("h2", { text: words }), wall]),
    // Between two that are there, never before the first or after the last: nobody is
    // missing a collection's future. And not of years a work begun before them runs into.
    settled(sections) {
      for (const line of node.querySelectorAll(".years-nothing")) line.remove();
      let until = null;
      for (const { group, wall, node: section } of sections) {
        const missing = nothingBetween(until, group);
        if (missing) section.before(el("p", { class: "years-nothing", text: missing }));
        for (const item of wall.querySelectorAll("[data-artwork]")) until = Math.max(until ?? -Infinity, reaches.get(item.dataset.artwork));
      }
    },
  });
  let waiting = loose;
  return {
    ...view,
    add(works, { last }) {
      if (!works.length && !last) return;
      const year = last ? null : works.at(-1).year;
      const reached = year === null ? Number.MAX_VALUE : stretchOf({ year }).at;
      const groups = [];
      const later = [];
      for (const work of chronological([...works, ...waiting])) {
        const stretch = stretchOf(work);
        if (stretch.at > reached) {
          later.push(work);
          continue;
        }
        reaches.set(work.artwork_id, stretch.until);
        if (!groups.length || groups.at(-1).words !== stretch.words) groups.push({ ...stretch, works: [] });
        groups.at(-1).works.push(work);
      }
      waiting = later;
      view.add(groups);
    },
    less(ids) {
      waiting = waiting.filter((work) => !ids.includes(work.artwork_id));
      view.less(ids);
    },
  };
}

/* Each colour is a room, and each room's ground begins as the last one's, so the page
 * goes from red to black as it is walked down. */
function coloursView(marks) {
  const node = el("div", { class: "colours" });
  const view = sectioned(node, {
    ...marks,
    draw: ({ words, ground }, wall) => room(ground, [el("h2", { text: words }), wall], { class: "colour" }),
    settled(sections) {
      sections.forEach((section, at) => {
        section.node.style.setProperty("--before", at ? sections[at - 1].node.style.getPropertyValue("--ground") : "var(--surface-0)");
      });
    },
  });
  return { ...view, add: (works) => view.add(byColour(works)) };
}

function artistName(work) {
  if (!work.artist) return "Artist unrecorded";
  return link({ view: "artist", id: work.artist.artist_id }, { class: "link", text: work.artist.name });
}

/* What stands between a work and a wall: kept off them all, or a picture too small, or
 * of nobody knows what size. Said in the list alone, where works are put in order. */
function standingOf(work) {
  const said = [statusBadge(work), fitBadge(work)].filter(Boolean);
  return said.length ? said : ["—"];
}

function listView(selection) {
  const row = (work) =>
    el("tr", { "data-artwork": work.artwork_id }, [
      selection ? el("td", { class: "row-select" }, [selection.heldBox(work, { className: "tile-select" })]) : null,
      el("td", {}, [link({ view: "work", id: work.artwork_id }, { class: "row-title", text: work.title, "aria-label": workName(work) })]),
      el("td", {}, [artistName(work)]),
      el("td", { text: work.date_created || "—" }),
      el("td", { text: work.medium || "—" }),
      el("td", {}, standingOf(work)),
    ]);
  const body = el("tbody");
  const table = el("table", { class: "work-table" }, [
    el("caption", { class: "visually-hidden", text: "Works, one row each." }),
    el("thead", {}, [
      el("tr", {}, [
        selection ? el("th", { scope: "col", class: "row-select" }, [el("span", { class: "visually-hidden", text: "Select" })]) : null,
        ...["Title", "Artist", "Date", "Medium", "Status"].map((name) => el("th", { scope: "col", text: name })),
      ]),
    ]),
    body,
  ]);
  const rowOf = (id) => body.querySelector(`[data-artwork="${CSS.escape(id)}"]`);
  return {
    node: el("div", { class: "table-scroll" }, [table]),
    add: (works) => body.append(...works.map(row)),
    less: (ids) => ids.forEach((id) => rowOf(id)?.remove()),
    mark: (work) => rowOf(work.artwork_id)?.replaceWith(row(work)),
  };
}

const DRAWN = {
  hung: (selection) => hungView(marker(selection)),
  years: (selection, loose) => yearsView(marker(selection), loose),
  colours: (selection) => coloursView(marker(selection)),
  list: listView,
};

/* Where in the window the work being opened is, for Back (`returnTo`). */
function rememberOpening(node) {
  node.addEventListener(
    "click",
    (event) => {
      const link = event.target.closest("[data-artwork] a[href]");
      if (link) remember({ above: link.getBoundingClientRect().top });
    },
    { capture: true },
  );
}

/* While selecting, a press on a picture ticks it, since the picture is what is being
 * chosen. A link reached and pressed from the keyboard still opens the work, which is
 * what a screen reader has said it does; the tick is the next stop. */
function pressTicks(node, selection) {
  node.addEventListener(
    "click",
    (event) => {
      const opener = event.target.closest("a.hang-link");
      if (!opener || !selection.selecting() || !event.detail || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      event.stopPropagation();
      opener.closest("[data-artwork]").querySelector(".tile-select").click();
    },
    { capture: true },
  );
}

/* -- reading them --------------------------------------------------------------------------- */

/* How many works to ask for at once where a great many are wanted. The server refuses
 * more than its own cap, which is its to lower, so a refusal is asked again without. */
const MANY_AT_ONCE = 100;

async function inBulk(narrowing, read) {
  try {
    return await read({ ...narrowing, limit: MANY_AT_ONCE });
  } catch (failure) {
    if (failure.status !== 400) throw failure;
    return read(narrowing);
  }
}

/* Every work a narrowing matches, in the shape of one page. */
const gather = (narrowing, sort) =>
  inBulk(narrowing, async (options) => {
    const { query, chosen } = narrowing;
    const first = await fetchWorksPage(query, chosen, sort, options);
    if (!first.truncated || !first.works.length) return first;
    const rest = await fetchWorksFrom(query, chosen, sort, options, first.works.length, first.total, first.limit);
    return { ...first, works: [...first.works, ...rest.works] };
  });

/* The works with no year that come after `page`: the last of all by year, so read from
 * the end back until one that has a year. */
const yearless = (narrowing, page) =>
  inBulk(narrowing, async (options) => {
    const found = [];
    let end = page.total;
    while (end > page.works.length) {
      const from = Math.max(page.works.length, end - (options.limit || page.limit));
      const body = await fetchWorksPage(narrowing.query, narrowing.chosen, "year", options, from);
      const none = body.works.slice(0, end - from).filter((work) => work.year === null);
      found.unshift(...none);
      if (none.length < end - from) break;
      end = from;
    }
    return found;
  });

/* How many works were on the page when this entry in the history was left, for Back.
 * On the entry itself, beside the scroll and the link the router keeps there. */
const entry = () => window.history.state || {};
const remember = (what) => window.history.replaceState({ ...entry(), ...what }, "");

/* How far below the window the end of the works may be when more are asked for, in
 * pixels: about a screen, so they are up before anybody reaches the end of these. */
const NEAR_THE_END = 800;

/* -- the page ----------------------------------------------------------------------------------- */

export async function viewCollection(generation) {
  // One change of this page to another keeps the works up until the new ones are here; on
  // arrival its name is there at once and only the works are waited for.
  const standing = document.querySelector("#view > .collection");
  if (!standing) {
    render(generation, head(viewOf(state.params)), el("p", { class: "muted", text: "Loading your works…" }));
    await draw(generation, null);
    return;
  }
  standing.setAttribute("aria-busy", "true");
  try {
    await draw(generation, standing);
  } catch (failure) {
    standing.removeAttribute("aria-busy");
    // What went wrong is said at the top of the page, which a sheet over it would hide.
    const sheet = standing.querySelector("dialog[open]");
    if (sheet) sheet.dispatchEvent(new Event("cancel", { cancelable: true }));
    throw failure;
  }
}

async function draw(generation, standing) {
  const view = viewOf(state.params);
  const asked = narrowingIn(state.params);

  const forWall = await chosenFor();
  const sort = view.sort || sortIn(state.params);
  const ask = (narrowing) => (view.whole ? gather(narrowing, sort) : fetchWorksPage(narrowing.query, narrowing.chosen, sort, narrowing));

  // A bookmark can outlive the theme it names, which the server rightly refuses to
  // answer for. The page is then what the rest of the address asks for, and says so;
  // but only where dropping the theme is what makes the server answer.
  let narrowing = asked;
  let page;
  try {
    page = await ask(narrowing);
  } catch (failure) {
    if (!asked.theme || (failure.status !== 400 && failure.status !== 404)) throw failure;
    narrowing = { ...asked, theme: null };
    page = await ask(narrowing);
  }
  const { query, chosen } = narrowing;

  // Back to a page several answers long: as many works as it had, so the one that was
  // opened is there to be scrolled to.
  let ended = view.whole || !page.truncated || !page.works.length;
  if (!ended && entry().loaded > page.works.length) {
    const rest = await fetchWorksFrom(query, chosen, sort, narrowing, page.works.length, entry().loaded, page.limit);
    page.works.push(...rest.works);
    ended = rest.exhausted;
  }
  const loose = view.key === "years" && !ended ? await yearless(narrowing, page) : [];
  if (generation !== state.nav) return;

  const theme = page.themes.find((option) => option.selected) || null;
  const narrowed = isNarrowed(narrowing, theme);
  const works = [...page.works];
  let total = page.total;
  const forTheme = page.themes.find((option) => option.theme_id === state.params[ADD_TO]) || null;

  /* -- what the page is made of ------------------------------------------------------ */

  const facts = howMany(total, page, narrowed);
  const top = head(view, works.length ? facts : null);
  const layout = el("div", { class: "collection", "data-view": view.key });
  const main = el("div", { class: "collection-main" });
  const on = narrowedBy(narrowing, theme, { everything: works.length > 0 });
  const panel = narrowPanel(narrowGroups(page, narrowing), {
    total,
    on: on ? on.querySelectorAll(".narrowed-word").length : 0,
    skipTo: () => main.querySelector(".hang ul, .work-table, .scale ul") || main,
    onToggle(open) {
      layout.classList.toggle("narrowing", open);
      if (generation === state.nav) remember({ narrowing: open });
    },
  });
  const notes = [
    forWall.wall ? forWallNote(forWall.wall) : forWall.gone ? wallGoneNote() : forTheme ? forThemeNote(forTheme) : null,
    narrowing === asked ? null : staleThemeNote(),
  ];

  /* Put it all up. The panel is left as it was on the page this replaces, and as it was
   * left on an entry gone back to. */
  function show(...parts) {
    const before = document.querySelector("#view > .collection.narrowing .rails");
    const open = before || (!standing && entry().narrowing);
    const scrolled = before && (before.closest("dialog") || before).scrollTop;
    fill(main, ...notes, ...parts);
    fill(layout, panel.node, main);
    render(generation, top, layout);
    if (!open) return;
    panel.open();
    const rails = layout.querySelector(".rails");
    (rails.closest("dialog") || rails).scrollTop = scrolled || 0;
  }

  if (!works.length) {
    // With nothing here at all there is nothing to narrow or arrange.
    const controls = narrowed ? toolbar({ filters: panel.button }) : null;
    show(controls, on, nothingShown(narrowing, theme));
    return;
  }

  /* -- selecting ------------------------------------------------------------------------- */

  const shownWorks = new Map([...works, ...loose].map((work) => [work.artwork_id, work]));
  const selection = !view.selects
    ? null
    : selectionMode({
        held: {
          // The first is the one *Add to theme…* opens on.
          themes: [...page.themes].sort((a, b) => (b === forTheme) - (a === forTheme)).map(({ theme_id, name }) => ({ theme_id, name })),
          shownTheme: theme,
          hang: true,
          hangOn: forWall.wall || null,
          // Back to Walls, at the wall, which now shows what was hung: a new entry rather
          // than Back, since the wall's card takes the keyboard.
          onHung: () => go("walls", null, { wall: forWall.wall.wall_id }),
          filter: worksFilterBody(query, chosen, sort, narrowing),
          total,
          onAdded: moveThemeCount,
          onArchived(ids) {
            for (const id of ids) {
              const work = shownWorks.get(id);
              if (work) drawn.mark(Object.assign(work, { status: "archived" }));
            }
          },
          onRemoved: () => {},
          afterRemoval: leave,
        },
        onToggle(selecting) {
          layout.classList.toggle("selecting", selecting);
          // *Stop selecting* while choosing for a wall or a theme ends the choosing too: the
          // note would go on naming one no selection is for.
          if (!selecting && (forWall.wall || forTheme)) goWithParams({ [HANG_ON]: "", [ADD_TO]: "" });
        },
      });

  // -- the works ----------------------------------------------------------------------------

  const wall = view.key === "scale" ? wallAtScale(works, { onAlong: (along) => generation === state.nav && remember({ along }) }) : null;
  const drawn = wall || DRAWN[view.key](selection, loose);
  // By colour has them all and draws them as they are reached; the rest draw what came.
  const inOrder = view.key === "colours" ? byColour(works).flatMap((group) => group.works) : works;
  const AT_ONCE = 60;
  let up = 0;
  if (view.key === "colours") up = Math.max(AT_ONCE, entry().loaded || 0);
  if (!wall) drawn.add(up ? inOrder.slice(0, up) : inOrder, { last: ended });
  if (selection) pressTicks(drawn.node, selection);
  if (!wall) rememberOpening(drawn.node);

  /* -- the rest of them -------------------------------------------------------------------- */

  const drawnCount = () => drawn.node.querySelectorAll("[data-artwork]").length;
  const waitingToDraw = () => view.key === "colours" && up < inOrder.length;
  const more = el("div", { class: "show-more-row" });
  const showing = el("p", { class: "muted show-more-count" });
  const showMore = el("button", { class: "action quiet show-more", type: "button", text: "Show more" });
  let taken = works.length;
  let gone = 0;
  let watcher = null;
  let inflight = null;

  function settleMore() {
    if (generation === state.nav && !wall) remember({ loaded: drawnCount() });
    if (!ended || waitingToDraw()) {
      showing.textContent = `Showing ${number(drawnCount())} of ${number(total)}.`;
      if (!more.contains(showMore)) fill(more, showing, showMore);
      return;
    }
    if (watcher) watcher.disconnect();
    // The server stopped short of its own total: said, since a list that ends early reads
    // as a collection that holds no more.
    fill(more, !wall && drawnCount() < total ? shortfallNote({ works: { length: drawnCount() }, total }) : null);
  }

  async function fetchMore() {
    const body = await fetchWorksPage(query, chosen, sort, narrowing, taken - gone);
    if (generation !== state.nav) return;
    taken += body.works.length;
    // By year has had the ones with no year since the start, and they are all that is left.
    ended = !body.truncated || !body.works.length || taken >= page.total - loose.length;
    // The server's order can shift under a page's edge when a work joins or leaves it.
    const fresh = body.works.filter((work) => !shownWorks.has(work.artwork_id));
    for (const work of fresh) shownWorks.set(work.artwork_id, work);
    works.push(...fresh);
    drawn.add(fresh, { last: ended });
  }

  /* One at a time: *Show more* pressed while the scroll has asked waits for that. */
  function loadPage() {
    if (inflight) return inflight;
    if (generation !== state.nav) return Promise.resolve();
    if (waitingToDraw()) {
      drawn.add(inOrder.slice(up, up + AT_ONCE));
      up += AT_ONCE;
      settleMore();
      return Promise.resolve();
    }
    if (ended) return Promise.resolve();
    inflight = fetchMore().finally(() => {
      inflight = null;
    });
    return inflight.then(settleMore);
  }

  /* An answer short enough to leave the end in view does not move it out and back, so the
   * observer would not say so again. */
  async function loadAsScrolled() {
    await loadPage();
    if (!more.contains(showMore) || !more.isConnected || generation !== state.nav) return;
    if (more.getBoundingClientRect().top < window.innerHeight + NEAR_THE_END) await loadAsScrolled();
  }

  // From *Show more* the keyboard goes to the first work that came, counting from when the
  // button was reached: reaching it scrolls it into view, which asks for works of its own,
  // and those land above a button the keyboard already stands on.
  let reachedAt = null;
  showMore.addEventListener("focus", () => (reachedAt = drawnCount()));
  showMore.addEventListener("blur", () => (reachedAt = null));
  showMore.addEventListener("click", () =>
    attempt(showMore, "show more works", async () => {
      const before = reachedAt ?? drawnCount();
      await loadPage();
      const arrived = drawn.node.querySelectorAll("[data-artwork]")[before];
      if (arrived) arrived.querySelector("a[href]").focus();
    }),
  );

  /* -- works leaving the theme they are shown in ---------------------------------------------- */

  async function leave({ removed, complete }) {
    gone += removed.length;
    total -= removed.length;
    drawn.less(removed);
    for (const id of removed) shownWorks.delete(id);
    for (const list of [works, inOrder]) {
      const kept = list.filter((work) => shownWorks.has(work.artwork_id));
      list.splice(0, list.length, ...kept);
    }
    up = Math.min(up, inOrder.length);
    top.querySelector(".page-facts").textContent = howMany(total, page, narrowed);
    if (!drawnCount() && total <= 0) {
      drawn.node.replaceWith(nothingShown(narrowing, theme));
      more.remove();
    } else settleMore();
    if (!removed.length) return;
    // Every other count beside them fell too, and a value only they had now leads nowhere.
    const recount = async () => panel.refill(narrowGroups(await fetchFilterCounts(query, chosen, narrowing), narrowing));
    if (complete) await guard(recount);
    else {
      // The removal was refused part-way, and that refusal is what has to be read: the
      // banner stays quiet about the counts, and the console has them.
      await recount().catch((failure) => console.warn("The choices could not be recounted after the refused removal:", failure));
    }
  }

  /* -- walking through them --------------------------------------------------------------------- */

  const walk = el("button", { class: "action quiet walk-through", type: "button", text: "Walk through" });
  walk.addEventListener("click", () =>
    attempt(walk, "open your works one after another", async () => {
      const every = wall ? wall.works : ended ? inOrder : (await gather(narrowing, sort)).works;
      if (generation !== state.nav) return;
      look((view.key === "years" ? chronological(every) : every).filter(copiesOf), 0, { title: narrowed ? narrowedWords(narrowing, theme) : "Your works", trigger: walk });
    }),
  );

  /* -- on the page -------------------------------------------------------------------------------- */

  const controls = toolbar({
    actions: [works.some(copiesOf) ? walk : null, ...(wall ? wall.moves : [])],
    sort: view.sort || wall ? null : menuButton({ label: "Sort", options: SORTS, current: sortIn(state.params) || "title", onChoose: (value) => goWithParams({ sort: value === "title" ? "" : value }) }),
    filters: panel.button,
    selection,
  });
  settleMore();
  show(controls, on, drawn.node, more);
  if (wall) wall.hang(entry().along || 0);
  else for (const one of main.querySelectorAll(".hang")) hangNow(one);
  if (!standing) returnTo(drawn.node);
  if (selection && (forWall.wall || forTheme)) selection.start();
  if (standing) {
    say(facts);
    backToTheTop(controls);
  }

  if (more.contains(showMore)) {
    watcher = new IntersectionObserver(
      (entries) => {
        if (generation !== state.nav || !more.isConnected) watcher.disconnect();
        else if (entries.some((one) => one.isIntersecting)) guard(loadAsScrolled);
      },
      { rootMargin: `0px 0px ${NEAR_THE_END}px 0px` },
    );
    watcher.observe(more);
  }

  /* Other works in the same place: how many, for somebody who cannot see them change. */
  function say(words) {
    const said = el("p", { class: "visually-hidden", "aria-live": "polite" });
    main.append(said);
    // A region has to be on the page before its words are for them to be read out.
    setTimeout(() => (said.textContent = words), 100);
  }
}

/* Back to the work that was opened, where it was in the window. The router scrolls to
 * where the page was, which is close: a page of hundreds is only as tall as the browser
 * guesses until the works near the window have been drawn, and drawing them moves it. So
 * it is held there until it has stopped moving, or the reader has moved. */
const STILL_FOR = 6;
const AT_MOST = 90;

function returnTo(node) {
  const { opened, above } = entry();
  if (!opened || above === undefined) return;
  const moved = new AbortController();
  for (const kind of ["wheel", "touchstart", "pointerdown", "keydown"]) {
    window.addEventListener(kind, () => moved.abort(), { capture: true, passive: true, signal: moved.signal });
  }
  let still = 0;
  let frames = 0;
  const hold = () => {
    const link = document.activeElement;
    if (moved.signal.aborted || !node.contains(link)) return moved.abort();
    const off = link.getBoundingClientRect().top - above;
    still = Math.abs(off) < 1 ? still + 1 : 0;
    if (!still) window.scrollBy(0, off);
    frames += 1;
    if (still >= STILL_FOR || frames >= AT_MOST) return moved.abort();
    requestAnimationFrame(hold);
  };
  // Once the router has done its part.
  setTimeout(hold);
}

/* A choice made part-way down is answered from the top of what it chose. */
function backToTheTop(controls) {
  const above = controls.getBoundingClientRect().top;
  if (above < 0) window.scrollBy(0, above);
}
