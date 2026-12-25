/* What became of a Keep, followed from the press to its end.
 *
 * A Keep answers at once and the finding goes on behind it, in the server and not here:
 * nothing on this page has to stay open for it. This asks how it goes, soon at first and
 * then less often, since most end within ten seconds and a few take a minute, and tells
 * whoever is drawing it (`watch`).
 *
 * **Kept here by the work's Wikidata item, for as long as the app is open**, and not by the
 * button that was pressed: a person who leaves the page and comes back finds the button as
 * the Keep stands. After a reload the server is asked which Get is looking for the item
 * (`resume`), so the answer is the same.
 *
 * `stage` is where it stands:
 * - `looking`: being looked for, to be kept;
 * - `sought`: being looked for, and nobody has asked to keep it: it was only got;
 * - `coming`: theirs, its picture on the way;
 * - `yours`: theirs, with its picture and its mat, so it can be hung;
 * - `bare`: theirs, and its picture could not be fetched;
 * - `waiting`: something was found that Arrt is unsure of, and `because` says why;
 * - `unfound`: no museum has a copy;
 * - `unasked`: no copy, and at least one museum could not be asked;
 * - `stopped`: the search ended before it had an answer;
 * - `declined`, `wanted`: somebody has answered it in New arrivals meanwhile. */

import { api } from "./api.js";
import { state } from "./state.js";

/* How long after each asking the next one is, in milliseconds; the last goes on. */
const ASK_AFTER = [700, 1000, 1000, 1500, 1500, 2000, 2000, 3000, 3000, 5000, 5000, 5000, 10_000];

/* After so many askings it is not a matter of waiting any more: one a minute. */
const PATIENCE = 40;
const ASK_SELDOM = 60_000;

/* How many askings in a row fail before the page says it has lost touch. */
const LOST_AFTER = 4;

/* Where a Keep has ended, and nothing more is asked. */
const ENDS = new Set(["yours", "waiting", "unfound", "unasked", "stopped", "declined", "wanted"]);

const keeps = new Map();

/* The Keep of an item, or null when this app has not seen one. */
export function keepOf(qid) {
  return keeps.get(qid) || null;
}

/* The Keep that brought a work of the library, by the library's own id, or null. */
export function keepThatBrought(artworkId) {
  return [...keeps.values()].find((keep) => keep.artworkId === artworkId) || null;
}

/* Begin to follow the Keep of an item: `asked` is `{ run_id, work_id }`, the work's own id
 * null until the run has named it. Where the server's answer to the press said how it stands
 * already, `stage` is that, with `artwork_id` once it is theirs: it is said at once, and read
 * once all the same. A Keep asked again is followed afresh. */
export function follow(qid, asked) {
  const before = keeps.get(qid);
  const keep = {
    qid,
    runId: asked.run_id,
    workId: asked.work_id || null,
    stage: asked.stage || "looking",
    because: null,
    // Whether it is asked to be kept, as the server last said; a press here asks for that.
    promised: true,
    artworkId: asked.artwork_id || null,
    // The work as `/api/works/{id}` answers it, once its picture is here.
    detail: null,
    lost: false,
    // Whether the offer to hang it has been made: it is made once.
    offered: false,
    asking: null,
    // Whether it has been read how it stands, since this was begun.
    read: false,
  };
  if (before) before.asking = null;
  keeps.set(qid, keep);
  tell(keep);
  ask(keep);
  return keep;
}

/* Follow what the server says was asked for of an item, unless it is followed already.
 * `asked` is its own answer where the caller has it (`GET /api/registry/works/{qid}`);
 * otherwise it is asked here. Answers the Keep, or null where nobody has asked. */
export async function resume(qid, asked = undefined) {
  if (keeps.has(qid)) return keeps.get(qid);
  const answer = asked === undefined ? (await api(`/api/registry/works/${encodeURIComponent(qid)}`)).asked : asked;
  return keeps.get(qid) || (answer ? follow(qid, answer) : null);
}

/* Tell `told(keep)` how the Keep of an item stands, now if there is one and whenever that
 * changes, until `node` has left the page or the page it was drawn for has been left
 * (`letGoOfGone`). A Keep nobody is drawing is still followed: the person may come back
 * to it. */
const watched = new Map();

export function watch(qid, node, told) {
  if (!watched.has(qid)) watched.set(qid, new Set());
  watched.get(qid).add({ node, told, nav: state.nav, seen: false });
  const keep = keeps.get(qid);
  if (keep) told(keep);
}

/* Whether nobody will see a watcher's node again: it was on the page and is not now, or
 * another page has been gone to and it is not on that. One drawn for this page and not yet
 * put on it is told, so it is right when it is. */
function gone(watcher) {
  if (watcher.node.isConnected) watcher.seen = true;
  return !watcher.node.isConnected && (watcher.seen || watcher.nav !== state.nav);
}

/* Let go of every watcher that is gone. Most works offered are never kept, so nothing is
 * ever told of them, and each would hold the whole page it was drawn on for as long as the
 * app is open. Called by the router as each page is drawn. */
export function letGoOfGone() {
  for (const [qid, watchers] of watched) {
    for (const watcher of watchers) if (gone(watcher)) watchers.delete(watcher);
    if (!watchers.size) watched.delete(qid);
  }
}

function tell(keep) {
  letGoOfGone();
  for (const watcher of watched.get(keep.qid) || []) watcher.told(keep);
}

/* Ask until it has ended. Never throws: a server that does not answer is asked again. */
async function ask(keep) {
  const mine = (keep.asking = {});
  let failed = 0;
  let turn = 0;
  while (!keep.read || !ENDS.has(keep.stage)) {
    const after = turn < PATIENCE ? ASK_AFTER[Math.min(turn, ASK_AFTER.length - 1)] : ASK_SELDOM;
    await new Promise((resolve) => setTimeout(resolve, after));
    turn += 1;
    if (keep.asking !== mine) return;
    const was = `${keep.stage} ${keep.lost} ${keep.because}`;
    const stage = keep.stage;
    try {
      if (keep.artworkId) await itsPicture(keep);
      else await itsSearch(keep);
      keep.read = true;
      failed = 0;
      keep.lost = false;
    } catch (failure) {
      failed += 1;
      keep.lost = failed >= LOST_AFTER;
      console.warn(`How a Keep is going could not be read: ${failure.message}`);
    }
    if (keep.asking !== mine) return;
    // Found: its picture comes within a second or two of that, so it is asked for soon.
    if (keep.stage !== stage) turn = 0;
    if (`${keep.stage} ${keep.lost} ${keep.because}` !== was) tell(keep);
  }
}

/* Where the search stands, of the work itself and not of its run: a run ends once every
 * work of it has, and its museums have all been heard from. */
async function itsSearch(keep) {
  const { run, works } = await api(`/api/runs/${encodeURIComponent(keep.runId)}`);
  const work = works.find((one) => (keep.workId ? one.work_id === keep.workId : one.wikidata_qid === keep.qid));
  if (!work) {
    if (run.is_terminal) keep.stage = "stopped";
    return;
  }
  keep.workId = work.work_id;
  keep.because = work.not_kept_because;
  keep.promised = work.keep;
  // One that waits with a scan to judge is the person's to keep, and no search's. What an
  // earlier search made of any other stands on it until this one ends, and is no answer.
  const theirs = work.verdict === "pending" && (work.resolution_status === "resolved" || work.unresolved_reason === "below_floor");
  const sought = !run.is_terminal && (work.resolution_status === "pending" || (run.kind === "resolve" && !theirs));
  if (work.verdict === "accepted" && work.artwork_id) {
    keep.artworkId = work.artwork_id;
    keep.stage = "coming";
    await itsPicture(keep);
  } else if (work.verdict === "rejected") keep.stage = "declined";
  else if (sought) keep.stage = work.keep ? "looking" : "sought";
  else if (work.verdict === "wanted") keep.stage = "wanted";
  else if (work.resolution_status === "pending") keep.stage = work.not_kept_because === "not_asked" ? "unasked" : "stopped";
  else keep.stage = work.not_kept_because === "not_found" || work.unresolved_reason === "not_held" ? "unfound" : "waiting";
}

/* Whether its picture is here, with the mat it will hang in: the mat is read off the
 * picture a moment after it lands, and a wall shows nothing without one. */
async function itsPicture(keep) {
  const detail = await api(`/api/works/${encodeURIComponent(keep.artworkId)}`);
  const { acquisition, work } = detail;
  if (work.image.available && (!acquisition || detail.mat_colors.some((mat) => mat.is_current))) {
    keep.detail = detail;
    keep.stage = "yours";
  } else if (acquisition && (acquisition.phase === "failed" || acquisition.phase === "gave_up")) keep.stage = "bare";
  else keep.stage = "coming";
}
