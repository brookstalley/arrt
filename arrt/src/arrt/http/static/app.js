/* The browser client: boot, and the table of every screen it can show.
 *
 * No framework and no build step, deliberately: this is one operator's tool on
 * a private network, and the client is small enough that plain modules carry it.
 * A toolchain would be a second thing to pin, update and keep building for no
 * gain a curator can see. ES
 * modules are the browser's own, so `type="module"` in `index.html` is the whole
 * of the "build".
 *
 * **This file holds boot and the route table and nothing else.** Everything it
 * imports obeys one structural rule, recorded in `architecture.md` § Components
 * & Responsibilities: `core/` is shared and knows no screen; a module under
 * `screens/` may import from `core/` and must never import another screen. The
 * route table below is the one place they meet. That is what lets several
 * screens be built at once — a screen reaching sideways into another rebuilds
 * the single writer this split exists to end.
 *
 * TEXT IS SET WITH textContent, NEVER innerHTML — the rule is stated at
 * `core/render.js`, where the helper that enforces it lives, and it binds every
 * module here.
 */

import { OPTIONAL_ID } from "./core/route.js";
import { install, go, refresh } from "./core/router.js";
import { installScrollRegions } from "./core/scrolling.js";
import { installSearch, paintSearch } from "./core/search.js";
import { installStatus, paintStatus } from "./core/status.js";
import { paintWanted } from "./core/awaiting.js";
import { state } from "./core/state.js";
import { viewHistory, viewQueue, viewWanted } from "./screens/activity.js";
import { viewToReview } from "./screens/arrivals.js";
import { viewArtist } from "./screens/artist.js";
import { viewArtists } from "./screens/artists.js";
import { viewAsk } from "./screens/ask.js";
import { viewClients } from "./screens/clients.js";
import { viewCollection } from "./screens/collection.js";
import { viewDiscover } from "./screens/discover.js";
import { viewHealth } from "./screens/health.js";
import { viewLogs } from "./screens/logs.js";
import { viewReview } from "./screens/review.js";
import { RUN_POLL_MAX_FAILURES, viewRun } from "./screens/run.js";
import { viewSearch } from "./screens/search.js";
import { viewSettings } from "./screens/settings.js";
import { viewSources } from "./screens/sources.js";
import { viewSpend } from "./screens/spend.js";
import { viewTasks } from "./screens/tasks.js";
import { viewGeneral } from "./screens/general.js";
import { viewWatches } from "./screens/watches.js";
import { viewTaste } from "./screens/taste.js";
import { viewTheme } from "./screens/theme.js";
import { viewToday } from "./screens/today.js";
import { viewTopic } from "./screens/topic.js";
import { viewTopics } from "./screens/topics.js";
import { viewWalls } from "./screens/walls.js";
import { viewWork } from "./screens/work.js";
import { learnMuseums } from "./core/providers.js";
import { learnUnits } from "./core/units.js";
import { api } from "./core/api.js";

/* The product's sections, in order: `information-architecture.md` § Navigation
 * Structure.
 *
 * **The four marked `front` are the front of the house**: links in the masthead,
 * their pages on a quiet line beneath it (`core/masthead.js`). The rest are the
 * machinery behind Manage, in the sidebar every *arr app has (`core/sidebar.js`),
 * each with the glyph that app gives it. A section's link opens its first page
 * below.
 *
 * **A new section behind Manage needs an *arr precedent or an owner ruling** —
 * § Direction. A subsystem that gains a UI gets a page in an existing section.
 * Wanted is a section of its own, as in Sonarr, Radarr and Lidarr (the owner's
 * ruling of 2026-10-05): the works the curator wants and holds no acceptable
 * scan of. **Always shown, with its count when non-zero**, as every *arr
 * app keeps it (ruling 5 of 2026-10-07); `paintWanted` writes the count. */
const SECTIONS = [
  { key: "today", label: "Today", front: true },
  { key: "discover", label: "Discover", front: true },
  // `theirs`: its pages are of what the household has, so nothing else is in it.
  { key: "collection", label: "Collection", front: true, theirs: true },
  { key: "walls", label: "Walls", front: true },
  { key: "activity", label: "Activity", glyph: "↻" },
  // `badge` names the count `core/awaiting.js` writes beside the label.
  { key: "wanted", label: "Wanted", glyph: "◑", badge: "wanted" },
  { key: "settings", label: "Settings", glyph: "⚙" },
  // `status` marks the section whose link carries the health badge.
  { key: "system", label: "System", glyph: "♥", status: true },
];

/* The page the masthead's Manage link opens: how the appliance is doing, which is
 * the reason most visits behind it are made. */
const MANAGE = "health";

/* Every screen, and how it is reached.
 *
 * **A listed page carries `section` and `page`**: the section it sits in, and
 * the label its link shows. Behind Manage each is where the *arr app it follows
 * puts it, and the table in § The *arr layout names that page for every row.
 * **The first page in this table is the product's home**, so its order is not
 * cosmetic for that one line.
 *
 * **The keys are addresses, and they keep the spellings they had before the
 * labels changed** — `#collection` is Works, `#to_review` is New arrivals,
 * `#health` is Status. A bookmark or an agent's link is an address, and every
 * one of them would otherwise break for a word the curator never sees.
 *
 * **A contextual screen carries `title`**, which a listed page takes from
 * `page`: what the browser's tab, history and bookmarks call it until the
 * screen knows the name of what it shows (`core/router.js`, `setTitle`).
 *
 * `opensFrom` is a *default* return, not a parent: a contextual screen returns
 * to the page it was actually opened from, which travels in the address as
 * `?from=`. The default is what a bookmark or an agent's link gets, having no
 * opener to remember. It also says which frame the screen is drawn in
 * (`core/router.js`, `placed`).
 *
 * **A screen about one thing is itself a place to return to**, and says so with
 * `returnLabel` (what its way back calls it until it has named itself) and
 * `returnFor` (the screens that, opened from it, come back to it rather than
 * to its index). `thing` names what an address of it is the address of, for
 * the page an address naming nothing gets (`core/router.js`, `notFound`).
 */
const ROUTES = {
  // Labelled as its section, so it is the section's link and has no line of
  // pages under it; Walls likewise.
  today: { render: viewToday, section: "today", page: "Today" },
  // From one picture to the next, each a step a person can go back from.
  discover: { render: viewDiscover, section: "discover", page: "Wander", steps: "at" },
  // One thread with Ask's agent. After Wander, which costs nothing: a page that
  // spends is never the one a section opens on.
  ask: { render: viewAsk, section: "discover", page: "Ask" },
  // The periods, movements, subjects and media the library's works are in, each
  // a way into Wikidata's as well as the library's own.
  topics: { render: viewTopics, section: "discover", page: "Topics" },
  collection: { render: viewCollection, section: "collection", page: "Works" },
  // Lidarr's artist index, which is that app's library: every held artist, and
  // at `#artist/<id>` one of them as the hub (ruling 4).
  artist: { render: (artistId, generation) => (artistId ? viewArtist(artistId, generation) : viewArtists(generation)), detail: OPTIONAL_ID, section: "collection", page: "Artists", thing: "artist", returnLabel: "Artist", returnFor: ["work", "artist", "topic", "search"] },
  // An index *and* an addressable detail, which is what the optional id buys:
  // `#theme` is every theme, `#theme/<id>` is one. § Navigation Structure
  // requires every consequential state to be addressable and one theme is one —
  // it is what a wall's theme control points at and what a curator bookmarks.
  theme: { render: viewTheme, detail: OPTIONAL_ID, section: "collection", page: "Themes", thing: "theme", returnLabel: "Theme", returnFor: ["work", "search"] },
  // What waits for the curator's verdict. At the front rather than under Activity:
  // deciding what joins the collection is looking at pictures, not minding a queue,
  // and so its link carries no count (`experience-vision.md`, rule 6). Today says
  // what has arrived.
  to_review: { render: viewToReview, section: "collection", page: "New arrivals" },
  walls: { render: viewWalls, section: "walls", page: "Walls" },
  // Radarr's Activity: the Gets in flight, and what has happened.
  queue: { render: viewQueue, section: "activity", page: "Queue" },
  history: { render: viewHistory, section: "activity", page: "History" },
  // Lidarr's Wanted: works the curator wants and holds no acceptable scan of.
  // Its section is always in the sidebar, counted when anything is wanted.
  wanted: { render: viewWanted, section: "wanted", page: "Wanted" },
  // Sonarr's and Radarr's v4 /settings: the section's link opens a list of its
  // pages, each with a line on what it holds. Labelled as its section, so it is
  // the section's link and not listed again beneath it.
  settings: { render: viewSettings, section: "settings", page: "Settings" },
  // Radarr's Settings › Download Clients: the external programs the server
  // works with, which here are the installed Players (`clients.md` ruling 1).
  // Labelled *Clients* until ruling 7 of 2026-10-27; its address kept its
  // spelling, as every renamed page's has (§ Navigation Structure).
  clients: { render: viewClients, section: "settings", page: "Players" },
  // Radarr's Settings › Indexers: the places the server searches, which here
  // are the installed source plugins, with where each came from.
  sources: { render: viewSources, section: "settings", page: "Sources" },
  // Radarr's Settings › Lists: what the server checks on its own and adds from,
  // which here are the household's Watches. After the places it searches,
  // before its own settings.
  watches: { render: viewWatches, section: "settings", page: "Watches" },
  // Radarr's and Sonarr's Settings › General: the server's own settings, each
  // changed where it is shown. After what the server works with, before Taste.
  general: { render: viewGeneral, section: "settings", page: "General" },
  // Radarr's Profiles: the preferences that rank what it finds. Last, after
  // what the server works with, since it is what the server has come to believe.
  taste: { render: viewTaste, section: "settings", page: "Taste" },
  health: { render: viewHealth, section: "system", page: "Status" },
  // What was spent, by month, and the calls nobody could price: listed under
  // System beside Status, and reached from the sidebar's budget line and from Status.
  spend: { render: viewSpend, section: "system", page: "Spend" },
  // Sonarr's and Radarr's System › Tasks: the jobs the server runs on its own,
  // when each last ran and runs next. Read-only: no job starts from here.
  tasks: { render: viewTasks, section: "system", page: "Tasks" },
  // Sonarr's and Radarr's System › Logs, after Tasks as theirs is: the newest
  // lines since the server started.
  logs: { render: viewLogs, section: "system", page: "Logs" },
  work: { render: viewWork, detail: true, opensFrom: "collection", title: "Work", thing: "work", returnLabel: "Work", returnFor: ["artist", "theme", "topic", "search"] },
  // Everything a few words find, the library's and Wikidata's (ruling 2), as
  // Sonarr's search results are a page of their own. Reached by Enter in the
  // search box (the owner, 2026-10-06) and from the dropdown's last row; it
  // returns to Works by default.
  search: { render: viewSearch, opensFrom: "collection", everywhere: true, title: "Search results", returnLabel: "Search results", returnParam: "q", returnFor: ["work", "artist", "topic", "theme"] },
  // One topic, browsed like a genre, reached from Discover › Topics, the
  // search's dropdown, or a search on the Topics page, and returned to Topics by a
  // bookmark. Its own route rather than an id on `topics`: it is a
  // detail screen, which needs `detail`, `opensFrom` and `returnFor` and a title
  // of its own, and `topics` is the list page it opens from. It is addressed
  // `#topic/<qid>`.
  topic: { render: viewTopic, detail: true, opensFrom: "topics", title: "Topic", thing: "topic", returnLabel: "Topic", returnFor: ["work", "artist", "topic", "search"] },
  // A Get is listed under Activity, so a bookmark to one returns to Queue. A
  // Get and its Review share that default because they are one Get's two
  // pages: each opens the other, and with different defaults every hop between
  // them would record an opener the curator never chose.
  //
  // A Get's page holds the review cards of a Get of chosen works, so a Work
  // opened from one of them returns to it, as one opened from Review returns
  // to Review. Addressed `#get/<id>`; `#run/<id>`, its address before every
  // spending request was called a Get, is an alias (`core/route.js`).
  get: { render: viewRun, detail: true, opensFrom: "queue", title: "Get", thing: "Get", returnLabel: "Get", returnFor: ["work"] },
  // Keyed by the run whose works are being judged, not by a work: a curator
  // reviews a run's output as a set, and a per-work address would make the grid
  // unreachable by URL.
  // `returnLabel` makes Review a place to come back to: a Work opened from a
  // review card returns to that review, not to the page the review sits under.
  review: { render: viewReview, detail: true, opensFrom: "queue", title: "Review", thing: "review", returnLabel: "Review", returnFor: ["work"] },
};

// The masthead answers from the moment the client runs. Installed before the
// read below rather than after it: a search pressed while that read was out
// went to the browser, which submitted the form as a page load.
installStatus();
installSearch();
installScrollRegions();

// Before the first paint names a source or says a size: the installed plugins' own
// museum names, and the units this household says sizes in. Without them every page
// still paints, naming a plugin from elsewhere by its id and saying sizes in
// centimetres, so a route that cannot be read costs only that.
await Promise.allSettled([
  api("/api/sources").then(({ sources }) => learnMuseums(sources)),
  api("/api/settings").then(({ settings }) => learnUnits(settings)),
]);

install(ROUTES, {
  sections: SECTIONS,
  manage: MANAGE,
  onNavigate: () => {
    paintSearch();
    paintStatus();
    paintWanted();
  },
});
// Marked once the masthead and the router are installed and the first screen
// has been asked for, so a test waits for the client rather than for the
// placeholder the page is served with. Not when that screen has painted: a
// test holding one of its reads open is waiting to see it part-way.
document.documentElement.dataset.started = "true";

/* The handful of internals the browser suite drives directly.
 *
 * A module's bindings are not globals, which is right — the client should not
 * be scattering names onto `window` — but `tests/browser` reaches four of them
 * through `page.evaluate` to express states a real server cannot be asked for on
 * purpose: a paint that loses its view, two refreshes racing, a watch's failure
 * count. Published explicitly, in one place, so what the tests may touch is a
 * decision recorded here rather than an accident of which functions happened to
 * be top-level.
 *
 * It is also the console surface for the operator this product is built for,
 * which is why it is not hidden behind a debug flag: a tool on a private network
 * whose author is its only user gains nothing from being harder to poke at. */
Object.assign(window, { go, refresh, state, viewRun, RUN_POLL_MAX_FAILURES });
