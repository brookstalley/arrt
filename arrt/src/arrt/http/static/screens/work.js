/* Work — one work, in its own room: what it is, how big it is, what it is to you, and
 * what else is like it.
 *
 * Contextual: reached by pressing its picture, anywhere, and it **returns to the page it
 * was opened from** (`core/router.js` `backRow`).
 *
 * **The page is mostly the picture.** It opens on the work's own mat, the picture as
 * large as the window allows, with a label beside it carrying the acts: *Hang…* is the
 * one filled, and everything done rarely is under *More*. The picture itself opens the
 * viewer (`core/looking.js`), where the arrows go through the list the work was opened
 * from. Below come its own story, its size beside a person, its life with you, and then
 * other pictures to go to: like it here, and like it elsewhere, each saying why. What is
 * asked for after the page is drawn keeps its place and fills it, or says in a sentence
 * that it could not, and nothing waits for it.
 *
 * **There is no delete of a work here, and there is no route that could do one.**
 * `Artwork.status` is `accepted` or `archived`, restoration is permitted, and the
 * control therefore reads *Archive* with *Restore* as its undo. A button reading
 * "Remove" would promise the work was gone while it is in fact still catalogued,
 * still in every theme that held it, and one click from being back on the wall —
 * and a person who learns that a confirmation overstates will read the next one
 * less carefully.
 *
 * **A work the library does not hold has the same page**, at `#work/Q…`: the same room,
 * in the picture's own colour once it is there to be read, from what Wikidata says of it, *Keep* as its one filled act, and further down the
 * slower way, where the scans the sources hold can be compared and the theme chosen. A
 * QID the library holds is sent to the library's own page, in place, and a work kept from
 * this page becomes that page under the person's eyes, with the offer to hang it
 * (`becomesYours`). Every string on it
 * is registry text, shown as text. */

import { acquisitionLine } from "../core/acquiring.js";
import { attempt, readFirst } from "../core/acting.js";
import { api } from "../core/api.js";
import { facts, fitBadge, noPicture, pixelSize, statusBadge, table } from "../core/badges.js";
import { confirmAct } from "../core/confirm.js";
import { listed, number } from "../core/counting.js";
import { dated, day } from "../core/dates.js";
import { DEBUG } from "../core/debug.js";
import { openPanel } from "../core/editing.js";
import { keepThatBrought, resume, watch } from "../core/following.js";
import { getOne } from "../core/getting.js";
import { GLYPHS } from "../core/glyphs.js";
import { hang, hangMore, hungWith } from "../core/hang.js";
import { hungPlace } from "../core/hung.js";
import { identityControl } from "../core/identity.js";
import { keepControl } from "../core/keeping.js";
import { label, relabel } from "../core/label.js";
import { look } from "../core/looking.js";
import { matChooser } from "../core/matting.js";
import { addWorksToTheme, offeredThemes, openTheme, themeChoice } from "../core/membership.js";
import { recall, remember } from "../core/met.js";
import { noteField, noteSettled } from "../core/note.js";
import { offerOf } from "../core/offer.js";
import { passage } from "../core/passage.js";
import { copiesOf, picture } from "../core/picture.js";
import { wallLinks } from "../core/places.js";
import { FETCH_WORDS, museumName, RIGHTS_WORDS } from "../core/providers.js";
import { firstReason } from "../core/reasons.js";
import { isQid, named, namedOne, personLink, wikidataLink } from "../core/registry.js";
import { captioned, el, emphasised, fill, meanwhile, render, whileAsking } from "../core/render.js";
import { readScans, scanStrip, takenOf } from "../core/reproductions.js";
import { room, setRoom } from "../core/room.js";
import { backRow, becomes, link, redirect, setTitle } from "../core/router.js";
import { scanAsPicture, watchLook } from "../core/scans.js";
import { sizeFigure } from "../core/size.js";
import { state } from "../core/state.js";
import { theirWork } from "../core/theirs.js";
import { actionMenu } from "../core/toolbar.js";
import { roomFromPicture, roomToCome } from "../core/unheld.js";
import { hangOnAWall } from "../core/wallsheet.js";

/* The typed vocabulary a work is filed under, in the words a label uses.
 *
 * The six are `VocabularyKind`, which `Affinity.kind` shares — one set of terms
 * for what a work *is*, what the curator likes, and what discovery weights. A
 * kind with no entry here falls through to its raw token, which is why a unit
 * test reads this map against the enum: a seventh kind should arrive as a
 * failing test rather than as `date_range` printed on a museum label. */
const FACET_KIND_WORDS = {
  artist: "Artist",
  movement: "Movement",
  era: "Era",
  subject: "Subject",
  medium: "Medium",
  palette: "Palette",
};

/* How each value it is filed under is known, which a person must be able to tell: read
 * in a museum's record or Wikidata's, or worked out here, by a model or by a rule.
 *
 * **What is recorded is what gets marked**, with a tick that says what it is when it is
 * pointed at. A finger cannot point, so a line under the values says it once, and says
 * only what is so of the values over it: no word of a tick where nothing has one, nor of
 * the rest where there is none. Under rather than over them, because what holds for every
 * work must not outrank the facts of this one. */
const RECORDED = "Recorded by a museum or Wikidata";

const recorded = (facet) => facet.derivation === "sourced";

function howKnown(facets) {
  if (!facets.some(recorded)) return "Arrt's own reading of the work.";
  return `${GLYPHS.yes} ${RECORDED}.${facets.every(recorded) ? "" : " The rest is Arrt's own reading."}`;
}

/* What a restore does at the wall.
 *
 * **The MCP surface's own sentence, deliberately.** Two surfaces stating one
 * fact in different words is how a reader learns to trust neither, and the
 * agent-facing notice for `art_catalogue(action='restore')` already says this.
 * It says the wall catches up by itself, for the reason `RESTORE_NOTICE` gives
 * in `mcp/bindings.py`, where the literal lives; it is asserted into this file
 * by `tests/unit/test_client_vocabulary.py`, so the two surfaces cannot drift
 * into saying one thing in two wordings. */
const RESTORE_CONSEQUENCE = "It goes back into the rotation of every wall hanging a theme that holds it.";

/* Under a disabled *Hang…*, on a work with no picture yet: why it cannot be
 * pressed, in the words the picture's place already says ("No picture"). */
const NO_PICTURE_TO_HANG = "No picture yet, so there is nothing to show on a wall.";
const PICTURE_GONE_TO_HANG = "Its picture can't be found, so there is nothing to show on a wall.";

/* Under *Commentary* in *Edit…*: what the line is for, and that it is the
 * label's first to go (`accessibility-spec.md`: the last thing admitted to a
 * label and the first dropped). A box with no cue invites a paragraph. */
const COMMENTARY_HELP = "One sentence, read from across the room. A small label leaves it off first.";

/* The most the server keeps (`MAX_COMMENTARY_CHARS`); the count below the field
 * says how near it is, and the server refuses past it by name. Held to the
 * server's figure by the browser test that reads the count. */
const COMMENTARY_MAX = 280;

function workPath(artworkId) {
  return `/api/works/${encodeURIComponent(artworkId)}`;
}

export async function viewWork(artworkId, generation) {
  // Read first, while the page being left is still the one that is drawn.
  const among = cameFrom(artworkId);
  if (isQid(artworkId)) {
    await viewRegistryWork(artworkId, generation, among);
    return;
  }
  await noteSettled(artworkId);
  // Together, and the page waits for both: where the work hangs decides what it offers.
  const [detail, placements] = await Promise.all([api(workPath(artworkId)), api(`${workPath(artworkId)}/placements`)]);
  const visit = { generation, among, where: { placements } };
  paint(detail, visit);
  // Kept a moment ago, and come to here rather than waited for where it was pressed: the
  // offer to hang it is still owed.
  const keep = keepThatBrought(artworkId);
  if (!keep || keep.offered) return;
  const room = document.querySelector("#view .work-room");
  if (room) watch(keep.qid, room, (now) => now.stage === "yours" && !now.offered && becomesYours(room, now, visit));
}

/* How often it is looked whether the person is at the picture again, in milliseconds. */
const LOOKED_AT_MS = 400;

/* Wait until somebody is looking at the room and not in the middle of something else:
 * below it, in a dialog over it, or on a control the page drawn next has no equal of.
 * False once they have left the page. */
async function lookedAt(room, generation) {
  const at = () => {
    const on = document.activeElement;
    const free = !on || on === document.body || on.id === "view" || (room.contains(on) && Boolean(on.dataset.focusKey));
    return free && !document.querySelector("dialog[open]") && room.getBoundingClientRect().bottom > window.innerHeight / 2;
  };
  while (generation === state.nav && room.isConnected) {
    if (!document.hidden && at()) return true;
    await new Promise((resolve) => window.setTimeout(resolve, LOOKED_AT_MS));
  }
  return false;
}

/* A work kept is theirs, and has its picture: the page they are looking at becomes its
 * page, with the wall it could hang on. The picture on the page stands in until the
 * library's copy is here, and stays where it is. */
async function becomesYours(room, keep, { generation, among }) {
  const { artworkId, detail } = keep;
  const visit = { generation, among, where: {} };
  const [placements, offer] = await Promise.all([
    api(`${workPath(artworkId)}/placements`),
    offerOf(detail, { focusKey: ACT, others: false, changed: () => visit.page && refreshPlacements(visit.page) }).catch((failure) => {
      // The work is theirs whether or not a wall can be drawn for it.
      console.warn(`A wall could not be offered: ${failure.message}`);
      return null;
    }),
  ]);
  if (!(await lookedAt(room, generation))) return;
  keep.offered = true;
  Object.assign(visit, { where: { placements }, offer });
  const drawn = room.querySelector(".picture img:not(.picture-under)");
  const stood = drawn && drawn.getBoundingClientRect();
  becomes("work", artworkId);
  lists.set(listKey(artworkId), among);
  paint(detail, visit, { under: drawn && drawn.currentSrc, said: offer ? `It's yours. It can be hung on ${offer.wall.name}.` : "It's yours." });
  if (stood) holdStill(document.querySelector("#view .work-room > .picture"), stood);
}

/* Hold a picture where its elder stood, however tall the words beside it make the room,
 * until the window changes and it is hung afresh. */
function holdStill(frame, stood) {
  frame.style.alignSelf = "start";
  const now = frame.getBoundingClientRect();
  frame.style.marginTop = `${Math.max(0, stood.top + stood.height / 2 - (now.top + now.height / 2))}px`;
  window.addEventListener(
    "resize",
    () => {
      frame.style.removeProperty("align-self");
      frame.style.removeProperty("margin-top");
    },
    { once: true },
  );
}

/* The key of the page's filled act, *Keep* until the work is theirs and the one that hangs
 * it after, so the keyboard is on the next thing to do (`core/render.js` `render`). */
const ACT = "work-act";

/* -- the list a work was opened from ------------------------------------------
 *
 * The viewer's arrows go through it. It is the hang the picture was pressed in, taken
 * from the page being left (`core/hang.js` `hungWith`), and remembered for the way back
 * to this page, when the page being left is another. A page opened by its address came
 * from no list, and the viewer then shows the one work. */

const lists = new Map();

/* How many of them are remembered: enough for the way back along a long wander. */
const LISTS = 30;

const listKey = (id) => `${(window.history.state || {}).came || ""} ${id}`;

function cameFrom(id) {
  const key = listKey(id);
  if (!lists.has(key)) {
    lists.set(key, hungWith(id));
    if (lists.size > LISTS) lists.delete(lists.keys().next().value);
  }
  return lists.get(key);
}

/* Open the viewer on `work`, among those it came from that have a picture to show. */
function lookClosely(work, among, trigger) {
  const id = work.artwork_id || work.qid;
  const at = among.findIndex((one) => [one.artwork_id, one.qid].includes(id));
  // This page's own reading of the work, which may be newer than the list's.
  const works = (at < 0 ? [work] : among.with(at, work)).filter((one) => copiesOf(one));
  look(works, works.indexOf(work), { trigger });
}

/* The picture as the page shows it, and the button beside it that says what pressing it
 * does. The button is the keyboard's way, so the picture is no second Tab stop. */
function lookable(frame, open) {
  const button = el("button", { class: "action quiet", type: "button", text: "Look closely", "data-focus-key": CLOSELY, onclick: () => open(button) });
  frame.classList.add("picture-opens");
  frame.addEventListener("click", () => open(button));
  return button;
}

/* The key of *Look closely*, which stands on both pages of a work. */
const CLOSELY = "work-look";

const PICTURE_SIZES = "(max-width: 52rem) 100vw, 65vw";

/* -- a work of yours ----------------------------------------------------------- */

/* The work as the shared pieces read one. The mat is the one the page was last told of,
 * which a choice on this page is a step ahead of the list's. */
function shownWork(detail) {
  const current = detail.mat_colors.find((mat) => mat.is_current);
  return { ...detail.work, mat: current ? current.hex_rgb : null };
}

/* Draw the whole page from one dossier and where the work is.
 *
 * Separate from the fetch because archive, restore, a new commentary and a new Wikidata
 * match answer with the same dossier `GET /api/works/{id}` does, so the act repaints
 * from what the server recorded rather than from the client's opinion of what it asked
 * for. `visit` is what outlives such a repaint: which themes hold the work, the list it
 * came from, the note being written, and the parts that were asked for once.
 *
 * `focus` is how the keyboard survives that repaint: "primary" puts it on the filled act
 * (Restore after an archive, Hang… after a restore), "more" back on *More*. The act's
 * own control is replaced, and a page that rebuilt itself under a focused control would
 * drop focus to `<body>`. This is not a poll — the accessibility rule that a poll must
 * never move focus is about paints nobody asked for, and this one is the direct answer
 * to a press.
 *
 * `under` is a copy of its picture that the page is showing already, and `said` a sentence
 * for the line under its acts. `visit.offer` is the wall it can be hung on (`core/offer.js`)
 * where it became theirs on this page: then *Hang it* is the filled act, and *Hang…*
 * beside it the way to the other walls. */
function paint(detail, visit, { focus = null, under = null, said: saying = "" } = {}) {
  const { generation, among } = visit;
  const work = shownWork(detail);
  const archived = work.status !== "accepted";
  const seen = work.image.available;
  setTitle(generation, work.title);

  if (archived) visit.offer = null;
  const { offer } = visit;
  const page = { work, visit, state: el("div", { class: "state-strip" }), kept: el("div", { class: "work-kept" }), said: el("p", { class: "strip-said", role: "status" }) };
  visit.page = page;
  // What *Hang…* hung is said where the offer says it, when there is one.
  page.hung = offer || hungPlace({ changed: () => refreshPlacements(page) });
  const frame = seen ? picture(work, { eager: true, sizes: PICTURE_SIZES, under }) : awaited(detail, visit);
  const closely = seen ? lookable(frame, (trigger) => lookClosely(work, among, trigger)) : null;

  // A work with no picture yet has nothing a wall could show, so *Hang…* is there,
  // disabled, with why under it: an act that vanished would say nothing.
  page.hang = archived
    ? null
    : el("button", {
        class: offer ? "action quiet" : "action",
        type: "button",
        text: "Hang…",
        "aria-haspopup": "dialog",
        "data-focus-key": offer ? null : ACT,
        disabled: !seen,
        onclick: (event) => chooseWall(event.currentTarget, page),
      });
  page.hangSlot = page.hang && page.hang.disabled ? captioned(page.hang, detail.original ? PICTURE_GONE_TO_HANG : NO_PICTURE_TO_HANG) : page.hang;
  const restoring = archived ? el("button", { class: "action", type: "button", text: "Restore", onclick: (event) => restore(event.currentTarget, page) }) : null;
  page.add = el("button", {
    class: "action quiet",
    type: "button",
    text: "Add to theme…",
    "aria-haspopup": "dialog",
    onclick: (event) => addToTheme(event.currentTarget, page),
  });

  let around = null;
  const mats = seen ? matChooser(work.artwork_id, { current: work.mat, show: (hex) => setRoom(around, hex), chosen: (hex) => (work.mat = hex) }) : null;
  const more = actionMenu({
    label: `More acts on ${work.title}`,
    text: "More",
    items: [
      { label: "Edit…", act: (trigger) => editWork(trigger, page) },
      // The choices are tried on the picture, so opening them leaves both in the window.
      mats ? { label: "Change the mat…", act: (trigger) => mats.open(trigger).then(() => frame.scrollIntoView({ block: "nearest" })) } : null,
      { label: "Match on Wikidata…", act: (trigger) => matchOnWikidata(trigger, page) },
      archived ? null : { label: "Archive…", act: (trigger) => archive(trigger, page) },
    ].filter(Boolean),
  });
  page.more = more.querySelector("button");

  const said = label(work, {
    heading: "h1",
    kicker: statusBadge(work),
    acts: [page.hangSlot || restoring, closely, page.add, more],
  });
  if (offer) {
    // Where *Keep* was pressed, which is under the facts: the words about the work wait
    // below, or on a phone they would push the wall out of the window.
    const acts = said.querySelector(".label-acts");
    const words = said.querySelector(".label-words");
    acts.before(page.said, offer.node);
    if (words) acts.after(words);
    said.append(page.kept);
  } else said.append(page.kept, page.said, page.hung.said, page.hung.acts);
  around = room(work.mat, [backRow(), frame, said, mats ? mats.node : null].filter(Boolean), { class: "room-work work-room" });
  paintPlacements(page, { said: saying });

  visit.note = visit.note || noteField({ artworkId: work.artwork_id, title: work.title, text: detail.note, at: detail.note_updated_at });
  visit.size = visit.size || howBig(work);
  visit.life = visit.life || lifeOf(work);
  visit.like = visit.like || likeIt(work);
  visit.elsewhere = visit.elsewhere || elsewhere(`${workPath(work.artwork_id)}/beyond`, "Elsewhere", "What a picture like this leads to, not yet yours.");

  render(
    generation,
    around,
    detail.scan_question ? scanQuestion(detail, visit, generation) : null,
    el("div", { class: "work-about" }, [
      about(detail),
      visit.size,
      el("section", { class: "work-yours", "aria-labelledby": "with-you" }, [
        el("h2", { id: "with-you", text: "With you" }),
        visit.life,
        page.state,
        el("p", {}, [link({ view: "history", params: { artwork_id: work.artwork_id } }, { class: "link", text: "What has happened to it" })]),
        visit.note,
      ]),
    ]),
    visit.like,
    visit.elsewhere,
    record(detail),
  );
  // Only if the paint actually landed. `render` declines a paint whose navigation has
  // been superseded, and focusing a control that was never put on the page would move
  // the keyboard onto a detached node. The first act the label shows: *Hang…* is there
  // but hidden while the work is kept off every wall, which an archive and a restore
  // leave as it was.
  const first = [page.hang, restoring, page.add].find((control) => control && !control.closest("[hidden]") && !control.disabled);
  const target = focus === "primary" ? first : focus === "more" ? page.more : null;
  if (target && document.contains(target)) target.focus();
}

/* Whether the scan it hangs from is the right one, asked of a work kept before Arrt
 * looked at what a scan shows (`kept_scans.py`): its scans side by side, and one act,
 * which says what the scan that is pressed would do. The picture on the wall stays
 * until another has come. */
function scanQuestion(detail, visit, generation) {
  const { work, scan_question: question } = detail;
  const place = el("div", {}, [el("p", { class: "muted", text: "Looking at its scans…" })]);
  const answer = (act, scan) =>
    attempt(
      act,
      scan.is_selected ? "say that it is the right one" : "take that scan instead",
      () => api(`${workPath(work.artwork_id)}/scan`, { method: "POST", body: JSON.stringify({ image_id: scan.image_id }) }),
      {
        then: (after) => {
          const words = scan.is_selected ? "It stays as it is." : "The other scan is on its way. This one stays until it has come.";
          paint(after, visit, { said: words, focus: "primary" });
        },
      },
    );
  const draw = async () => {
    const { listing, scans } = await readScans(question.work_id);
    if (generation !== state.nav || !scans.length) return;
    let chosen = takenOf(scans) || scans[0];
    const act = el("button", { type: "button", class: "action", onclick: () => answer(act, chosen) });
    const strip = scanStrip({ work: listing.work }, scans, {
      showing: chosen,
      takenWords: "Yours now",
      choose: (scan) => {
        chosen = scan;
        strip.show(scan);
        name();
      },
    });
    const name = () => (act.textContent = chosen.is_selected ? "It is the right one" : "Take this one instead");
    name();
    fill(place, strip.node, act);
  };
  draw().catch((failure) => fill(place, el("p", { text: failure.message })));
  return el("section", { class: "work-scans", "aria-labelledby": "scan-question" }, [
    el("h2", { id: "scan-question", text: "Is this the whole picture?" }),
    el("p", { text: "Yours may show only part of it, or something else. These are the scans that were found." }),
    place,
  ]);
}

/* In the picture's place while there is none: what is happening to it, and when, from
 * the acquisition queue (`core/acquiring.js`), with *Retry* where trying again is a
 * person's to ask. A work the queue owes nothing says that it has none, or that the one
 * it had is gone from where it was kept. */
function awaited(detail, visit) {
  const { work, original, acquisition } = detail;
  const why = original ? "Its picture was here, and the file can't be found now." : "This work has no picture yet.";
  const again = async () => paint(await api(workPath(work.artwork_id)), visit);
  return el("div", { class: "picture-awaited" }, [
    noPicture(work.image.note),
    acquisition ? acquisitionLine(acquisition, work.title, again) : el("p", { text: why }),
  ]);
}

/* -- about it ------------------------------------------------------------------ */

/* What the work is: the museum's account of it whole and credited, the household's own
 * line apart from it, and what it is filed under. Nothing, for a work nobody has said
 * anything of. */
function about(detail) {
  const { work, facets, description_credit: credit } = detail;
  if (!work.description && !work.commentary && !facets.length) return null;
  return el("section", { class: "work-story", "aria-labelledby": "about-it" }, [
    el("h2", { id: "about-it", text: "About it" }),
    work.description ? emphasised(work.description) : null,
    work.description && credit
      ? el("p", { class: "described-by" }, [
          "From ",
          el("a", { href: credit.url, rel: "noopener noreferrer", target: "_blank", text: credit.source }),
          credit.licence ? `, ${credit.licence}` : null,
        ].filter(Boolean))
      : null,
    // The person's own line, set as text: it is theirs, never markup. A break inside it
    // is kept, as the label keeps it.
    work.commentary
      ? el("div", { class: "work-commentary" }, [el("h3", { text: "Your words for its label" }), el("p", { class: "commentary-text", text: work.commentary })])
      : null,
    filedUnder(facets, work.artist),
  ]);
}

/* -- how big it is -------------------------------------------------------------- */

/* The size beside a person (`core/size.js`). */
function howBig(work) {
  if (!work.height_cm && !work.width_cm) return null;
  return el("section", { class: "work-size", "aria-labelledby": "how-big" }, [el("h2", { id: "how-big", text: "How big it is" }), sizeFigure(work)]);
}

/* -- with you ------------------------------------------------------------------- */

/* When it came and how it has hung, in sentences, from `GET /api/works/{id}/life`. */
function lifeOf(work) {
  const place = el("div", { class: "work-life" });
  api(`${workPath(work.artwork_id)}/life`).then(
    (life) => fill(place, ...lifeWords(life).map((words) => el("p", { text: words }))),
    () => fill(place, el("p", { text: "When it came and how often it has hung could not be read just now." })),
  );
  return place;
}

function times(count) {
  return count === 1 ? "once" : count === 2 ? "twice" : `${number(count)} times`;
}

/* **It never claims to know more than it does**: a work can have hung before anybody
 * was counting (`counted_since`), and then the count is said from that day. */
function lifeWords(life) {
  const came = `Yours since ${day(life.added_at)}.`;
  const since = life.counted_since ? day(life.counted_since) : null;
  if (!life.times_hung) return [came, since ? `It has not had its turn on a wall since ${since}, when Arrt began to count.` : "It has not had its turn on a wall yet."];
  const walls = life.walls.map((wall) => ({ name: wall.name || "a wall since taken away", times: wall.times }));
  const where = walls.length === 1 ? ` on ${walls[0].name}` : "";
  const each = walls.length > 1 ? `: ${listed(walls.map((wall) => `${times(wall.times)} on ${wall.name}`))}` : "";
  const counted = since ? ` since ${since}, when Arrt began to count` : "";
  const last = life.last_hung_at ? ` ${life.times_hung === 1 ? "That was" : "The last was"} on ${day(life.last_hung_at)}.` : "";
  return [came, `Hung ${times(life.times_hung)}${where}${counted}${each}.${last}`];
}

/* Where it hangs and which themes hold it, read from `GET /api/works/{id}/placements`,
 * which lists every theme holding the work with the walls hanging each, selections
 * included. **A selection is said as its wall**, never by its made-up theme name: the
 * person chose works, not a theme. A real theme is named, and links to its page. */
function wallsHanging(placements) {
  const walls = new Map();
  for (const placement of placements.themes) {
    for (const wall of placement.hanging_on) walls.set(wall.wall_id, wall);
  }
  return [...walls.values()];
}

/* A real theme, as a link to its page, and the walls it hangs on. */
function themeLine(placement) {
  const name = link({ view: "theme", id: placement.theme.theme_id }, { class: "link", text: placement.theme.name });
  return placement.hanging_on.length ? [name, " (on ", ...wallLinks(placement.hanging_on), ")"] : [name];
}

/* Paint where the work is. `said` is a sentence about the act just taken, or its parts
 * where one is a link, beside the acts it answers.
 *
 * **Kept off every wall is an exception, and quiet**: one line under the acts, with its
 * undo, said only when it is true. While it is, *Hang…* leaves the label, since a hang
 * would put up a work every wall is told to keep down. */
function paintPlacements(page, { said = "" } = {}) {
  const { work, visit } = page;
  const { placements } = visit.where;
  const held = work.status === "accepted";
  const themes = placements.themes.filter((placement) => !placement.theme.hidden);
  const walls = wallsHanging(placements);
  const kept = held ? placements.excluded_at : null;

  fill(
    page.state,
    held && !kept ? el("p", { class: "on-walls" }, walls.length ? ["Hangs on ", ...wallLinks(walls), "."] : ["Not hanging on any wall."]) : null,
    el("p", { class: "in-themes" }, themes.length ? ["In ", ...themes.flatMap((placement, at) => (at ? ["; ", ...themeLine(placement)] : themeLine(placement))), "."] : ["In no theme."]),
  );
  fill(
    page.kept,
    kept
      ? el("p", { class: "kept-off" }, [
          `Kept off every wall since ${dated(kept)}. `,
          el("button", { class: "action quiet", type: "button", text: "Allow on walls again", onclick: (event) => allowAgain(event.currentTarget, page) }),
        ])
      : null,
  );
  if (page.hangSlot) page.hangSlot.hidden = Boolean(kept);
  // Emptied, and filled a task later, as a live region must be to be heard twice over
  // (`accessibility-spec.md` § Announcement and semantics).
  page.said.textContent = "";
  if (said) window.setTimeout(() => fill(page.said, ...[].concat(said)), 0);
}

/* -- what is like it ------------------------------------------------------------- */

const why = (reasons) => firstReason(reasons, { against: "work" });

/* *Like it, in your collection*: `GET /api/works/{id}/related`, the catalogue's own
 * answer, each picture with why it is here. */
function likeIt(work) {
  const part = passage("like-it", "Like it, in your collection", { waiting: "Looking through your collection…" });
  api(`${workPath(work.artwork_id)}/related`).then(
    ({ related }) => {
      const reasons = new Map(related.map((one) => [one.work.artwork_id, one.reasons]));
      if (!related.length) part.say("It is the only work you have.");
      else part.put(hang(related.map((one) => one.work), { name: "Like it, in your collection", height: 14, why: (one) => why(reasons.get(one.artwork_id)) }));
    },
    () => part.say("What is like it could not be read just now."),
  );
  return part.node;
}

/* How long after an unfinished answer the rest is asked for, and how many times: the
 * server goes on asking behind it, so the same request a little later has more. */
const BEYOND_AGAIN_MS = 3000;
const BEYOND_TRIES = 10;

const NOTHING_BEYOND = {
  not_configured: "Arrt looks for these on Wikidata, which is not set up on this server.",
  registry_unavailable: "Wikidata could not be asked just now.",
  nothing_to_go_on: "Too little is known about it to say what it leads to.",
};

/* Works that are not here and that this one leads to, each with why and *Keep*, from a
 * `…/beyond` route. It can take seconds, so its place is held; what comes late is added
 * at the end, and nothing already hung moves or goes. */
function elsewhere(path, heading, line) {
  const part = passage("elsewhere", heading, { line, waiting: "Looking further afield…" });
  const reasons = new Map();
  let wall = null;
  const hangThe = (offers) => {
    const fresh = offers.filter((offer) => !reasons.has(offer.qid));
    for (const offer of fresh) reasons.set(offer.qid, offer.reasons);
    if (!fresh.length) return;
    if (wall) {
      hangMore(wall, fresh);
      return;
    }
    wall = hang(fresh, { name: heading, height: 14, why: (offer) => why(reasons.get(offer.qid)), act: (offer) => keepControl(offer) });
    part.put(wall);
  };
  (async () => {
    for (let tries = 1; ; tries += 1) {
      let answer = null;
      try {
        answer = await api(path);
      } catch (failure) {
        if (!wall) part.say("What it leads to could not be read just now.");
        return;
      }
      // The first answer can come before the page is drawn; after it, the page is
      // either there or gone.
      if (tries > 1 && !part.node.isConnected) return;
      hangThe(answer.beyond);
      if (answer.complete || tries === BEYOND_TRIES) {
        if (!wall) part.say(NOTHING_BEYOND[answer.reason] || "Nothing was found that it leads to.");
        return;
      }
      await new Promise((resolve) => setTimeout(resolve, BEYOND_AGAIN_MS));
      if (!part.node.isConnected) return;
    }
  })();
  return part.node;
}

/* -- where it came from ----------------------------------------------------------- */

/* The machinery behind one door, at the foot of the page: the picture's own file, every
 * source it can be had from, the Get that brought it, and its Wikidata item. */
function record(detail) {
  const { work, original, get } = detail;
  const measured = original
    ? facts([
        ["Pixels", `${original.width} × ${original.height}`],
        ["Size", `${(original.byte_size / 1048576).toFixed(1)} MB`],
        // Where it lies and what it hashes to are for whoever is debugging the store.
        ["File", DEBUG ? original.relative_path : null],
        ["Content hash", DEBUG ? original.content_hash : null],
      ])
    : null;
  return el("details", { class: "work-record", open: DEBUG }, [
    el("summary", {}, [el("h2", { text: "Where it came from" })]),
    el("div", { class: "work-record-parts" }, [
      facts([
        [
          "Came from",
          get
            ? el("span", {}, [
                link({ view: "get", id: get.run_id }, { class: "link", text: "Its Get", "aria-label": `Open the Get ${work.title} came from` }),
                ` · accepted ${dated(get.accepted_at)}`,
              ])
            : null,
        ],
        ["Wikidata", work.wikidata_qid ? wikidataLink(work.wikidata_qid, work.wikidata_qid) : null],
      ]),
      original
        ? el("section", {}, [
            el("h3", { text: "Picture" }),
            measured,
            fitBadge(work),
            work.fit_note ? el("p", { class: "muted", text: work.fit_note }) : null,
          ])
        : null,
      el("section", {}, [
        el("h3", { text: "Where it can be obtained" }),
        detail.sources.length
          ? table(
              "Every recorded source, the primary one first.",
              ["Source", "Rights", "Primary", "Last fetch", "URL"],
              detail.sources.map((s) => [
                museumName(s.provider),
                RIGHTS_WORDS[s.rights_status] || s.rights_status,
                s.is_primary ? "Yes" : "No",
                s.last_fetch_status ? FETCH_WORDS[s.last_fetch_status] || s.last_fetch_status : "Not fetched yet",
                s.url,
              ]),
            )
          : el("p", { class: "muted", text: "No sources are recorded." }),
      ]),
      // What was made from the master, and the mat's colour as a hex, are the store's
      // own record, shown only in debug (ruling 1 of 2026-10-11).
      DEBUG ? rendered(detail.renditions) : null,
      DEBUG ? matRecord(detail.mat_colors) : null,
    ]),
  ]);
}

function rendered(renditions) {
  return el("section", {}, [
    el("h3", { text: "What has been rendered" }),
    renditions.length
      ? table(
          "A rendition is stale when the picture it was made from is no longer the picture this work holds.",
          ["Kind", "Target", "File", "State"],
          renditions.map((r) => [
            r.kind,
            `${r.target_width} × ${r.target_height}`,
            r.relative_path,
            r.stale ? `${GLYPHS.problem} stale — needs regenerating` : `${GLYPHS.good} current`,
          ]),
        )
      : el("p", { class: "muted", text: "Nothing has been rendered for this work yet." }),
  ]);
}

/* What this work is said to be, in the vocabulary the collection filters by.
 * `artist` is the work's own artist, for the one facet that names them. */
function filedUnder(facets, artist) {
  if (!facets.length) return null;
  // `facts` as well as `facets`, so it inherits the two-column grid every other
  // labelled list on this screen is drawn in — one list of facts about a work
  // should not be laid out two ways because one of them carries a mark.
  const list = el("dl", { class: "facts facets" });
  // Grouped by kind rather than one row per facet: a work with three subjects is
  // three claims of one kind, and three "Subject" terms down the left would read
  // as three different questions. Ordered by the vocabulary rather than by what
  // the store happened to return, so two works read in the same order.
  const known = Object.keys(FACET_KIND_WORDS);
  // Anything the client has no word for still goes on the page, after the six it
  // does. A kind this map has not caught up with is a fact about the work, and
  // dropping it silently is worse than printing its raw token.
  const unknown = [...new Set(facets.map((facet) => facet.kind))].filter((kind) => !(kind in FACET_KIND_WORDS));
  for (const kind of [...known, ...unknown]) {
    const held = facets.filter((facet) => facet.kind === kind);
    if (!held.length) continue;
    list.append(el("dt", { text: FACET_KIND_WORDS[kind] || kind }), el("dd", {}, facetValues(held, artist)));
  }
  return el("div", { class: "filed-under" }, [list, el("p", { class: "footnote", text: howKnown(facets) })]);
}

/* One kind's values, each recorded one with its mark.
 *
 * A tick and not a word: an annotation is read after the value it qualifies and must be
 * quieter than it. The word is there for assistive technology, so neither colour nor
 * shape is the sole carrier of a distinction that decides how much authority a value has. */
function facetValues(held, artist) {
  const nodes = [];
  for (const facet of held) {
    if (nodes.length) nodes.push(", ");
    nodes.push(facetValue(facet, artist));
    if (recorded(facet)) {
      nodes.push(
        el("span", { class: "sourced", title: RECORDED }, [
          // Hidden from a screen reader, which hears "recorded" instead.
          el("span", { class: "tick", text: GLYPHS.yes, "aria-hidden": true }),
          el("span", { class: "visually-hidden", text: "recorded" }),
        ]),
      );
    }
  }
  return nodes;
}

/* One value, as the way to its page where it has one. The artist facet is the
 * work's artist, read by the server from who made it, and opens the Artist page:
 * an artist is not a topic, and their QID's Topic page would hold none of their
 * works. Any other value naming a Wikidata item is a topic, and opens its page; one that
 * names none opens Works, showing yours that share it. */
function facetValue(facet, artist) {
  if (facet.kind === "artist" && artist) {
    return link({ view: "artist", id: artist.artist_id }, { class: "facet-value link", text: facet.value });
  }
  if (facet.value_qid) return link({ view: "topic", id: facet.value_qid }, { class: "facet-value link", text: facet.value });
  if (!(facet.kind in FACET_KIND_WORDS)) return el("span", { class: "facet-value", text: facet.value });
  // Escaped here as well as by the address: Works keeps several values to a kind in one
  // parameter, each escaped on its own (`screens/collection.js`).
  return link({ view: "collection", params: { [facet.kind]: encodeURIComponent(facet.value) } }, { class: "facet-value link", text: facet.value });
}

/* *Edit…*: the work's settings, of which it has one, its commentary — the
 * curator's own line on the label, never the source's metadata
 * (`information-architecture.md` § Boundaries). Saved and repainted from the
 * dossier the server answers; the keyboard comes back to *More*. A count under
 * the field says how long it is against the server's cap, which is the cue
 * against a paragraph; the server trims, turns nothing into none, and refuses
 * past the cap, said beside *Save*. */
function editWork(opener, page) {
  const { work } = page;
  const fieldId = "work-commentary";
  const helpId = "work-commentary-help";
  const countId = "work-commentary-count";
  const field = el("textarea", { id: fieldId, rows: "3", "aria-describedby": `${helpId} ${countId}` });
  field.value = work.commentary || "";
  const count = el("p", { class: "muted commentary-count", id: countId });
  const recount = () => {
    // Characters as the server counts them, after its trim: code points, so an
    // accented letter or an emoji is one.
    const length = Array.from(field.value.trim()).length;
    const over = length > COMMENTARY_MAX;
    count.textContent = over
      ? `${length} of ${COMMENTARY_MAX} characters: too long to save.`
      : `${length} of ${COMMENTARY_MAX} characters.`;
    count.classList.toggle("commentary-over", over);
  };
  field.addEventListener("input", recount);
  recount();
  let panel = null;
  const save = el("button", {
    class: "action",
    type: "button",
    text: "Save",
    "aria-label": `Save the commentary on ${work.title}`,
    onclick: (event) =>
      attempt(
        event.currentTarget,
        `save the commentary on ${work.title}`,
        () => api(`${workPath(work.artwork_id)}/commentary`, { method: "POST", body: JSON.stringify({ commentary: field.value }) }),
        {
          then: (detail) => {
            panel.close();
            paint(detail, page.visit, { focus: "more" });
          },
        },
      ),
  });
  panel = openPanel({
    title: `Edit ${work.title}`,
    closeLabel: "Cancel",
    body: [
      el("div", { class: "field commentary-field" }, [
        el("label", { for: fieldId, text: "Commentary" }),
        el("p", { class: "muted field-help", id: helpId, text: COMMENTARY_HELP }),
        field,
        count,
      ]),
    ],
    actions: [save],
    onClose: () => {
      if (opener.isConnected) opener.focus();
    },
  });
}

/* Read afresh where the work is and say so, with a sentence about the act, putting the
 * keyboard on `focus`, the control that stands where the pressed one stood. */
async function refreshPlacements(page, said = "", focus = null) {
  page.visit.where.placements = await api(`${workPath(page.work.artwork_id)}/placements`);
  if (!page.state.isConnected) return;
  paintPlacements(page, { said });
  if (focus && !focus.hidden) focus.focus();
}

/* *Hang…*: the walls of the house with this work on each (`core/wallsheet.js`), where
 * pressing one hangs it. What became of it is said after, with the way back beside it: the
 * build names a work that was hung and cannot be shown yet, and why, which a curator
 * should hear now rather than notice at the wall. */
function chooseWall(control, page) {
  const { work } = page;
  return hangOnAWall({
    control,
    artworkIds: [work.artwork_id],
    title: work.title,
    then: (hung) => page.hung.tell(hung),
  });
}

/* *Add to theme…*: the selection's dialog (`core/membership.js`), for this one
 * work. The themes are read when it is pressed; a theme already holding the
 * work is not offered, since adding it there would do nothing. */
async function addToTheme(control, page) {
  const { work } = page;
  const themes = await readFirst("add to theme", control, `add ${work.title} to a theme`, async () => offeredThemes(await api("/api/themes")));
  if (!themes) return;
  const holding = new Set(page.visit.where.placements.themes.map((placement) => placement.theme.theme_id));
  const confirm = el("button", { class: "action add-confirm", type: "button" });
  const settle = () => {
    confirm.disabled = !choice.ready();
    confirm.textContent = `Add to ${choice.destination()}`;
  };
  const choice = themeChoice(themes.filter((theme) => !holding.has(theme.theme_id)), { known: themes, onChange: settle });
  settle();
  const panel = openPanel({ title: `Add ${work.title} to a theme`, body: choice.fields, actions: [confirm], closeLabel: "Cancel" });
  confirm.addEventListener("click", () =>
    attempt(confirm, `add ${work.title} to ${choice.destination()}`, async () => {
      const theme = await choice.chosen();
      await addWorksToTheme(theme.theme_id, [work.artwork_id]);
      // Closed before the page takes the keyboard, so the dialog handing
      // focus back to its opener does not land after it.
      panel.close();
      const said = theme.made ? `Made ${theme.name}, with ${work.title} in it. ` : `Added ${work.title} to ${theme.name}. `;
      await refreshPlacements(page, [said, openTheme(theme)], control);
    }),
  );
}

/* The undo for *Remove…* from every wall. The work goes back on the walls whose
 * theme holds it as the undo lands, and the sentence says so. */
async function allowAgain(control, page) {
  const { work } = page;
  await attempt(control, `allow ${work.title} on walls again`, () => api(`/api/exclusions/${encodeURIComponent(work.artwork_id)}`, { method: "DELETE" }), {
    then: () => refreshPlacements(page, ALLOWED_AGAIN, page.hang),
  });
}

/* Said after the undo, in the words `art_display(action='allow_again')` uses, so
 * an agent and a click are told one thing about when the work returns. */
const ALLOWED_AGAIN = RESTORE_CONSEQUENCE;

/* *Match on Wikidata…*: which item the work is, corrected in a dialog
 * (`core/identity.js`), its form open since opening the dialog was the asking.
 * The page repaints from the record the route answers with. */
function matchOnWikidata(trigger, page) {
  const { work } = page;
  const panel = openPanel({
    title: `Match ${work.title} on Wikidata`,
    body: [
      identityControl("work", work, (answer) => {
        panel.close();
        // What it leads to is asked of its item, so it is asked again.
        page.visit.elsewhere = null;
        paint(answer, page.visit, { focus: "more" });
      }, { open: true }),
    ],
  });
}

/* *Archive…* under *More*, and *Restore* the filled act once it is archived.
 *
 * The two directions of one state machine, so a page offers only the one the
 * work's status leaves available. Nothing alarming either way: both are
 * ordinary reversible acts, and there is no danger class in this stylesheet to
 * reach for. `control` is what was pressed (*More* for Archive…), and a refusal is
 * said beside it. */
async function archive(control, page) {
  const { work } = page;
  const act = `archive ${work.title}`;
  let showing = null;
  // The walls are asked before the question, which needs them; a failure there
  // is this act failing, and is said beside it.
  const asked = await attempt(control, act, async () => {
    showing = await wallsShowing(work.artwork_id);
  });
  if (!asked) return;
  const agreed = await confirmAct({
    title: `Archive ${work.title}?`,
    consequence: wallConsequence(showing),
    confirmLabel: "Archive",
  });
  if (!agreed) return;
  await attempt(control, act, () => api(`${workPath(work.artwork_id)}/archive`, { method: "POST" }), {
    then: (detail) => paint(detail, page.visit, { focus: "primary" }),
  });
}

async function restore(control, page) {
  const { work } = page;
  const agreed = await confirmAct({
    title: `Restore ${work.title}?`,
    consequence: RESTORE_CONSEQUENCE,
    confirmLabel: "Restore",
  });
  if (!agreed) return;
  await attempt(control, `restore ${work.title}`, () => api(`${workPath(work.artwork_id)}/restore`, { method: "POST" }), {
    then: (detail) => paint(detail, page.visit, { focus: "primary" }),
  });
}

/* Which walls are showing this work, asked of the walls themselves.
 *
 * **Evaluated, never predicted.** `GET /api/manifest` builds a wall's manifest
 * without writing it, applying the same five exclusion rules the real build
 * applies — so a work that is in a hung theme but has no rendition is in that
 * wall's *exclusions* and not on its wall, and archiving it costs that room
 * nothing. A client that answered this from theme membership would name a wall
 * that was never showing the picture, which is a confirmation teaching the
 * curator that its sentences are guesses.
 *
 * **Per wall, because the manifest is per wall.** Two rooms hang different
 * themes and are asked separately. A wall with nothing hanging is not asked at
 * all — the route refuses one, and correctly: there is no theme to evaluate, and
 * a room showing nothing cannot lose a picture.
 *
 * The same two-request shape the Walls screen uses. It is written here rather
 * than shared because a `core/` module is what two callers earn, and these two
 * want different answers out of the same reads — that screen renders every
 * manifest, this one asks a single yes-or-no of each. */
async function wallsShowing(artworkId) {
  const walls = await api("/api/walls");
  const hung = walls.walls.filter((wall) => wall.theme);
  const builds = await Promise.all(
    hung.map(async (wall) => [wall, await api(`/api/manifest?wall_id=${encodeURIComponent(wall.wall_id)}`)]),
  );
  return builds
    .filter(([, manifest]) => manifest.entries.some((entry) => entry.artwork_id === artworkId))
    .map(([wall]) => wall.name);
}

/* The sentence that names which walls lose the picture, or no sentence at all.
 *
 * **The empty string is a real answer and not a degenerate one.** `confirmAct`
 * renders no description element for it, which is the difference between a
 * confirmation that says nothing about the wall because there is nothing to say
 * and one that says nothing because it never looked.
 *
 * **It says "now"**, because the archive takes the work off every feed as it
 * lands, and that Restore brings it back, which it does as the restore lands. It
 * is worded to survive more than one wall — these names can be walls hanging
 * *different* themes, so it cannot say "that theme". */
function wallConsequence(names) {
  if (!names.length) return "";
  const walls = listed(names);
  const showing = names.length === 1 ? "is showing" : "are showing";
  const losing = names.length === 1 ? "loses" : "lose";
  // Now, not at the next hang: Programming takes an archived work off every
  // published feed that carries it as the archive lands
  // (`tests/unit/test_reconciliation.py`).
  return `${walls} ${showing} this work, and ${losing} it now. It stays in the theme, and Restore brings it back.`;
}

/* The mat shows its colour and nothing else.
 *
 * `MatColor` keeps the method, the model and the date it was derived, and must —
 * that record is what makes "the new model picked a worse colour" answerable and
 * reversible, and what makes the engine's silent fallback to a darkened dominant
 * colour visible at all. But that is a diagnostic question asked rarely, and the
 * superseded-choices table that stood here put the audit trail where the label
 * goes. **Nothing about this reduces what is stored.** */
function matRecord(matColors) {
  const current = matColors.find((mat) => mat.is_current);
  return el("section", {}, [
    el("h3", { text: "Mat colour" }),
    current
      ? el("p", { class: "mat" }, [
          // The swatch is the only place in this client that puts data in a style
          // attribute, and it is safe because the catalogue refuses a mat colour
          // that is not `#rrggbb` on the way in. The hex is printed beside it, so
          // the colour is never the sole carrier.
          el("span", { class: "mat-swatch", style: `background: ${current.hex_rgb}` }),
          el("span", { text: current.hex_rgb }),
        ])
      : el("p", { class: "muted", text: "No mat colour has been chosen for this work." }),
  ]);
}

/* -- a work you do not have ------------------------------------------------------
 *
 * What the registry knows of a work the library does not hold, or why it cannot say. It is
 * Wikidata's to answer, which can take seconds, so the page opens at once on what the
 * picture that was pressed had on it (`core/met.js`), and the rest is added to it: the
 * picture that is up stays up, and only the lines of its label that have changed change. */

async function viewRegistryWork(qid, generation, among) {
  const arriving = state.arriving;
  const met = arriving ? recall(qid) : null;
  const asked = api(`/api/registry/works/${encodeURIComponent(qid)}`);
  const visit = { generation, among };
  let shown = met && unheldRoom(qid, met, visit);
  if (shown) {
    shown.say("Asking Wikidata for the rest…");
    setTitle(generation, named(met.title, qid));
    render(generation, shown.node);
  }
  let page;
  try {
    page = await (shown || !arriving ? asked : whileAsking(generation, asked, () => roomToCome("Asking Wikidata about this work…")));
  } catch (failure) {
    if (!shown) throw failure;
    shown.say(NOT_ANSWERED);
    return;
  }
  if (page.held_artwork_ids.length) {
    if (generation === state.nav) redirect("work", page.held_artwork_ids[0]);
    return;
  }
  if (page.state !== "known") {
    if (shown) {
      shown.say(page.note);
      return;
    }
    render(
      generation,
      backRow(),
      el("h1", { text: page.state === "not_found" ? "Wikidata has no such work" : `Wikidata ${qid}` }),
      el("p", { class: "note", text: page.note }),
    );
    return;
  }
  setTitle(generation, named(page.title, qid));
  remember(qid, page);
  if (shown) {
    shown.say("");
    shown.learn(page);
  } else {
    shown = unheldRoom(qid, page, visit);
    render(generation, shown.node);
  }
  // Asked for before this page was opened, it is followed from here, and *Keep* says so.
  if (page.asked) await resume(qid, page.asked);
  const maker = page.creators[0];
  const scans = el("section", { class: "passage look", "aria-labelledby": "look-heading" });
  const more = maker ? passage("more-by", `More by ${namedOne(maker.name, maker.qid)}`, { waiting: "Asking Wikidata…" }) : null;
  // Nothing at all, when the page has been left and the room is not on it.
  shown.node.after(
    ...[
      el("div", { class: "work-about" }, [whereItIs(page, qid), howBig(page)]),
      elsewhere(`/api/registry/works/${encodeURIComponent(qid)}/beyond`, "What is like it", null),
      more ? more.node : null,
      scans,
    ].filter(Boolean),
  );
  // Neither waits for the other: the scans are polled for as long as a source is still
  // being asked.
  meanwhile(generation, () =>
    Promise.all([watchLook(scans, qid, { first: page.image ? null : (found) => shown.showScan(found, maker), lead: slowerWay(page, qid) }), more ? paintMoreBy(more, maker, qid) : null]),
  );
}

const NOT_ANSWERED = "Wikidata could not be asked for the rest just now. Reload the page to ask again.";

/* The room of a work not held, from what is known of it, a tile's worth or the whole.
 * `learn(page)` takes what Wikidata has said, `showScan(found, maker)` the first scan a
 * source answers with where the work has no picture of its own, and `say(words)` is the
 * line under the acts that tells what is being waited for, or why it did not come. */
function unheldRoom(qid, known, visit) {
  const { among } = visit;
  const work = { ...known };
  let open = () => lookClosely(work, among, closely);
  const closely = el("button", { class: "action quiet", type: "button", text: "Look closely", "data-focus-key": CLOSELY, onclick: () => open() });
  // What stands in the place until there is a picture opens nothing.
  const opening = (node, opens) => {
    closely.hidden = !opens;
    node.classList.toggle("picture-opens", opens);
    if (opens) node.addEventListener("click", () => open());
    return node;
  };
  const drawn = () => opening(picture(work, { eager: true, sizes: PICTURE_SIZES, under: work.under }), Boolean(work.image));
  const swap = (next) => {
    frame.replaceWith(next);
    frame = next;
  };
  let frame = drawn();
  const saying = () => ({ heading: "h1", kicker: work.wanted ? "Not in your collection. It is on your Wanted list." : "Not in your collection" });
  const said = label(work, {
    ...saying(),
    acts: [
      keepControl({ qid, title: named(work.title, qid), state: "image_found", in_review: null }, {
        className: "action",
        focusKey: ACT,
        ended: (keep) => {
          becomesYours(node, keep, visit).catch((failure) => console.warn(`The work's own page could not be drawn: ${failure.message}`));
          return true;
        },
      }),
      closely,
    ],
  });
  const whose = el("p", { class: "picture-whose" });
  const asking = el("p", { class: "label-asking", role: "status" });
  said.append(whose, asking);
  const node = room(work.mat, [backRow(), frame, said].filter(Boolean), { class: "room-work work-room" });
  roomFromPicture(work, frame);
  return {
    node,
    learn(page) {
      const { image } = work;
      // Wikidata's word over the tile's on who made it; its colour, and the shape its
      // picture is drawn in, stay.
      Object.assign(work, { artist: null, artist_qid: null }, page);
      relabel(said, work, saying());
      if (page.image === image) return;
      swap(drawn());
      roomFromPicture(work, frame);
    },
    showScan(found, maker) {
      const scan = scanAsPicture(found, qid, { title: named(work.title, qid), maker });
      open = () => scan.open(closely);
      swap(opening(scan.frame, true));
      whose.textContent = scan.words;
    },
    say(words) {
      asking.textContent = words;
    },
  };
}

/* Who made it, each a way to their page, and who has it. */
function whereItIs(page, qid) {
  const makers = page.creators.flatMap((person, at) => (at ? [", ", personLink(person)] : [personLink(person)]));
  return el("section", { class: "work-story", "aria-labelledby": "about-it" }, [
    el("h2", { id: "about-it", text: "About it" }),
    facts([
      ["By", makers.length ? el("span", {}, makers) : null],
      ["Held by", page.holders.length ? page.holders.map(holderLine).join("; ") : null],
      ["Its item", wikidataLink(qid, `Wikidata ${qid}`)],
    ]),
  ]);
}

function holderLine(holder) {
  return holder.inventory ? `${holder.name} (${holder.inventory})` : holder.name;
}

/* Under the scans' heading: what *Keep* does without them, and *Get*, which lets a
 * person choose the theme and judge the copy. */
const SLOWER_WAY = "Keep finds the best copy by itself. To choose the theme it joins, or to judge the copy first, get it here.";

/* What the panel below shows, and what a Get adds. */
const GET_LINE = "These are what the sources hold now; getting the work records them and spends nothing.";

/* Said because the two can differ: Wikidata's choice of picture is not necessarily what
 * a Get brings back, and the scans below are. */
const WIKIDATA_PICTURE_LINE = "The picture above is the one Wikidata names";

function slowerWay(page, qid) {
  const size = pixelSize(page.image_width, page.image_height);
  return [
    el("p", { text: SLOWER_WAY }),
    getOne(qid, { quiet: true }),
    el("p", { class: "muted", text: GET_LINE }),
    page.image
      ? el("div", { class: "row picture-size" }, [el("span", { class: "muted", text: size ? `${WIKIDATA_PICTURE_LINE}, ${size}.` : `${WIKIDATA_PICTURE_LINE}.` }), size && page.fit ? fitBadge(page) : null])
      : null,
  ].filter(Boolean);
}

/* The rest of the artist's work, the next thing to look at: what the Artist page lists,
 * without this one, asked after the page is drawn. */
async function paintMoreBy(part, maker, qid) {
  let view;
  try {
    view = await api(maker.artist_id ? `/api/artists/${encodeURIComponent(maker.artist_id)}/registry` : `/api/registry/artists/${encodeURIComponent(maker.qid)}`);
  } catch (failure) {
    view = { state: "unavailable", note: "Wikidata could not be asked just now." };
  }
  if (!part.node.isConnected) return;
  if (view.state !== "known") {
    part.say(view.note);
    return;
  }
  const others = view.works.filter((work) => work.qid !== qid);
  if (others.length) part.put(...theirWork(others, { name: `More by ${namedOne(maker.name, maker.qid)}`, by: maker }));
  else part.say("Wikidata lists nothing else by them.");
}
