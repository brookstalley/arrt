/* One artist: who they are, their work that is here, and their work that is not.
 *
 * `#artist/<id>` is an artist the library holds, and `#artist/Q…` one it does not, the
 * same page from what Wikidata says of them; a QID the library holds is sent to its own
 * page, in place. The page opens on a picture of theirs, large, in its own room, with
 * their name and years beside it; then everything of theirs that is here, hung; then
 * their other work, each picture with *Keep*; then whoever is like them.
 *
 * **Two halves, asked separately, and the order is the design.** The library half
 * (`/api/artists/<id>` and the artist's works) always answers and is drawn first. The
 * registry half (`/api/artists/<id>/registry`) can take seconds, may not be configured,
 * and may fail; it fills its own place when it answers and says which of those it was
 * when it does not, so a slow or absent Wikidata never holds back what is already here.
 *
 * **Every string from the registry is untrusted text.** Titles, descriptions, movement
 * and collection names are written by anyone, so they reach the page through `el`'s
 * `text` and never as markup; image sources are Commons file URLs the server has already
 * checked, and nothing else is offered as one. */

import { attempt } from "../core/acting.js";
import { api, fetchAllWorks, worksFilterBody } from "../core/api.js";
import { counted, number } from "../core/counting.js";
import { hang } from "../core/hang.js";
import { identityControl, storeIdentity } from "../core/identity.js";
import { calledOf, factsOf } from "../core/label.js";
import { look } from "../core/looking.js";
import { offeredThemes } from "../core/membership.js";
import { asShown, recall, remember } from "../core/met.js";
import { passage } from "../core/passage.js";
import { copiesOf, picture } from "../core/picture.js";
import { isQid, lifeDates, namedOne, personLink, wikidataLink } from "../core/registry.js";
import { el, fill, meanwhile, render, whileAsking } from "../core/render.js";
import { room } from "../core/room.js";
import { backRow, link, redirect, refresh, setTitle } from "../core/router.js";
import { selectionMode } from "../core/selecting.js";
import { state } from "../core/state.js";
import { recordReaction } from "../core/taste.js";
import { theirWork } from "../core/theirs.js";
import { toolbar } from "../core/toolbar.js";
import { roomToCome } from "../core/unheld.js";

export async function viewArtist(artistId, generation) {
  if (isQid(artistId)) await registryArtist(artistId, generation);
  else await heldArtist(artistId, generation);
}

/* -- the opening: a picture of theirs, and who they are --------------------------- */

/* The nodes the page opens with, from `works` in the order the viewer goes through them, `first`
 * the one it opens on, and `beside`, the nodes under their name. A page with no picture
 * of theirs to show opens on the name alone. */
function opening({ name, works, first, beside }) {
  const heading = el("h1", { class: "artist-name", text: name });
  if (!first) return [backRow(), el("header", { class: "artist-head" }, [heading, ...beside()])];
  const at = works.indexOf(first);
  const open = () => look(works, at, { title: name, trigger: closely });
  const closely = el("button", { class: "action", type: "button", text: works.length > 1 ? "Walk through" : "Look closely", onclick: open });
  const frame = picture(first, { eager: true, sizes: "(max-width: 52rem) 100vw, 65vw" });
  frame.classList.add("picture-opens");
  frame.addEventListener("click", open);
  const { title, date } = factsOf(first);
  const caption = el("p", { class: "artist-shown" }, [
    link({ view: "work", id: first.artwork_id || first.qid, known: first.artwork_id ? null : () => asShown({ ...first, artist: name, artist_qid: state.detailId }, frame.querySelector("img")) }, { text: title, "aria-label": `${calledOf(first)}, the picture shown` }),
    date ? `, ${date}` : null,
  ]);
  return [
    room(first.mat, [
      backRow(),
      frame,
      el("div", { class: "wall-label artist-label" }, [heading, ...beside(el("div", { class: "label-acts" }, [closely])), caption]),
    ].filter(Boolean), { class: "room-work work-room" }),
  ];
}

const withPictures = (works) => works.filter((work) => copiesOf(work));

/* -- an artist the library holds ---------------------------------------------------- */

async function heldArtist(artistId, generation) {
  // An address naming nobody the catalogue holds is refused, and the router turns the
  // refusal into the page saying so (`core/router.js`, `notFound`).
  const page = await api(`/api/artists/${encodeURIComponent(artistId)}`);
  const artist = page.artist;
  // Paged by the shared loop, which sends no limit of its own: the server's default and
  // cap govern, and the client holds no copy of either (`core/api.js`).
  const [works, themes] = await Promise.all([
    fetchAllWorks("", null, null, null, { artistId, status: "accepted" }),
    api("/api/themes"),
  ]);
  setTitle(generation, artist.name);

  // One selection over both halves (`core/selecting.js`): works of theirs here, to hang,
  // add to a theme or archive, and those that are not, to get. *Select all* on the held
  // half means every work of theirs in circulation, by the filter the list was read with.
  const wall = el("div", { class: "passage-place" });
  let hung = works.works;
  const selection = selectionMode({
    held: hung.length
      ? {
          themes: offeredThemes(themes),
          hang: true,
          filter: worksFilterBody("", null, null, { artistId, status: "accepted" }),
          total: works.total,
          // Archived works leave circulation, and so leave the wall.
          onArchived: (ids) => {
            hung = hung.filter((work) => !ids.includes(work.artwork_id));
            paintWall();
          },
        }
      : null,
    notHeld: {},
  });
  const tick = (work) => el("label", { class: "work-tick", "data-artwork": work.artwork_id }, [selection.heldBox(work), el("span", { "aria-hidden": "true", text: "Select" })]);
  const paintWall = () =>
    fill(wall, hung.length ? hang(hung, { name: "In your collection", act: tick }) : el("p", { class: "muted", text: "None of their works is in circulation." }));
  paintWall();

  const taste = tasteControls(artist);
  const words = el("div", { class: "artist-words" }, [artist.biography ? el("p", { text: artist.biography }) : null]);
  const life = [artist.display_nationality || artist.nationality, lifeDates(artist)].filter(Boolean).join(", ");
  const pictured = withPictures(hung);
  const twice = el("div", { class: "held-twice" });
  const theirs = passage("their-work", "Their other work", { waiting: "Asking Wikidata…" });
  const similar = artist.wikidata_qid ? passage("similar-artists", "Similar artists", { waiting: "Asking Wikidata…" }) : null;
  const holdings = el("div", { class: "artist-holdings" });
  render(
    generation,
    ...opening({
      name: artist.name,
      works: pictured,
      first: pictured.find((work) => work.artwork_id === page.pictured_artwork_id) || pictured[0],
      beside: (acts = null) => [life ? el("p", { class: "label-life", text: life }) : null, words, acts, taste],
    }),
    el("section", { class: "passage", "aria-labelledby": "in-your-collection" }, [
      el("header", { class: "passage-head" }, [
        el("h2", { id: "in-your-collection", text: "In your collection" }),
        el("p", { class: "page-facts", text: counted(works.total, "work") }),
      ]),
      toolbar({ selection }),
      wall,
      works.total > works.works.length ? el("p", { class: "muted", text: `Showing ${number(works.works.length)} of ${number(works.total)}.` }) : null,
      twice,
    ]),
    theirs.node,
    similar ? similar.node : null,
    el("footer", { class: "artist-foot" }, [holdings, identityControl("artist", artist, () => refresh(), { quietWhenUnmatched: true })]),
  );

  // After the page is drawn, and into its own places: see the module's note on the two
  // halves.
  meanwhile(generation, async () => {
    let view;
    try {
      view = await api(`/api/artists/${encodeURIComponent(artistId)}/registry`);
    } catch (failure) {
      view = { state: "unavailable", note: "Wikidata could not be asked just now. What you have is above; try again later." };
    }
    if (!theirs.node.isConnected) return;
    if (!artist.biography) paintWords(words, view);
    paintTwice(twice, view, hung);
    paintTheirs(theirs, view, { name: artist.name, qid: artist.wikidata_qid, artistId, selection, here: new Set(hung.map((work) => work.artwork_id)) });
    paintHoldings(holdings, view);
    if (similar) await paintSimilar(similar, artist.wikidata_qid);
  });
}

/* Two works here that Wikidata has as one item: a duplicate to see, and to archive. */
function paintTwice(place, view, hung) {
  const here = new Map(hung.map((work) => [work.artwork_id, work]));
  const doubled = (view.works || []).map((work) => work.held_artwork_ids.filter((id) => here.has(id))).filter((ids) => ids.length > 1);
  fill(place, ...doubled.map((ids) =>
    el("p", { class: "muted" }, [
      `You have one work ${ids.length === 2 ? "twice" : `${number(ids.length)} times`}: `,
      ...ids.flatMap((id, at) => [at ? ", " : null, link({ view: "work", id }, { class: "link", text: here.get(id).title })]),
      ".",
    ]),
  ));
}

/* The three reactions, in sentence case: *More like this*, *Not this* and *Tell me
 * more*, the same judgments as Ask's cards and Taste's rows record (`core/taste.js`).
 * The one place *Tell me more* is offered for an artist with no judgment yet, since
 * Ask's cards carry two (the owner, 2026-10-09). Quiet, under who they are: they are
 * about what to be shown later, and the page is for looking now. */
function tasteControls(artist) {
  const said = el("p", { class: "taste-said", "aria-live": "polite" });
  const react = (reaction, text) =>
    el("button", {
      class: "taste-act",
      type: "button",
      text,
      onclick: (event) =>
        attempt(event.currentTarget, `record ${reaction} for ${artist.name}`, () => recordReaction({ kind: "artist", value: artist.name, reaction }), {
          then: () => {
            said.textContent = `Recorded: ${reaction} for ${artist.name}.`;
          },
        }),
    });
  return el("div", { class: "artist-taste", role: "group", "aria-label": `What you think of ${artist.name}` }, [
    react("more like this", "More like this"),
    react("not this", "Not this"),
    react("tell me more", "Tell me more"),
    said,
  ]);
}

/* -- an artist the library does not hold ------------------------------------------------ */

/* Their page before Wikidata has answered: who they are as the link that was pressed said
 * it (`core/met.js`), and the place of the picture that is coming. */
function whoItIs(qid, met) {
  if (!met || !met.name) return roomToCome("Asking Wikidata about this artist…");
  return roomToCome("Asking Wikidata for their work…", [
    el("h1", { class: "artist-name", text: met.name }),
    met.life ? el("p", { class: "label-life", text: met.life }) : null,
  ]);
}

async function registryArtist(qid, generation) {
  const met = recall(qid);
  const asked = api(`/api/registry/artists/${encodeURIComponent(qid)}`);
  if (state.arriving && met && met.name) setTitle(generation, met.name);
  let view;
  try {
    view = await (state.arriving ? whileAsking(generation, asked, () => whoItIs(qid, met)) : asked);
  } catch (failure) {
    if (failure.status !== 400) throw failure;
    view = { state: "unavailable", note: "That is not a Wikidata address.", works: [], holdings: [], movements: [] };
  }
  if (view.artist_id) {
    if (generation === state.nav) redirect("artist", view.artist_id);
    return;
  }
  const known = view.state === "known";
  const name = view.name ? namedOne(view.name, qid) : `Wikidata ${qid}`;
  setTitle(generation, name);
  if (view.name) remember(qid, { name, life: lifeDates(view) });
  const selection = selectionMode({ notHeld: {} });
  const words = el("div", { class: "artist-words" });
  paintWords(words, view);
  const pictured = withPictures(view.works || []);
  const theirs = passage("their-work", "Their work");
  const similar = passage("similar-artists", "Similar artists", { waiting: "Asking Wikidata…" });
  const holdings = el("div", { class: "artist-holdings" });
  // Said only when it can be known. A held work listed here belongs to a library artist
  // who is not matched to this item, so the person is told where it is; when Wikidata
  // did not answer, nothing is claimed either way.
  const filedElsewhere = known && view.works.some((work) => work.held_artwork_ids.length);
  const here = !known
    ? null
    : el("p", { text: filedElsewhere ? "You have some of their work, filed under another artist." : "Nothing of theirs is in your collection." });
  render(
    generation,
    ...opening({
      name,
      works: pictured,
      first: pictured.find((work) => !work.image_doubted),
      beside: (acts = null) => [lifeDates(view) ? el("p", { class: "label-life", text: lifeDates(view) }) : null, words, here, acts],
    }),
    ...(view.unlinked || []).map((artist) => namesakeOffer(artist, qid)),
    theirs.node,
    similar.node,
    el("footer", { class: "artist-foot" }, [holdings, el("p", { class: "muted" }, [wikidataLink(qid, `Wikidata ${qid}`)])]),
  );
  // The toolbar stands inside their work, which is what it selects from.
  if (known && view.works.length) theirs.node.querySelector(".passage-head").after(toolbar({ selection }));
  paintTheirs(theirs, view, { name: view.name && view.name !== qid ? view.name : null, qid, selection });
  paintHoldings(holdings, view);
  meanwhile(generation, () => paintSimilar(similar, qid));
}

/* A library artist of this name with no Wikidata item: most likely the same person, held
 * under a record nothing has linked yet, which is why search shows them twice. The
 * person says so here, and the item is stored as their choice (`POST
 * /api/artists/{id}/wikidata`, the identity control's route, which refuses an item
 * another artist has); their own page then opens. Never linked without the click: two
 * people can share a name. */
function namesakeOffer(artist, qid) {
  const life = lifeDates(artist);
  return el("div", { class: "row namesake" }, [
    el("p", { class: "note", text: `Your collection has ${artist.name}${life ? ` (${life})` : ""}, not linked to Wikidata. If they are this person, link them, and this page becomes theirs.` }),
    el("button", {
      class: "action",
      type: "button",
      text: "Link them to this item",
      "aria-label": `Link ${artist.name}, in your collection, to ${qid}`,
      onclick: (event) =>
        attempt(event.currentTarget, `link ${artist.name} to ${qid}`, () => storeIdentity("artist", artist.artist_id, qid), {
          then: () => redirect("artist", artist.artist_id),
        }),
    }),
  ]);
}

/* -- what the registry says, once it has answered ----------------------------------------- */

/* A few words on who they are, and the movements they were in. */
function paintWords(place, view) {
  fill(
    place,
    view.description ? el("p", { text: view.description }) : null,
    (view.movements || []).length ? el("p", { class: "label-life", text: view.movements.join(", ") }) : null,
  );
}

/* Their work that Wikidata lists, the best known first, as pictures to keep. `here` are
 * the library's works already hung above, which are not hung twice. Every work that is
 * not here can be ticked and got, picture or not: a museum may hold one Wikidata has no
 * picture of (`core/theirs.js`). */
function paintTheirs(part, view, { name = null, qid = null, artistId = null, selection, here = new Set() }) {
  if (view.state !== "known") {
    const candidates = view.candidates || [];
    // Said once: the server's note says why nothing is listed, and where people are
    // offered instead, their list asks the question it would have answered. The line at
    // the foot does not repeat it on this page (`identityControl`'s
    // `quietWhenUnmatched`).
    if (candidates.length && artistId) part.put(candidateList(candidates, artistId));
    else part.say(view.note);
    return;
  }
  const others = view.works.filter((work) => !work.held_artwork_ids.some((id) => here.has(id)));
  if (others.length) {
    part.put(
      view.works_total > view.works.length ? el("p", { class: "muted", text: `The best known of the ${number(view.works_total)} works Wikidata lists.` }) : null,
      ...theirWork(others, { name: part.node.querySelector("h2").textContent, by: { name, qid }, selection }),
    );
  } else if (view.works.length) part.say("Everything Wikidata lists of theirs is in your collection.");
  else {
    part.put(el("p", { class: "muted", text: "Wikidata lists no works for them." }), name ? askForTheirWork(name) : null);
  }
}

/* The way on when Wikidata lists nothing of theirs: Ask, which searches the web and the
 * image sources rather than Wikidata, and is how a living painter's work is usually
 * found. Filled in and never started, as search's *Ask about* is: asking is a paid run,
 * and the person presses the button beside its price. */
function askForTheirWork(name) {
  return el("div", { class: "row" }, [
    link({ view: "ask", params: { term: `Paintings by ${name}` } }, { class: "action", text: "Ask for their work" }),
  ]);
}

/* Who Wikidata's name search says an unlinked artist might be, those whose years agree
 * with the library's first, each with *This is them*. The choice is stored as the
 * person's, through the identity control's route, and the page is drawn again: with an
 * item, *Their other work* lists what Wikidata does. */
function candidateList(candidates, artistId) {
  return el("div", { class: "stack" }, [
    el("p", { id: "candidates", text: "Is it one of these? Wikidata knows them by that name." }),
    el("ul", { class: "results-list", "aria-labelledby": "candidates" }, candidates.map((person) => {
      const life = lifeDates(person);
      return el("li", {}, [
        el("span", { text: namedOne(person.name, person.qid) }),
        life ? el("span", { class: "muted", text: ` ${life}` }) : null,
        // The item is the link's target, not words on the page: a person reads who they
        // are, and opens Wikidata to check.
        el("span", { class: "muted" }, [" · ", wikidataLink(person.qid, "on Wikidata")]),
        person.years_agree ? el("span", { class: "muted", text: " · their years agree" }) : null,
        " ",
        el("button", {
          class: "action quiet",
          type: "button",
          text: "This is them",
          "aria-label": `${namedOne(person.name, person.qid)}${life ? `, ${life}` : ""}, ${person.qid}: this is them`,
          onclick: (event) =>
            attempt(event.currentTarget, `say ${namedOne(person.name, person.qid)} is them`, () => storeIdentity("artist", artistId, person.qid), {
              then: () => refresh(),
            }),
        }),
      ]);
    })),
  ]);
}

/* The collections holding their work, and how many of it each. */
function paintHoldings(place, view) {
  if (view.state !== "known") return;
  fill(
    place,
    el("h2", { id: "holdings", text: "Where their work is" }),
    view.holdings.length
      ? el("ul", { "aria-labelledby": "holdings" }, view.holdings.map((holding) => el("li", { text: `${namedOne(holding.name, holding.qid)}: ${number(holding.works)}` })))
      : el("p", { class: "muted", text: "Wikidata names no collection holding their work." }),
  );
}

/* After a similar artist's name: when they lived, and what there is of theirs to see. */
function besideTheirName(person) {
  const seen = person.artist_id ? "in your collection" : person.images ? `${counted(person.images, "work")} with a picture` : "no picture known";
  return `${lifeDates(person) ? `, ${lifeDates(person)}` : ""} · ${seen}`;
}

/* *Similar artists*: visual artists sharing a movement, by renown, each by a picture of
 * theirs where the library has one and by name where it has none, with how many of their
 * works have an image, so nobody sets off after an artist nobody can supply. Asked last:
 * the query takes seconds. */
async function paintSimilar(part, qid) {
  // Which work pictures each artist the library holds; without it they are all by name.
  const index = api("/api/artists").catch(() => ({ artists: [] }));
  let view;
  try {
    view = await api(`/api/registry/artists/${encodeURIComponent(qid)}/similar`);
  } catch (failure) {
    view = { state: "unavailable", note: "Wikidata could not be asked just now.", artists: [] };
  }
  const { artists: held } = await index;
  if (!part.node.isConnected) return;
  if (view.state !== "known") {
    part.say(view.note);
    return;
  }
  if (!view.artists.length) {
    part.say("Wikidata records no movement shared with another painter.");
    return;
  }
  const pictures = new Map(held.map((entry) => [entry.artist.artist_id, entry.pictured_artwork_id]));
  const shown = view.artists.filter((person) => pictures.get(person.artist_id));
  const others = view.artists.filter((person) => !shown.includes(person));
  part.put(
    shown.length
      ? hang(
          // A tile is a work's picture under its maker's name, and opens the maker.
          shown.map((person) => ({
            artwork_id: pictures.get(person.artist_id),
            title: namedOne(person.name, person.qid),
            date_created: lifeDates(person),
            image: { available: true, note: null },
            artist_id: person.artist_id,
          })),
          { name: "Similar artists", height: 11, opens: (one) => ({ view: "artist", id: one.artist_id }), why: () => "In your collection" },
        )
      : null,
    others.length
      ? el("div", { class: "unseen" }, [
          shown.length ? el("h3", { text: "And others, by name" }) : null,
          el("ul", {}, others.map((person) => el("li", {}, [personLink(person), el("span", { class: "muted", text: besideTheirName(person) })]))),
        ])
      : null,
  );
}
