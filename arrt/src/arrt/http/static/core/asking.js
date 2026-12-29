/* Ask's thread: the curator's words, the agent's reply as it is written, and
 * what the reply offers.
 *
 * One renderer draws a reply from its stream events (3tears' vocabulary, one a
 * line: `stream_start`, `stream_token`, `tool_call_start`, `tool_call_end`, then
 * `stream_end` or `stream_error`), whether they arrive live or are read back
 * from `GET /api/ask/threads/<id>` when the curator returns to the page. A
 * returning page and a live one cannot then draw a reply differently.
 *
 * The thread lives on the server, in memory, and a restart forgets it (the
 * owner, 2026-10-08). This module remembers which thread is open while the
 * app is, and a thread the server has forgotten is replaced by a new one.
 *
 * **What the agent proposes, the curator makes.** An arrangement of the collection
 * comes as a card with a name to write over and one press; the press makes the
 * theme it shows, and the card then offers the walls to hang it on. The works it looked for
 * bigger scans of come as what the museums have of each, filling in as they answer, each
 * find with the press that takes it (`core/better.js`).
 *
 * In `core/` because a screen never imports another, and Ask's screen is
 * `screens/ask.js`. */

import { attempt } from "./acting.js";
import { thumbnailOf } from "./addresses.js";
import { api, apiLines } from "./api.js";
import { ORDERS } from "./arranging.js";
import { scansOf } from "./better.js";
import { counted } from "./counting.js";
import { getOne } from "./getting.js";
import { GLYPHS } from "./glyphs.js";
import { hang } from "./hangsheet.js";
import { hungPlace } from "./hung.js";
import { asShown } from "./met.js";
import { standsForIt } from "./picture.js";
import { captioned, el, fill } from "./render.js";
import { personLink, topicKinds, topicName, workLink } from "./registry.js";
import { prose } from "./reviewing.js";
import { link, refresh } from "./router.js";
import { CARD_REACTIONS, reactionRow } from "./taste.js";
import { hasScreen, wallsToHangOn } from "./wallsheet.js";

/* What an empty Ask offers to start from: an artist's neighbours, a mood for a
 * room, a period and a subject. Pressing one fills the box and sends nothing,
 * as *Ask about* does, so the curator can change the words before they spend. */
export const EXAMPLES = [
  "Who paints like Robert and Sonia Delaunay?",
  "Quiet interiors for a pale room",
  "Winter landscapes from the 1500s",
];

/* What Ask says, once, when the server has no key to answer with: the page's
 * box and its act are disabled beside it, so nothing can be asked and refused.
 * The server's refusal of a send (`503`) is this same sentence, so a page left
 * open across a restart ends here too, never at "the server failed". */
export const ASK_UNAVAILABLE =
  "Ask needs an OpenRouter key, which the person who runs this server adds; until then nothing can be asked.";

/* The open thread's id, kept while the app is open. */
let openThread = null;

/* What a topic's kind is recorded as when the curator reacts to it. Taste
 * calls a period an era; a kind with no entry gets no reactions rather than
 * one recorded under a kind taste does not have. */
const TASTE_KIND = { period: "era", movement: "movement", subject: "subject", medium: "medium" };

/* A Wikidata item in brackets, as the agent is told to cite one. The card
 * shows the item, so the identifier is dropped from the words. */
const CITED = /\s*\[Q[1-9][0-9]*\]/g;

/* The open thread as the server holds it, or an empty one when none is open
 * or the server has forgotten it. Only reads: opening a page writes nothing,
 * and a thread is opened when the curator first says something (`opened`). */
async function thread() {
  if (openThread) {
    try {
      return await api(`/api/ask/threads/${encodeURIComponent(openThread)}`);
    } catch (failure) {
      if (failure.status !== 404) throw failure;
      openThread = null;
    }
  }
  const status = await api("/api/ask");
  return { thread_id: null, available: status.available, turns: [] };
}

async function opened() {
  if (!openThread) openThread = (await api("/api/ask/threads", { method: "POST" })).thread_id;
  return openThread;
}

/* The Ask panel: the thread so far, and the box to say the next thing in.
 * `term` fills the box and sends nothing, as the search's "Ask about …" asks.
 * `examples` are what an empty thread offers to start from. */
export async function askPanel({ term = "", examples: offered = EXAMPLES } = {}) {
  const current = await thread();
  const turns = el("div", { class: "ask-turns" });
  // Announced, not shown: the reply's own ending already says how it ended
  // and what it cost, and the steps show it working.
  const status = el("p", { class: "visually-hidden ask-status", role: "status" });
  for (const turn of current.turns) turns.append(turnView(turn.asked, turn.events).node);

  const words = el("textarea", { id: "ask-words", rows: 3 });
  words.value = term;
  const send = el("button", { class: "action", type: "button", text: "Ask" });
  const restart = el("button", {
    class: "action quiet",
    type: "button",
    text: "Start over",
    // Writes nothing: the next thing said opens a new thread, and the server
    // drops the old one in time (`THREADS_KEPT`).
    onclick: () => {
      openThread = null;
      fill(turns);
      fill(status);
      restart.hidden = true;
      words.focus();
    },
  });
  // Offered once something has been said: on an empty thread there is nothing
  // to start over from.
  restart.hidden = !current.turns.length;

  /* Ask cannot answer here: the box and the act wait, and the one sentence says
   * why. Idempotent, so a refusal after the page was drawn as available
   * (the server restarted without its key) lands on the same page as one drawn
   * without a key. */
  function unavailable() {
    words.disabled = true;
    send.disabled = true;
    words.setAttribute("aria-describedby", "ask-unavailable");
    if (!panel.querySelector("#ask-unavailable")) {
      words.closest(".field").before(el("p", { class: "muted", id: "ask-unavailable", text: ASK_UNAVAILABLE }));
    }
    if (examples) examples.remove();
  }

  async function ask() {
    if (send.disabled) return;
    const said = words.value.trim();
    if (!said) {
      words.focus();
      return;
    }
    const view = turnView(said, []);
    turns.append(view.node);
    restart.hidden = false;
    if (examples) examples.remove();
    panel.classList.remove("ask-opening");
    words.value = "";
    send.disabled = true;
    status.textContent = "Ask is answering…";
    const sendTo = async () =>
      apiLines(`/api/ask/threads/${encodeURIComponent(await opened())}/replies`, (event) => view.take(event), {
        method: "POST",
        body: JSON.stringify({ words: said }),
      });
    let refused = false;
    try {
      await attempt(send, "ask", async () => {
        try {
          await sendTo();
        } catch (failure) {
          if (failure.status === 503) {
            // The server has no key: a refusal made before anything was spent,
            // said once as the page's own sentence and not as a fault.
            refused = true;
            view.node.remove();
            words.value = said;
            restart.hidden = !turns.children.length;
            unavailable();
            return;
          }
          // The server forgot the thread (it restarted, or let the thread go):
          // what it held is gone either way, so the words go to a new one.
          if (failure.status !== 404) throw failure;
          openThread = null;
          await sendTo();
        }
      });
    } finally {
      send.disabled = refused;
      status.textContent = refused ? ASK_UNAVAILABLE : view.summary();
    }
  }
  send.addEventListener("click", ask);
  words.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      // The button is disabled while a reply streams; Enter must wait as it does.
      if (!send.disabled) ask();
    }
  });

  // A reply still running when the page opens (the curator left mid-reply and
  // came back): the server refuses a second send until it ends, so the button
  // waits too, and the page fills in when the reply is done.
  const waiting = current.replying
    ? el("p", { class: "muted ask-waiting", text: "Still answering what you last asked. This fills in when it finishes." })
    : null;
  const examples = current.turns.length || !current.available ? null : startingPoints(words, offered);
  const panel = el("div", { class: examples ? "panel ask ask-opening" : "panel ask" }, [
    turns,
    waiting,
    examples,
    el("div", { class: "field" }, [el("label", { for: "ask-words", text: "What are you looking for?" }), words]),
    el("div", { class: "row" }, [
      // The owner ruled that Ask spends without asking and says afterwards
      // what each reply cost (2026-10-08), so there is no estimate here.
      captioned(send, "Searches as it answers; each reply says what it cost"),
      restart,
    ]),
    status,
  ]);
  if (!current.available) unavailable();
  if (current.replying) {
    send.disabled = true;
    untilReplied(current.thread_id, panel);
  }
  return panel;
}

/* The examples over an empty thread's box, each a quiet button that fills it.
 * Gone once something has been said: they are a way in, not a menu. */
function startingPoints(words, offered) {
  const points = el("div", { class: "ask-examples" }, [
    el("p", { class: "muted", id: "ask-examples", text: "Start with one of these, and change it as you like:" }),
    el("ul", { "aria-labelledby": "ask-examples" }, offered.map((example) =>
      el("li", {}, [
        el("button", {
          class: "link",
          type: "button",
          text: example,
          onclick: () => {
            words.value = example;
            words.focus();
            points.remove();
          },
        }),
      ]),
    )),
  ]);
  return points;
}

/* How often a page opened mid-reply asks whether the reply has ended. */
const REPLY_POLL_MS = 2000;

/* Repaint Ask once the thread's running reply has ended, unless the page has
 * gone. A read that fails repaints too: the thread may be gone, and the page
 * then shows what the server has. */
async function untilReplied(threadId, panel) {
  for (;;) {
    await new Promise((resolve) => setTimeout(resolve, REPLY_POLL_MS));
    if (!panel.isConnected) return;
    const now = await api(`/api/ask/threads/${encodeURIComponent(threadId)}`).catch(() => null);
    if (!panel.isConnected) return;
    if (!now || !now.replying) {
      refresh();
      return;
    }
  }
}

/* One turn: what the curator said, and the reply drawn from its events. */
function turnView(asked, events) {
  const answer = el("div", { class: "ask-answer" });
  const steps = el("ul", { class: "ask-steps", "aria-label": "What Ask looked at" });
  const offered = el("ul", { class: "grid ask-cards", "aria-label": "What this reply offers" });
  const proposed = el("div", { class: "ask-proposals" });
  const scans = el("div", { class: "ask-scans" });
  const ending = el("p", { class: "ask-ending" });
  let text = "";
  let ended = null;

  function take(event) {
    if (event.type === "stream_token") {
      text += event.token;
      fill(answer, ...paragraphs(text));
    } else if (event.type === "tool_call_start") {
      steps.append(
        el("li", { class: "ask-step pending", "data-tool": event.tool_name }, [
          el("span", { class: "glyph", "aria-hidden": true, text: GLYPHS.waiting }),
          event.arguments_summary,
        ]),
      );
    } else if (event.type === "tool_call_end") {
      const step = [...steps.querySelectorAll(".ask-step.pending")].find((each) => each.dataset.tool === event.tool_name);
      if (step) {
        step.classList.remove("pending");
        step.querySelector(".glyph").textContent = event.success ? GLYPHS.good : GLYPHS.problem;
        if (!event.success) step.append(" — it could not answer");
      }
    } else if (event.type === "stream_end") {
      ended = event;
      fill(answer, ...paragraphs(event.content));
      fill(offered, ...(event.metadata.cards || []).map(card));
      fill(proposed, ...(event.metadata.proposals || []).map(proposal));
      fill(scans, event.metadata.scans && event.metadata.scans.length ? scansOf(event.metadata.scans) : null);
      fill(ending, costSentence(event.metadata));
    } else if (event.type === "stream_error") {
      ended = event;
      fill(ending, el("span", { class: "error-text", text: event.message }));
    }
  }
  for (const event of events) take(event);

  const node = el("div", { class: "ask-turn" }, [
    el("p", { class: "ask-asked" }, [el("strong", { text: "You: " }), asked]),
    el("div", { class: "ask-reply" }, [steps, answer, proposed, scans, offered, ending]),
  ]);
  return {
    node,
    take,
    summary: () => (ended ? ending.textContent : "The reply stopped before it finished."),
  };
}

/* What a reply cost, in the server's words (`summary`, `SpendTotal.words`,
 * the one writer of a cost): "at least $0.002, and 1 call whose cost is
 * unknown" when a step carried no cost, so it never reads as cheaper than it
 * was, and in the words the Spend page uses. None is formatted here;
 * an end that carries no summary says so. */
export function costSentence(metadata) {
  const summary = metadata && typeof metadata.summary === "string" && metadata.summary ? metadata.summary : null;
  return summary ? `This reply cost ${summary}.` : "What this reply cost was not said.";
}

/* The answer's words as paragraphs and lists, its Markdown as words and links
 * (`prose`), with the cited Wikidata items dropped: each is a card below. */
export function paragraphs(text) {
  const blocks = [];
  let list = null;
  for (const raw of String(text).replace(CITED, "").split("\n")) {
    const line = raw.trim();
    const bullet = /^[-*•]\s+/.exec(line);
    if (!line) {
      list = null;
    } else if (bullet) {
      if (!list) {
        list = el("ul");
        blocks.push(list);
      }
      list.append(el("li", {}, prose(line.slice(bullet[0].length))));
    } else {
      list = null;
      blocks.push(el("p", {}, prose(line.replace(/^#+\s*/, ""))));
    }
  }
  return blocks;
}

/* A span of years as a heading says it, with those before the common era in words. */
function years({ first_year: first, last_year: last }) {
  if (first === null) return null;
  const said = (year) => (year < 0 ? `${-year} BCE` : String(year));
  return first === last ? said(first) : `${said(first)}–${said(last)}`;
}

/* The themes made from proposals while the app is open, by the proposal: a page returned to
 * draws its replies again, and one already made says so instead of offering it twice. */
const made = new Map();

let proposals = 0;

/* An arrangement of the collection, as the agent proposed it: how it runs, a name to write
 * over, and the press that makes it. The server works the order out again as it is made, by
 * the same rule, so a work kept since is in it. */
function proposal(offer) {
  proposals += 1;
  const by = ORDERS[offer.arranged_by].toLowerCase();
  const nameId = `ask-proposal-${proposals}`;
  const key = JSON.stringify(offer);
  const name = el("input", { type: "text", id: nameId, autocomplete: "off" });
  name.value = offer.name || `My collection ${by}`;
  const named = offer.groups.filter((group) => group.name);
  const facts = [counted(offer.works, "work"), `in order ${by}`];
  if (!named.length && offer.groups.length) facts.push(years(offer.groups[0]));
  const last = [
    offer.unplaced ? `${counted(offer.unplaced, "work")} in no group ${offer.unplaced === 1 ? "comes" : "come"} last.` : null,
    offer.undated ? `${counted(offer.undated, "work")} with no known date ${offer.undated === 1 ? "stands" : "stand"} last${named.length ? (offer.undated === 1 ? " in its group" : " in their groups") : ""}.` : null,
    "It keeps itself in order, and works you keep join it.",
  ];
  const body = el("div", { class: "ask-proposal-act" });
  const node = el("section", { class: "ask-proposal", "aria-label": `A theme of your collection, ${by}` }, [
    el("p", { class: "ask-proposal-facts", text: facts.filter(Boolean).join(" · ") }),
    named.length
      ? el(
          "ol",
          { class: "ask-proposal-groups" },
          named.map((group) =>
            el("li", {}, [
              el("span", { class: "ask-proposal-group", text: group.name }),
              el("span", {
                class: "muted",
                text: [years(group), counted(group.works, "work"), group.placed ? `${group.placed === group.works ? "all" : group.placed} placed by Ask` : null].filter(Boolean).join(" · "),
              }),
            ]),
          ),
        )
      : null,
    el("p", { class: "muted", text: last.filter(Boolean).join(" ") }),
    body,
  ]);
  const settled = (theme, { arrived = false } = {}) => {
    const opened = link({ view: "theme", id: theme.theme_id }, { class: "link", text: theme.name });
    fill(body, el("p", { role: "status" }, ["Made: ", opened]), wallsFor(theme));
    // The button pressed has gone, so the keyboard goes on from what took its place.
    if (arrived) opened.focus({ preventScroll: true });
  };
  if (made.has(key)) {
    settled(made.get(key));
    return node;
  }
  const make = el("button", {
    class: "action",
    type: "button",
    text: "Make this theme",
    onclick: () => {
      const wanted = name.value.trim();
      return attempt(
        make,
        wanted ? `make ${wanted}` : "make the theme",
        () => api("/api/themes", { method: "POST", body: JSON.stringify({ name: wanted, arranged_by: offer.arranged_by, placings: offer.placings }) }),
        {
          then: (theme) => {
            made.set(key, theme);
            settled(theme, { arrived: true });
          },
        },
      );
    },
  });
  fill(body, el("div", { class: "field" }, [el("label", { for: nameId, text: "Name" }), name]), make);
  return node;
}

/* The walls a theme just made can hang on, each a press, filled in once they are read; with
 * no wall a Player shows there is nothing to offer, and the theme is there all the same. */
function wallsFor(theme) {
  const place = el("div", { class: "ask-proposal-walls" });
  wallsToHangOn().then(
    (walls) => {
      const shown = walls.filter(hasScreen);
      if (!shown.length) return;
      const choice = { theme_id: theme.theme_id, title: theme.name };
      const hanging = hungPlace({
        before: () =>
          shown.map((wall) =>
            el("button", {
              class: "action quiet",
              type: "button",
              text: `Hang it on ${wall.name}`,
              onclick: (event) => hang({ control: event.currentTarget, wall, choice, then: hanging.tell }),
            }),
          ),
      });
      fill(place, hanging.said, hanging.acts);
    },
    // The theme is made, and its own page hangs it.
    (failure) => console.warn(`The walls could not be read: ${failure.message}`),
  );
  return place;
}

/* The Commons rendering a card's picture is asked at. Commons serves fixed
 * widths only and answers any other with the next one up; 330 stays sharp on a
 * poster at the grid's narrowest on a 3x screen (`app.css`, `.ask-cards`). */
const POSTER_WIDTH = 330;


function sized(url) {
  return url ? `${url}?width=${POSTER_WIDTH}` : null;
}

function thumbnail(artworkId) {
  return thumbnailOf(artworkId);
}

function firstPictured(works) {
  return sized((works || []).find(standsForIt)?.image);
}

/* Where a card's picture comes from: a work's own; an artist's as Collection ›
 * Artists pictures them when held, else their most renowned work Wikidata has a
 * picture of (the registry lists them by renown); a topic's first pictured
 * representative work. Asked after the card is drawn, from the routes the
 * Artist and Topic pages use, whose answers the server keeps for a week, so a
 * reply never waits on Wikidata and a card seen again costs nothing. Null when
 * there is none; a rejection when it could not be asked. */
async function pictureFor(item) {
  if (item.kind === "work") return item.held ? thumbnail(item.held) : sized(item.image);
  if (item.kind === "artist" && item.held) {
    const { pictured_artwork_id: pictured } = await api(`/api/artists/${encodeURIComponent(item.held)}`);
    return pictured ? thumbnail(pictured) : null;
  }
  if (item.kind === "artist") return asked(async () => firstPictured((await api(`/api/registry/artists/${encodeURIComponent(item.qid)}`)).works));
  return asked(() => topicPicture(item.qid));
}

/* A topic's picture from the first line of its works' stream that has one to put up
 * (`standsForIt`): the ranked works, before the makers query the Topic page waits for and
 * a card has no use for, unless their pictures are all still to be looked into. The
 * stream is read to its end, since the page keeps the topic's answer. */
function topicPicture(qid) {
  return new Promise((resolve, reject) => {
    let found = null;
    apiLines(`/api/topics/${encodeURIComponent(qid)}/works`, (line) => {
      if (found === null) {
        found = firstPictured(line.works);
        if (found) resolve(found);
      }
    }).then(() => resolve(found), reject);
  });
}

/* How many Wikidata lookups the cards make at once. A reply can name fifteen
 * artists, each a registry query the server makes while nothing it keeps has
 * them; three at a time keeps a reply from becoming fifteen at once, as the
 * topic sweep's one-at-a-time keeps its own (`api-contract.md` § Topics). */
const LOOKUPS_AT_ONCE = 3;
const waiting = [];
let running = 0;

function asked(lookup) {
  return new Promise((resolve, reject) => {
    waiting.push(() => lookup().then(resolve, reject));
    next();
  });
}

function next() {
  while (running < LOOKUPS_AT_ONCE && waiting.length) {
    running += 1;
    waiting
      .shift()()
      .finally(() => {
        running -= 1;
        next();
      });
  }
}

/* The card's picture box, drawn empty and filled when `pictureFor` answers:
 * the grid keeps its shape while pictures arrive. One with no picture to show
 * says *No picture*; one that could not be asked or would not load says so
 * differently, since that is an outage and not a gap in what was chosen. */
function posterPicture(item, target) {
  const box = link(target, { class: "card-image", tabindex: "-1", "aria-hidden": true });
  const say = (text) => fill(box, el("span", { class: "card-image-absent", text }));
  const failed = () => say("Picture unavailable");
  pictureFor(item).then((src) => {
    if (!src) return say("No picture");
    const img = el("img", { src, alt: "", loading: "lazy" });
    img.addEventListener("error", failed);
    fill(box, img);
  }, failed);
  return box;
}

/* One thing the reply offers, as a poster: its picture, its name, one line
 * under it, and what can be done with it (a work's Get, an artist's or topic's
 * two reactions). Held things are marked; nothing is said of what is not. */
function card(item) {
  const held = item.held ? el("p", { class: "card-meta" }, [el("span", { class: "glyph", text: GLYPHS.good, "aria-hidden": true }), " In your collection"]) : null;
  if (item.kind === "work") {
    const work = { qid: item.qid, title: item.label, image: item.image, held_artwork_ids: item.held ? [item.held] : [] };
    const target = { view: "work", id: item.held || item.qid, known: item.held ? null : () => asShown(work) };
    return poster(item, target, workLink(work), item.detail, held, item.held ? null : getOne(item.qid, { bare: true }));
  }
  if (item.kind === "artist") {
    const target = { view: "artist", id: item.held || item.qid, known: () => ({ name: item.label }) };
    const name = personLink({ qid: item.qid, name: item.label, artist_id: item.held });
    return poster(item, target, name, item.detail, held, reactionRow({ kind: "artist", value: item.label }, { only: CARD_REACTIONS }));
  }
  const kind = item.kinds.map((each) => TASTE_KIND[each]).find(Boolean);
  const name = link({ view: "topic", id: item.qid }, { class: "link", text: topicName(item.label, item.qid) });
  const acts = kind ? reactionRow({ kind, value: item.label }, { only: CARD_REACTIONS }) : null;
  return poster(item, { view: "topic", id: item.qid }, name, item.kinds.length ? topicKinds(item.kinds) : "", null, acts);
}

function poster(item, target, name, detail, held, acts) {
  return el("li", { class: "card ask-card", "data-ask-card": item.kind }, [
    posterPicture(item, target),
    el("div", { class: "card-body" }, [
      el("h3", { class: "card-title" }, [name]),
      detail ? el("p", { class: "card-meta", text: detail }) : null,
      held,
      acts,
    ]),
  ]);
}
