/* Navigation: which screen is showing, which frame and page are lit, and where back goes.
 *
 * **Pages in sections, and everything else contextual.**
 * `information-architecture.md` § Direction is the norm this implements: the
 * rooms for looking at art are the masthead's (`core/masthead.js`), and the
 * machinery is laid out like the *arr apps behind Manage (`core/sidebar.js`).
 * This module says which a screen is in and lights both.
 *
 * The route table itself lives in `app.js`, which is the only module that knows
 * every screen. This file holds the mechanism and no policy: it is handed the
 * table at boot and reads it thereafter. That is what lets a screen module be
 * added by editing two files — its own, and the table — with nothing sideways
 * between screens (`architecture.md` § Components & Responsibilities).
 *
 * A table entry is one of two shapes:
 *
 *   { render, section: "<key>", page: "<label>", detail? }  a listed page in that section
 *   { render, opensFrom: "<view>", detail? }                contextual; that is where it returns by default
 *
 * `detail` means the screen addresses one thing and carries its id in the
 * fragment. Held as data rather than as a chain of comparisons about which
 * screen is which: the dispatch, the fragment and the highlight all read it, and
 * three hand-written conditions are three chances for them to disagree.
 *
 * **`detail` has three values, not two, and the third is easy to miss from
 * here.** `true` means the id is required — the screen is not entered without
 * one. `OPTIONAL_ID`, exported by `core/route.js`, means the screen is an index
 * *and* an addressable detail: `#theme` and `#theme/<id>` are both it. Nothing
 * in this file distinguishes them, because everything here asks only whether
 * `detail` is truthy — which is what let the third mode arrive with no change to
 * this module, and is also why its shape list would otherwise go on describing
 * two. A new index-and-detail screen written from the list above with
 * `detail: true` gets its index address falling through to the product's home,
 * three files from the entry that caused it. `core/route.js` holds the grammar
 * and the reasoning.
 *
 * **`steps: "<param>"` is a listed page that goes from one thing to another**, and
 * names the parameter saying which. Going to another is an arrival, as opening
 * another work is: it starts at its top, and Back returns to the place and the link
 * it was left by. Any other change of parameters repaints the page a person is on.
 * It is not a `detail`, whose id would make the page contextual and take away its
 * section's line of pages.
 */

import { letGoOfGone } from "./following.js";
import { state } from "./state.js";
import { lightMasthead, paintMasthead } from "./masthead.js";
import { remember } from "./met.js";
import { plainPress } from "./pressing.js";
import { el, fill, guard, keyed, render, whenDrawn } from "./render.js";
import { forgetHeight, leaving as placeLeft, leftAlone, letGo, putBack } from "./returning.js";
import { formatRoute, parseRoute, resolveAlias } from "./route.js";
import { installDrawer, lightSidebar, paintSidebar } from "./sidebar.js";

let table = {};
let home = null;
// The sections of the front of the house, by key (`install`).
let front = new Set();
// The section whose pages are of what this household has, and of nothing else.
let theirs = null;
let announce = () => {};
let closeDrawer = () => {};

/* Which listed page a screen belongs to, for the highlight and for back.
 *
 * **A contextual screen returns to the page it was opened from, not to a fixed
 * parent.** That is the requirement — a Work opened from Review returns to
 * Review's page, the same Work opened from Works returns to Works — and
 * `params.from` is how it survives being bookmarked, reloaded
 * and sent to somebody else. A fixed parent is what this replaced: the old table
 * hard-coded `work → works` and `run → discovery`, so every route out of a
 * detail screen led to the same place however you had arrived.
 *
 * `opensFrom` is the fallback for a deep link that carries no opener, which is
 * every link an agent or a bookmark produces. It is a default, not a parent.
 *
 * **A listed page showing one of its things is contextual too.** `#theme` is
 * the Themes page; `#theme/<id>` is one theme, reached from a wall as often as
 * from the index, and it returns to whichever it was opened from. Its default
 * is its own index. */
export function pageFor(view = state.view, params = state.params, detailId = state.detailId) {
  const entry = table[view];
  if (!entry) return null;
  if (entry.page && !detailId) return view;
  const from = params && params.from;
  if (from && table[from] && table[from].page) return from;
  // Opened from a screen that is itself a place to return to: what is lit is
  // whatever that screen belongs to.
  const opener = returnTarget(from);
  if (opener) return pageFor(opener.view, {}, opener.id);
  return entry.page ? view : entry.opensFrom || null;
}

/* The page to light, and whether the screen is shown at the front of the house.
 *
 * A screen is shown in the frame of the page it belongs to (`pageFor`), with one
 * exception: a screen whose own place is at the front (a Work, an artist, a
 * topic, the search) stays there wherever it was opened from. A work reached
 * from a finished Get is a work to look at, not a part of the machinery; its way
 * back still names the Get. The other way round is not an exception: a Get
 * opened from Ask, or a Review from New arrivals, is a step in what the curator
 * was doing there, and moving them behind Manage for it would lose their place.
 *
 * **Some things are at the front and in none of its places**, and the bar marks
 * none. A search is of everything there is (`everywhere`), from wherever it was
 * made. A work or an artist addressed by its Wikidata item is not the household's,
 * so it is not in their collection however it was reached; met in Today or in
 * Discover, it is there. */
function placed() {
  const page = pageFor();
  const own = defaultReturn(state.view);
  const atFront = (view) => Boolean(table[view]) && front.has(table[view].section);
  const at = !atFront(page) && atFront(own) ? own : page;
  const nowhere = table[state.view].everywhere || (ITEM.test(state.detailId || "") && Boolean(table[at]) && table[at].section === theirs);
  return { page: nowhere ? null : at, front: nowhere || atFront(at) };
}

/* A Wikidata item's number, which addresses a thing this household does not have. */
const ITEM = /^Q[1-9]\d*$/;

/* A screen about one thing that a curator can be returned to, named in `?from=`
 * with its id.
 *
 * `information-architecture.md` § Direction: a back link "returns to the page it
 * was opened from". A listed page is returned to by its name alone; a screen
 * about one thing needs the thing too, so `from` carries `view/id` — a work
 * opened from Dalí's page returns to Dalí, not to the Artists index. Only a
 * screen whose table entry declares `returnLabel` is one, and only for the
 * screens its `returnFor` names, because Review also opens Run, and Run has its
 * own way back.
 *
 * **Search results are about a query rather than an id**, and declare
 * `returnParam`: the query rides in `from` where an id would, and goes back
 * into that parameter on the way back, so the results return as they were. */
function returnTarget(from) {
  if (!from || !from.includes("/")) return null;
  const slash = from.indexOf("/");
  // An opener written under an old name still returns where it says.
  const view = resolveAlias(from.slice(0, slash));
  const id = from.slice(slash + 1);
  return table[view] && table[view].returnLabel && id ? { view, id } : null;
}

/* What the screen showing would be recorded as, if it opened another: its id,
 * or for search results its query. */
function openerId(view, detailId, params) {
  const entry = table[view];
  if (!entry) return null;
  if (entry.returnParam) return (params && params[entry.returnParam]) || null;
  return detailId || null;
}

/* The address of an opener, from what `returnTarget` read. Its parameters are
 * given rather than inherited: a way back is not an opening, and inheriting
 * would record the page being left as the opener of the page it returns to. */
function openerAddress(opener) {
  const entry = table[opener.view];
  return { view: opener.view, id: entry.returnParam ? null : opener.id, params: entry.returnParam ? { [entry.returnParam]: opener.id } : {} };
}

/* The names screens have given themselves this visit, by the `from` they would
 * be recorded as, so a way back can say "← Salvador Dalí" rather than
 * "← Artist". `setTitle` writes it, since a screen names itself there once it
 * knows what it shows. A page reached from a bookmark has no such name yet, and
 * says what kind of thing it returns to instead: the address still knows where. */
const names = new Map();

/* Where a screen returns to when nothing says otherwise. */
function defaultReturn(view) {
  const entry = table[view];
  return entry.page ? view : entry.opensFrom;
}

/* The way back out of a contextual screen, named for where it goes.
 *
 * Named rather than a bare "Back" for the reason every wall control is named:
 * a control whose target the reader has to infer is one they can only check by
 * pressing it.
 *
 * **A listed page has no way back, because it is not inside anything** — its
 * way out is the masthead or the sidebar. The exception is a page showing one of
 * its things, `#theme/<id>`, whose way back is its own index.
 *
 * **A breadcrumb link, never a button** (`design-direction.md` § How a page
 * reads; ruling 1 of 2026-10-27): `back-link`, small and muted above the
 * page's name, not the act's bordered shape. */
export function backLink() {
  const from = state.params && state.params.from;
  const opener = returnTarget(from);
  if (opener) return returning(openerAddress(opener), `← ${names.get(`${opener.view}/${opener.id}`) || table[opener.view].returnLabel}`);
  const page = pageFor();
  if (!page) return null;
  if (page === state.view && !state.detailId) return null;
  return returning({ view: page, id: null }, `← ${table[page].page}`);
}

/* A way back that is the browser's Back when that is where it goes.
 *
 * When the entry before this one is the screen the link names, the click goes
 * back to it — the same list, with its filters and its sort, scrolled where it
 * was and with the card that was opened in focus (`rememberPlace`). A new entry
 * at the same address would start at the top. Otherwise — a bookmark, a link
 * from somewhere else — it is the plain link to the screen. Captured so it is
 * decided before `link`'s own click handler, which then stands aside. */
function returning(target, text) {
  const { view, id = null, params = null } = target;
  const node = link(target, { class: "back-link", text });
  node.addEventListener(
    "click",
    (event) => {
      if (!plainPress(event)) return;
      const came = window.history.state && window.history.state.came;
      if (!came) return;
      const before = parseRoute(came, table, { fallback: home });
      if (before.view !== view || (before.id || null) !== (id || null)) return;
      // Search results are told apart by their query, which is where they keep it.
      const key = table[view] && table[view].returnParam;
      if (key && (before.params[key] || null) !== (params[key] || null)) return;
      event.preventDefault();
      window.history.back();
    },
    { capture: true },
  );
  return node;
}

/* The back link in the breadcrumb paragraph above the page's name, or nothing
 * when the screen is a listed page with nowhere to go back to. A screen sets
 * this first, before its `h1`, rather than wrapping `backLink` itself. */
export function backRow() {
  const back = backLink();
  return back ? el("p", { class: "breadcrumb" }, [back]) : null;
}

/* The state a navigation carries over when the caller did not say.
 *
 * Opening a contextual screen records the page it was opened from, and that is
 * the whole of the return path. Arriving at a page carries nothing over: a
 * search made in Works is not a search Ask is running, and inheriting it
 * would put a filter on a screen that never offered one.
 *
 * **Omitted when it is the screen's own default**, which is the ordinary case:
 * a Work opened from Works, a Run opened from Queue. A parameter that
 * says what its absence already says is noise in a URL a curator copies, and it
 * changes nothing — `pageFor` resolves a missing `from` to exactly the
 * default this would have written. The parameter appears when it carries
 * information: this Work was opened from somewhere else. */
function inherited(view, detailId) {
  const entry = table[view];
  if (!entry || (entry.page && !detailId)) return {};
  const here = table[state.view];
  const hereId = openerId(state.view, state.detailId, state.params);
  if (here && here.returnLabel && hereId && (here.returnFor || []).includes(view)) {
    return { from: `${state.view}/${hereId}` };
  }
  const from = pageFor();
  return from && from !== defaultReturn(view) ? { from } : {};
}

/* What a contextual screen opened with parameters of its own must still carry:
 * its opener. `go` with parameters uses exactly those, so a caller that has a
 * query to pass and a return path to keep merges this in. */
export function openedFrom(view, detailId = null) {
  return inherited(view, detailId);
}

/* The address `go` would write for this navigation, for a link to carry. */
export function hrefFor(view, detailId = null, params = null) {
  const entry = table[view];
  const next = params === null ? inherited(view, detailId) : params;
  return formatRoute(view, entry && entry.detail ? detailId : null, next);
}

/* A navigation, as `information-architecture.md` § Direction requires one:
 * an `<a href="#…">`, so it opens in a new tab, copies as an address, previews
 * in the status bar and is announced as a link.
 *
 * `target` is `{ view, id, params }`, read as `go` reads its arguments: a
 * missing `params` inherits the opener, as every `go` without them does.
 *
 * **A plain click still goes through `go`.** Following a link to the address
 * already showing fires no `hashchange`, and the click is also where the place
 * being left is remembered, with the link itself as the thing Back refocuses —
 * a pointer press does not focus a link in every browser, so the active
 * element cannot be trusted to name it. A click with a modifier, or any other
 * button, is the browser's: a new tab or window, or a download.
 *
 * `known`, where a target has one, answers what is shown here of the thing it opens, as
 * the click is made: its page opens on that while it asks for the rest (`core/met.js`). */
export function link(target, attrs = {}, children = []) {
  const { view, id = null, params = null, known = null } = target;
  return el(
    "a",
    {
      href: hrefFor(view, id, params),
      ...attrs,
      onclick: (event) => {
        if (event.defaultPrevented || !plainPress(event)) return;
        event.preventDefault();
        if (known) remember(id, known());
        navigate(view, id, params, event.currentTarget);
      },
    },
    children,
  );
}

/* Remember, on the history entry being left, where its page was scrolled and
 * which link left it (`core/returning.js`) — so Back can put the curator where they
 * were, on the card they opened, rather than at the top of a list sixty-eight Tabs
 * from it.
 *
 * Kept in `history.state` because that is the entry's own: it survives Back and
 * Forward and goes when the entry does, which a table keyed by address would
 * not — two entries can share an address and mean two different scrolls. */
function rememberPlace(opener) {
  window.history.replaceState({ ...(window.history.state || {}), ...placeLeft(opener) }, "");
}

/* The address this client is navigating away from, until the new entry has
 * arrived and been told it (`came`, which `returning` reads). */
let leaving = null;

export function go(view, detailId = null, params = null) {
  navigate(view, detailId, params, null);
}

function navigate(view, detailId, params, opener) {
  const entry = table[view];
  const next = params === null ? inherited(view, detailId) : params;
  rememberPlace(opener);
  const from = formatRoute(state.view, state.detailId, state.params);
  state.view = view;
  state.detailId = detailId;
  state.params = next;
  // Leaving a view invalidates any refresh it had scheduled, so a run page left
  // open does not keep repainting behind whatever replaced it — and discards
  // what was painted, since the DOM that record describes is about to go.
  //
  // The `nav` bump here is load-bearing only on the path that does NOT change
  // the hash — navigating to the screen already displayed, which is what
  // clicking the current page does. Every other path writes the fragment
  // and re-enters through `readHash`, which bumps it again. Written down because
  // a mutation sweep survives its removal: the cross-screen case is covered, and
  // this is the narrow one that is not, so the next reader should not take the
  // survivor for proof that the line does nothing.
  state.nav += 1;
  state.poll += 1;
  state.painted = null;
  const hash = formatRoute(view, entry && entry.detail ? detailId : null, next);
  if (window.location.hash !== hash) {
    leaving = from;
    window.location.hash = hash;
    return; // hashchange re-enters here
  }
  // The screen already showing, asked for again: a fresh arrival, at the top.
  shown = null;
  refresh(true);
}

/* Replace the screen being drawn with another, in place: the address is
 * rewritten rather than added to, so Back skips the one that only forwarded.
 *
 * For a page that learns, once it has asked, that it is the wrong page: a work
 * reached by its Wikidata id that the library holds belongs on the library's own
 * Work page. `go` would leave the forwarding address in the history, and Back
 * would land on it and be sent forward again. The opener (`?from=`) is kept, so
 * the page that replaces it returns where this one would have. */
export function redirect(view, detailId) {
  const entry = table[view];
  window.history.replaceState(null, "", formatRoute(view, entry && entry.detail ? detailId : null, state.params));
  readHash();
  return refresh(true);
}

/* Change some of the addressable state of the screen that is showing.
 *
 * `go(state.view, state.detailId, { ...state.params, ...changes })`, named
 * because the Works toolbar has four callers of it — View, Sort, Filter, and
 * the note that brings hidden filters back. An empty value removes a key, as
 * `formatRoute` omits it. The top-bar search still writes its own, because the
 * rule about which state survives a search belongs beside it. */
export function goWithParams(changes) {
  go(state.view, state.detailId, { ...state.params, ...changes });
}

/* What the last paint showed, as `view/id`, so a refresh can tell arriving at
 * a screen from repainting the one already there. */
let shown = null;

function showing() {
  const { steps } = table[state.view];
  return `${state.view}/${state.detailId || (steps && state.params[steps]) || ""}`;
}

/* Say in the address what a page has settled on showing, once it knows: where a
 * page that starts somewhere began. The entry is rewritten, not added to, and
 * nothing is repainted, so a reload and Back both return to what was seen. */
export function settleOn(changes) {
  state.params = { ...state.params, ...changes };
  window.history.replaceState(window.history.state, "", formatRoute(state.view, state.detailId, state.params));
  shown = showing();
}

/* The thing this page is about has another address now, and the page goes on being the page:
 * a work kept here is the library's own from this moment. The entry is rewritten, and
 * nothing is counted as a navigation, so the page's own paint can go on from what is
 * drawn: no scroll, no focus moved, no wait. `redirect` is for a page that turns out to
 * be the wrong one. */
export function becomes(view, detailId) {
  state.view = view;
  state.detailId = detailId;
  state.arriving = false;
  window.history.replaceState(window.history.state, "", formatRoute(view, detailId, state.params));
  shown = showing();
  // A work just kept is in the collection from now on, and the bar says so.
  lightPlace();
}

/* The product's name, after the page's in every title, as the *arr apps write
 * theirs: the page is what a tab strip, a bookmark and a history list need to
 * tell apart, and every one of them used to read "Arrt". */
const PRODUCT = "Arrt";

function titled(name) {
  return `${name} - ${PRODUCT}`;
}

/* A screen's title before it knows what it is showing: its page's label, or
 * the `title` a contextual route declares. */
function routeTitle(entry) {
  return entry.title || entry.page;
}

/* Name the page after the thing a detail screen shows, once it knows it — the
 * work's title, the artist's name. `generation` is the paint's own, as
 * `render` takes it, so a paint that lost its view cannot retitle the one that
 * replaced it. */
export function setTitle(generation, name) {
  if (generation !== state.nav || !name) return;
  document.title = titled(name);
  const id = openerId(state.view, state.detailId, state.params);
  if (id) names.set(`${state.view}/${id}`, name);
}

/* Mark where the page showing is, in the bar and the sidebar. Answers whether the frame changed. */
function lightPlace() {
  const place = placed();
  lightSidebar(place.page);
  return lightMasthead({ ...place, index: place.page === state.view && !state.detailId });
}

export function refresh(moveFocus = false, { arrival = null } = {}) {
  const entry = table[state.view];
  const reframed = lightPlace();
  // The masthead's status indicator and search box, repainted on every
  // navigation. Registered by `app.js` rather than imported, because the
  // indicator navigates and the router would then import the thing that imports
  // it. It is called before the screen's own paint so the chrome is never a
  // navigation behind what it sits above.
  announce();
  // Captured here, before the view starts, so it is the navigation that
  // commissioned this paint rather than whatever is current when it finishes.
  const generation = state.nav;
  const here = showing();
  const arrived = here !== shown;
  shown = here;
  if (arrived) document.title = titled(routeTitle(entry));
  // The page being left stays until the new one is drawn, but not in the other
  // frame: a wall of pictures would sit beside the sidebar for as long as Status
  // took to read. Not on the first paint, whose placeholder says it is loading.
  if (reframed && arrived && moveFocus) fill(document.getElementById("view"));
  const restoring = moveFocus && arrival && typeof arrival.scrollY === "number";
  state.arriving = arrived;
  // A new screen starts at its top. Without this the page kept the scroll of
  // the one it replaced, so a work opened from low on a list opened at its
  // sources table. As it is drawn and not before: the page being left stays on
  // the screen until then, and would be seen to jump to its own top first. A
  // change of state on the same screen — a sort, a filter — keeps the curator
  // where they were, as any act on a page does. Back is to where they were.
  const from = document.activeElement;
  let back = null;
  const begin = () => {
    if (restoring) {
      back = putBack(arrival, from);
      return;
    }
    forgetHeight();
    if (arrived) window.scrollTo(0, 0);
  };
  if (moveFocus) letGo();
  whenDrawn(moveFocus ? begin : null);
  // A change of state on the same screen — a facet, a theme in the rail —
  // repaints the control that made it, and focus would fall to the view's top,
  // a Tab sequence away from where the curator was. The control's key is what
  // finds it again in the new paint.
  const keep = moveFocus && !arrived ? focusKey(document.activeElement) : null;
  const paint = entry.detail ? () => entry.render(state.detailId, generation) : () => entry.render(generation);
  const done = guard(async () => {
    try {
      await paint();
    } catch (failure) {
      // An address that names nothing is a page of its own, not a fault, and
      // the curator is owed what was asked for and a way on rather than the
      // previous page under the new title or a load that never ends. The
      // server refuses a read of one thing that is not there with 404 (a
      // thing named that is absent; an older server answered 400, and one
      // that still does is read the same way), as the Artist and Topic
      // screens read it; a fault is a 5xx and stays the banner's.
      if ((failure.status === 400 || failure.status === 404) && state.detailId && entry.thing) {
        render(generation, ...notFound());
        return;
      }
      // Any other failure on arrival still leaves nothing of the page being
      // left: the banner says what went wrong, and the view says only that this
      // page could not be shown, which is not the page's own empty state. A
      // failed repaint of the page already showing keeps it.
      if (arrived) render(generation, backRow(), el("p", { class: "muted not-shown", text: "This page could not be shown. The message above says why." }));
      throw failure;
    }
  });
  state.painting = done;
  // The page before this one is off the screen by now, and what was drawing a Keep on it.
  done.then(letGoOfGone);
  if (moveFocus) {
    // Navigating replaces the whole view, which destroys the control that was
    // focused — leaving focus on <body>, so the next Tab starts from the top of
    // the page. Sending it to the new view is what makes the surface navigable
    // by keyboard at all. Not done on first paint: stealing focus from a
    // freshly loaded page is its own bug.
    //
    // `preventScroll`, because focusing a view taller than the window scrolls
    // it, and where the page sits is decided above, not by the focus.
    done.then(() => {
      if (generation !== state.nav) return;
      // A page that changes in place (Wander, Works) may have drawn nothing anew.
      if (whenDrawn(null)) begin();
      const kept = keep && keyed(keep);
      if (kept) {
        kept.focus({ preventScroll: true });
        return;
      }
      // A page asked for one of its things by address (a wall, a client) has
      // marked it, and the reader came for that rather than the page's top.
      const asked = arrived && !restoring ? document.querySelector("#view [data-arrive]") : null;
      if (asked) {
        // `data-arrive="top"` is what a page is about, seen with the page at its top:
        // it takes the focus, and scrolling to it would hide what is over it.
        if (asked.dataset.arrive !== "top") asked.scrollIntoView({ block: "start" });
        asked.focus({ preventScroll: true });
        return;
      }
      if (back && back.drawn()) return;
      if (leftAlone(from)) document.getElementById("view").focus({ preventScroll: true });
    });
  } else {
    // A fresh load of such an address scrolls to the thing asked for, and
    // leaves the focus where a freshly loaded page has it.
    done.then(() => {
      const asked = generation === state.nav ? document.querySelector("#view [data-arrive]") : null;
      if (asked && asked.dataset.arrive !== "top") asked.scrollIntoView({ block: "start" });
    });
  }
  // Come to, once the keyboard is where arriving puts it: what the page draws again by
  // itself from here on, as a poll does, leaves the keyboard where it finds it (`render`).
  done.then(() => {
    if (generation === state.nav) state.arriving = false;
  });
  return done;
}

/* The page for an address whose thing is not there: what was asked for, why
 * it may be missing, then the index that lists what is. One shape for every
 * screen about one thing, marked `not-found` so a test can find it whatever its
 * words. A screen that knows more about why (a topic's address has a grammar)
 * passes its own words. */
export function notFound(lead = null, why = null) {
  const entry = table[state.view];
  const index = defaultReturn(state.view);
  return [
    backRow(),
    el("div", { class: "not-found" }, [
      el("h1", { text: lead || `That ${entry.thing} is not here` }),
      el("p", { class: "note", text: why || "Nothing here has this address. It was most likely removed." }),
      el("div", { class: "row" }, [link({ view: index }, { class: "action", text: table[index].page })]),
    ]),
  ];
}

/* The key of a control that keeps the keyboard across a repaint of its own screen
 * (`keyed`, `core/render.js`), if it has one. */
function focusKey(node) {
  const view = document.getElementById("view");
  if (!node || !view || !view.contains(node)) return null;
  return node.dataset ? node.dataset.focusKey || null : null;
}

export function readHash() {
  const route = parseRoute(window.location.hash, table, { path: window.location.pathname, fallback: home });
  state.view = route.view;
  state.detailId = route.id;
  state.params = route.params;
  // An address that meant something else — `#works`, `#manifest` — is rewritten
  // to what it resolved to, so the URL a curator copies from the bar is the one
  // this surface would produce. `replaceState` rather than assigning the hash:
  // assigning would fire `hashchange` and re-enter here, and it would put the
  // old spelling in the history so Back landed on it and bounced forward again.
  // Only when there is a fragment to correct — a path deep link has no hash and
  // acquiring one is not a correction.
  if (window.location.hash) {
    const canonical = formatRoute(route.view, route.id, route.params);
    if (window.location.hash !== canonical) window.history.replaceState(window.history.state, "", canonical);
  }
  // A fragment change is a navigation like any other, and the screen being left
  // may have had a refresh scheduled over a page it is about to lose.
  state.nav += 1;
  state.poll += 1;
  state.painted = null;
}

/* The skip link moves focus past the masthead and the sidebar, and leaves the
 * address alone.
 *
 * Every `#…` is an address to this router, so a plain `href="#view"` would be a
 * link to a page called "view" — which does not exist, and falls back to the
 * home page. The link keeps its `href` for anything that reads it, and the
 * click does the skip instead. */
function installSkipLink() {
  document.querySelector(".skip-link").addEventListener("click", (event) => {
    event.preventDefault();
    document.getElementById("view").focus();
  });
}

/* The product's name in the masthead goes home, as it does in every *arr app.
 *
 * Its address is the home page's, read from the table rather than written in
 * the page, so the two cannot disagree. A plain click goes through `go`, as the
 * masthead's other links do: pressed on the home page itself it fires no
 * `hashchange`, and it must still return the page to its unfiltered state. It
 * closes the drawer for the same reason a sidebar pick does. A click with a
 * modifier is the browser's, a new tab. */
function installBrand() {
  const brand = document.getElementById("brand");
  brand.href = hrefFor(home, null, {});
  brand.addEventListener("click", (event) => {
    if (event.defaultPrevented || !plainPress(event)) return;
    event.preventDefault();
    closeDrawer();
    go(home);
  });
}

/* `sections` is every section, in order, those of the front of the house marked
 * `front`; `manage` the page the masthead's Manage link opens.
 *
 * **The home page is the first listed page in the table**, and is the one
 * place it is decided: an address that names nothing lands there. */
export function install(routes, { sections, manage, onNavigate } = {}) {
  table = routes;
  home = Object.keys(table).find((view) => table[view].page);
  front = new Set(sections.filter((section) => section.front).map((section) => section.key));
  theirs = (sections.find((section) => section.theirs) || {}).key || null;
  if (onNavigate) announce = onNavigate;
  const pick = (view) => {
    closeDrawer();
    go(view);
  };
  paintMasthead(table, sections, { pick, manage });
  paintSidebar(table, sections.filter((section) => !section.front), pick);
  closeDrawer = installDrawer();
  installSkipLink();
  installBrand();
  // The scroll a history entry is returned to is this client's to decide
  // (`core/returning.js`): the browser's own restoration runs before the screen has
  // repainted, against a page that is not yet the one it remembers.
  window.history.scrollRestoration = "manual";
  window.addEventListener("hashchange", () => {
    // A new entry this client made records the address it came from, which is
    // how a way back knows the entry behind it is where it leads.
    if (leaving !== null && !window.history.state) window.history.replaceState({ came: leaving }, "");
    leaving = null;
    readHash();
    // The entry arrived at: one this client left, by Back or Forward, carries
    // where it was; a new one carries nothing and starts at the top.
    refresh(true, { arrival: window.history.state });
  });
  readHash();
  refresh();
}
