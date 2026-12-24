/* Today: the page the product opens on.
 *
 * One picture first, as large as the window allows, with a line saying why it is
 * today's; then a few ways on from it, each a different kind of looking: works that
 * share something, a part of one to puzzle at, pictures not yet yours, one with a
 * birthday, some not seen lately. The server chooses them all by the household's date
 * (`services/today.py`), so the page is the same at supper as at breakfast.
 *
 * **A passage with nothing true to show is not here.** The server sends it empty, and
 * the page closes over the place: it never says "none".
 *
 * **The order is the same each day, and is a rhythm.** Rooms on a work's own colour
 * stand between passages on the page's paper, and what changes daily is the pictures.
 *
 * **What comes from outside waits for nothing and holds nothing up.** The museums'
 * finds are a request of their own, drawn when they arrive. */

import { api } from "../core/api.js";
import { counted } from "../core/counting.js";
import { sinceWhen, weekday } from "../core/dates.js";
import { hang } from "../core/hang.js";
import { hungPlace } from "../core/hung.js";
import { anniversaryHeadline, opened, threadHeadline } from "../core/headlines.js";
import { keepControl } from "../core/keeping.js";
import { label } from "../core/label.js";
import { look } from "../core/looking.js";
import { part } from "../core/part.js";
import { copiesOf, picture } from "../core/picture.js";
import { wallLink } from "../core/places.js";
import { firstReason, reasonWords } from "../core/reasons.js";
import { el, fill, render } from "../core/render.js";
import { room } from "../core/room.js";
import { link } from "../core/router.js";
import { hangOnAWall } from "../core/wallsheet.js";
import { state } from "../core/state.js";

/* How long until the museums are asked again while the day's finds are being
 * gathered, and how many times before the page stops asking. */
const ASK_AGAIN_MS = 20_000;
const ASK_AGAIN_MOST = 15;

const pictured = (work) => Boolean(work && work.image && work.image.available);

export async function viewToday(generation) {
  // Asked together, so the finds are usually here by the time there is a page to
  // put them on; a refusal is kept, and is that passage's own to say.
  const finds = api("/api/today/finds").then(
    (answer) => answer,
    () => ({ state: "unread", finds: [] }),
  );
  const today = await api("/api/today");
  if (generation !== state.nav) return;
  if (!today.lead) {
    await drawEmpty(generation, today, finds);
    return;
  }
  const passages = [
    threadPassage(today.thread),
    partPassage(today.detail),
    findsPassage(generation, finds),
    anniversaryPassage(today.anniversary),
    unseenPassage(today.unseen),
  ].filter(Boolean);
  render(generation, leadRoom(today), ...passages, waitingLine(today.waiting), checkLine(today.scans_to_check));
  // Alone, one picture is a page with a way on from it and not half a page.
  if (passages.length === 1) finds.then((answer) => alone(generation, answer));
}

/* -- the picture of the day ------------------------------------------------------- */

function leadRoom({ date, lead }) {
  const { work, why, wall } = lead;
  const closely = el("button", { type: "button", class: "action", text: "Look closely" });
  closely.addEventListener("click", () => look([work], 0, { trigger: closely }));
  const shown = picture(work, { eager: true });
  shown.classList.add("picture-opens");
  shown.addEventListener("click", () => look([work], 0, { trigger: closely }));
  const reason = wall ? onTheWall(wall, work) : el("span", { class: "today-because", text: `${reasonWords(why) || reasonWords({ kind: "chosen" })}.` });
  return room(
    work.mat,
    [
      el("h1", { class: "visually-hidden", text: "Today" }),
      shown,
      label(work, {
        kicker: el("span", {}, [`${weekday(date)}. `, reason]),
        acts: [closely, link({ view: "work", id: work.artwork_id }, { class: "action quiet", text: "More about it" })],
      }),
    ],
    { class: "room-work" },
  );
}

/* A picture that is up now, in this home, said so that a person might lift their
 * head: the wall by its name, and since when, once the walls have been read. When it
 * went up is the wall's record of this work and not of its screen, which may have
 * been showing pictures all week. */
function onTheWall(wall, work) {
  const since = el("span");
  api("/api/walls").then(
    ({ walls }) => {
      const now = walls.find((each) => each.wall_id === wall.wall_id);
      const shown = now && now.last_shown;
      if (shown && shown.work_id === work.artwork_id && !shown.ended) since.textContent = `, since ${sinceWhen(shown.started_at)}`;
    },
    // The line is true without it.
    () => {},
  );
  return el("span", { class: "today-because today-on-wall" }, ["On ", wallLink(wall.wall_id, wall.name), " now", since, "."]);
}

/* -- some that share something ------------------------------------------------------ */

function threadPassage(thread) {
  if (!thread) return null;
  const works = thread.works.filter(pictured);
  const named = works.length > 1 ? threadHeadline(thread, works) : null;
  if (!named) return null;
  const hung = hungPlace();
  const together = el("button", { type: "button", class: "action quiet", text: "Hang these together" });
  together.addEventListener("click", () =>
    hangOnAWall({
      control: together,
      artworkIds: works.map((work) => work.artwork_id),
      title: `these ${counted(works.length, "work")}`,
      then: hung.tell,
    }),
  );
  const through = el("button", { type: "button", class: "action quiet", text: "Walk through" });
  through.addEventListener("click", () => look(works, 0, { title: named, trigger: through }));
  return passage({ class: "today-thread" }, named, [el("div", { class: "today-acts" }, [together, through]), hung.said, hung.acts], [
    hang(works, { line: true, name: named }),
  ]);
}

/* -- do you know this one? ------------------------------------------------------------ */

function partPassage(detail) {
  const band = detail && part(detail);
  if (!band) return null;
  const node = passage({ class: "today-part" }, "Do you know this one?", [el("p", { text: "A part of a picture in your collection." })], [band]);
  band.addEventListener("partabsent", () => node.remove());
  return node;
}

/* -- from the museums ------------------------------------------------------------------- */

const FINDS = "From the museums";

/* What stands in the pictures' place while there are none to draw, by the answer. An
 * answer with no line here leaves the passage out: there is nothing in it for the
 * person reading, only for whoever sets the server up, and that waits in Manage. */
const FINDS_WORDS = {
  asking: "Looking at what they have.",
  gathering: "Arrt is looking through the museums for pictures near to yours. They will be here in a little while.",
  registry_unavailable: "The museums cannot be reached just now, so there is nothing new from them today.",
  unread: "What the museums have could not be read just now.",
};

function findsPassage(generation, asked) {
  const lead = el("p", { "aria-live": "polite", text: FINDS_WORDS.asking });
  const place = el("div", { class: "today-finds-place", "data-waiting": "" });
  const node = passage({ class: "today-finds" }, FINDS, [lead], [place]);
  const draw = async (answer, asks = 0) => {
    const found = await thatLoad(answer.finds);
    if (generation !== state.nav) return;
    if (answer.state === "ready" && found.length) {
      fill(lead, "None of these is yours yet. Looking is free.");
      fill(place, offeredHang(found, { why: (find) => firstReason(find.reasons, { against: "collection" }), name: FINDS }));
      place.removeAttribute("data-waiting");
      return;
    }
    // Named, but not one of their pictures came: Commons is out of reach from here.
    const words = answer.finds.length ? FINDS_WORDS.unread : FINDS_WORDS[answer.reason] || FINDS_WORDS[answer.state];
    if (!words) {
      node.remove();
      return;
    }
    // Only a change is written: this is a live region, and the same words written
    // again are read out again.
    if (lead.textContent !== words) fill(lead, words);
    // Gathering takes minutes, and a hole that size for that long is a broken page.
    place.removeAttribute("data-waiting");
    if (answer.state !== "gathering" || asks >= ASK_AGAIN_MOST) return;
    window.setTimeout(async () => {
      if (generation !== state.nav) return;
      const again = await api("/api/today/finds").catch(() => answer);
      draw(again, asks + 1);
    }, ASK_AGAIN_MS);
  };
  asked.then((answer) => draw(answer));
  return node;
}

/* How long a museum's picture is waited for before it is hung without its shape. */
const LOADS_IN_MS = 6_000;

/* The works whose pictures can really be seen, each with its picture's size. Wikidata
 * may name a file Commons no longer has, and a frame saying so is no way to be shown
 * something new; and Commons does not say how large one is, so a hang drawn before
 * they arrived would shuffle as each one did. */
async function thatLoad(works) {
  const loaded = await Promise.all(
    works
      .filter((work) => work.image)
      .map(
        (work) =>
          new Promise((done) => {
            const image = new Image();
            image.referrerPolicy = "no-referrer";
            image.addEventListener("load", () => done({ ...work, picture: { width: image.naturalWidth, height: image.naturalHeight } }));
            image.addEventListener("error", () => done(null));
            window.setTimeout(() => done(work), LOADS_IN_MS);
            image.src = copiesOf(work).src;
          }),
      ),
  );
  return loaded.filter(Boolean);
}

/* Pictures nobody here has, each with a Keep under it. */
function offeredHang(works, { why = null, name }) {
  return hang(works, { height: 16, opens: (work) => ({ view: "work", id: work.qid }), why, act: (work) => keepControl(work), name });
}

/* The page of a collection whose one picture is all there is to say. */
function alone(generation, answer) {
  if (generation !== state.nav || answer.finds.length || answer.state === "gathering") return;
  const onward = passage({ class: "today-onward" }, "Something to hang beside it", [
    el("p", { text: "This is the only picture there is to show so far." }),
    link({ view: "discover" }, { class: "action", text: "Look for another" }),
  ]);
  const waiting = document.querySelector("#view .today-waiting");
  if (waiting) waiting.before(onward);
  else document.getElementById("view").append(onward);
}

/* -- a birthday ---------------------------------------------------------------------------- */

function anniversaryPassage(anniversary) {
  const works = anniversary ? anniversary.works.filter(pictured) : [];
  if (!works.length) return null;
  // Set large in a narrow column, where "Seventy-five" would part at its hyphen.
  const named = anniversaryHeadline(anniversary.years).replaceAll("-", "\u2011");
  return passage({ class: "today-anniversary" }, named, [], [hang(works, { height: 22, name: named })]);
}

/* -- not seen for a while -------------------------------------------------------------------- */

function unseenPassage(unseen) {
  const shown = unseen.filter(({ work }) => pictured(work));
  if (!shown.length) return null;
  const last = new Map(shown.map(({ work, last_hung_at: at }) => [work, at]));
  const named = "Not seen for a while";
  return passage({ class: "today-unseen" }, named, [], [
    hang(shown.map(({ work }) => work), {
      height: 11,
      name: named,
      // One no wall is known to have shown says nothing: nobody kept a record of
      // the walls before the Players began to report.
      why: (work) => (last.get(work) ? reasonWords({ kind: "unseen", value: last.get(work) }) : null),
    }),
  ]);
}

/* -- what is waiting ------------------------------------------------------------------------------ */

function waitingLine(waiting) {
  if (!waiting) return null;
  return el("p", { class: "today-waiting" }, [
    waiting === 1 ? "One new arrival is waiting, whenever you like. " : `${opened(waiting)} new arrivals are waiting, whenever you like. `,
    link({ view: "to_review" }, { class: "link", text: waiting === 1 ? "See it" : "See them" }),
  ]);
}

/* The most works whose scans are asked about on one day; the next come as these are answered. */
const CHECKED_AT_ONCE = 3;

/* Works kept before scans were compared, whose scan may not be the whole picture. */
function checkLine(works) {
  if (!works.length) return null;
  const shown = works.slice(0, CHECKED_AT_ONCE);
  const named = shown.flatMap((work, at) => [
    at === 0 ? null : at === shown.length - 1 ? " and " : ", ",
    link({ view: "work", id: work.artwork_id }, { class: "link", text: work.title }),
  ]);
  return el("p", { class: "today-waiting" }, [
    shown.length === 1 ? "Your scan of " : "Your scans of ",
    ...named.filter(Boolean),
    " may show only part of the picture.",
  ]);
}

/* -- before there is anything -------------------------------------------------------------------- */

/* The first thing anyone sees of Arrt, and not the shape other pages take when a list of
 * theirs is empty (`emptyState`): **pictures, on the first screen**, under one sentence
 * saying what this is and the way to begin. The server has some to offer an empty
 * collection before any museum has answered (`first_edition.py`), and they are asked for
 * with the page, so it is drawn once and whole. With none to show, the words are the page. */
async function drawEmpty(generation, today, finds) {
  const answer = await finds;
  if (generation !== state.nav) return;
  const place = el("div", { class: "welcome-pictures" });
  const next = el("p", { class: "welcome-next" });
  const welcome = room(
    null,
    [
      el("h1", { class: "visually-hidden", text: "Today" }),
      el("div", { class: "welcome-words" }, [
        el("p", {
          class: "welcome-lead",
          text: "Arrt finds pictures in the world’s museums, keeps the ones you choose, and hangs them on the walls of your home.",
        }),
        next,
      ]),
      place,
    ],
    { class: "today-welcome" },
  );
  const alone = () => {
    welcome.setAttribute("data-alone", "");
    fill(next, "It begins with one you like.");
    fill(place, link({ view: "discover" }, { class: "action", text: "Find a first picture" }));
  };
  const show = (works) => {
    welcome.removeAttribute("data-alone");
    fill(next, "Keep one to begin, or ", link({ view: "discover" }, { text: "find another" }), ".");
    fill(place, firstPictures(works, alone));
  };
  const works = answer.finds.filter((work) => work.image);
  if (works.length) show(works);
  else alone();
  render(generation, welcome, waitingLine(today.waiting));
  if (answer.state !== "gathering") return;
  const found = await beginnings(generation, answer);
  if (generation === state.nav && found.length) show(found);
}

/* The hang of them: at once where the server says how large each picture is, so each has
 * its place before it is here; otherwise the place is held open until they have shown
 * their shapes. `none` is told when not one can be seen: Commons is out of reach. */
function firstPictures(works, none) {
  const drawn = (shown) => {
    const node = offeredHang(shown, { name: "Pictures to begin with" });
    node.addEventListener("error", () => window.setTimeout(() => node.isConnected && !node.querySelector(".picture:not(.picture-absent)") && none()), true);
    return node;
  };
  if (works.every((work) => work.picture)) return drawn(works);
  const held = el("div", { class: "today-finds-place", "data-waiting": "" });
  thatLoad(works).then((seen) => {
    if (!held.isConnected) return;
    if (seen.length) held.replaceWith(drawn(seen));
    else none();
  });
  return held;
}

/* The first pictures of a server that is still gathering them, asked for until they come. */
async function beginnings(generation, first) {
  let answer = first;
  for (let asks = 0; answer.state === "gathering" && asks < ASK_AGAIN_MOST; asks += 1) {
    await new Promise((done) => window.setTimeout(done, ASK_AGAIN_MS));
    if (generation !== state.nav) return [];
    const last = answer;
    answer = await api("/api/today/finds").catch(() => last);
  }
  return answer.finds.filter((work) => work.image);
}

/* A passage of the page: its name, what stands on the name's line, and what is under it. */
function passage(attrs, named, beside, children = []) {
  return el("section", { class: `passage ${attrs.class}` }, [el("header", { class: "passage-head" }, [el("h2", { text: named }), ...beside]), ...children]);
}
