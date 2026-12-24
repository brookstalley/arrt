/* New arrivals: what Arrt has found and is unsure of, at `#to_review`.
 *
 * A few pictures brought to the door to be looked at. **One at a time**, large, with why
 * it is here and what is in doubt, and two acts, *Keep* and *Pass*; or **all together**
 * (`?view=all`), a hang to choose several from. `?work=<id>` is the picture showing.
 *
 * **It is never a chore** (`experience-vision.md`, rule 6). Nothing here counts what is
 * left, nothing is late, and leaving is as good as deciding. **Going to the next picture
 * decides nothing**: only *Keep* and *Pass* do.
 *
 * A decision is held a while before it is sent, because the server takes none back
 * (`core/arriving.js`), so *Undo* is offered for as long as it can be kept and not a
 * moment after. The buttons stay where they are while the pictures change above them, so
 * the hand and the focus do too.
 *
 * The room is one brown throughout: a picture nobody has kept has no mat, and scans that
 * differ in their colour are to be seen against a ground that does not. Everything a Get's
 * own page can do is one step away, through the line that says why a picture is here. */

import { attempt } from "../core/acting.js";
import { decide, doubtsOf, joinsWords, keptLately, readAgain, readArrivals, takeBack, whyHere } from "../core/arriving.js";
import { ANOTHER_PICTURE, facts, pixelSize, REASON_SENTENCES } from "../core/badges.js";
import { paintWanted } from "../core/awaiting.js";
import { api } from "../core/api.js";
import { compare } from "../core/comparing.js";
import { confirmAct } from "../core/confirm.js";
import { counted } from "../core/counting.js";
import { stamp } from "../core/dates.js";
import { destinationOf, readThemes } from "../core/destination.js";
import { openPanel } from "../core/editing.js";
import { hang, hangMore } from "../core/hang.js";
import { calledOf, label } from "../core/label.js";
import { look } from "../core/looking.js";
import { copiesOf, picture } from "../core/picture.js";
import { museumName, RIGHTS_WORDS } from "../core/providers.js";
import { el, emptyState, fill, guard, render } from "../core/render.js";
import { prose } from "../core/reviewing.js";
import { room } from "../core/room.js";
import { hrefFor, link } from "../core/router.js";
import { runKind } from "../core/runs.js";
import { asWork, readScans, scanStrip, sizeWords, stripWaiting } from "../core/reproductions.js";
import { state } from "../core/state.js";
import { actionMenu, toolbar } from "../core/toolbar.js";

/* What is on the page: its reading, its view, and the end of everything it listens to. */
let page = null;

/* The decisions made on this page that can still be taken back, the last at the end. */
let held = [];

/* What was last done here, said beside the acts: `{ words, record }`. */
let done = null;

const idOf = (arrival) => arrival.card.work.work_id;
const titleOf = (arrival) => arrival.card.work.title;
const nameOf = (arrival) => calledOf(asWork(arrival.card, null));

export async function viewToReview(generation) {
  const together = state.params.view === "all";
  // The same pictures seen the other way: the page is still up, so what it has read is
  // what there is. Asked for again as it was, it is read again.
  const turned = Boolean(page) && page.node.isConnected && page.together !== together;
  const reading = turned ? page.reading : begin();
  if (page) page.ended.abort();
  await reading.opened;
  // The picture an address names may be in a Get not read yet.
  if (state.params.work) await until(reading, () => find(reading, state.params.work));
  if (generation !== state.nav) return;
  // The router keeps the place of a page that changes under somebody. These are two
  // pages, and the second begins at its top.
  if (turned) window.scrollTo(0, 0);
  held = [];
  done = null;
  if (!reading.waiting.length) return drawEnd(generation, reading);
  if (together) return drawTogether(generation, reading);
  drawOne(generation, reading, find(reading, state.params.work) || reading.waiting[0]);
}

const find = (reading, workId) => reading.waiting.find((arrival) => idOf(arrival) === workId);

/* A reading whose batches go to whatever is on the page by then. */
function begin() {
  const reading = readArrivals({
    arrived: (some) => {
      if (page && page.reading === reading && page.arrived) page.arrived(some);
      for (const waiting of reading.watchers || []) waiting();
    },
  });
  return reading;
}

function until(reading, there) {
  if (there()) return null;
  return Promise.race([
    new Promise((resolve) => {
      (reading.watchers ||= []).push(() => there() && resolve());
    }),
    reading.ended.catch(() => {}),
  ]);
}

/* Put `nodes` on the page as its new view. `arrived` is told of pictures read later. */
function open(generation, reading, together, nodes, arrived = null) {
  if (page) page.ended.abort();
  page = { reading, together, arrived, node: nodes[0], ended: new AbortController() };
  render(generation, ...nodes);
  return page.ended.signal;
}

// -- what was done, and taking it back --------------------------------------------------------

const DONE = { keep: "Kept", pass: "Passed on" };
const UNDOING = { keep: "keep", pass: "pass on" };

/* The line saying what was last done, with Undo while it can be. Not a live region: one
 * sentence, `announce`, says it together with what is showing now. */
function doneLine() {
  const words = el("span", {});
  const undo = el("button", { type: "button", class: "action quiet arrivals-undo", text: "Undo" });
  const node = el("div", { class: "arrivals-done" }, [words, undo]);
  const draw = () => {
    // Its place is kept where the buttons over it would otherwise move.
    node.toggleAttribute("data-nothing", !done);
    if (!done) return;
    fill(words, ...done.words);
    const can = Boolean(done.record);
    // Hidden under the finger, the keyboard would fall to the top of the page.
    if (!can && document.activeElement === undo) page.view.stand();
    undo.hidden = !can;
    if (can) undo.setAttribute("aria-label", `Undo: don't ${UNDOING[done.act]} ${done.title}`);
  };
  draw();
  return { node, undo, draw };
}

/* A sentence for a screen reader, in a region that is there before it is filled. */
function announcer() {
  const node = el("p", { class: "visually-hidden arrivals-said", role: "status" });
  return { node, say: (words) => setTimeout(() => (node.textContent = words), 0) };
}

const titled = (title) => el("em", { text: title });

/* Decide on `chosen` (`core/arriving.js`, `decide`), take them off what is waiting, and
 * keep how to say so and how to take it back. What the page showing then does about it is
 * its own (`page.view`): `settled()` when a decision has been sent, `back(arrivals)` when
 * some came to nothing and wait again, and `stand()`, where the focus goes when the
 * control it was on is no more. */
function act(reading, chosen, verb, { reason = null } = {}) {
  const works = chosen.map(({ arrival }) => arrival);
  const wanting = verb === "keep" ? chosen.filter(({ scan }) => !scan).length : 0;
  // Back among the others where each was, whatever has gone from between them since.
  const bring = (some) => {
    reading.waiting = [...new Set([...reading.waiting, ...some])].sort((a, b) => a.came - b.came);
  };
  const live = () => page && page.reading === reading && page.node.isConnected;
  const record = decide(chosen, verb, {
    reason,
    sent: (answers) => {
      forget(record);
      const notices = answers.map(({ notice }) => notice).filter(Boolean);
      if (done && done.record === record) {
        done.record = null;
        if (notices.length) done.words = [...done.words, ` ${notices.join(" ")}`];
      }
      if (live()) page.view.settled();
    },
    failed: (some) => {
      forget(record);
      if (done && done.record === record) done = null;
      bring(some.map(({ arrival }) => arrival));
      if (live()) page.view.back(some.map(({ arrival }) => arrival));
    },
  });
  if (!record) return false;
  reading.waiting = reading.waiting.filter((arrival) => !works.includes(arrival));
  const title = works.length === 1 ? titleOf(works[0]) : counted(works.length, "picture");
  held.push(record);
  done = { record, act: verb, title, bring: () => bring(works), works, words: wordsFor(verb, works, wanting) };
  record.done = done;
  return true;
}

/* What was last done, as a sentence to be heard. */
const spoken = () => done.words.map((part) => (typeof part === "string" ? part : part.textContent)).join("");

function wordsFor(verb, works, wanting) {
  const what = works.length === 1 ? titled(titleOf(works[0])) : counted(works.length, "picture");
  if (!wanting) return [`${DONE[verb]} `, what, "."];
  if (works.length === 1) return [what, " waits in ", link({ view: "wanted" }, { class: "link", text: "Wanted" }), " for a scan."];
  return [`${DONE[verb]} `, what, `. ${counted(wanting, "of them waits", "of them wait")} in `, link({ view: "wanted" }, { class: "link", text: "Wanted" }), " for a scan."];
}

function forget(record) {
  held = held.filter((one) => one !== record);
}

/* Take the last decision back: the works it was about, or null when none could be. The
 * one before it is then the last, and can be taken back in its turn. */
function undoLast() {
  const record = held.pop();
  if (!record || !takeBack(record)) return null;
  record.done.bring();
  done = held.length ? held.at(-1).done : null;
  return record.done;
}

// -- one at a time --------------------------------------------------------------------------------

/* The keys, and whether somebody has turned them off: a letter alone is an act here, and
 * WCAG 2.1.4 asks that such a key can be. Kept on this device, which is what has the
 * keyboard. */
const KEYS_OFF = "arrt.arrivals.keys-off";
const keysOn = () => localStorage.getItem(KEYS_OFF) === null;

/* Where typing goes, and where a key means something already. */
const TYPED_INTO = "input, textarea, select, [contenteditable], [role=menu], [role=menuitem], dialog";

function drawOne(generation, reading, first) {
  let now = null;
  let scan = null;
  let strip = null;
  let shown = 0;

  const said = announcer();
  const line = doneLine();
  const labelled = el("div", { class: "arrival-label" });
  const doubts = el("div", { class: "arrival-doubts" });
  const about = el("p", { class: "arrival-scan-line" });
  const joins = el("p", { class: "arrival-joins" });
  const scans = el("div", { class: "arrival-scans" });
  const more = el("div", { class: "arrival-more" });
  let frame = el("span", { class: "picture" });

  const button = (attrs, onclick) => el("button", { type: "button", ...attrs, onclick });
  // Two presses of a double click are one: the second would decide on a picture that
  // came in under the pointer between them.
  const once = (does) => (event) => event.detail > 1 || does();
  const keep = button({ class: "action", "aria-keyshortcuts": "K" }, once(() => judge("keep")));
  const pass = button({ class: "action quiet", text: "Pass", "aria-keyshortcuts": "P" }, once(() => judge("pass")));
  const closely = button({ class: "action quiet", text: "Look closely" }, () => lookClosely());
  // Whether the picture up now can be opened (`mayLook`), on the button or on ⋯.
  let opens = false;
  const before = button({ class: "arrivals-way", "aria-keyshortcuts": "ArrowLeft" }, () => turn(-1));
  const after = button({ class: "arrivals-way", "aria-keyshortcuts": "ArrowRight" }, () => turn(1));
  before.append(el("span", { "aria-hidden": true, text: "←" }), " Previous");
  after.append("Next ", el("span", { "aria-hidden": true, text: "→" }));
  const keyLine = el("p", { class: "arrival-keys", "aria-hidden": true });
  line.undo.addEventListener("click", undo);

  const side = el("div", { class: "arrival-side" }, [
    labelled,
    doubts,
    about,
    joins,
    el("div", { class: "arrival-acts" }, [keep, pass, closely, more]),
    line.node,
    el("div", { class: "arrival-ways" }, [before, after, link({ view: "to_review", params: { view: "all" } }, { class: "arrivals-way", "data-focus-key": "arrivals-view", text: "All together" })]),
    keyLine,
  ]);
  const wall = el("div", { class: "room-work arrival" }, [frame, side, scans]);
  const node = room(null, [el("h1", { class: "visually-hidden", text: "New arrivals" }), said.node, wall]);

  // -- drawing it -------------------------------------------------------------------------

  /* Put one picture up. `eases` when it takes another's place. */
  function show(arrival, { eases = true } = {}) {
    const { card } = arrival;
    const within = node.contains(document.activeElement);
    now = arrival;
    shown += 1;
    strip = null;
    scan = arrival.showing || card.shown;
    const heldId = card.held_artwork_id;
    const title = titleOf(arrival);
    fill(labelled, label(asWork(card, scan), { kicker: link({ view: "get", id: arrival.run.run_id }, { text: whyHere(arrival) }) }));
    fill(
      doubts,
      ...doubtsOf(card).map(({ kind, words }) =>
        el("p", { "data-doubt": kind }, [
          words,
          kind === "already_held" && heldId ? " " : null,
          kind === "already_held" && heldId ? link({ view: "work", id: heldId }, { text: "See the one you have" }) : null,
        ]),
      ),
    );
    keep.textContent = !card.instances_surviving ? "Add to Wanted" : heldId ? "Keep it too" : "Keep";
    keep.setAttribute("aria-label", !card.instances_surviving ? `Add ${title} to Wanted` : heldId ? `Keep it too: ${title}` : `Keep ${title}`);
    pass.setAttribute("aria-label", `Pass on ${title}`);
    mayLook(copiesOf(asWork(card, scan)));
    drawAbout();
    drawJoins();
    hangScan(eases);
    if (card.instances_surviving > 1) drawScans(arrival);
    else fill(scans);
    drawWays();
    window.history.replaceState(window.history.state, "", hrefFor("to_review", null, { ...state.params, work: idOf(arrival) }));
    state.params = { ...state.params, work: idOf(arrival) };
    // The buttons stay. A link in the label or a scan under it goes with its picture,
    // and the keyboard would fall to the top of the page from it.
    if (within && !node.contains(document.activeElement)) keep.focus({ preventScroll: true });
    ready();
  }

  function hangScan(eases) {
    const next = picture(asWork(now.card, scan), { sizes: "(max-width: 52rem) 100vw, 62vw", eager: true });
    if (copiesOf(asWork(now.card, scan))) {
      next.classList.add("picture-opens");
      next.addEventListener("click", lookClosely);
      // Nothing to look into once it has failed, and everything else still stands.
      const image = next.querySelector("img");
      // A museum's record can be of the frame or the sheet and its picture of the paint.
      image.addEventListener("load", () => next.style.setProperty("--shape", String(image.naturalWidth / image.naturalHeight)));
      image.addEventListener("error", () => {
        next.classList.remove("picture-opens");
        next.removeEventListener("click", lookClosely);
        if (frame === next) mayLook(null);
      });
    }
    if (eases) next.classList.add("arrival-comes");
    frame.replaceWith(next);
    frame = next;
  }

  /* Whether there is a picture to look closely at. With no scan it is not one to judge, and
   * looking is among the quieter acts, on ⋯. */
  function mayLook(copies) {
    opens = Boolean(copies);
    closely.hidden = !opens || !now.card.instances_surviving;
    drawMore();
  }

  function drawAbout() {
    const whose = scan ? [museumName(scan.provider), pixelSize(scan.width, scan.height)].filter(Boolean).join(", ") : "";
    const wikidatas = now.card.work.not_kept_because === "not_asked" ? "No copy yet. This is the picture Wikidata shows of it." : "This is the picture Wikidata shows of it.";
    // Said of this one only where it is not said above of them all.
    const another = scan && scan.shows_picture === false && !doubtsOf(now.card).some(({ kind }) => kind === "another_picture");
    about.textContent = another ? `${whose}. ${ANOTHER_PICTURE}.` : whose || wikidatas;
    about.hidden = !scan && !copiesOf(asWork(now.card, null));
  }

  /* Where a kept one goes, only when that is not where everything goes. */
  function drawJoins() {
    fill(joins);
    joins.hidden = true;
    const { run } = now;
    if (!run.destination_theme_id) return;
    const whose = shown;
    guard(async () => {
      const place = destinationOf(run, await readThemes());
      if (whose !== shown) return;
      if (place.state !== "theme" && place.state !== "deleted") return;
      joins.textContent = joinsWords(place);
      joins.hidden = false;
    });
  }

  function drawWays() {
    const several = reading.waiting.length > 1;
    before.hidden = !several;
    after.hidden = !several;
  }

  function drawKeys() {
    const lit = keysOn();
    const key = (name, does) => el("span", {}, [el("kbd", { text: name }), ` ${does}`]);
    keyLine.hidden = !lit;
    const keeps = keep.textContent;
    fill(keyLine, key("K", keeps.charAt(0).toLowerCase() + keeps.slice(1)), key("P", "pass"), key("← →", "look at another"), now && now.card.instances_surviving > 1 ? key(`1–${Math.min(now.card.instances_surviving, 9)}`, "scans") : null, held.length ? key("U", "undo") : null);
  }

  function drawMore() {
    const had = more.contains(document.activeElement);
    const { card } = now;
    fill(
      more,
      actionMenu({
        label: "More acts on this picture",
        items: [
          opens && closely.hidden ? { label: "Look closely", act: lookClosely } : null,
          { label: "How it was found…", act: () => howFound(now, scan) },
          { label: "Pass, and say why…", act: () => passSayingWhy() },
          card.instances_surviving ? { label: "Turn this scan down…", act: turnScanDown } : null,
          { label: keysOn() ? "Turn the keys off" : "Turn the keys on", act: toggleKeys },
        ].filter(Boolean),
      }),
    );
    if (had) more.querySelector("button").focus();
  }

  /* The scans side by side, once they are read, in the place kept for them. */
  function drawScans(arrival) {
    const whose = shown;
    const several = Math.min(arrival.card.instances_surviving, 12);
    if (!arrival.scans) fill(scans, stripWaiting(several));
    guard(async () => {
      try {
        arrival.scans ||= (await readScans(idOf(arrival))).scans;
      } catch (failure) {
        if (whose === shown) fill(scans, el("p", { class: "arrival-scans-lost" }, ["The other scans could not be read just now. ", button({ class: "link", text: "Try again" }, () => drawScans(arrival))]));
        console.warn(`The scans of an arrival could not be read: ${failure.message}`);
        return;
      }
      if (whose !== shown) return;
      const found = arrival.scans;
      scan = found.find((one) => scan && one.image_id === scan.image_id) || found[0] || scan;
      if (found.length < 2) return fill(scans);
      strip = scanStrip(arrival.card, found, { showing: scan, choose: putUp });
      fill(scans, strip.node, button({ class: "action quiet arrival-compare", text: "Compare them in one place" }, (event) => comparing(event.currentTarget)));
      // Each large copy, so that going from one to the next shows no empty wall.
      for (const one of found) if (one.preview_available) new Image().src = copiesOf(asWork(arrival.card, one)).large;
      drawAbout();
    });
  }

  /* Another scan of the same work, in the same place. */
  function putUp(next) {
    if (!next || next === scan) return;
    scan = next;
    now.showing = next;
    if (strip) strip.show(next);
    drawAbout();
    mayLook(copiesOf(asWork(now.card, scan)));
    hangScan(false);
    said.say(`Showing the scan from ${museumName(next.provider)}, ${sizeWords(next, now.scans)}.`);
  }

  /* The next along, on its way before it is asked for. */
  function ready() {
    const at = reading.waiting.indexOf(now);
    const next = reading.waiting[(at + 1) % reading.waiting.length];
    const copies = next !== now && copiesOf(asWork(next.card, next.card.shown));
    if (copies) new Image().src = copies.large;
  }

  // -- acts --------------------------------------------------------------------------------

  const view = {
    stand: () => keep.focus(),
    settled: () => {
      line.draw();
      drawKeys();
    },
    back: (some) => {
      line.draw();
      drawKeys();
      show(some[0]);
      said.say(`${titleOf(some[0])} is back.`);
    },
  };

  function judge(verb, { reason = null, by = scan } = {}) {
    const at = reading.waiting.indexOf(now);
    // Decided on already, and still up while the last of the others are read.
    if (at < 0) return;
    const { card } = now;
    if (!act(reading, [{ arrival: now, scan: card.instances_surviving ? by : null, work: asWork(card, by) }], verb, { reason })) return;
    follow(at);
  }

  /* What comes after the picture at `at` was decided on. */
  function follow(at) {
    const what = spoken();
    line.draw();
    if (!reading.waiting.length) {
      last(generation, reading, what);
      return;
    }
    show(reading.waiting[at] || reading.waiting[0]);
    drawKeys();
    said.say(`${what} Now showing ${nameOf(now)}.`);
  }

  function undo() {
    const back = undoLast();
    if (!back) return;
    line.draw();
    // Its own button, which has just gone from under the finger.
    if (!done || line.undo.hidden) keep.focus();
    show(back.works[0]);
    drawKeys();
    said.say(`Undone. ${titleOf(now)} is back.`);
  }

  function turn(by) {
    const several = reading.waiting.length;
    if (several < 2) return;
    show(reading.waiting[(reading.waiting.indexOf(now) + by + several) % several]);
    drawKeys();
    said.say(`Now showing ${nameOf(now)}.`);
  }

  function lookClosely() {
    if (!opens) return;
    if (now.scans && now.scans.length > 1) comparing(closely);
    else look([asWork(now.card, scan)], 0, { trigger: closely.hidden ? more.querySelector("button") : closely });
  }

  function comparing(trigger) {
    compare(now.card, now.scans, { showing: scan, looks: strip ? strip.looks : new Map(), trigger, left: putUp, keep: (by) => judge("keep", { by }) });
  }

  function passSayingWhy() {
    const why = el("input", { type: "text", id: "arrival-why", autocomplete: "off" });
    const send = button({ class: "action", text: "Pass" }, () => {
      panel.close();
      judge("pass", { reason: why.value.trim() || null });
    });
    why.addEventListener("keydown", (event) => {
      if (event.key !== "Enter") return;
      event.preventDefault();
      send.click();
    });
    const panel = openPanel({
      title: `Pass on ${titleOf(now)}`,
      lead: "It is not brought to you again. What you say here is remembered with it.",
      body: [el("div", { class: "field" }, [el("label", { for: "arrival-why", text: "Why" }), why])],
      actions: [send],
      closeLabel: "Cancel",
    });
    why.focus();
  }

  async function turnScanDown(trigger) {
    const arrival = now;
    const turned = scan;
    const sure = await confirmAct({
      title: "Turn this scan down?",
      consequence: turned.is_selected
        ? `${titleOf(arrival)} then waits in Wanted for a better scan, and this one is not offered again.`
        : `It is not offered again.${arrival.card.instances_surviving > 1 ? " The other scans stay as they are." : ""}`,
      confirmLabel: "Turn it down",
    });
    if (!sure) return;
    await attempt(trigger, `turn down this scan of ${titleOf(arrival)}`, () => api(`/api/candidate-images/${encodeURIComponent(turned.image_id)}/reject`, { method: "POST", body: "{}" }), {
      then: async () => {
        paintWanted();
        arrival.showing = null;
        const waits = await readAgain(arrival);
        if (now !== arrival) return;
        if (waits) {
          show(arrival, { eases: false });
          said.say(`That scan was turned down. Still showing ${nameOf(arrival)}.`);
          return;
        }
        const at = reading.waiting.indexOf(arrival);
        reading.waiting = reading.waiting.filter((one) => one !== arrival);
        done = { record: null, words: wordsFor("keep", [arrival], 1) };
        follow(at);
      },
    });
  }

  function toggleKeys() {
    if (keysOn()) localStorage.setItem(KEYS_OFF, "yes");
    else localStorage.removeItem(KEYS_OFF);
    drawKeys();
    drawMore();
    said.say(keysOn() ? "Keys are on: K keeps, P passes." : "Keys are off. Every act still has its button.");
  }

  // -- keys --------------------------------------------------------------------------------------

  const KEYS = {
    k: () => judge("keep"),
    p: () => judge("pass"),
    u: undo,
    ArrowLeft: () => turn(-1),
    ArrowRight: () => turn(1),
  };
  const signal = open(generation, reading, false, [node], () => {
    drawWays();
    ready();
  });
  page.view = view;
  document.addEventListener(
    "keydown",
    (event) => {
      // Gone from the page, or under a dialog, whose keys are its own.
      if (!node.isConnected || !keysOn() || event.defaultPrevented || event.repeat) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      if (event.target.closest(TYPED_INTO) || document.querySelector("dialog[open]")) return;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if (/^[1-9]$/.test(key) && now.scans && now.scans.length > 1) putUp(now.scans[Number(key) - 1]);
      else if (Object.hasOwn(KEYS, key)) KEYS[key]();
      else return;
      event.preventDefault();
    },
    { signal },
  );
  show(first, { eases: false });
  drawKeys();
}

/* What the search knows of a work and of the scan on the wall: everything its card on the
 * Get's own page says, for the time somebody wants it. */
function howFound({ card, run }, scan) {
  const { work } = card;
  const where = el("p", { class: "muted", text: "" });
  const offers = work.offered_artist_matched ? `${museumName(work.offered_by)} holds ${counted(work.offered_artist_matched, "work")} by them.` : null;
  openPanel({
    title: titleOf({ card }),
    body: [
      work.rationale ? el("p", {}, prose(work.rationale)) : null,
      offers ? el("p", { text: offers }) : null,
      work.unresolved_reason ? el("p", { text: REASON_SENTENCES[work.unresolved_reason] || work.unresolved_reason }) : null,
      scan
        ? facts([
            ["Scan from", museumName(scan.provider)],
            ["Size", pixelSize(scan.width, scan.height) || "Nobody says how large"],
            ["Rights", scan.rights_status ? RIGHTS_WORDS[scan.rights_status] || scan.rights_status : null],
            ["Match", `${Math.round(scan.confidence * 100)}% sure`],
            ["Why this scan", scan.selection_rationale ? el("span", {}, prose(scan.selection_rationale)) : null],
            // As text and not a link: the address is a museum's, and one press from
            // somewhere this product knows nothing of.
            ["Where it lives", scan.url],
            ["Picture", scan.preview_note],
          ])
        : null,
      el("p", { class: "muted" }, [`${runKind(run)}, `, el("time", stamp(run.started_at)), "."]),
      where,
      el("div", { class: "row" }, [
        // A Get of chosen works is reviewed on its own page; any other on Review.
        link({ view: "get", id: run.run_id }, { class: "link", text: "Open the Get it came from" }),
        run.kind === "get" ? null : link({ view: "review", id: run.run_id }, { class: "link", text: "See everything it found" }),
        work.wikidata_qid ? link({ view: "work", id: work.wikidata_qid }, { class: "link", text: "See it on Wikidata" }) : null,
      ]),
    ].filter(Boolean),
  });
  guard(async () => {
    where.textContent = joinsWords(destinationOf(run, await readThemes()));
  });
}

// -- all together ----------------------------------------------------------------------------------

function drawTogether(generation, reading) {
  const ticked = new Set();
  let selecting = false;

  const said = announcer();
  const line = doneLine();
  const wall = el("div", { class: "arrivals-wall" });
  const boxes = new Map();
  const button = (attrs, onclick) => el("button", { type: "button", ...attrs, onclick });

  const toggle = button({ class: "action quiet select-toggle", text: "Select" }, () => select(!selecting));
  const everything = button({ class: "action quiet select-all" }, () => {
    const all = ticked.size < reading.waiting.length;
    ticked.clear();
    if (all) for (const arrival of reading.waiting) ticked.add(idOf(arrival));
    for (const [id, box] of boxes) box.checked = ticked.has(id);
    settle();
  });
  const keep = button({ class: "action" }, () => judge("keep"));
  const pass = button({ class: "action quiet" }, () => judge("pass"));
  const bar = el("div", { class: "selection" }, [everything, keep, pass]);
  const one = link({ view: "to_review", params: {} }, { class: "arrivals-way", "data-focus-key": "arrivals-view", text: "One at a time" });
  const tools = toolbar({ view: one, selection: { toggle, bar } });

  /* One tile: its picture, and its tick while choosing. */
  const tile = (arrival) => ({ ...asWork(arrival.card, arrival.showing || arrival.card.shown), arrival });
  const tick = ({ arrival }) => {
    const id = idOf(arrival);
    const box = el("input", { type: "checkbox", checked: ticked.has(id) });
    box.addEventListener("change", () => {
      if (box.checked) ticked.add(id);
      else ticked.delete(id);
      settle();
    });
    boxes.set(id, box);
    return el("label", { class: "arrivals-tick" }, [box, el("span", { text: "Select" }), el("span", { class: "visually-hidden", text: ` ${nameOf(arrival)}` })]);
  };
  // What is in doubt and not why it came: a page of them came for one reason, mostly.
  const why = ({ arrival }) => (doubtsOf(arrival.card)[0] || { words: null }).words;
  let hung = null;

  function draw() {
    boxes.clear();
    hung = hang(reading.waiting.map(tile), {
      name: "New arrivals",
      height: 15,
      why,
      act: tick,
      opens: ({ arrival }) => ({ view: "to_review", params: { work: idOf(arrival) } }),
    });
    // While choosing, a press on the picture chooses it: the tick under it is small,
    // and going to another page would lose what is ticked.
    hung.addEventListener(
      "click",
      (event) => {
        const item = selecting && event.target.closest(".hang-link") && event.target.closest("li");
        // With a modifier it is the browser's: a new tab, and the ticks still here.
        if (!item || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        event.stopPropagation();
        item.querySelector("input").click();
      },
      { capture: true },
    );
    fill(wall, hung);
  }

  function settle() {
    const count = ticked.size;
    const some = count ? ` ${counted(count, "picture")}` : "";
    keep.textContent = `Keep${some}`;
    pass.textContent = `Pass${count ? ` on${some}` : ""}`;
    keep.disabled = !count;
    pass.disabled = !count;
    everything.textContent = count && count === reading.waiting.length ? "Select none" : "Select all";
  }

  function select(on) {
    selecting = on;
    toggle.textContent = on ? "Stop selecting" : "Select";
    bar.hidden = !on;
    tools.classList.toggle("selecting", on);
    section.classList.toggle("selecting", on);
    if (!on) {
      ticked.clear();
      for (const box of boxes.values()) box.checked = false;
    }
    settle();
  }

  const view = {
    stand: () => toggle.focus(),
    settled: line.draw,
    back: (some) => {
      line.draw();
      draw();
      settle();
      said.say(`${some.length === 1 ? titleOf(some[0]) : counted(some.length, "picture")} ${some.length === 1 ? "is" : "are"} back.`);
    },
  };

  function judge(verb) {
    const chosen = reading.waiting.filter((arrival) => ticked.has(idOf(arrival)));
    if (!chosen.length) return;
    const decided = act(
      reading,
      chosen.map((arrival) => {
        const scan = arrival.showing || arrival.card.shown;
        return { arrival, scan: arrival.card.instances_surviving ? scan : null, work: asWork(arrival.card, scan) };
      }),
      verb,
    );
    if (!decided) return;
    const what = spoken();
    ticked.clear();
    line.draw();
    if (!reading.waiting.length) {
      last(generation, reading, what);
      return;
    }
    draw();
    // The button pressed has nothing left to act on, and a disabled one drops the focus.
    toggle.focus({ preventScroll: true });
    settle();
    said.say(`${what} The rest are still here.`);
  }

  line.undo.addEventListener("click", () => {
    const back = undoLast();
    if (!back) return;
    if (!held.length) toggle.focus({ preventScroll: true });
    // Chosen again, as they were: whoever took it back is likely to choose nearly the same.
    if (selecting) for (const arrival of back.works) ticked.add(idOf(arrival));
    view.back(back.works);
  });

  const section = el("section", { class: "arrivals-together" }, [
    el("div", { class: "page-head" }, [el("h1", { text: "New arrivals" }), el("p", { text: "They can wait here as long as you like." })]),
    said.node,
    tools,
    line.node,
    wall,
  ]);
  draw();
  select(false);
  open(generation, reading, true, [section], (some) => {
    hangMore(hung, some.map(tile));
    settle();
  });
  page.view = view;
  reading.ended.then(
    () => {
      if (!section.isConnected || !(reading.missed || reading.more)) return;
      const words = reading.missed ? "Some of what waits here could not be read just now." : "There are more behind these, from older Gets. They come when some of these are gone.";
      section.append(el("p", { class: "note arrivals-unread", text: words }));
    },
    () => {},
  );
}

// -- the end ------------------------------------------------------------------------------------------

const again = (words) => el("button", { type: "button", class: "action", text: words, onclick: () => guard(() => viewToReview(state.nav)) });

/* The last on the page has been decided on; others may still be on their way. */
async function last(generation, reading, what) {
  await reading.ended.catch(() => {});
  if (generation !== state.nav || !page || page.reading !== reading) return;
  if (reading.waiting.length) drawOne(generation, reading, reading.waiting[0]);
  else drawEnd(generation, reading, what);
}

/* What the page says when nothing on it is left to look at: the sentence, a line under it,
 * and the way on. Never that this is everything where it may not be. */
function endOf(reading, looked) {
  const on = [link({ view: "today" }, { class: "action quiet", text: "Go to Today" }), link({ view: "discover" }, { class: "action quiet", text: "Go to Discover" })];
  if (reading.missed) return emptyState("Some of what waits here could not be read just now.", "Nothing is lost. It is here when you come back.", [again("Try again"), ...on]);
  if (reading.more) return emptyState("There are more behind these.", "They came with older Gets, and they can wait.", [again("Show the next ones"), ...on]);
  const lead = looked ? "That is everything. Thank you for looking." : "Nothing new has arrived.";
  return emptyState(lead, "A picture Arrt finds and is not sure of waits here for you, for as long as you like.", on);
}

/* The pictures of this sitting: those the server has, and those it is about to be told of. */
function kept() {
  const told = held.filter(({ done: { act: verb } }) => verb === "keep").flatMap(({ chosen }) => chosen);
  return [...keptLately(), ...told.filter(({ scan }) => scan).map(({ arrival, work }) => ({ ...work, from: arrival.run.run_id }))];
}

/* A picture has a page of its own once the server has kept it. Until then what there is
 * to open is the Get it came from. */
const whereKept = ({ artwork_id: id, from }) => (id ? { view: "work", id } : { view: "get", id: from });

/* Nothing waits. After a sitting, what was kept in it, as a small hang. */
function drawEnd(generation, reading, what = null) {
  const said = announcer();
  const line = doneLine();
  const empty = endOf(reading, Boolean(what) || kept().length > 0);
  const leading = empty.querySelector(".empty-lead");
  leading.setAttribute("tabindex", "-1");
  const wall = el("section", { class: "passage arrivals-kept" });
  const hangKept = () => {
    const works = kept();
    const on = [...wall.querySelectorAll("a")].indexOf(document.activeElement);
    wall.hidden = !works.length;
    if (works.length) fill(wall, el("div", { class: "passage-head" }, [el("h2", { text: "What you kept" })]), hang(works, { line: works.length < 5, height: 12, name: "What you kept", opens: whereKept }));
    // The same pictures in the same places, whatever they open now.
    if (on >= 0 && works.length > on) wall.querySelectorAll("a")[on].focus({ preventScroll: true });
  };
  hangKept();

  // What was done is where the focus goes when the button pressed goes with its page.
  const stand = () => leading.focus({ preventScroll: true });
  const had = Boolean(page) && page.node.isConnected && page.node.contains(document.activeElement);
  const goBack = (arrival) => {
    drawOne(generation, reading, arrival);
    page.view.stand();
  };
  line.undo.addEventListener("click", () => {
    const back = undoLast();
    if (back) goBack(back.works[0]);
  });
  open(generation, reading, false, [el("h1", { text: "New arrivals" }), empty, line.node, wall, said.node]);
  page.view = {
    stand,
    settled: () => {
      line.draw();
      hangKept();
    },
    back: ([first]) => drawOne(generation, reading, first),
  };
  if (had) stand();
  if (what) said.say(`${what} ${leading.textContent}`);
}
