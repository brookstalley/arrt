/* Ways in: topics and artists, each shown as a picture of what it means.
 *
 * A name tells somebody who knows it where it leads, and a picture tells anybody.
 * The picture is a work of theirs where they have one, else one Wikidata holds.
 *
 * **Every place has its size before its picture.** The library answers at once, but
 * a topic nobody here has a work in is asked of Wikidata, which takes from no time
 * to half a minute: the names are drawn and pressed without it, nothing moves when
 * it lands, and one that never comes says so. Asked for only as a place nears the
 * window, and a few at a time, because a page of topics is dozens of questions. */

import { api, apiLines } from "./api.js";
import { counted } from "./counting.js";
import { picture } from "./picture.js";
import { topicName } from "./registry.js";
import { el, fill } from "./render.js";
import { link } from "./router.js";

/* How many of Wikidata's answers are waited for at once. */
const AT_ONCE = 3;

/* How far from the window a place is when its picture is asked for. */
const NEAR = "300px";

const pictured = (work) => Boolean(work.image && work.image.available);

/* -- a picture of a topic ------------------------------------------------------- */

let asking = 0;
const queue = [];

function next() {
  while (asking < AT_ONCE && queue.length) {
    asking += 1;
    queue.shift()().finally(() => {
      asking -= 1;
      next();
    });
  }
}

/* The works Wikidata would show a topic by, as soon as it has named any with a
 * picture: [] when it knows none, null when it did not say. */
function theWorlds(qid) {
  return new Promise((resolve) => {
    queue.push(async () => {
      let state = null;
      try {
        await new Promise((shown, failed) => {
          apiLines(`/api/topics/${encodeURIComponent(qid)}/works`, (line) => {
            state = line.state;
            const works = line.works.filter((work) => work.image);
            if (!works.length) return;
            resolve(works);
            shown();
          }).then(shown, failed);
        });
      } catch { // prawduct:allow prawduct/broad-except -- a picture that could not be asked for is said in its place, and the name beside it still opens
        state = null;
      }
      resolve(state === "known" || state === "not_found" ? [] : null);
    });
    next();
  });
}

const shownBy = new Map();

/* The works that can stand for a topic, theirs first. Kept while the client is
 * open, except an answer that never came, which is worth asking for again. */
function worksFor(qid, held) {
  if (!shownBy.has(qid)) {
    const asked = held
      ? api(`/api/topics/${encodeURIComponent(qid)}`).then(
          ({ works }) => (works.some(pictured) ? works.filter(pictured) : theWorlds(qid)),
          () => null,
        )
      : theWorlds(qid);
    shownBy.set(qid, asked);
    asked.then((works) => {
      if (!works) shownBy.delete(qid);
    });
  }
  return shownBy.get(qid);
}

/* -- the ways ------------------------------------------------------------------------ */

/* A topic as a way in. `topic` is `{ qid, label, works? }`, as the index lists it. `here` is
 * that the library is who is asked what can stand for it. */
export function topicWay(topic) {
  return {
    to: { view: "topic", id: topic.qid },
    name: topicName(topic.label, topic.qid),
    count: topic.works ? counted(topic.works, "work") : null,
    here: Boolean(topic.works),
    works: () => worksFor(topic.qid, Boolean(topic.works)),
  };
}

/* An artist as one, from the artists' index. */
export function artistWay({ artist, held, pictured_artwork_id: pictureId }) {
  return {
    to: { view: "artist", id: artist.artist_id },
    name: artist.name,
    count: counted(held, "work"),
    here: true,
    works: async () => (pictureId ? [{ artwork_id: pictureId, title: artist.name, image: { available: true } }] : []),
  };
}

/* A dozen or so, of every sort: those with the most of their works first, then the
 * movements and centuries always offered, for a library with little in any yet. */
export function waysIn(listing, artists, most = 12) {
  const of = (kind) => (listing ? listing.kinds.find((group) => group.kind === kind) : null) || { topics: [], offered: [] };
  const top = (kind, count) => [...of(kind).topics].sort((a, b) => b.works - a.works).slice(0, count).map(topicWay);
  const makers = (artists || [])
    .filter((entry) => entry.pictured_artwork_id)
    .sort((a, b) => b.held - a.held)
    .slice(0, 3)
    .map(artistWay);
  const theirs = [...top("movement", 4), ...top("subject", 3), ...top("period", 2), ...makers];
  const offered = [...(of("movement").offered || []), ...(of("period").offered || [])].map(topicWay);
  return [...theirs, ...offered].slice(0, most);
}

/* What the lists of one page share: which works have been shown on it, and the places
 * waiting for theirs. Made once for a page that has several lists, so that the subjects do
 * not show again what the movements over them did. */
export function onOnePage() {
  const shown = new Map();
  const places = new Map();
  const near = new IntersectionObserver(
    (entries) => {
      const coming = entries.filter((entry) => entry.isIntersecting).map(({ target }) => ({ place: target, door: places.get(target) }));
      for (const { place } of coming) near.unobserve(place);
      // What the library answers comes together and is hung together; what Wikidata does, as it comes.
      showTogether(coming.filter(({ door }) => door.here), shown);
      for (const one of coming) if (!one.door.here) showTogether([one], shown);
    },
    { rootMargin: NEAR },
  );
  return {
    add(place, door) {
      places.set(place, door);
      near.observe(place);
    },
  };
}

/* The list itself. `attrs` goes on it, for what names it; `page` is `onOnePage()`, the
 * same for every list of a page that has more than one. */
export function ways(doors, attrs = {}, page = onOnePage()) {
  return el("ul", { ...attrs, class: ["ways", attrs.class].filter(Boolean).join(" ") }, doors.map((door) => {
    // The name beside it is the link's, and "No picture found" is no part of a name.
    const place = el("span", { class: "way-picture way-waiting", "aria-hidden": "true" });
    page.add(place, door);
    return el("li", {}, [
      link(door.to, { class: "way" }, [
        place,
        el("span", { class: "way-name", text: door.name }),
        door.count ? el("span", { class: "way-count", text: door.count }) : null,
      ]),
    ]);
  }));
}

const keyOf = (work) => work.artwork_id || work.qid;

/* Give each of these places a picture. One work can be in four movements, and four tiles
 * of it say nothing of any, so each is given the work shown least on the page so far.
 * **Those with the fewest to choose from choose first**, and of works shown as often the one
 * the fewest others here could have had: a topic of forty works leaves the one work of a
 * smaller topic to it. */
async function showTogether(coming, shown) {
  const each = await Promise.all(coming.map(async ({ place, door }) => ({ place, works: await door.works() })));
  const wanted = new Map();
  for (const { works } of each) for (const work of works || []) wanted.set(keyOf(work), (wanted.get(keyOf(work)) || 0) + 1);
  const times = (work) => shown.get(keyOf(work)) || 0;
  const better = (one, other) => times(one) - times(other) || wanted.get(keyOf(one)) - wanted.get(keyOf(other));
  for (const { place, works } of each.toSorted((one, other) => (one.works || []).length - (other.works || []).length)) {
    place.classList.remove("way-waiting");
    if (!works || !works.length) {
      // Not the shared "No picture", which is said of a work: this is of a topic.
      fill(place, el("span", { class: "way-none", text: works ? "No picture found" : "Wikidata did not answer" }));
      continue;
    }
    const chosen = works.reduce((best, work) => (better(work, best) < 0 ? work : best));
    shown.set(keyOf(chosen), times(chosen) + 1);
    fill(place, picture(chosen, { alt: "", sizes: "(max-width: 52rem) 45vw, 14rem" }));
  }
}
