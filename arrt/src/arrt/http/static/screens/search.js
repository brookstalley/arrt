/* What a few words find: a wall of pictures, the one everybody means first.
 *
 * For somebody who half remembers a picture and types what they remember. **The work
 * their words name stands first, and large, in a room of its own**; which one that is,
 * the server says (`named`, `library/naming.py`). Everything else hangs below it on one
 * wall: theirs first, then the world's, the best known first, each with its artist, its
 * year and *Keep*. What nobody has a picture of follows as words, and at the foot are the
 * artists and the topics the words found. **When the words are somebody's name**, or a
 * topic's, and no work's, the way to their page is the first line.
 *
 * Their collection is searched by what a work *is* as well as by name (`/api/search`):
 * "Japanese", "orange", "1950s". A work found that way says what matched, since its title
 * does not, and one where the words were only written about it hangs last of all.
 *
 * **What is theirs never waits long for Wikidata, and nothing moves under the eye.** The
 * wall is hung whole when Wikidata answers in `SOON_MS`. When it does not, theirs is hung
 * without it and the rest is added below; the foot waits for that, since it would only be
 * pushed down. **Theirs waits a little longer where the words name none of it**
 * (`LATEST_MS`): hung first, a Bosch that has an Adam in it stands over *The Creation of
 * Adam* for good. The page says meanwhile that Wikidata is asked.
 *
 * Reached by Enter in the search box and by the dropdown's last row, so it returns to the
 * page it was opened from. Nothing on it spends: *Ask about* fills in Ask and does not
 * start it. Every string from the registry is untrusted text, shown as text. */

import { api } from "../core/api.js";
import { number } from "../core/counting.js";
import { hangLess, hangMore } from "../core/hang.js";
import { label } from "../core/label.js";
import { offeredThemes } from "../core/membership.js";
import { asShown } from "../core/met.js";
import { picture } from "../core/picture.js";
import { lifeDates, namedOne, reviewMark, topicKinds, topicName } from "../core/registry.js";
import { el, fill, render } from "../core/render.js";
import { room } from "../core/room.js";
import { backRow, link, setTitle } from "../core/router.js";
import { asksWikidata, fold } from "../core/search.js";
import { selectionMode } from "../core/selecting.js";
import { state } from "../core/state.js";
import { asHung, isHeld, isPictured, keep, standing, theirWork, tick, unseenList } from "../core/theirs.js";
import { toolbar } from "../core/toolbar.js";
import { roomFromPicture } from "../core/unheld.js";

/* How many of the collection's works the page hangs. Collection, one press away, has the
 * rest and the tools to act on them. */
const WORKS_SHOWN = 50;

/* How long the page waits for Wikidata before it is drawn without it, in milliseconds. */
const SOON_MS = 900;

/* How long it waits where theirs only has the words in it. Ten searches nobody had made
 * before took 0.8 to 1.3 seconds (2026-12-24). */
const LATEST_MS = 2500;

const passed = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/* A picture on the wall is large enough to know it by, in rem. */
const TALL = 16;

const NOT_SEARCHED = "Wikidata could not be searched just now.";

export async function viewSearch(generation) {
  const query = (state.params.q || "").trim();
  if (!query) {
    render(generation, backRow(), el("h1", { text: "Search" }), el("p", { class: "note", text: "Type in the search box above to search." }));
    return;
  }
  const registry = { found: null, topics: null };
  const soon = passed(SOON_MS);
  const latest = passed(LATEST_MS);
  const asked = api(`/api/registry/search?q=${encodeURIComponent(query)}&wide=true`)
    .catch(() => ({ state: "unavailable", note: NOT_SEARCHED, artists: [], works: [] }))
    .then((answer) => (registry.found = answer));
  // Below the registry's floor the search of works says so itself; topics are not asked for.
  const topicsAsked = (
    asksWikidata(query)
      ? api(`/api/registry/topics?q=${encodeURIComponent(query)}`).catch(() => ({ state: "unavailable", note: "Wikidata's topics could not be searched just now.", topics: [] }))
      : Promise.resolve({ state: "known", note: null, topics: [] })
  ).then((answer) => (registry.topics = answer));
  const [page, people, ours, themes] = await Promise.all([
    api(`/api/search?q=${encodeURIComponent(query)}&limit=${WORKS_SHOWN}`),
    api(`/api/artists?q=${encodeURIComponent(query)}`),
    // Their topics fail on their own: the pictures still hang, and the foot says so.
    api("/api/topics").catch(() => null),
    // What a selection can be added to. Without it nothing of theirs can be ticked: a
    // picker holding only *New theme…* would make a second theme of one they have.
    api("/api/themes").catch(() => null),
  ]);
  const library = libraryOf(query, page, people, ours);
  await Promise.race([asked, soon]);

  const drawn = draw(generation, query, library, themes, registry);
  if (!registry.found && !theirsIsMeant(query, library)) await Promise.race([asked, latest]);
  drawn.hang();
  if (!registry.found) {
    await asked;
    drawn.answered();
  }
  await topicsAsked;
  drawn.topicsAnswered();
}

/* What the collection has, in the shape Wikidata's half is in. */
function libraryOf(query, page, people, ours) {
  const topics = (ours ? ours.kinds : []).flatMap((group) => group.topics.map((topic) => ({ ...topic, kinds: [group.kind] })));
  return {
    works: page.works.map(({ work, matched, named }) => ({
      ...work,
      held_artwork_ids: [work.artwork_id],
      pictured_artwork_id: work.image && work.image.available ? work.artwork_id : null,
      matched,
      named,
    })),
    total: page.total,
    // What the same words find in Collection, which reads names and text alone.
    byWords: page.by_words,
    artists: people.artists.map(({ artist }) => ({ id: artist.artist_id, name: artist.name, life: lifeDates(artist), held: true })),
    topics: topics.filter((topic) => fold(topic.label).includes(fold(query))),
    // Every topic a work of theirs is in, by whatever name the words found it.
    topicIds: new Set(topics.map((topic) => topic.qid)),
    topicsFailed: !ours,
  };
}

/* The page, and what adds to it as Wikidata answers. */
function draw(generation, query, library, themes, registry) {
  const said = el("p", { class: "page-facts", "aria-live": "polite" });
  const ask = el("div");
  const meant = el("div", { class: "search-meant" });
  const pictures = el("div", { class: "search-pictures" });
  const words = el("div", { class: "search-words" });
  const foot = el("div", { class: "search-foot" });
  // No filter, so *Select all* ticks the works on the page and no more.
  const selection = selectionMode({
    held: themes ? { themes: offeredThemes(themes), hang: true, filter: null, total: 0, onArchived: (ids) => takeDown(ids) } : null,
    notHeld: {},
  });
  let wall = null;
  let lead = null;
  let shown = [];
  let named = [];
  let topicsDrawn = false;

  const paintWords = () => {
    const unseen = shown.filter((work) => !isPictured(work));
    const after = Boolean(pictures.firstElementChild);
    fill(words, unseen.length ? unseenList(unseen, { after, selection, ticksHeld: true, why: whyHere, words: "with no picture" }) : null, intoCollection(query, library));
  };
  /* Hang `works` after what hangs already, `first` in a room of its own before them. */
  const add = (works, first) => {
    shown = [...shown, ...works];
    if (first) {
      lead = first;
      pictures.append(leadRoom(first, selection));
      // What came before the room keeps its wall, and what follows it has its own.
      wall = null;
    }
    const hung = works.filter((work) => work !== first && isPictured(work));
    if (wall) hangMore(wall, hung.map(asHung));
    else if (hung.length) {
      [wall] = theirWork(hung, { name: lead ? "More that was found" : "What was found", selection, ticksHeld: true, why: whyHere, height: TALL });
      pictures.append(wall);
    }
    paintWords();
  };
  const say = () => {
    const { words: line, nothing } = saying(query, library, registry, shown);
    if (said.textContent !== line) said.textContent = line;
    fill(ask, nothing ? link({ view: "ask", params: { term: query } }, { class: "action", text: `Ask about “${query}”` }) : null);
  };
  // Words that name a work are not asking for whoever else has that name.
  const paintMeant = () => {
    named = lead ? [] : whatIsMeant(query, library, registry);
    fill(meant, ...named.map(wayTo));
  };
  const paintFoot = () => {
    const above = new Set(named.map(({ id }) => id));
    fill(foot, artistsFound(library, registry.found, above), topicsFound(library, registry.topics, above));
  };
  const takeDown = (ids) => {
    for (const hang of pictures.querySelectorAll(".hang")) hangLess(hang, ids);
    if (lead && ids.includes(heldId(lead))) {
      pictures.querySelector(".search-lead").remove();
      lead = null;
    }
    const before = shown.length;
    shown = shown.filter((work) => !ids.includes(heldId(work)));
    library.total -= before - shown.length;
    paintWords();
    say();
  };

  setTitle(generation, `Results for “${query}”`);
  render(
    generation,
    backRow(),
    el("header", { class: "page-head search-head" }, [el("h1", { text: `Results for “${query}”` }), said, toolbar({ selection })]),
    meant,
    pictures,
    words,
    ask,
    foot,
  );

  say();

  return {
    /* What there is to hang by now: theirs, and Wikidata's where it has answered. */
    hang() {
      if (!foot.isConnected) return;
      const all = inOrder(library, registry.found);
      add(all, leadOf(all));
      paintMeant();
      if (registry.found) {
        paintFoot();
        topicsDrawn = Boolean(registry.topics);
      }
      say();
    },
    /* Wikidata's works and artists, after a page that was drawn without them. */
    answered() {
      if (!foot.isConnected) return;
      const bare = !shown.length;
      const more = fromWikidata(registry.found, new Set(shown.map(heldId)));
      add(more, lead ? null : leadOf(more));
      // Over what hangs already it would push it down: whoever is meant is at the foot then.
      if (bare) paintMeant();
      paintFoot();
      say();
    },
    topicsAnswered() {
      if (topicsDrawn || !foot.isConnected) return;
      paintFoot();
      say();
    },
  };
}

/* -- the works ------------------------------------------------------------------------- */

const heldId = (work) => (isHeld(work) ? work.held_artwork_ids[0] : null);

/* Wikidata's works, without the ones `here` already, by the library's ids. */
function fromWikidata(found, here) {
  if (!found || found.state !== "known") return [];
  return found.works
    .filter((work) => !work.held_artwork_ids.some((id) => here.has(id)))
    .map((work) => ({ ...work, creators: work.creator ? [work.creator] : [] }));
}

/* Everything, in the order it hangs: theirs, the world's, and theirs again where the
 * words are only in what somebody wrote of it. */
function inOrder(library, found) {
  const all = fromWikidata(found, new Set());
  // How well a work is known, and so whether the start of its title means it, only Wikidata says.
  const meant = new Set(all.filter((work) => work.named).flatMap((work) => work.held_artwork_ids));
  const works = library.works.map((work) => ({ ...work, named: work.named || meant.has(work.artwork_id) }));
  const told = works.filter((work) => work.matched.length && work.matched.every(({ kind }) => kind === "description"));
  const here = new Set(works.map((work) => work.artwork_id));
  const more = all.filter((work) => !work.held_artwork_ids.some((id) => here.has(id)));
  return [...works.filter((work) => !told.includes(work)), ...more.filter(isHeld), ...more.filter((work) => !isHeld(work)), ...told];
}

/* The work the words name, theirs before another; null when they name none. One nobody has
 * a picture of cannot stand in a room. */
function leadOf(works) {
  const named = works.filter((work) => work.named && isPictured(work));
  return named.find(isHeld) || named[0] || null;
}

function leadRoom(work, selection) {
  const seen = asHung(work);
  const frame = picture(seen, { eager: true, sizes: "(max-width: 52rem) 100vw, 60vw" });
  const image = frame.querySelector("img");
  const id = heldId(work) || work.qid;
  const known = isHeld(work) ? null : () => asShown(seen, image);
  const node = room(
    seen.mat,
    [
      link({ view: "work", id, known }, { class: "search-lead-way" }, [frame]),
      label(seen, {
        kicker: whyHere(work),
        sentences: 1,
        acts: [
          keep(work, { className: "action" }),
          link({ view: "work", id, known }, { class: isHeld(work) ? "action" : "action quiet", text: "More about it", "aria-label": `More about ${seen.title}` }),
          tick(work, selection, { held: true, words: "Select" }),
        ],
      }),
    ],
    { class: "room-work search-lead" },
  );
  roomFromPicture(seen, frame);
  return node;
}

/* Where it stands with them, and what of it the words found where that was not its name. */
const whyHere = (work) => [standing(work), ...(work.matched || []).map(matchWords)].filter(Boolean).join(" · ") || null;

const matchWords = ({ kind, value }) => (kind === "description" ? `“${value}” in its description` : value);

/* The way to their matches in Collection, whose page has the tools to act on them. It
 * finds by name and text alone, so the link says how many it will show; and where more
 * were found than hang here, each thing they were found by that Collection can be narrowed
 * to is a way to the rest. */
const NARROWS = ["movement", "subject", "palette"];

function intoCollection(query, library) {
  if (!library.works.length) return null;
  const more = library.total > library.works.length;
  const ways = [];
  if (library.byWords) {
    const all = library.byWords === library.total;
    const text = !all ? `${number(library.byWords)} by their words in Collection` : library.total > 1 ? `All ${number(library.total)} in Collection` : "Open in Collection";
    ways.push(link({ view: "collection", params: { q: query } }, { class: "link", text }));
  }
  if (more) {
    const by = new Map(library.works.flatMap((work) => work.matched).filter((match) => NARROWS.includes(match.kind)).map((match) => [`${match.kind} ${match.value}`, match]));
    // Escaped once here and once by the link, as `core/narrowing.js` keeps a value in the address.
    for (const { kind, value } of by.values()) ways.push(link({ view: "collection", params: { [kind]: encodeURIComponent(value) } }, { class: "link", text: `${value} in Collection` }));
  }
  if (!more && !ways.length) return null;
  return el("p", { class: "muted search-into" }, [
    more ? `Your collection has ${number(library.total)} matching works; the first ${number(library.works.length)} are here. ` : "",
    ...ways.flatMap((way, index) => (index ? [" · ", way] : [way])),
  ]);
}

/* -- what the page says it found -------------------------------------------------------- */

/* The one line under the page's name: `{ words, nothing }`, `nothing` that no search found
 * anything at all, which is when asking in words is the way on. */
function saying(query, library, { found, topics }, shown) {
  // Every match of theirs, hung here or not, and the ones only Wikidata's words found.
  const yours = library.total + shown.filter((work) => isHeld(work) && !work.matched).length;
  const others = shown.filter((work) => !isHeld(work)).length;
  const have = yours ? `${number(yours)} in your collection` : null;
  if (!found) return { words: have ? `${have}. Asking Wikidata for more…` : "Asking Wikidata…" };
  if (found.state === "too_short") return { words: [have && `${have}.`, "Wikidata is searched from three letters."].filter(Boolean).join(" ") };
  if (found.state !== "known") return { words: [have && `${have}.`, found.note || NOT_SEARCHED].filter(Boolean).join(" ") };
  // How many more is not said: Wikidata is asked for so many and no further.
  if (others && have) return { words: `${have}, then the best known elsewhere.` };
  if (others) return { words: others === 1 ? "It is not in your collection yet." : "None of these is in your collection yet." };
  if (have) return { words: `${have}, and nothing more was found.` };
  const beside = artistsOf(library, found).length + topicsOf(library, topics).length;
  if (beside || !topics) return { words: `No work was found for “${query}”.` };
  return { words: `Nothing was found for “${query}”.`, nothing: true };
}

/* -- somebody, or something, by that name ----------------------------------------------- */

/* The artists found, theirs first and each once. */
function artistsOf(library, found) {
  const shown = new Set(library.artists.map((artist) => artist.id));
  const more = (found && found.state === "known" ? found.artists : [])
    .filter((person) => !person.artist_id || !shown.has(person.artist_id))
    .map((person) => ({
      id: person.artist_id || person.qid,
      name: namedOne(person.name, person.qid),
      life: lifeDates(person),
      held: Boolean(person.artist_id),
      inReview: person.artist_id ? null : person.in_review || null,
    }));
  return [...library.artists, ...more.filter((artist) => artist.held), ...more.filter((artist) => !artist.held)];
}

/* The topics found, the ones works of theirs are in first and each once. */
function topicsOf(library, topics) {
  const shown = new Set(library.topics.map((topic) => topic.qid));
  const more = (topics && topics.state === "known" ? topics.topics : []).filter((topic) => !shown.has(topic.qid));
  const row = (topic) => ({
    id: topic.qid,
    name: topicName(topic.label, topic.qid),
    kinds: topicKinds(topic.kinds),
    // What tells six *Impressionism*s apart.
    description: topic.description || null,
    held: library.topicIds.has(topic.qid),
  });
  const rows = [...library.topics, ...more].map(row);
  return [...rows.filter((topic) => topic.held), ...rows.filter((topic) => !topic.held)];
}

/* Whom, and what, the words are the name of: at most one artist and one topic. */
function whatIsMeant(query, library, registry) {
  const artist = whoIsMeant(query, library, registry.found);
  const topic = topicsOf(library, registry.topics).find(({ name }) => fold(name) === fold(query));
  return [artist && { ...artist, view: "artist" }, topic && { ...topic, view: "topic" }].filter(Boolean);
}

/* Whether what they have answers to the words by name, so that nothing of Wikidata's would hang before it. */
const theirsIsMeant = (query, library) => library.works.some((work) => work.named) || Boolean(whoIsMeant(query, library, null));

const wordsOf = (text) => fold(text).match(/[\p{L}\p{N}]+/gu) || [];

/* The one artist found whose name holds every word; of several, the one who made at least
 * half of the works found, and nobody when none did. */
function whoIsMeant(query, library, found) {
  const asked = wordsOf(query);
  const naming = artistsOf(library, found).filter(({ name }) => asked.length && asked.every((word) => wordsOf(name).includes(word)));
  if (naming.length < 2) return naming[0] || null;
  const works = inOrder(library, found);
  const made = ({ id }) => works.filter((work) => [work.artist, ...(work.creators || [])].some((maker) => maker && [maker.artist_id, maker.qid].includes(id))).length;
  return naming.find((artist) => made(artist) && made(artist) * 2 >= works.length) || null;
}

const opens = ({ view, id, name, life }, attrs, children) => link({ view, id, known: view === "artist" ? () => ({ name, life }) : null }, { text: name, ...attrs }, children);

function wayTo(found) {
  const more = [found.view === "artist" ? found.life : found.kinds, found.held ? "in your collection" : null].filter(Boolean).join(" · ");
  return el("p", {}, [opens(found, {}), more ? el("span", { class: "muted", text: ` ${more}` }) : null, found.inReview ? reviewMark(found.inReview) : null]);
}

const listed = (id, heading, rows, note = null) =>
  rows.length || note
    ? el("section", { "aria-labelledby": id }, [el("h2", { id, text: heading }), rows.length ? el("ul", { class: "results-list" }, rows) : null, note ? el("p", { class: "muted", text: note }) : null])
    : null;

function artistsFound(library, found, above) {
  const rows = artistsOf(library, found)
    .filter(({ id }) => !above.has(id))
    .map((artist) =>
      el("li", {}, [
        opens({ ...artist, view: "artist" }, { class: "row-title" }),
        artist.life || artist.held ? el("span", { class: "muted", text: ` ${[artist.life, artist.held ? "in your collection" : null].filter(Boolean).join(" · ")}` }) : null,
        artist.inReview ? reviewMark(artist.inReview) : null,
      ]),
    );
  return listed("results-artists", "Artists", rows);
}

function topicsFound(library, topics, above) {
  const rows = topicsOf(library, topics)
    .filter(({ id }) => !above.has(id))
    .map((topic) =>
      el("li", {}, [
        opens({ ...topic, view: "topic" }, { class: "row-title" }),
        el("span", { class: "muted", text: ` ${[topic.kinds, topic.description, topic.held ? "in your collection" : null].filter(Boolean).join(" · ")}` }),
      ]),
    );
  const failed = library.topicsFailed ? "Your topics could not be listed just now." : topics && topics.state !== "known" && topics.state !== "not_configured" ? topics.note : null;
  return listed("results-topics", "Topics", rows, failed);
}
