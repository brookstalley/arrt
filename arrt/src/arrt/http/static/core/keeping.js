/* Keep: the one act that makes a picture yours (`experience-vision.md`, rule 4).
 *
 * It is a Get that finishes the job: the server looks for the best copy it can
 * trust, takes it, and puts the work in the default theme. Nothing is asked,
 * because the person has already chosen the picture and which scan of it to
 * hold is a question Arrt can answer. A copy it doubts waits in New arrivals
 * instead, so the sentence a Keep leaves promises no more than that.
 *
 * It answers at once, before the server has, and the finding goes on behind, followed to
 * its end (`core/following.js`) wherever it was pressed, and the control says plainly which
 * end that was: it is theirs, and the place it was pressed offers to hang it
 * (`core/offer.js`); it waits in New arrivals, and why; the only copy is a small one, which
 * they may take all the same; or no copy was found, and what can be done. A person who wants
 * to choose the theme or judge the copy has *Get* on the work's own page.
 *
 * **What it says is true and is said once.** A next try is promised only where the server
 * has said when it makes one, and the same words are never put in the live region twice. */

import { attempt } from "./acting.js";
import { api } from "./api.js";
import { NOT_KEPT_WORDS, smallWords, notAskedWords } from "./arriving.js";
import { paintWanted } from "./awaiting.js";
import { follow, keepOf, resume, watch } from "./following.js";
import { askFor } from "./gets.js";
import { offerBeside } from "./offer.js";
import { el, fill } from "./render.js";
import { link } from "./router.js";

const KEEPING = "Keeping it. It joins your collection when a good copy is found, or waits in New arrivals if there is a doubt.";

/* What stands in the place of that when this page has stopped hearing from the server: the
 * Keep is not this page's to lose. */
const lostTouch = (doing) => `Arrt cannot be reached just now. The ${doing} goes on without this page, which says how it ends when it can.`;

/* What a Keep says when the server started nothing for it, by `SkipReason`.
 * `kept` is a work that was waiting for a verdict, which this act has given. */
export const NOT_STARTED_WORDS = {
  held: "It is already in your collection.",
  being_got: "It is already on its way.",
  in_review: "It is waiting in New arrivals.",
  not_found: "Wikidata has no such work, so there is nothing to look for.",
  kept: "It was waiting in New arrivals, and is yours now.",
};

/* What the button reads after a Keep that started nothing and still got the person what
 * they asked for: it is theirs, or it is coming. The rest leave it as it was. */
const NOW = { kept: "Kept", being_got: "Keeping" };

/* Where a work proposed already stands by the answer to a Keep, as a stage of
 * `core/following.js`. One not here is still being looked for. */
const STANDS = { kept: "coming", in_review: "waiting" };

/* What stands in the button's place for a work something has already happened
 * to, by the server's `state` for it. The states not here offer the button. */
export const ALREADY_WORDS = {
  in_review: "Waiting in New arrivals",
  getting: "On its way",
};

const WANTED = "It waits in Wanted for a copy.";

const yours = (keep) => link({ view: "work", id: keep.artworkId }, { class: "link", text: "It's yours." });
const arrivals = (keep) => link({ view: "to_review", params: { work: keep.workId } }, { class: "link", text: "New arrivals" });

/* How each end reads, by `stage` (`core/following.js`): what the button says, the sentence
 * given the Keep, and, where Arrt has not kept it, what another press does (`next`, in
 * `control`) and whether it can be waited for (`wants`). */
const STAGES = {
  looking: { reads: "Keeping", says: (keep) => [keep.lost ? lostTouch("keeping") : KEEPING] },
  sought: { reads: "Keep", next: "keep", says: (keep) => [keep.lost ? lostTouch("search") : "It is being looked for. What is found waits for you in New arrivals."] },
  coming: { reads: "Kept", says: (keep) => [yours(keep), " Its picture is on its way."] },
  yours: { reads: "Kept", says: (keep) => [yours(keep)] },
  bare: { reads: "Kept", says: (keep) => [yours(keep), " Its picture could not be fetched. Its own page says why."] },
  waiting: { reads: "Keep", next: "keep", says: (keep) => ["It waits in ", arrivals(keep), ".", keep.because ? ` ${NOT_KEPT_WORDS[keep.because] || "Arrt was not sure of it."}` : null] },
  // Whatever museum could not be asked: this copy is there to be taken today.
  small: { reads: "Keep it anyway", next: "anyway", wants: true, says: (keep) => [smallWords(keep.copy)] },
  unfound: { reads: "Try again", next: "again", wants: true, says: () => ["No copy of it could be found."] },
  // One museum that could not be asked is enough for this end, whatever the others said.
  unasked: { reads: "Try again", next: "again", wants: true, says: (keep) => [notAskedWords(keep.unasked, keep.againAt)] },
  stopped: { reads: "Try again", next: "again", says: () => ["The search was stopped before it found a copy."] },
  declined: { reads: "Keep", says: () => ["What was found of it was turned down in New arrivals."] },
  wanted: { reads: "Keep", says: () => [WANTED] },
};

/* Take the copy the person has seen and chosen: that one and no other, whatever Arrt
 * thinks of its size. Answers the verdict's answer, with the work's own id. */
function keepOnThis(workId, copy) {
  const answer = { verdict: "accepted", image_id: copy.image_id };
  return api(`/api/candidates/${encodeURIComponent(workId)}/verdict`, { method: "POST", body: JSON.stringify(answer) });
}

/* The control for one work you do not have: `{ qid, title, state, in_review }`,
 * as `beyond` and Today's finds send it. `kept(answer)` runs once the server
 * has taken it. `ended(keep)` is told when the work is theirs and can be hung, and answers
 * whether it has seen to that itself; otherwise the offer to hang it is made here.
 * `focusKey` is the button's, on a page that is drawn again.
 *
 * `asked` is the promise of what the server says was asked for of the work before
 * (`GET /api/registry/works/{qid}`), on a page that asks it anyway: how that went is then
 * said here, after a reload and on a later day.
 *
 * `hanging(keep, tell)` answers the page's own *Hang…*, which takes the button's place once
 * the work is theirs. The offer then leaves the other walls to it, and `tell(hung)` says in
 * the offer what it hung, answering whether there was one to say it in.
 *
 * The sentence is a live region beside the button, and the keyboard stays on
 * the button: keeping several from one page is the ordinary case, and moving
 * would lose the person's place in the pictures. The button stays focusable
 * after, marked as done with, for the same reason. */
export function keepControl(offered, { asked = undefined, ...how } = {}) {
  const already = keepOf(offered.qid) ? null : ALREADY_WORDS[offered.state];
  const review = offered.in_review;
  const node = already
    ? el("p", { class: "keep keep-already" }, [review ? link({ view: "review", id: review.run_id }, { class: "link", text: already }) : already])
    : control(offered, how);
  // Asked for before this app was opened: followed from here on.
  if (asked !== undefined || (already && offered.state === "getting")) {
    resume(offered.qid, asked).then(
      (keep) => keep && already && node.replaceWith(control(offered, how)),
      (failure) => console.warn(`How a Keep is going could not be read: ${failure.message}`),
    );
  }
  return node;
}

function control(offered, { kept = () => {}, className = "action quiet", ended = null, hanging = null, focusKey = null }) {
  const { qid, title } = offered;
  const status = el("p", { class: "keep-status", "aria-live": "polite" });
  const button = el("button", { class: className, type: "button", text: "Keep", "aria-label": `Keep ${title}`, "data-focus-key": focusKey });
  const node = el("div", { class: "keep" }, [button, status]);
  // What another press does, or null once there is nothing more to press for.
  let press = null;
  let want = null;
  let offer = null;

  const NAMED = { Keep: `Keep ${title}`, "Try again": `Try again to keep ${title}`, "Keep it anyway": `Keep it anyway: ${title}` };
  const named = (words) => {
    button.textContent = words;
    button.setAttribute("aria-label", NAMED[words] || `${words} ${title}`);
  };
  const reads = (words, next = null) => {
    named(words);
    if (next) button.removeAttribute("aria-disabled");
    else button.setAttribute("aria-disabled", "true");
    press = next;
  };

  /* The sentence, put there only when it is another one: a live region filled again with
   * the same words is heard again. */
  let saying = "";
  const say = (...parts) => {
    const words = parts.map((part) => (part instanceof Node ? part.textContent : part || "")).join("");
    if (words === saying) return;
    saying = words;
    fill(status, ...parts);
  };

  const keep = () =>
    attempt(button, `keep ${title}`, () => askFor([qid], { keep: true }), {
      then: (answer) => {
        const [skipped] = answer.skipped;
        const [run] = answer.runs;
        reads(skipped ? NOW[skipped.reason] || "Keep" : "Keeping");
        say(skipped ? NOT_STARTED_WORDS[skipped.reason] : KEEPING);
        kept(answer);
        if (run) follow(qid, { run_id: run.run_id, work_id: null });
        // The Keep was taken of a work proposed already, and the server says which search that
        // is followed by: what this app knew of it is from before the press.
        else if (skipped && skipped.asked) follow(qid, { ...skipped.asked, stage: STANDS[skipped.reason] });
      },
    });

  /* Looked for again: the work has been proposed already, so it is searched for as itself,
   * and still kept if it is found. */
  const again = (followed) => () =>
    attempt(button, `look for ${title} again`, () => api("/api/runs/resolve", { method: "POST", body: JSON.stringify({ work_ids: [followed.workId] }) }), {
      then: (run) => follow(qid, { run_id: run.run_id, work_id: followed.workId }),
    });

  /* The small copy they have been told the size of, taken as it is. */
  const anyway = (followed) => () =>
    attempt(button, `keep ${title}`, () => keepOnThis(followed.workId, followed.copy), {
      then: (answer) => follow(qid, { run_id: followed.runId, work_id: followed.workId, artwork_id: answer.artwork_id }),
    });

  // A search by itself keeps nothing, so one that was only got is asked to be kept, once.
  const NEXT = {
    again: (followed) => (followed.workId && followed.promised ? again(followed) : keep),
    keep: (followed) => (followed.promised ? null : keep),
    anyway,
  };

  /* No museum has it today, and one may later: it goes on the list of what they want. */
  const wanting = (followed) =>
    el("button", {
      class: "action quiet keep-want",
      type: "button",
      text: "Add to Wanted",
      "aria-label": `Add ${title} to Wanted`,
      onclick: (event) =>
        attempt(event.currentTarget, `add ${title} to Wanted`, () => api(`/api/candidates/${encodeURIComponent(followed.workId)}/want`, { method: "POST", body: "{}" }), {
          then: async () => {
            const here = node.contains(document.activeElement);
            want.remove();
            want = null;
            reads("Keep");
            say(WANTED);
            if (here) button.focus({ preventScroll: true });
            await paintWanted();
          },
        }),
    });

  const told = (followed) => {
    const stage = STAGES[followed.stage];
    reads(stage.reads, stage.next ? NEXT[stage.next](followed) : null);
    say(...stage.says(followed));
    if (want) want.remove();
    want = stage.wants && followed.workId ? wanting(followed) : null;
    if (want) button.after(want);
    if (followed.stage === "yours") theirs(followed);
  };

  /* Said in the offer, where there is one on the page. */
  const tell = (hung) => {
    if (!offer || !offer.node.isConnected) return false;
    offer.tell(hung);
    return true;
  };

  /* It is theirs, seen to once this control is on the page: a Keep can end while its page is
   * still being drawn, or while the person is on another. It is offered a wall once, and
   * the page's own way to one stands wherever it is drawn. */
  const theirs = async (followed) => {
    if (!(await onPage(node))) return;
    if (hanging && button.isConnected) {
      const act = hanging(followed, tell);
      const here = document.activeElement === button;
      button.replaceWith(act);
      if (here) act.focus({ preventScroll: true });
    }
    if (followed.offered) return;
    followed.offered = true;
    if (ended && ended(followed)) return;
    try {
      offer = await offerBeside(node, followed.detail, { others: !hanging });
      if (offer) status.append(el("span", { class: "visually-hidden", text: ` It can be hung on ${offer.wall.name}, just after this.` }));
    } catch (failure) {
      // The work is theirs, which is said; its own page hangs it.
      console.warn(`A wall could not be offered: ${failure.message}`);
    }
  };

  press = keep;
  // The button answers under the finger and not when the server has; one it refuses is as it
  // was, with the reason beside it.
  button.addEventListener("click", async () => {
    if (!press) return;
    const before = { words: button.textContent, press };
    named("Keeping");
    press = null;
    button.setAttribute("aria-busy", "true");
    if (!(await before.press())) reads(before.words, before.press);
    button.removeAttribute("aria-busy");
  });
  watch(qid, node, told);
  return node;
}

/* Whether a node comes to be on the page, waited for a moment. */
async function onPage(node) {
  for (let tries = 0; tries < 20 && !node.isConnected; tries += 1) await new Promise((resolve) => setTimeout(resolve, 50));
  return node.isConnected;
}
