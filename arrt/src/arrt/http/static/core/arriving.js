/* What Arrt has found and is unsure of: reading it, saying why each is here, and
 * deciding on it.
 *
 * An **arrival** is `{ card, run, came }`: a work waiting for somebody to look at it, as
 * its review card says it (`GET /api/runs/{id}/candidates`), the Get that found it, and
 * its place among them all. New arrivals draws them (`screens/arrivals.js`).
 *
 * **No route lists them across Gets**, so `readArrivals` asks which Gets hold any and
 * reads those, the newest first. What is waiting is the server's rule
 * (`list_works_awaiting_verdict`), and its count for each Get says when all of that
 * Get's have been found, so a Get of two hundred works with one waiting is not read
 * to the end. **Those no copy came of are last**, after every picture there is to look at,
 * whichever Get each is of: this is a place to look, and they are errands.
 *
 * **Deciding is final on the server**, so a decision is held here for a while and
 * only then sent (`core/holding.js`). `takeBack` undoes one that has not been, and
 * says when it is too late. */

import { outcome, reportElsewhere } from "./acting.js";
import { api, PAGE_CEILING } from "./api.js";
import { paintWanted } from "./awaiting.js";
import { pixelSize } from "./badges.js";
import { counted, listed, number } from "./counting.js";
import { clockTime } from "./dates.js";
import { hold, release } from "./holding.js";
import { museumName } from "./providers.js";

/* How long a decision here can be taken back, in milliseconds. Longer than a review
 * card's, whose Undo stands where the button pressed was: here the next picture has
 * come in, and a second thought comes a look later. */
export const CHANGE_OF_MIND_MS = 10_000;

/* How many Gets are read at once after the first, and how many decisions are sent. */
const AT_ONCE = 4;

/* Works decided on here, by id: for ever while the decision is held, then the moment
 * the server answered. A reading that began before that moment may still list one. */
const DECIDED = new Map();

/* Whether a copy of it is here to be looked at. */
const pictured = ({ card }) => Boolean(card.shown && card.shown.preview_available);

const isWaiting = ({ work }) => work.verdict === "pending" && (work.resolution_status === "resolved" || Boolean(work.not_kept_because));

/* Read everything waiting. Answers at once with `{ waiting, whole, missed, more,
 * opened, ended }`: `waiting` fills in order as Gets are read, `arrived(some)` is
 * told of each batch, `opened` settles when there is something to look at or nothing left
 * to read, and `ended` when the reading is over. `missed` counts Gets that could not be
 * read, and `more` says the server listed only the newest of them. */
export function readArrivals({ arrived = () => {} } = {}) {
  const began = Date.now();
  const reading = { waiting: [], whole: false, missed: 0, more: false };
  const bare = [];
  let came = 0;
  let open;
  let fail;
  reading.opened = new Promise((resolve, reject) => {
    open = resolve;
    fail = reject;
  });
  const add = (some) => {
    bare.push(...some.filter((one) => !pictured(one)));
    put(some.filter(pictured));
  };
  const put = (some) => {
    const fresh = some.filter(({ card }) => !(DECIDED.get(card.work.work_id) >= began));
    if (!fresh.length) return;
    for (const arrival of fresh) arrival.came = came++;
    reading.waiting.push(...fresh);
    open();
    arrived(fresh);
  };
  const missing = (failure) => {
    reading.missed += 1;
    console.warn(`A Get's arrivals could not be read: ${failure.message}`);
  };

  reading.ended = (async () => {
    const listing = await api("/api/runs?awaiting=true");
    reading.more = listing.truncated;
    const [first, ...rest] = listing.runs.filter((run) => listing.awaiting[run.run_id]);
    // The first Get's works are shown as each page of them comes; the others are read
    // a few at a time and added in the order their Gets are in.
    if (first) await waitingIn(first, listing.awaiting[first.run_id], add).catch(missing);
    for (let at = 0; at < rest.length; at += AT_ONCE) {
      const read = await Promise.allSettled(rest.slice(at, at + AT_ONCE).map((run) => waitingIn(run, listing.awaiting[run.run_id])));
      for (const one of read) {
        if (one.status === "fulfilled") add(one.value);
        else missing(one.reason);
      }
    }
    put(bare);
    reading.whole = true;
    open();
  })();
  reading.ended.catch(fail);
  return reading;
}

/* One Get's arrivals, reading no further than the last of them. */
async function waitingIn(run, expected, each = () => {}) {
  const found = [];
  let offset = 0;
  for (let page = 0; page < PAGE_CEILING && found.length < expected; page += 1) {
    const body = await api(`/api/runs/${encodeURIComponent(run.run_id)}/candidates?offset=${offset}`);
    const some = body.works.filter(isWaiting).map((card) => ({ card, run: body.run }));
    found.push(...some);
    each(some);
    offset += body.works.length;
    if (!body.truncated || !body.works.length) break;
  }
  return found;
}

/* One work as it stands now, after something about it changed: its arrival brought up
 * to date, and whether it still waits here. */
export async function readAgain(arrival) {
  arrival.card = await api(`/api/candidates/${encodeURIComponent(arrival.card.work.work_id)}`);
  arrival.scans = null;
  return isWaiting(arrival.card);
}

// -- why it is here, and what is unsure ----------------------------------------------

/* The longest a person's own words are quoted before they are cut at a word. */
const QUOTED = 90;

export function quoted(words) {
  const text = words.trim();
  const cut = text.length > QUOTED ? `${text.slice(0, QUOTED).replace(/\s+\S*$/u, "")}…` : text;
  return `“${cut}”`;
}

/* One line saying what brought it. */
export function whyHere({ card, run }) {
  const { work } = card;
  if (run.watch_id) return run.intent ? `From your Watch for ${quoted(run.intent)}` : "From one of your Watches";
  if (work.provenance === "offered") {
    const by = work.offered_by ? `Offered by ${museumName(work.offered_by)}` : "Offered by a museum";
    return run.intent ? `${by} when you asked for ${quoted(run.intent)}` : by;
  }
  if (work.provenance === "chosen") return work.keep ? "You asked to keep it" : "You chose it";
  return run.intent ? `You asked for ${quoted(run.intent)}` : "You asked for it";
}

/* What Arrt is unsure of, by the server's reason for not keeping a work it was asked to
 * (`NotKept`). A work nobody asked to keep has no such reason, and the same doubts are
 * read off its scan instead (`doubtsOf`). Held to the enum by the vocabulary test. */
export const NOT_KEPT_WORDS = {
  doubtful_match: "The scan that was found may not be of this work.",
  below_minimum: "The best copy found is too small for a wall.",
  size_unknown: "Nothing says how large the scan is, so it may be too small for a wall.",
  not_found: "No copy of it was found.",
  not_asked: "Not every museum could be asked.",
  turned_down: "You turned down another scan of it.",
  already_held: "You may already have this one.",
  // Of a detail, of somebody standing before it, and of another work of the same name.
  another_picture: "None of the copies found is surely this picture.",
  not_compared: "The copies found could not be checked against its picture.",
};

/* That the best copy that shows it is a small one, and how small. */
export function smallWords(copy) {
  const size = copy && pixelSize(copy.width, copy.height);
  // A size is read whole, so no line of a narrow label ends in the middle of it.
  return size ? `The best copy found is ${size.replaceAll(" ", "\u00a0")}, too small for a wall.` : NOT_KEPT_WORDS.below_minimum;
}

/* Which museums could not be asked, by their sources' names, and when Arrt asks again by
 * itself: `againAt` is the server's own word for that (`asked_again_at`), and with none
 * nothing is promised. */
export function notAskedWords(sources = [], againAt = null) {
  if (!sources.length) return NOT_KEPT_WORDS.not_asked;
  const names = listed(sources.map(museumName));
  if (!againAt) return `${names} could not be asked.`;
  return `${names} could not be asked just now. Arrt asks again by itself at about ${clockTime(againAt)}.`;
}

/* How sure of a match Arrt has to be before it says nothing about it: the server's
 * `CONFIDENT`, which `test_client_vocabulary.py` holds this to. */
const CONFIDENT = 0.95;

/* Each doubt as `{ kind, words }`, the server's own first, and none where there is none. */
export function doubtsOf({ work, shown, held_artwork_id: heldId, instances_held: held, instances_surviving: standing }) {
  const kinds = [work.not_kept_because];
  if (heldId) kinds.push("already_held");
  if (!standing) kinds.push(held ? "all_turned_down" : work.not_kept_because === "not_asked" ? null : "not_found");
  if (work.confirmation !== "confirmed") kinds.push(work.confirmation === "unconfirmed" ? "unconfirmed" : "unchecked");
  if (shown) {
    if (shown.confidence < CONFIDENT) kinds.push("doubtful_match");
    if (shown.shows_picture === false) kinds.push("another_picture");
    if (!shown.fit) kinds.push("size_unknown");
    else if (shown.fit.verdict === "below_minimum") kinds.push("below_minimum");
  }
  return [...new Set(kinds.filter(Boolean))].map((kind) => ({ kind, words: doubtIn(kind, { work, shown, standing }) }));
}

function doubtIn(kind, { work, shown, standing }) {
  if (kind === "below_minimum") return smallWords(shown);
  if (kind === "not_asked") return notAskedWords(work.not_asked_of, work.asked_again_at);
  if (kind === "doubtful_match" && standing > 1) return `${counted(standing, "scan")} were found, and none is certainly this work.`;
  if (kind === "all_turned_down") return "You have turned down every scan of it.";
  if (kind === "unconfirmed") return "Nothing that was found names this work by this artist, so it may not exist.";
  if (kind === "unchecked") return "Nobody has checked that this work exists.";
  return NOT_KEPT_WORDS[kind] || "Arrt was not sure of it.";
}

/* Where one that is kept goes, by `destinationOf` (`core/destination.js`). */
export function joinsWords({ state, name }) {
  if (name) return `If you keep it, it joins ${name}.`;
  if (state === "deleted") return "It was meant for a theme that has been deleted, so it joins none.";
  if (state === "none") return "If you keep it, it joins no theme, since none is the default.";
  if (state === "parent") return "If you keep it, it goes where the earlier Get it came from sends its works.";
  return "Which theme it would join could not be looked up just now.";
}

// -- deciding -----------------------------------------------------------------------------

/* What a failure calls each decision, after "Couldn't". */
const ACT_WORDS = { keep: "keep", pass: "pass on" };

/* The pictures kept since the page was loaded, the newest last, as the hang takes them:
 * what a sitting leaves behind it. */
const KEPT = [];
const A_SITTING_MS = 2 * 60 * 60 * 1000;

export function keptLately() {
  return KEPT.filter(({ at }) => Date.now() - at < A_SITTING_MS).map(({ work }) => work);
}

let groups = 0;

/* Decide on `chosen`, each `{ arrival, scan, work }`: the scan to keep it by (null when
 * there is none) and the work as the hang draws it. `act` is `keep` or `pass`, `reason`
 * why it is passed on. Answers the held decision, for `takeBack`.
 *
 * **A Keep is of the scan on the screen.** The server accepts a work on its selected
 * scan, so another is selected now and not when the hold runs out: a page being closed
 * has time for one request to a work and not for two in turn. **Keeping a work no scan
 * was found for is wanting it**, which is the only thing the server can do with one.
 *
 * `sent(answers)` follows the server's; `failed(chosen)` is told which came to nothing,
 * so the page can bring them back. */
export function decide(chosen, act, { reason = null, sent = () => {}, failed = () => {} }) {
  for (const { arrival } of chosen) DECIDED.set(arrival.card.work.work_id, Infinity);
  const picks = chosen.map(({ scan }) => {
    if (act !== "keep" || !scan || scan.is_selected) return null;
    const picking = select(scan.image_id);
    // Its failure is the decision's, and is said when that is sent.
    picking.catch(() => {});
    return picking;
  });
  const title = chosen.length === 1 ? chosen[0].arrival.card.work.title : counted(chosen.length, "picture");
  groups += 1;
  const record = hold({
    key: chosen.length === 1 ? chosen[0].arrival.card.work.work_id : `arrivals-${groups}`,
    act: ACT_WORDS[act],
    title,
    lasts: CHANGE_OF_MIND_MS,
    write: async ({ keepalive }) => {
      const tried = await inTurn(chosen, keepalive ? chosen.length : AT_ONCE, async (one, at) => {
        if (picks[at]) await picks[at];
        return send(one, act, reason, keepalive);
      });
      const lost = tried.map((each, at) => ({ ...each, one: chosen[at] })).filter(({ failure }) => failure);
      if (lost.length) {
        for (const { one } of lost) DECIDED.delete(one.arrival.card.work.work_id);
        failed(lost.map(({ one }) => one));
        // All of it: the hold says so, in the words it says every failure in.
        if (lost.length === chosen.length) throw lost[0].failure;
        reportElsewhere(`Couldn't ${ACT_WORDS[act]} ${number(lost.length)} of ${title}: ${outcome(lost[0].failure)}`);
      }
      return tried.map(({ answer }) => answer).filter(Boolean);
    },
    then: (answers) => {
      if (answers.some((answer) => answer.wanted)) paintWanted();
      sent(answers);
    },
  });
  if (record) Object.assign(record, { chosen, picks });
  return record;
}

/* Take a decision back, if it has not been sent: whether it could be. A scan selected
 * for it is put back too, where another was on offer before, and said to be put back:
 * the server keeps a work on a scan a person chose, and nobody chose this one now. */
export function takeBack(record) {
  if (!release(record)) return false;
  record.chosen.forEach(({ arrival }, at) => {
    const { work, shown, shown_is_on_offer: onOffer } = arrival.card;
    DECIDED.delete(work.work_id);
    if (record.picks[at] && onOffer) {
      record.picks[at].then(() => select(shown.image_id, { put_back: true })).catch((failure) => reportElsewhere(`Couldn't put back the scan of ${work.title}: ${outcome(failure)}`));
    }
  });
  return true;
}

function select(imageId, how = {}) {
  return api(`/api/candidate-images/${encodeURIComponent(imageId)}/select`, { method: "POST", body: JSON.stringify(how), keepalive: true });
}

async function send({ arrival, scan, work }, act, reason, keepalive) {
  const at = `/api/candidates/${encodeURIComponent(arrival.card.work.work_id)}`;
  const wanted = act === "keep" && !scan;
  const body = wanted ? {} : { verdict: act === "keep" ? "accepted" : "rejected", reason };
  const answer = await api(`${at}/${wanted ? "want" : "verdict"}`, { method: "POST", body: JSON.stringify(body), keepalive });
  DECIDED.set(arrival.card.work.work_id, Date.now());
  if (answer.artwork_id) KEPT.push({ at: Date.now(), work: { ...work, artwork_id: answer.artwork_id } });
  return { wanted, notice: answer.notice || null };
}

/* Do each in turn, `width` at a time, answering `{ answer }` or `{ failure }` for every
 * one: a decision that fails takes none of its neighbours with it. */
async function inTurn(chosen, width, each) {
  const done = [];
  for (let at = 0; at < chosen.length; at += width) {
    const some = chosen.slice(at, at + width).map((one, among) =>
      each(one, at + among).then(
        (answer) => ({ answer }),
        (failure) => ({ failure }),
      ),
    );
    done.push(...(await Promise.all(some)));
  }
  return done;
}
