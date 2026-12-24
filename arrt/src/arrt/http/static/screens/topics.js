/* Topics — the periods, movements, subjects and media your works are in, and the
 * artists who made them, each as a picture of what it means.
 *
 * Every topic the library's works are in, by kind, with how many, and a search of
 * Wikidata for any other. Beside them the centuries from the 13th to the 21st and a
 * short list of movements, whether or not a work is in them (the server's
 * `OFFERED_TOPICS`), so a curator need not know a period's name to open it.
 *
 * **The library's half is drawn first and never waits.** `GET /api/topics` reads the
 * facet rows and asks no registry. A picture that only Wikidata has is asked for
 * after the page is drawn, into a place already kept for it (`core/ways.js`).
 *
 * **Every string from the registry is untrusted text.** Labels and descriptions
 * reach the page through `el`'s `text`. */

import { api } from "../core/api.js";
import { counted } from "../core/counting.js";
import { TOPIC_KINDS, topicKinds, topicName, topicYears } from "../core/registry.js";
import { el, emptyState, fill, render } from "../core/render.js";
import { go, link } from "../core/router.js";
import { state } from "../core/state.js";
import { artistWay, onOnePage, topicWay, ways } from "../core/ways.js";

/* What the search says when its request failed outright, rather than answering with
 * a state of its own: the server's own sentence for an outage. */
const UNAVAILABLE = "Wikidata could not be asked just now. Try again later.";

/* How many artists are shown here; the rest are on their own page. */
const ARTISTS = 12;

export async function viewTopics(generation) {
  // `find`, not `q`: the masthead's box shows `q` on every page, and this is
  // not a search of the artworks it would claim.
  const query = (state.params.find || "").trim();
  const [listing, artists] = await Promise.all([
    api("/api/topics"),
    // The artists are a second way in: a page of topics is whole without them.
    api("/api/artists").then((answer) => answer.artists, () => []),
  ]);
  const configured = listing.state === "known";
  const found = el("section", { class: "topic-found", "aria-labelledby": "topic-search" });
  const held = listing.kinds.some((group) => group.topics.length);
  // With nothing held, only the kinds the server offers topics of: the empty
  // state says once that no work is in a topic, rather than once per kind.
  const page = onOnePage();
  const groups = held
    ? listing.kinds.map((group) => kindSection(group, page))
    : listing.kinds.filter((group) => offeredOf(group).length).map((group) => kindSection(group, page, { libraryEmpty: true }));
  // A search that can only answer "not configured" is a dead end, so it is not
  // offered then (`information-architecture.md` § A control never offers a dead end).
  render(
    generation,
    el("header", { class: "page-head" }, [el("h1", { text: "Topics" }), configured ? searchForm(query) : null]),
    // Said first, and only when it is so: without a registry the groups hold
    // what an earlier configuration recorded, and nothing renews them.
    configured ? null : el("p", { class: "note", text: listing.note }),
    configured && query ? found : null,
    held
      ? null
      : emptyState(
          "None of your works is in a topic yet.",
          "A work's topics are read from Wikidata once it, or its artist, is matched to a Wikidata item.",
        ),
    ...groups,
    artistsSection(artists, page),
  );
  if (configured && query) await paintFound(found, query);
}

/* One kind's topics, by name, each opening its page, with how many of your works
 * are in it. */
function kindSection(group, page, { libraryEmpty = false } = {}) {
  const words = TOPIC_KINDS[group.kind] || [group.kind, group.kind];
  const id = `topics-${group.kind}`;
  const offers = offeredOf(group);
  return el("section", { class: "passage", "aria-labelledby": id }, [
    el("header", { class: "passage-head" }, [
      el("h2", { id, text: words[1] }),
      group.topics.length || libraryEmpty ? null : el("p", { text: `None of your works is in a ${words[0]}.` }),
    ]),
    group.topics.length ? ways(group.topics.map(topicWay), { class: "topic-held" }, page) : null,
    offers.length ? el("h3", { class: "ways-more", text: offeredHeading(group) }) : null,
    offers.length ? ways(offers.map(topicWay), { class: "topic-offered" }, page) : null,
  ]);
}

/* The artists with the most of your works. */
function artistsSection(artists, page) {
  if (!artists.length) return null;
  const most = [...artists].sort((a, b) => b.held - a.held).slice(0, ARTISTS);
  return el("section", { class: "passage", "aria-labelledby": "topics-artist" }, [
    el("header", { class: "passage-head" }, [
      el("h2", { id: "topics-artist", text: "Artists" }),
      artists.length > most.length ? link({ view: "artist" }, { class: "action quiet", text: `All ${counted(artists.length, "artist")}` }) : null,
    ]),
    ways(most.map(artistWay), { class: "topic-artists" }, page),
  ]);
}

/* The topics the server offers of a kind whether or not a work is in them:
 * the centuries from the 13th to the 21st and a short list of movements, so S12
 * can open the 16th century without its name being typed. The server leaves out
 * any already listed above with a count, and offers none without Wikidata. */
function offeredOf(group) {
  return group.offered || [];
}

/* What the offered list is headed: "Centuries", or "Other centuries" under the
 * ones your works are in. */
const OFFERED_WORDS = { period: "centuries", movement: "major movements" };

function offeredHeading(group) {
  const words = OFFERED_WORDS[group.kind] || (TOPIC_KINDS[group.kind] || [group.kind, group.kind])[1].toLowerCase();
  return group.topics.length ? `Other ${words}` : words.charAt(0).toUpperCase() + words.slice(1);
}

/* *Find a topic*: any period, movement, subject or medium Wikidata knows, not
 * only those your works are in. A navigation, so the search is in the address
 * and Back undoes it, as the masthead's is. */
function searchForm(query) {
  // Text, as every other field on a page here is, so it takes their styling.
  const field = el("input", { type: "text", id: "topic-search-words", autocomplete: "off", value: query });
  const form = el("form", { class: "row topic-search", role: "search", "aria-label": "Topics Wikidata knows" }, [
    el("div", { class: "field" }, [el("label", { for: "topic-search-words", text: "Find a topic" }), field]),
    el("button", { class: "action", type: "submit", text: "Find" }),
  ]);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    go("topics", null, { find: field.value.trim() });
  });
  return form;
}

async function paintFound(section, query) {
  const heading = el("h2", { id: "topic-search", text: `Topics Wikidata finds for “${query}”` });
  fill(section, heading, el("p", { class: "muted", "aria-live": "polite", text: "Asking Wikidata…" }));
  let answer;
  try {
    answer = await api(`/api/registry/topics?q=${encodeURIComponent(query)}`);
  } catch (failure) {
    answer = { state: "unavailable", note: UNAVAILABLE, topics: [] };
  }
  if (!section.isConnected) return;
  if (answer.state !== "known") {
    fill(section, heading, el("p", { class: "note", text: answer.note }));
    return;
  }
  fill(section,
    heading,
    answer.topics.length
      ? el("ul", { class: "results-list" }, answer.topics.map((topic) =>
          el("li", {}, [
            link({ view: "topic", id: topic.qid }, { class: "row-title", text: topicName(topic.label, topic.qid) }),
            el("span", { class: "muted", text: ` — ${[topicKinds(topic.kinds), topicYears(topic)].filter(Boolean).join(", ")}` }),
            // What tells six *Impressionism*s apart: the music one, the Greek one.
            topic.description ? el("p", { class: "muted", text: topic.description }) : null,
          ]),
        ))
      : el("p", { class: "muted", text: `Wikidata has no period, movement, subject or medium called “${query}”.` }),
  );
}
