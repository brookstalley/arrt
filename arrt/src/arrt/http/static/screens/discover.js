/* Discover — wandering from a picture to a picture.
 *
 * One picture large in its own room, and under it five doors: pictures it leads to,
 * each with the reason. Choosing one makes it the picture in the room. Nothing is
 * typed and nothing is spent: `related` is read from the library and `beyond` from
 * Wikidata, and neither asks a model.
 *
 * **Every step is an address** (`#discover?at=<id>`, the library's id or Wikidata's),
 * so Back walks back, and a step can be shared or opened in a tab of its own. A bare
 * `#discover` starts somewhere and then says where in its address.
 *
 * **The room stays and what is in it changes**, because the room's colour moving from
 * one picture's to the next is the walk being felt (`design-direction.md` § Motion);
 * a page drawn afresh would cut. One not held moves it twice: to the neutral room, and
 * to its own once the picture is there to be read (`core/unheld.js`). `core/wander.js` decides what stands at each door. */

import { api } from "../core/api.js";
import { attempt, refused } from "../core/acting.js";
import { openPanel } from "../core/editing.js";
import { follow, keepOf } from "../core/following.js";
import { askFor, unaskedWords } from "../core/gets.js";
import { keepControl, NOT_STARTED_WORDS } from "../core/keeping.js";
import { calledOf, factsOf, label } from "../core/label.js";
import { look } from "../core/looking.js";
import { asShown } from "../core/met.js";
import { moodLike } from "../core/moods.js";
import { picture } from "../core/picture.js";
import { isQid } from "../core/registry.js";
import { hungPlace } from "../core/hung.js";
import { el, emptyState, fill, render } from "../core/render.js";
import { room, setRoom } from "../core/room.js";
import { go, link, setTitle, settleOn } from "../core/router.js";
import { hangOnAWall } from "../core/wallsheet.js";
import { state } from "../core/state.js";
import { roomFromPicture } from "../core/unheld.js";
import { onOnePage, waysIn, ways } from "../core/ways.js";
import { doorWords, freeName, hangDoors, isHeld, keepWalk, keptWalk, keyOf, nameFor, startOn, walkedOn } from "../core/wander.js";

/* How many of the household's own are read to choose a start or a stranger from. */
const POOL = 40;

/* How long a start waits for today's finds before it begins on one of theirs. */
const FINDS_WAIT_MS = 600;

/* Wikidata answers in parts: how long before it is asked for the rest, and how
 * many times, before the doors settle for what has come. */
const REST_AFTER_MS = 2500;
const TIMES_ASKED = 4;

/* What is on the page now, or null: its nodes, and the picture in the room. */
let page = null;

/* The heading of the page that said there was no picture, while it is up: going on from
 * it is a step like any other. */
let nowhere = null;

/* Pictures met since the client opened, by `keyOf`, so a step draws at once from
 * what its door already said. */
const known = new Map();

/* The doors each picture opened on, so Back finds the ones that were left. */
const doorsOf = new Map();

/* What Wikidata's own page of each unheld picture says, as a promise, by its item: asked
 * once a picture, for its label and for how an earlier Keep of it went. */
const pagesOf = new Map();

let walk = null;
let pooled = null;

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const at = (work) => ({ view: "discover", params: { at: keyOf(work) } });

export async function viewDiscover(generation) {
  if (!walk) {
    walk = keptWalk();
    // What had been asked for of a picture was true when the page was left, and is asked again.
    for (const step of walk) if (!isHeld(step)) known.set(keyOf(step), { ...step, asked: undefined });
  }
  const standing = page && page.room.isConnected ? page : null;
  const asked = state.params.at || null;
  let found;
  try {
    found = asked ? await met(asked) : await beginning(standing && keyOf(standing.centre));
  } catch (failure) {
    if (generation !== state.nav) return;
    page = null;
    throw failure;
  }
  if (generation !== state.nav) return;
  const { work, missing } = found;
  if (!work) {
    page = null;
    const said = nothingHere(missing);
    [nowhere] = said;
    render(generation, ...said);
    return;
  }
  // The address says the picture by the name it is known by here: a start had none,
  // and a work offered by Wikidata may be the household's by now.
  if (keyOf(work) !== asked) settleOn({ at: keyOf(work) });
  setTitle(generation, factsOf(work).title);
  known.set(keyOf(work), work);

  if (standing) {
    // Asked for by its address: a start that chance put at one of these doors is no step.
    if (asked && standing.leads.has(keyOf(work))) walk = walkedOn(walk, standing.centre, work);
    keepWalk(walk);
    page = standing;
    // A picture that came by a step has the reader's attention, and its name the focus.
    stand(page, work, { arrived: true });
    setRoom(page.room, work.mat);
  } else {
    page = blank(work);
    stand(page, work, { arrived: Boolean(nowhere && nowhere.isConnected) });
    render(generation, page.room, page.below);
    onFromHere(page);
  }
  paintWalk(page);
  leadOn(page, work, generation);
}

/* -- finding the picture ---------------------------------------------------------- */

/* The picture an address names: `{ work }`, or `{ missing }` saying why not. */
async function met(key) {
  if (known.has(key)) return { work: known.get(key) };
  if (!isQid(key)) {
    try {
      return { work: (await api(`/api/works/${encodeURIComponent(key)}`)).work };
    } catch (failure) {
      if (failure.status === 404 || failure.status === 400) return { missing: "gone" };
      throw failure;
    }
  }
  const item = await api(`/api/registry/works/${encodeURIComponent(key)}`);
  if (item.held_artwork_ids && item.held_artwork_ids.length) return met(item.held_artwork_ids[0]);
  if (item.state === "not_found") return { missing: "unknown" };
  if (item.state !== "known") return { missing: "unanswered" };
  return { work: offeredBy(item) };
}

/* Wikidata's page of a work, as `beyond` would offer it: its artist by name, and
 * what a Keep has to know. */
function offeredBy(item) {
  const [maker] = item.creators || [];
  return { ...item, artist: maker ? item.creators.map((creator) => creator.name).join(", ") : null, artist_qid: maker ? maker.qid : null };
}

/* A picture to begin on, other than the one just left. */
async function beginning(not) {
  const finds = todaysFinds();
  const [offers, pool] = await Promise.all([Promise.race([finds, wait(FINDS_WAIT_MS).then(() => [])]), ours()]);
  // With none of theirs to begin on, the finds are worth the whole wait.
  const start = startOn({ finds: pool.length ? offers : await finds, pool, not });
  return start ? { work: start.work } : { missing: "empty" };
}

/* Today's finds, or none: nothing found today is one of theirs instead, not a page that failed. */
const todaysFinds = () => api("/api/today/finds").then((answer) => answer.finds, () => []);

/* Some of the household's own works, a different handful each visit. */
function ours() {
  if (!pooled) {
    pooled = (async () => {
      const first = await api(`/api/works?limit=${POOL}`);
      if (first.total <= POOL) return first.works;
      const offset = Math.floor(Math.random() * (first.total - POOL + 1));
      return (await api(`/api/works?limit=${POOL}&offset=${offset}`)).works;
    })();
    pooled.catch(() => {
      pooled = null;
    });
  }
  return pooled;
}

const MISSING = {
  gone: ["That picture is not here", "Nothing in your collection has this address. It was most likely removed."],
  unknown: ["That picture is not here", "Wikidata has no work at this address."],
  unanswered: ["That picture cannot be shown just now", "It is not one of yours, and Wikidata, which knows it, did not answer."],
  empty: ["There is no picture to start from yet", "Bring one in, and it leads to others from here."],
};

function nothingHere(missing) {
  const [lead, why] = MISSING[missing];
  const next =
    missing === "empty"
      ? [link({ view: "topics" }, { class: "action", text: "Look through topics" }), link({ view: "ask" }, { class: "action quiet", text: "Ask for something" })]
      : [elsewhere("action"), link({ view: "topics" }, { class: "action quiet", text: "Look through topics" })];
  return [el("h1", { text: "Wander" }), emptyState(`${lead}.`, why, next)];
}

function elsewhere(className) {
  return link({ view: "discover", params: {} }, { class: className, text: "Start somewhere else" });
}

/* -- the room ------------------------------------------------------------------------ */

function blank(work) {
  const on = drawn(work);
  // Pictures under the room are never one of those in it.
  on.ways = onOnePage({ once: true, elsewhere: () => [on.centre, ...on.led] });
  return on;
}

function drawn(work) {
  const centre = el("div", { class: "wander-centre" });
  const doors = el("ul", { class: "doors", "aria-labelledby": "wander-doors" });
  doors.addEventListener("keydown", alongTheDoors);
  const status = el("p", { class: "visually-hidden", role: "status" });
  const note = el("p", { class: "wander-note" });
  const walked = el("div", { class: "wander-walk" });
  return {
    centre: work,
    led: [],
    leads: new Set(),
    tiles: new Map(),
    hung: centre,
    doors,
    status,
    note,
    walked,
    words: null,
    below: el("div", { class: "wander-below" }),
    room: room(
      work.mat,
      [
        centre,
        el("section", { class: "wander-doors", "aria-labelledby": "wander-doors" }, [
          el("h2", { class: "visually-hidden", id: "wander-doors", text: "Go on from here" }),
          doors,
          note,
          status,
        ]),
        walked,
      ],
      { class: "wander" },
    ),
  };
}

/* The picture in the room, its label, and the one act on it: *Hang…* for one of theirs, and
 * *Keep* for any other, which says how an earlier one went. */
function stand(on, work, { arrived }) {
  const under = on.tiles.get(keyOf(work));
  on.centre = work;
  // The copy its door showed stands in until the large one is here.
  const frame = picture(work, { eager: true, sizes: "(max-width: 52rem) 100vw, 55vw", under });
  const image = frame.querySelector("img");
  const closely = el("button", { type: "button", class: "action quiet", text: "Look closely" });
  closely.addEventListener("click", () => look([work], 0, { trigger: closely }));
  if (image) {
    frame.classList.add("picture-opens");
    frame.addEventListener("click", () => closely.click());
  }
  const hung = hungPlace();
  const about = isHeld(work) ? null : itsPage(work);
  const keeping = () =>
    keepControl(work, {
      className: "action",
      asked: about.then((item) => item && item.asked),
      hanging: ({ detail }, tell) => {
        becomesTheirs(on, work, detail.work, told);
        told.append(hung.said, hung.acts);
        return hanging(detail.work, { tell: (now) => tell(now) || hung.tell(now) });
      },
    });
  const told = label(work, {
    heading: "h1",
    sentences: 1,
    kicker: kicker(work),
    acts: [isHeld(work) ? hanging(work, hung) : keeping(), image ? closely : null, more(work, image)],
  });
  if (isHeld(work)) told.append(hung.said, hung.acts);
  const name = told.querySelector("h1");
  name.tabIndex = -1;
  if (arrived) name.dataset.arrive = "top";
  fill(on.hung, frame, told);
  roomFromPicture(work, frame);
  if (on.words) on.words.placeholder = moodLike(factsOf(work).artist);
  if (about) learnMore(on, work, told, about);
}

const kicker = (work) => `${work.wanted ? "It is on your Wanted list. " : ""}Pick any picture to go on from it.`;

/* What Wikidata's own page of a work says, and null where it could not be read: what of and
 * how big, whether the household has it by now, and what was asked for of it. A picture
 * come to by its address has just been asked about. */
function itsPage(work) {
  if (work.asked !== undefined) return Promise.resolve(work);
  if (!pagesOf.has(work.qid)) {
    pagesOf.set(
      work.qid,
      api(`/api/registry/works/${encodeURIComponent(work.qid)}`).catch(() => { // prawduct:allow prawduct/broad-except -- the label is whole without it, and a line saying facts are missing is noise on it
        pagesOf.delete(work.qid);
        return null;
      }),
    );
  }
  return pagesOf.get(work.qid);
}

/* The picture in the room has become one of theirs while it stood there. It and its label
 * stay as they are, and everything that leads to it leads to theirs: the walk, the address,
 * the doors it opened on and the way to its page. */
function becomesTheirs(on, was, theirs, told) {
  known.set(keyOf(theirs), theirs);
  doorsOf.set(keyOf(theirs), doorsOf.get(keyOf(was)));
  walk = walk.map((step) => (keyOf(step) === keyOf(was) ? theirs : step));
  keepWalk(walk);
  if (on.centre !== was) return;
  on.centre = theirs;
  settleOn({ at: keyOf(theirs) });
  paintWalk(on);
  told.querySelector(".wander-more").replaceWith(more(theirs, on.hung.querySelector(".picture img")));
}

function hanging(work, hung) {
  const button = el("button", { type: "button", class: "action", text: "Hang…", "aria-label": `Hang ${work.title}…` });
  button.addEventListener("click", () => hangOnAWall({ control: button, artworkIds: [work.artwork_id], title: work.title, then: hung.tell }));
  return button;
}

function more(work, image) {
  return link({ view: "work", id: keyOf(work), known: () => asShown(work, image) }, { class: "action quiet wander-more", text: "More about it", "aria-label": `More about ${work.title}` });
}

/* What Wikidata's own page of a work adds to what its door said: that it is theirs by now,
 * or on their Wanted list, and what of and how big. The facts alone are replaced, so the
 * act beside them, which may be in the middle of keeping it, is left as it is. */
async function learnMore(on, work, told, about) {
  const item = await about;
  if (!item) return;
  const [mine] = item.held_artwork_ids || [];
  // Its control takes it from there, as it does at the end of a Keep. It was theirs before
  // they came to it, so no wall is offered for it now.
  if (mine && !keepOf(work.qid)) follow(work.qid, { run_id: null, artwork_id: mine, offered: true });
  const here = () => on.centre === work && told.isConnected;
  if (here()) told.querySelector(".label-kicker").textContent = kicker(item);
  if (work.media || item.state !== "known") return;
  const full = { ...work, wanted: item.wanted, media: item.media || [], height_cm: item.height_cm, width_cm: item.width_cm, image_width: item.image_width, image_height: item.image_height };
  known.set(keyOf(work), full);
  if (!here()) return;
  const facts = label(full, { heading: "h1" }).querySelector(".label-facts");
  if (!facts) return;
  const now = told.querySelector(".label-facts");
  if (now) now.replaceWith(facts);
  else told.querySelector(".label-title").after(facts);
}

/* -- the doors -------------------------------------------------------------------------- */

/* Hang the doors `centre` leads by: the library's at once, and the world's in the
 * places left for them as Wikidata answers. Never throws and is never waited for:
 * the picture in the room is whole without it. */
async function leadOn(on, centre, generation) {
  const key = keyOf(centre);
  const here = () => generation === state.nav && on.room.isConnected;
  const kept = doorsOf.get(key);
  let places = kept ? kept.places : null;
  on.note.textContent = "";
  on.status.textContent = "";
  if (kept) hangThem(on, places, { afresh: true });
  if (kept && kept.settled) return;

  const from = { centre, related: [], pool: [], offers: [], met: new Set(walk.map(keyOf).filter((step) => step !== key)) };
  const show = (expecting) => {
    const first = !places;
    places = hangDoors(places, { ...from, expecting });
    doorsOf.set(key, { places, settled: !expecting });
    if (here()) hangThem(on, places, { afresh: first });
  };
  const path = isHeld(centre) ? `/api/works/${encodeURIComponent(key)}` : `/api/registry/works/${encodeURIComponent(key)}`;
  const askBeyond = () =>
    api(`${path}/beyond`).catch((failure) => {
      console.warn(`What is beyond the collection could not be read: ${failure.message}`);
      // Nothing was heard of Wikidata, so nothing is said of it.
      return { beyond: [], state: "unread", reason: null, complete: true };
    });
  const beyond = askBeyond();
  if (isHeld(centre)) from.related = await api(`${path}/related`).then((answer) => answer.related, () => []);
  // Theirs to choose from where the library cannot be asked what is like this one.
  if (!from.related.length) from.pool = await ours().catch(() => []);
  if (!places) show(true);
  if (here()) on.status.textContent = "Looking further, beyond your collection.";

  let answer = await beyond;
  for (let asked = 1; ; asked += 1) {
    from.offers = [...from.offers, ...answer.beyond];
    const expecting = !answer.complete && asked < TIMES_ASKED;
    show(expecting);
    if (!expecting) break;
    await wait(REST_AFTER_MS);
    // Somebody who has gone on is not owed the rest, and Wikidata is not asked for it.
    if (!here()) {
      doorsOf.set(key, { places, settled: false });
      return;
    }
    answer = await askBeyond();
  }
  if (!places.length) {
    // An empty library, and nobody to say what this one leads to: the day's others are
    // still pictures to go on to, each for the reason it was found.
    places = null;
    from.offers = await todaysFinds();
    show(false);
  }
  if (!here()) return;
  const count = places.length;
  on.status.textContent = count ? `${count} ${count === 1 ? "picture leads" : "pictures lead"} on from here.` : "";
  if (!count) on.note.textContent = "Nothing leads on from this picture yet.";
  else if (places.every(({ door }) => isHeld(door.work))) {
    if (answer.reason === "registry_unavailable") on.note.textContent = "Nothing further could be looked up just now, so these are all yours.";
    else if (answer.state === "unread") on.note.textContent = "Looking further did not work just now, so these are all yours.";
  }
}

/* Put each place on the page. A door that is up is never touched again: a place that
 * was waiting is filled where it stands, and one that stays empty goes. */
function hangThem(on, places, { afresh }) {
  if (afresh) {
    on.tiles = new Map();
    on.leads = new Set();
    fill(on.doors, ...places.map(({ name, door }) => el("li", { "data-place": name, "aria-hidden": door ? null : true }, [door ? null : waiting()])));
  }
  on.led = places.filter(({ door }) => door).map(({ door }) => door.work);
  for (const item of [...on.doors.children]) {
    const place = places.find(({ name }) => name === item.dataset.place);
    if (!place) item.remove();
    else if (place.door && !item.querySelector("a")) {
      item.removeAttribute("aria-hidden");
      fill(item, doorTo(on, place.door));
    }
  }
  on.ways.again();
}

function waiting() {
  return el("span", { class: "door door-waiting" }, [el("span", { class: "door-picture" }), el("span", { class: "door-reason", text: "Looking further…" })]);
}

function doorTo(on, door) {
  const { work } = door;
  const { title, artist, date } = factsOf(work);
  const frame = picture(work, { alt: "", sizes: "(max-width: 52rem) 10rem, 18vw" });
  const key = keyOf(work);
  known.set(key, known.get(key) || work);
  on.leads.add(key);
  const image = frame.querySelector("img");
  if (image) image.addEventListener("load", () => on.tiles.set(key, image.currentSrc));
  return link(at(work), { class: "door" }, [
    el("span", { class: "door-picture" }, [frame]),
    el("span", { class: "door-reason", text: doorWords(door) }),
    el("span", { class: "door-title", text: title }),
    el("span", { class: "door-by", text: [artist, date].filter(Boolean).join(", ") }),
    isHeld(work) ? el("span", { class: "door-by", text: "Yours" }) : null,
  ]);
}

/* The arrows go from door to door, as they do along any row of pictures; Tab still
 * reaches each in order. */
function alongTheDoors(event) {
  const doors = [...event.currentTarget.querySelectorAll("a.door")];
  const from = doors.indexOf(event.target.closest("a.door"));
  const to = { ArrowRight: from + 1, ArrowLeft: from - 1, Home: 0, End: doors.length - 1 }[event.key];
  if (from === -1 || to === undefined || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
  event.preventDefault();
  const next = doors[Math.max(0, Math.min(doors.length - 1, to))];
  next.focus();
}

/* -- the walk ------------------------------------------------------------------------------ */

function paintWalk(on) {
  const centre = keyOf(on.centre);
  if (walk.length < 2) {
    fill(on.walked, elsewhere("link wander-elsewhere"));
    return;
  }
  const make = el("button", { type: "button", class: "action quiet", text: "Make a theme of it" });
  make.addEventListener("click", () => makeATheme(make));
  const clear = el("button", { type: "button", class: "link", text: "Clear", "aria-label": "Clear your walk" });
  clear.addEventListener("click", () => {
    walk = [];
    keepWalk(walk);
    paintWalk(on);
    on.status.textContent = "Your walk is cleared.";
    // Its button went with it, and what is left in its place is the way on.
    on.walked.querySelector("a").focus({ preventScroll: true });
  });
  const steps = el(
    "ol",
    { class: "walk-steps" },
    walk.map((step) =>
      el("li", {}, [
        link(at(step), { "aria-current": keyOf(step) === centre ? "step" : null, title: calledOf(step) }, [picture(step, { sizes: "5rem" })]),
      ]),
    ),
  );
  fill(on.walked, el("nav", { class: "walk", "aria-labelledby": "wander-walk" }, [el("h2", { id: "wander-walk", text: "Your walk" }), steps]), make, clear, elsewhere("link wander-elsewhere"));
  const current = steps.querySelector("[aria-current]");
  // A long walk scrolls sideways within itself, and shows where the reader is.
  if (current) requestAnimationFrame(() => (steps.scrollLeft = current.offsetLeft - steps.clientWidth / 2));
}

const works = (count) => `${count} ${count === 1 ? "work" : "works"}`;

/* The walk as a theme: what is theirs joins at once, and the rest is kept into it. */
async function makeATheme(button) {
  let themes = [];
  const read = await attempt(button, "make a theme of your walk", async () => {
    themes = (await api("/api/themes")).themes.map((placement) => placement.theme.name);
  });
  if (!read) return;
  const steps = [...walk];
  const mine = steps.filter(isHeld);
  const others = steps.filter((step) => !isHeld(step));
  const name = el("input", { type: "text", id: "walk-theme-name", autocomplete: "off", required: true });
  name.value = freeName(nameFor(steps), themes);
  const act = el("button", { type: "submit", class: "action", form: "walk-theme", text: "Make theme" });
  const form = el("form", { id: "walk-theme", class: "field" }, [el("label", { for: "walk-theme-name", text: "Name" }), name]);
  const lead = [
    mine.length ? `${works(mine.length)} of yours ${mine.length === 1 ? "joins" : "join"} it at once.` : null,
    others.length ? `${works(others.length)} you do not have ${others.length === 1 ? "is" : "are"} kept, and ${others.length === 1 ? "joins" : "join"} it when a good copy is found.` : null,
  ];
  const panel = openPanel({ title: "Make a theme of your walk", lead: lead.filter(Boolean).join(" "), body: [form], actions: [act], closeLabel: "Cancel" });
  name.focus();
  name.select();

  // What has been done stays done, so a second press takes up where the first failed.
  let made = null;
  let joined = false;
  let asking = others.map((step) => step.qid);
  const skipped = [];
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const called = name.value.trim();
    if (!called || act.getAttribute("aria-busy") === "true") return;
    act.setAttribute("aria-busy", "true");
    const done = await attempt(act, made ? `finish ${made.name}` : `make ${called}`, async () => {
      if (!made) {
        made = await api("/api/themes", { method: "POST", body: JSON.stringify({ name: called }) });
        name.readOnly = true;
      }
      if (mine.length && !joined) {
        await api(`/api/themes/${encodeURIComponent(made.theme_id)}/works/bulk`, {
          method: "POST",
          body: JSON.stringify({ artwork_ids: mine.map((step) => step.artwork_id) }),
        });
      }
      joined = true;
      const answer = await askFor(asking, { themeId: made.theme_id, keep: true }).catch((failure) => {
        // The theme is made by now, so a refusal is not to say that nothing was changed.
        if (!refused(failure)) throw failure;
        return { skipped: [], unasked: asking, failure };
      });
      skipped.push(...answer.skipped);
      asking = answer.unasked;
      if (!asking.length) return;
      // What was taken is on its way whatever is pressed next, so *Cancel* must not look like leaving it.
      const coming = others.length - asking.length - skipped.length;
      const taken = coming ? `, and ${works(coming)} ${coming === 1 ? "joins" : "join"} it when a good copy is found,` : ",";
      throw new Error(`the theme is there${taken} but ${unaskedWords(answer)}`);
    });
    act.removeAttribute("aria-busy");
    if (!done) return;
    panel.close();
    madeOf(made, { mine, others, skipped });
  });
}

/* What became of it: how many are in, how many are on their way, and by name any
 * that are not. */
function madeOf(theme, { mine, others, skipped }) {
  const coming = others.length - skipped.length;
  const said = [
    mine.length ? `${works(mine.length)} ${mine.length === 1 ? "is" : "are"} in it.` : null,
    coming ? `${works(coming)} ${coming === 1 ? "joins" : "join"} when a good copy is found, or ${coming === 1 ? "waits" : "wait"} in New arrivals if there is a doubt.` : null,
  ];
  const left = skipped.map(({ qid, reason }) => {
    const step = others.find((each) => each.qid === qid);
    return el("li", { text: `${step ? factsOf(step).title : qid}: ${NOT_STARTED_WORDS[reason] || "it could not be kept."}` });
  });
  const open = el("button", { type: "button", class: "action", text: "Open the theme" });
  const panel = openPanel({
    title: `${theme.name} is made`,
    lead: said.filter(Boolean).join(" "),
    body: left.length ? [el("p", { text: "These did not join it:" }), el("ul", {}, left)] : [],
    actions: [open],
  });
  open.addEventListener("click", () => {
    panel.close();
    go("theme", theme.theme_id);
  });
}

/* -- under the room --------------------------------------------------------------------------- */

/* The other ways on: words, for somebody who has some, and topics and artists. Drawn
 * once for the visit, whatever picture is in the room, and whole or not at all: a
 * part that could not be read is left out, since the room does not need it. */
async function onFromHere(on) {
  const quietly = (path) => api(path).catch(() => null);
  const [ask, listing, artists] = await Promise.all([quietly("/api/ask"), quietly("/api/topics"), quietly("/api/artists")]);
  const doors = waysIn(listing, artists && artists.artists);
  fill(
    on.below,
    ask && ask.available ? moodLine(on) : null,
    doors.length
      ? el("section", { class: "passage", "aria-labelledby": "ways-in" }, [
          el("header", { class: "passage-head" }, [
            el("h2", { id: "ways-in", text: "Ways in" }),
            el("p", { text: "Movements, centuries, subjects and artists, each by a picture of what it means." }),
            link({ view: "topics" }, { class: "action quiet", text: "All topics" }),
          ]),
          ways(doors, {}, on.ways),
        ])
      : null,
  );
}

/* One line that opens Ask with these words in its box, or with the ones shown in it,
 * which are about the picture in the room, where none are typed. Nothing is asked by it: Ask
 * spends, and says so beside its own button. */
function moodLine(on) {
  const words = el("input", { type: "text", id: "mood", autocomplete: "off", placeholder: moodLike(factsOf(on.centre).artist) });
  const form = el("form", { class: "mood" }, [
    el("label", { for: "mood", text: "Or say what you're in the mood for" }),
    el("div", { class: "mood-line" }, [words, el("button", { type: "submit", class: "action quiet", text: "Take it to Ask" })]),
  ]);
  on.words = words;
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    go("ask", null, { term: words.value.trim() || words.placeholder });
  });
  return form;
}
