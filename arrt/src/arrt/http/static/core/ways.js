/* Ways in: topics and artists, each shown as a picture of what it means.
 *
 * A name tells somebody who knows it where it leads, and a picture tells anybody.
 * The picture is a work of theirs where they have one, else one Wikidata holds.
 *
 * **Every place has its size before its picture.** The library answers at once, but
 * a topic nobody here has a work in is asked of Wikidata, which takes from no time
 * to half a minute: the names are drawn and pressed without it, nothing moves when
 * it lands, and one that never comes says so, or on a page that shows no picture twice
 * (`onOnePage`) gives its place to the name. Asked for only as a place nears the
 * window, and a few at a time, because a page of topics is dozens of questions. */

import { api, apiLines } from "./api.js";
import { counted } from "./counting.js";
import { factsOf } from "./label.js";
import { picture, standsForIt } from "./picture.js";
import { topicName } from "./registry.js";
import { el, fill } from "./render.js";
import { roomFor } from "./room.js";
import { link } from "./router.js";

/* How many of Wikidata's answers are waited for at once. */
const AT_ONCE = 3;

/* How far from the window a place is when its picture is asked for. */
const NEAR = "300px";

/* How many pictures of a topic are enough to choose its way in from while the newer ones are
 * still to be looked into: no picture stands on the page twice, so the first may be up. */
const ENOUGH = 4;

const UNANSWERED = "Wikidata did not answer";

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

/* The works Wikidata would show a topic by, as soon as it has named `ENOUGH` whose picture
 * may stand for it (`standsForIt`), or else all it has: [] when it knows none, null when it did
 * not say. */
function theWorlds(qid) {
  return new Promise((resolve) => {
    queue.push(async () => {
      let state = null;
      let few = null;
      try {
        await new Promise((shown, failed) => {
          apiLines(`/api/topics/${encodeURIComponent(qid)}/works`, (line) => {
            state = line.state;
            const works = line.works.filter(standsForIt);
            if (works.length) few = works;
            if (works.length < (line.complete ? 1 : ENOUGH)) return;
            resolve(works);
            shown();
          }).then(shown, failed);
        });
      } catch { // prawduct:allow prawduct/broad-except -- a picture that could not be asked for is said in its place, and the name beside it still opens
        state = null;
      }
      // Where the rest never came, the few it had named are what there is.
      resolve(few || (state === "known" || state === "not_found" ? [] : null));
    });
    next();
  });
}

const shownBy = new Map();

/* The works that can stand for a topic, theirs first. Kept while the client is
 * open, except an answer that never came or has none, which is worth asking for again:
 * Commons may only have been unable to say what the pictures are of just then. */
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
      if (!works || !works.length) shownBy.delete(qid);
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
    // Where all of theirs are up already: the world has more of it than they do.
    others: topic.works ? () => theWorlds(topic.qid) : null,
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
    others: () =>
      api(`/api/works?status=accepted&limit=12&artist_id=${encodeURIComponent(artist.artist_id)}`).then(
        ({ works }) => works.filter(pictured),
        () => null,
      ),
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
 * not show again what the movements over them did.
 *
 * One work can be in four movements, and four tiles of it say nothing of any, so each is
 * given the work shown least on the page so far. **`once`: no picture stands on the page
 * twice.** A way whose own are all taken is asked for others, and one with none left says
 * its name in the picture's place. `elsewhere` is what else is hung on that page now, and
 * `again()` is for when that has changed: only a way whose picture has just gone up there,
 * or that had none, chooses afresh. */
export function onOnePage({ once = false, elsewhere = () => [] } = {}) {
  const places = new Map();
  const shown = new Map();
  const count = (work, by) => namesOf(work).forEach((name) => shown.set(name, (shown.get(name) || 0) + by));
  const times = (work) => Math.max(0, ...namesOf(work).map((name) => shown.get(name) || 0));

  const near = new IntersectionObserver(
    (entries) => {
      const coming = entries.filter((entry) => entry.isIntersecting).map(({ target }) => places.get(target));
      for (const { place } of coming) near.unobserve(place);
      // What the library answers comes together and is hung together; what Wikidata does, as it comes.
      hangTogether(coming.filter(({ door }) => door.here));
      for (const one of coming) if (!one.door.here) hangTogether([one]);
    },
    { rootMargin: NEAR },
  );

  async function hangTogether(coming) {
    await Promise.all(coming.map(async (one) => (one.works = await one.door.works())));
    choose(coming);
  }

  /* **Those with the fewest to choose from choose first**, now and then in all, since what the
   * room has it gives back; and of works shown as often the one the fewest others here could
   * have had: a topic of forty works leaves the one work of a smaller topic to it. */
  function choose(among) {
    const up = new Set(once ? elsewhere().flatMap(namesOf) : []);
    const free = ({ works }) => (works || []).filter((work) => !once || (!times(work) && !namesOf(work).some((name) => up.has(name))));
    const wanted = new Map();
    for (const { works } of among) for (const work of works || []) wanted.set(keyOf(work), (wanted.get(keyOf(work)) || 0) + 1);
    const better = (one, other) => times(one) - times(other) || wanted.get(keyOf(one)) - wanted.get(keyOf(other));
    const all = ({ works }) => (works || []).length;
    for (const one of among.toSorted((a, b) => free(a).length - free(b).length || all(a) - all(b))) {
      one.chosen = free(one).reduce((best, work) => (best && better(work, best) >= 0 ? best : work), null);
      if (one.chosen) count(one.chosen, 1);
      if (one.chosen || !once || !one.door.others || one.askedOthers) show(one, { once });
      else askOthers(one);
    }
  }

  async function askOthers(one) {
    one.askedOthers = true;
    one.settled = false;
    const others = await one.door.others();
    if (others) one.works = [...(one.works || []), ...others];
    choose([one]);
  }

  return {
    add(place, door) {
      places.set(place, { place, door, works: null, chosen: null, askedOthers: false, settled: false });
      near.observe(place);
    },
    again() {
      const up = new Set(elsewhere().flatMap(namesOf));
      const loose = [...places.values()].filter(
        ({ settled, chosen, works }) => settled && (chosen ? namesOf(chosen).some((name) => up.has(name)) : works && works.length),
      );
      for (const { chosen } of loose) if (chosen) count(chosen, -1);
      choose(loose);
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

/* Every name one picture goes by: the library's ids for it and Wikidata's, its file, and its
 * title with who made it, for a copy here that is matched to no item. */
function namesOf(work) {
  const { title, artist } = factsOf(work);
  return [
    work.artwork_id,
    ...(work.held_artwork_ids || []),
    work.qid,
    work.wikidata_qid,
    typeof work.image === "string" ? work.image : null,
    artist ? `${title}, ${artist}`.toLowerCase() : null,
  ].filter(Boolean);
}

/* Put in a place what was chosen for it, or say why nothing was. */
function show(one, { once }) {
  const { place, door, works, chosen } = one;
  one.settled = true;
  place.classList.remove("way-waiting");
  place.closest(".way").classList.toggle("way-named", once && !chosen);
  if (chosen) {
    fill(place, picture(chosen, { alt: "", sizes: "(max-width: 52rem) 45vw, 14rem" }));
  } else if (once) {
    // On the ground a picture with no colour of its own hangs on, so it stands with them as one of them.
    const { ground, ink, muted } = roomFor(null);
    const plate = el("span", { class: "way-plate" }, [
      el("span", { class: "way-plate-name", text: door.name }),
      works ? null : el("span", { class: "way-plate-why", text: UNANSWERED }),
    ]);
    plate.style.cssText = `background:${ground};color:${ink};--ink-muted:${muted}`;
    fill(place, plate);
  } else {
    // Not the shared "No picture", which is said of a work: this is of a topic.
    fill(place, el("span", { class: "way-none", text: works ? "No picture found" : UNANSWERED }));
  }
}
