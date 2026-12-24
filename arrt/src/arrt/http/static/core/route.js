/* Reading and writing the address bar — the only client module with no DOM in it.
 *
 * Held apart from `router.js` deliberately. Everything else about navigation
 * touches `window`, `document` or the route table's render functions, and none
 * of that can be exercised without a browser; the *parsing* is a pure function
 * over two strings, and it is the part that grew a grammar. So it
 * lives where `node` can import it and a unit test can drive it directly —
 * `arrt/tests/unit/test_route_parsing.py` does exactly that.
 *
 * The grammar, which is the whole of this file's contract:
 *
 *     #<view>[/<id>][?<key>=<value>&…]
 *
 * `information-architecture.md` § Navigation Structure requires that "every
 * screen and every consequential state (a search query, an active filter set, a
 * run) is addressable". The query half was added when the
 * fragment could carry a view and an id and nothing else, so a search and a
 * filter set had nowhere to live and a contextual screen had no way to record
 * which page it was opened from.
 */

/* A route's `detail` says what it addresses, and there are three answers.
 *
 *   absent       the screen addresses nothing and takes no id.
 *   `true`       the screen addresses one thing and is not entered without it.
 *   `OPTIONAL_ID` the screen is both — an index at `#theme`, one theme at
 *                `#theme/<id>`.
 *
 * **A third value on the existing key rather than a second key beside it**,
 * because two keys make `{ detail: false, idOptional: true }` representable and
 * it means nothing. Every other reader of `detail` asks only whether it is
 * truthy — `router.js` formats the id and threads it to the render function on
 * exactly that test — so the third mode reaches them by being truthy, and only
 * the grammar below has to tell it from `true`.
 *
 * A constant rather than the bare string at the call site: a route table that
 * misspelled it would still be truthy, so the screen would demand an id and its
 * index address would fall through to the product's home — a failure that looks
 * like a routing bug three files away from the typo. */
export const OPTIONAL_ID = "optional";

/* The addresses this surface has answered to and no longer writes.
 *
 * Kept rather than dropped, and the reason is not nostalgia: `pages.py` serves
 * `/works`, `/discovery`, `/themes` and `/manifest` as real paths, the IA
 * promises an agent can link to a screen, and a bookmark that 404s teaches a
 * curator the collection moved. Each maps onto the screen that took over its
 * job, so an old address arrives at the new screen rather than at the default
 * one.
 *
 * They are aliases, never routes of their own: `formatRoute` never writes one, so
 * following an old link rewrites the address bar to the new spelling. */
export const FRAGMENT_ALIASES = {
  works: "collection",
  manifest: "walls",
  discovery: "ask",
  themes: "theme",
  // Every spending request is a Get (`ia-proposal.md` § Rulings 2026-10-07,
  // ruling 4); its page was addressed `#run/<id>` before that.
  run: "get",
};

/* The screen an address's first word names.
 *
 * **`discover` is one word with two screens behind it**, told apart by what the
 * address carries: Ask answered there, with the words to ask in `term`, and
 * Discover has no such parameter. So an address with words still opens the
 * conversation with them filled in, and a bare `#discover` opens Discover, which
 * links to Ask. */
export function resolveAlias(head, params = {}) {
  if (head === "discover" && params.term) return "ask";
  return FRAGMENT_ALIASES[head] || head;
}

/* Decode one `%`-escaped piece, or hand back what was there.
 *
 * `decodeURIComponent` throws `URIError` on a malformed escape, and a hand-typed
 * or hand-truncated URL is exactly where one comes from. Throwing here would
 * take the whole client down on boot — `readHash` runs before anything is
 * painted — so a piece that will not decode is used verbatim, which is wrong in
 * a way the curator can see rather than fatal in a way they cannot.
 *
 * Only `URIError` is swallowed. Anything else is a fault in this file and is
 * allowed to surface. */
function decode(piece) {
  try {
    return decodeURIComponent(piece);
  } catch (failure) {
    if (!(failure instanceof URIError)) throw failure;
    return piece;
  }
}

/* The `?key=value` tail, as a plain object.
 *
 * `URLSearchParams` would do this, and is not used for one reason: it decodes
 * `+` as a space. That is correct for a form-encoded *query string* and wrong
 * for a fragment, where `+` is an ordinary character — so a bookmarked search
 * for "Rothko + Newman" would come back as two spaces and quietly find nothing.
 * Everything this file writes is `encodeURIComponent`'d, which spells a space
 * `%20`, so the pair round-trips.
 *
 * A key with no `=` is kept with an empty value rather than dropped: `?matted`
 * is a filter someone will write by hand, and silently discarding it is the
 * failure mode this whole surface refuses. */
function parseParams(query) {
  const params = {};
  if (!query) return params;
  for (const pair of query.split("&")) {
    if (!pair) continue;
    const equals = pair.indexOf("=");
    const key = decode(equals === -1 ? pair : pair.slice(0, equals));
    if (!key) continue;
    params[key] = equals === -1 ? "" : decode(pair.slice(equals + 1));
  }
  return params;
}

/* Whether naming this route with no id after it opens a screen.
 *
 * True for a route that addresses nothing, and for one whose id is optional.
 * False for one that requires an id, because entering it without one renders a
 * detail for `null` — a blank screen and a fetch of `undefined`.
 *
 * **Shared between the fragment branch and the path branch deliberately.**
 * `pages.py` serves `/themes` as a real, reloadable path, and `FRAGMENT_ALIASES`
 * resolves it onto the Theme screen — so a predicate written out twice is
 * exactly how the fragment acquires a mode the path does not, and the tell is a
 * bookmark that works as `#theme` and lands on the product's home as `/themes`. */
function entersWithoutAnId(entry) {
  return Boolean(entry) && (!entry.detail || entry.detail === OPTIONAL_ID);
}

/* Where an address points, given what the surface knows how to render.
 *
 * `routes` is the router table — `{ <view>: { detail: bool, … } }` — passed in
 * rather than imported, which is what keeps this file free of everything else.
 *
 * The fallbacks are in the order a reader would guess, and each is there for a
 * defect that happened:
 *
 *   1. the fragment, if it names a screen this surface has;
 *   2. otherwise the path, so the deep links `pages.py` serves open the screen
 *      they name — without this every one of them fell through to the default
 *      view, which is worse than a 404 because it looks like it worked;
 *   3. otherwise `fallback`, the product's home, which the router passes in
 *      because the route table is where the home is decided (`core/router.js`).
 *
 * An id is taken only for a route that says it takes one, and a route that
 * *requires* one is not entered without it: `#work` with no id would otherwise
 * render the work detail for `null`. A route whose id is `OPTIONAL_ID` is
 * entered either way and gets `id: null` when the tail is absent — that is the
 * whole of the difference, and it is why the second line below asks about the
 * value rather than only about truthiness. */
export function parseRoute(fragment, routes, { path = "", fallback } = {}) {
  const raw = String(fragment || "").replace(/^#/, "");
  const mark = raw.indexOf("?");
  const locator = mark === -1 ? raw : raw.slice(0, mark);
  const params = parseParams(mark === -1 ? "" : raw.slice(mark + 1));

  const slash = locator.indexOf("/");
  const head = resolveAlias(slash === -1 ? locator : locator.slice(0, slash), params);
  const tail = slash === -1 ? null : decode(locator.slice(slash + 1));
  const entry = routes[head];

  if (entry && entry.detail && tail !== null && tail !== "") return { view: head, id: tail, params };
  if (entersWithoutAnId(entry)) return { view: head, id: null, params };

  const typed = resolveAlias(String(path || "").replace(/^\//, ""), params);
  if (entersWithoutAnId(routes[typed])) return { view: typed, id: null, params };
  return { view: fallback, id: null, params };
}

/* The address for a screen and its state — the only place a fragment is written.
 *
 * Keys are sorted, which is not cosmetic. `go` compares the fragment it composed
 * against the one in the address bar to decide whether navigating is a
 * `hashchange` or a repaint, so two spellings of the same state would make an
 * identical navigation look like a new one and repaint the screen underneath a
 * curator mid-scroll.
 *
 * An empty, null or undefined value is omitted rather than written as `key=`.
 * A cleared search field is the state "no search", and `?q=` is a search for
 * nothing — the grid would answer them differently and only one of them is what
 * the curator did. */
export function formatRoute(view, id = null, params = {}) {
  let address = `#${view}`;
  if (id !== null && id !== undefined && id !== "") address += `/${encodeURIComponent(id)}`;
  const keys = Object.keys(params || {})
    .filter((key) => params[key] !== null && params[key] !== undefined && params[key] !== "")
    .sort();
  if (keys.length) {
    address += `?${keys.map((key) => `${encodeURIComponent(key)}=${encodeURIComponent(params[key])}`).join("&")}`;
  }
  return address;
}
