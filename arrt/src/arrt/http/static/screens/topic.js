/* One topic (`#topic/<qid>`), browsed like a genre: a large picture of what it is, a
 * sentence about it, what you have of it, and the works it is known for that you do
 * not, each with Keep.
 *
 * **Shown as pictures, or as a list** (`?as=list`): the list is every work with its
 * state in a table, and is where *Select* is, for getting twenty works into a theme
 * of their own, hanging them, or archiving them. Its ticked works are got into a theme
 * named after the topic by default.
 *
 * **The library's half is drawn first and never waits.** `GET /api/topics/<qid>` reads
 * the facet rows. Wikidata's half is three separate requests, asked after the page is
 * drawn, each filling its own place and saying why when it cannot: a period's works
 * took 7 to 26 seconds to ask for (`wikidata-findings.md` § Topics). The works are
 * streamed, so they are drawn when their ranking lands rather than after their makers.
 *
 * **Every string from the registry is untrusted text.** Labels, descriptions, titles
 * and names reach the page through `el`'s `text`; the only link out is built from a QID
 * checked against `Q` and digits, never from a URL. */

import { thumbnailOf } from "../core/addresses.js";
import { api, apiLines } from "../core/api.js";
import { noPicture, workName } from "../core/badges.js";
import { counted, number } from "../core/counting.js";
import { hang, hangMore } from "../core/hang.js";
import { keepControl } from "../core/keeping.js";
import { calledOf, factsOf } from "../core/label.js";
import { offeredThemes } from "../core/membership.js";
import { asShown } from "../core/met.js";
import { picture, standsForIt } from "../core/picture.js";
import {
  gettable,
  isQid,
  lifeDates,
  named,
  personLink,
  stateMark,
  topicKinds,
  topicName,
  topicYears,
  byCell,
  listHeadings,
  wikidataLink,
  workCell,
  workLink,
  workState,
  yearCell,
} from "../core/registry.js";
import { el, fill, meanwhile, render } from "../core/render.js";
import { room, setRoom } from "../core/room.js";
import { backRow, link, notFound, setTitle } from "../core/router.js";
import { selectionMode } from "../core/selecting.js";
import { state } from "../core/state.js";
import { toolbar } from "../core/toolbar.js";
import { roomFromPicture } from "../core/unheld.js";

/* What a section says when its request failed outright, rather than answering
 * with a state of its own. The server's own sentence for an outage, so the
 * page reads the same whichever of the two it was. */
const UNAVAILABLE = "Wikidata could not be asked just now. Try again later.";

/* How many of your works are hung before the rest are asked for: a medium can be in
 * every one of two thousand. */
const HUNG = 24;

const pictured = (work) => Boolean(work.image && work.image.available);
const isHeld = (work) => (work.held_artwork_ids || []).length > 0;

export async function viewTopic(qid, generation) {
  const asList = state.params.as === "list";
  // What a held selection can be added to, asked beside the topic. Without it
  // the held half is not offered: a picker holding only *New theme…* would make
  // a second theme of one the curator already has.
  const themesAsked = asList ? api("/api/themes").catch(() => null) : null;
  let page;
  try {
    page = await api(`/api/topics/${encodeURIComponent(qid)}`);
  } catch (failure) {
    // Only the refusal says the address is wrong; a fault is the error banner's.
    if (failure.status !== 400) throw failure;
    render(
      generation,
      ...notFound("That is not a topic's address", "A topic is addressed by its Wikidata item, a Q and digits. The topics your works are in are listed together."),
    );
    return;
  }
  const opens = opening(page);
  const worksSection = asking("representative-works", "Representative works");
  const artistsSection = asking("topic-artists", "Artists");
  setTitle(generation, opens.name.textContent);
  const as = el("div", { class: "topic-as" }, [
    link(
      { view: "topic", id: qid, params: { ...state.params, as: asList ? "" : "list" } },
      { "data-focus-key": "topic-as", text: asList ? "Show as pictures" : "Show as a list" },
    ),
  ]);
  const heldGrid = el("ul", { class: "grid" });
  // Where the selection's toggle and bar go once the works to tick have arrived.
  const toggleSlot = el("span");
  render(
    generation,
    opens.room,
    as,
    asList ? toggleSlot : null,
    asList ? heldSection(page.works, heldGrid) : heldHung(page.works),
    worksSection,
    artistsSection,
  );

  meanwhile(generation, () => fillIn({ page, opens, worksSection, artistsSection, asList, heldGrid, toggleSlot, themesAsked, generation }));
}

/* What Wikidata says of the topic, once the page is drawn. */
async function fillIn({ page, opens, worksSection, artistsSection, asList, heldGrid, toggleSlot, themesAsked, generation }) {
  // All three at once, each into its own section. The
  // works wait for the head as well: a period's are headed with its years, and
  // a Get from them is named after the topic.
  const ask = (path, empty) =>
    api(path).catch(() => ({ state: "unavailable", note: UNAVAILABLE, ...empty }));
  const base = `/api/topics/${encodeURIComponent(page.qid)}`;
  const headAsked = ask(`${base}/registry`, {});
  const artistsAsked = ask(`${base}/artists`, { artists: [] });
  // Local and quick, and asked at the start; awaited here, after Wikidata has
  // been asked, so the slow questions are not held behind it.
  const themes = await themesAsked;
  // The works are streamed, a line as each of Wikidata's answers lands: the
  // ranked works first, their makers after (`get_topic_works`). Each line is
  // the whole section so far and is painted as it comes, once the head is
  // known; the last says it is complete, and a stream that ends short of that
  // is an outage, said as one.
  let known = null;
  let works = null;
  // The list's one selection (`core/selecting.js`), made once the works to
  // tick are whole, since a Get from them is named after the topic: held works
  // to add to a theme or archive, the rest to get. Made on every ending,
  // Wikidata's outage included, so the held half never waits on Wikidata to
  // be offered.
  let selection = null;
  const showWorks = () => {
    if (!works || !worksSection.isConnected) return;
    opens.show(works);
    if (!known) return;
    const arriving = works.state === "known" && !works.complete;
    if (!asList) {
      hangWorks(worksSection, known, works);
      return;
    }
    if (!arriving && !selection) {
      selection = topicSelection(page.works, heldGrid, themes, defaultName(page, known));
      if (toggleSlot.isConnected) toggleSlot.replaceWith(toolbar({ selection }));
    }
    listWorks(worksSection, known, works, arriving ? null : selection);
  };
  const unavailable = { state: "unavailable", note: UNAVAILABLE, works: [], complete: true };
  const worksAsked = apiLines(`${base}/works`, (line) => {
    works = line;
    showWorks();
  })
    .then(() => {
      if (!works || !works.complete) throw new Error("the works' answer ended before its last line");
    })
    .catch(() => {
      works = unavailable;
      showWorks();
    });
  await Promise.all([
    (async () => {
      known = await headAsked;
      if (!opens.room.isConnected) return;
      opens.tell(known);
      if (known.state === "known") setTitle(generation, opens.name.textContent);
      showWorks();
      await worksAsked;
    })(),
    (async () => {
      const people = await artistsAsked;
      if (!artistsSection.isConnected) return;
      paintArtists(artistsSection, people);
    })(),
  ]);
}

/* -- what it opens on ----------------------------------------------------------------- */

/* The topic's own room: a picture of what it is beside its name. One of yours at once
 * where you have one, on its mat; otherwise the best known that Wikidata has a picture
 * of, whose place is kept until it comes and whose colour follows it. `tell(known)` adds what
 * Wikidata says of the topic, and `show(works)` finds the picture among its works: from the
 * first line of them where one may stand there (`standsForIt`), and otherwise from the last,
 * by which Commons has said what the newer pictures are of. The one that stands stays. */
function opening(page) {
  // The server's QID, which it has checked; checked again here because it is
  // about to become part of an address out.
  const item = isQid(page.qid) ? page.qid : null;
  // Never the bare item: until a name arrives the page is "Topic", as its
  // route is, and the name replaces it in the heading and the tab.
  const name = el("h1", { class: "topic-name", text: page.label ? topicName(page.label, page.qid) : "Topic" });
  const kind = el("p", { class: "topic-kind" });
  const about = el("div", { class: "topic-about" });
  const place = el("div", { class: "topic-picture" });
  const shown = el("p", { class: "topic-shown" });
  const wander = el("div", { class: "label-acts" });
  const showKind = (kinds, years) => {
    const words = topicKinds(kinds);
    kind.textContent = [words && words.charAt(0).toUpperCase() + words.slice(1), years].filter(Boolean).join(", ");
  };
  showKind(page.kinds, null);
  const node = room(
    null,
    [
      backRow(),
      el("div", { class: "topic-open" }, [
        place,
        el("div", { class: "topic-words" }, [
          kind,
          name,
          about,
          el("p", { class: "topic-count", text: page.works.length ? `You have ${counted(page.works.length, "work")} of it.` : "You have nothing of it yet." }),
          wander,
          shown,
          item ? el("p", { class: "topic-out" }, [wikidataLink(item, "On Wikidata")]) : null,
        ]),
      ]),
    ],
    { class: "topic-room" },
  );
  // The work it opens on, once there is one.
  let standing = null;
  const credit = (work, id) =>
    fill(shown, "Shown: ", link({ view: "work", id, known: id === work.qid ? () => asShown(work, place.querySelector("img")) : null }, { text: calledOf(work) }));
  const stand = (work) => {
    standing = work;
    const frame = picture(work, { eager: true });
    fill(place, frame);
    const held = work.artwork_id || (work.held_artwork_ids || [])[0];
    const id = held || work.qid;
    fill(wander, link({ view: "discover", params: { at: id } }, { class: "action", text: "Wander from here" }));
    credit(work, id);
    if (work.mat) setRoom(node, work.mat);
    else roomFromPicture(work, frame);
  };
  const mine = page.works.find(pictured);
  if (mine) stand(mine);
  else place.append(el("p", { class: "topic-waiting", "aria-live": "polite", text: "Finding a picture of it…" }));
  return {
    room: node,
    name,
    tell(known) {
      if (known.state !== "known") {
        fill(about, el("p", { class: "note", text: known.note }));
        return;
      }
      name.textContent = topicName(known.label, page.qid);
      showKind(known.kinds, topicYears(known));
      fill(about, known.description ? el("p", { text: sentence(known.description) }) : null);
    },
    show(works) {
      if (standing) {
        // Who made it is known a while after what it is.
        const again = works.complete && standing !== mine && works.works.find((work) => work.qid === standing.qid);
        if (again) credit(again, (again.held_artwork_ids || [])[0] || again.qid);
        return;
      }
      const theirs = works.works.find(standsForIt);
      if (theirs) stand(theirs);
      else if (works.complete) place.querySelector(".topic-waiting").textContent = "No picture of it was found.";
    },
  };
}

/* Wikidata's description of a topic, which it writes as a phrase, set as a sentence. */
function sentence(words) {
  const said = words.trim();
  return `${said.charAt(0).toLocaleUpperCase("en")}${said.slice(1)}${/[.!?…]$/.test(said) ? "" : "."}`;
}

function asking(id, title) {
  return el("section", { class: "passage", "aria-labelledby": id }, [
    passageHead(id, title),
    el("p", { class: "muted topic-space", "aria-live": "polite", text: "Asking Wikidata…" }),
  ]);
}

function passageHead(id, title, words = null) {
  return el("header", { class: "passage-head" }, [el("h2", { id, text: title }), words ? el("p", { text: words }) : null]);
}

const NONE_HELD = "None of your works in circulation is in this topic.";

/* -- as pictures ------------------------------------------------------------------------ */

/* None is said in the room above, and not again under a heading of its own. */
function heldHung(works) {
  if (!works.length) return null;
  const hung = hang(works.slice(0, HUNG), { name: "In your collection" });
  const more = el("button", { type: "button", class: "action quiet", text: `Show all ${number(works.length)}` });
  more.addEventListener("click", () => {
    hangMore(hung, works.slice(HUNG));
    // To the first that came, which is where the person was reading to.
    hung.querySelectorAll("a.hang-link")[HUNG].focus();
    more.remove();
  });
  return el("section", { class: "passage", "aria-labelledby": "in-your-collection" }, [
    passageHead("in-your-collection", "In your collection"),
    hung,
    works.length > HUNG ? el("p", { class: "topic-more" }, [more]) : null,
  ]);
}

/* What the topic is known for and you do not have, the best known first: hung, each with
 * Keep, and by name those nobody has a picture of. No Keep until Wikidata has said who
 * made them, because the whole of this is drawn again then and one pressed would be lost. */
function hangWorks(section, known, view) {
  const heading = worksHeading(known);
  const words = !view.complete && view.state === "known" ? "Still asking Wikidata who made them…" : null;
  const head = passageHead("representative-works", heading, words);
  if (words) head.querySelector("p").setAttribute("aria-live", "polite");
  const none = nothingListed(view);
  if (none) {
    fill(section, head, none);
    return;
  }
  const theirs = view.works.filter((work) => !isHeld(work));
  const held = view.works.length - theirs.length;
  const seen = theirs.filter((work) => work.image);
  const unseen = theirs.filter((work) => !work.image);
  const at = section.contains(document.activeElement) ? document.activeElement.getAttribute("href") : null;
  fill(
    section,
    head,
    held ? el("p", { class: "muted", text: theirs.length ? `${counted(held, "more")} of its best known works ${held === 1 ? "is" : "are"} yours already.` : "You have every work it is best known for." }) : null,
    seen.length
      ? hang(seen, { name: heading, why: (work) => (work.wanted ? "On your Wanted list" : null), act: view.complete ? (work) => keepControl(offer(work)) : null })
      : null,
    unseen.length ? el("h3", { class: "ways-more", text: "No picture known" }) : null,
    unseen.length
      ? el("ul", { class: "topic-unseen" }, unseen.map((work) =>
          el("li", {}, [
            el("div", {}, [workLink(work), el("span", { class: "muted", text: [factsOf(work).artist, factsOf(work).date].filter(Boolean).map((fact) => `, ${fact}`).join("") })]),
            view.complete ? keepControl(offer(work)) : null,
          ]),
        ))
      : null,
  );
  // Drawn again under somebody reading along it: they stay where they were.
  if (at) {
    const again = [...section.querySelectorAll("a[href]")].find((node) => node.getAttribute("href") === at);
    if (again) again.focus({ preventScroll: true });
  }
}

function offer(work) {
  return { qid: work.qid, title: named(work.title, work.qid), state: work.state, in_review: null };
}

/* **A period's are headed with its years**, "Works from 1501–1600": a period's
 * works are matched by when they were made and nothing else, so *Las Meninas*
 * is a Dutch Golden Age work here, and the heading claims no more than that
 * (the owner's answer of 2026-10-02). Only when the period is the kind its works
 * were found by, which is the first the registry gives. */
function worksHeading(known) {
  const years = known.state === "known" && known.kinds[0] === "period" ? topicYears(known) : null;
  return years ? `Works from ${years}` : "Representative works";
}

/* What stands where the works would, when there are none: why, or that there are none. */
function nothingListed(view) {
  if (view.state !== "known") return el("p", { class: "note", text: view.note });
  if (!view.works.length) return el("p", { class: "muted", text: "Wikidata lists no works in this topic." });
  return null;
}

/* -- as a list --------------------------------------------------------------------------- */

/* The theme a Get from this page goes into unless the curator picks another:
 * one named after the topic (the owner's ruling, 2026-10-02). Wikidata's name
 * first, then the one the facets recorded; none when neither is readable, so
 * a QID never becomes a theme's name. */
function defaultName(page, known) {
  if (known.state === "known" && known.label && known.label !== page.qid) return known.label;
  if (page.label && page.label !== page.qid) return page.label;
  return null;
}

/* *In your collection*: your works in circulation in the topic, each opening its
 * page. Drawn before the selection exists; `topicSelection` adds the ticks. */
function heldSection(works, grid) {
  fill(grid, ...works.map(heldCard));
  return el("section", { class: "passage", "aria-labelledby": "in-your-collection" }, [
    passageHead("in-your-collection", "In your collection"),
    works.length ? grid : el("p", { class: "muted", text: NONE_HELD }),
  ]);
}

/* The selection over both halves, and a tick on each held card already drawn.
 * **No filter**: every held work in the topic is on the page, so *Select all*
 * ticks what is there. */
function topicSelection(heldWorks, grid, themes, name) {
  const selection = selectionMode({
    held:
      themes && heldWorks.length
        ? {
            themes: offeredThemes(themes),
            hang: true,
            filter: null,
            total: 0,
            // Archived works leave circulation, and so leave *In your collection*.
            onArchived: (ids) => {
              for (const artworkId of ids) {
                const card = grid.querySelector(`[data-artwork="${CSS.escape(artworkId)}"]`);
                if (card) card.remove();
              }
            },
          }
        : null,
    notHeld: { defaultName: name },
  });
  for (const work of heldWorks) {
    const box = selection.heldBox(work);
    const card = grid.querySelector(`[data-artwork="${CSS.escape(work.artwork_id)}"]`);
    if (box && card) card.prepend(el("label", { class: "card-select" }, [box]));
  }
  return selection;
}

function heldCard(work) {
  const shown = work.image.available
    ? el("img", { src: thumbnailOf(work.artwork_id), alt: "", loading: "lazy" })
    : noPicture(work.image.note);
  return el("li", { class: "card", "data-artwork": work.artwork_id }, [
    el("div", { class: "card-image" }, [shown]),
    el("div", { class: "card-body" }, [
      el("h3", { class: "card-title" }, [link({ view: "work", id: work.artwork_id }, { text: work.title, "aria-label": workName(work) })]),
      el("p", { class: "card-meta", text: [work.artist ? work.artist.name : null, work.date_created].filter(Boolean).join(", ") || " " }),
    ]),
  ]);
}

/* *Representative works*: the most renowned, in the server's order (pictures made to
 * hang first), each with its state as glyph and word, and every one the library does not hold tickable to get. */
function listWorks(section, known, view, selection) {
  const head = passageHead("representative-works", worksHeading(known));
  const none = nothingListed(view);
  if (none) {
    fill(section, head, none);
    return;
  }
  // No ticks while the works are still arriving: a repaint would lose them.
  if (!view.complete) return listArriving(section, head, view);
  const rows = view.works.map((work) =>
    el("tr", {}, [
      el("td", {}, [gettable(work) ? selection.registryBox(work.qid, named(work.title, work.qid)) : null]),
      workCell(work, { by: makers(work) }),
      byCell(makers(work)),
      yearCell(work),
      el("td", {}, [stateOf(work)]),
    ]),
  );
  fill(section,
    head,
    el("div", { class: "artist-works" }, [el("table", { class: "select-column" }, [
      el("caption", { text: "The most renowned works Wikidata lists in it, pictures made to hang first, each marked where you have it" }),
      el("thead", {}, [listHeadings(["Get", "Work", "By", "Year", "State"])]),
      el("tbody", {}, rows),
    ])]),
  );
}

/* The works as their ranking lands, before Wikidata has said who made them,
 * so the section is never blank for the length of that question. Each with its
 * picture, year and state, and "Still asking" where its makers will be: an
 * empty cell would read as nobody. No tick boxes yet, so nothing ticked is lost
 * when the whole list replaces this one; a Get is offered once it is whole. */
function listArriving(section, head, view) {
  const asking = () => [el("span", { class: "muted", text: "Still asking…" })];
  const rows = view.works.map((work) =>
    el("tr", {}, [
      el("td"),
      workCell(work, { by: asking() }),
      byCell(asking()),
      yearCell(work),
      el("td", {}, [stateOf(work)]),
    ]),
  );
  fill(section,
    head,
    el("p", { class: "muted", "aria-live": "polite", text: "Still asking Wikidata who made them…" }),
    el("div", { class: "artist-works" }, [el("table", { class: "select-column" }, [
      el("caption", { text: "The most renowned works Wikidata lists in it, pictures made to hang first, each marked where you have it" }),
      el("thead", {}, [listHeadings(["Get", "Work", "By", "Year", "State"])]),
      el("tbody", {}, rows),
    ])]),
  );
}

/* Who made it: each named maker opening their page, and "unknown" where
 * Wikidata records that somebody made it and nobody knows who. */
function makers(work) {
  const people = work.creators.map((person) => personLink(person));
  const parts = [];
  people.forEach((link, at) => {
    if (at) parts.push(", ");
    parts.push(link);
  });
  if (work.creator_unknown) parts.push(people.length ? ", and an unknown maker" : "Unknown maker");
  return parts.length ? parts : ["—"];
}

/* A work's mark as the Artist page draws it; and for a work with no picture
 * that is neither held nor wanted, ○ *No image known*, in words rather than a
 * dash, since a Get may still find one at a museum Wikidata has no picture
 * from. */
function stateOf(work) {
  return workState(work, { noImage: "No image known" });
}

/* -- its artists ------------------------------------------------------------------------------ */

/* *Artists*: those whose works in the topic are best known, each opening their page, the
 * library's own where it holds them. */
function paintArtists(section, view) {
  const head = passageHead("topic-artists", "Artists");
  if (view.state !== "known") {
    fill(section, head, el("p", { class: "note", text: view.note }));
    return;
  }
  fill(section,
    head,
    view.artists.length
      ? el("ul", { class: "results-list topic-people" }, view.artists.map((person) =>
          el("li", {}, [
            personLink(person),
            lifeDates(person) ? el("span", { class: "muted", text: ` ${lifeDates(person)}` }) : null,
            el("span", { class: "muted", text: ` · ${counted(person.images, "work")} with an image` }),
            stateMark({ held: Boolean(person.artist_id) }),
          ]),
        ))
      : el("p", { class: "muted", text: "Wikidata lists no artists for this topic." }),
  );
}
