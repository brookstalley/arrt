/* Keep: the one act that makes a picture yours (`experience-vision.md`, rule 4).
 *
 * It is a Get that finishes the job: the server looks for the best copy it can
 * trust, takes it, and puts the work in the default theme. Nothing is asked,
 * because the person has already chosen the picture and which scan of it to
 * hold is a question Arrt can answer. A copy it doubts waits in New arrivals
 * instead, so the sentence a Keep leaves promises no more than that.
 *
 * It answers at once and the finding goes on behind, so the button says it is
 * being kept, and does not wait to say it has been. A person who wants to choose
 * the theme or judge the copy has *Get* on the work's own page. */

import { api } from "./api.js";
import { attempt } from "./acting.js";
import { el, fill } from "./render.js";
import { link } from "./router.js";

const KEEPING = "Keeping it. It joins your collection when a good copy is found, or waits in New arrivals if there is a doubt.";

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

/* What stands in the button's place for a work something has already happened
 * to, by the server's `state` for it. The states not here offer the button. */
export const ALREADY_WORDS = {
  in_review: "Waiting in New arrivals",
  getting: "On its way",
};

/* The control for one work you do not have: `{ qid, title, state, in_review }`,
 * as `beyond` and Today's finds send it. `kept(answer)` runs once the server
 * has taken it.
 *
 * The sentence is a live region beside the button, and the keyboard stays on
 * the button: keeping several from one page is the ordinary case, and moving
 * would lose the person's place in the pictures. The button stays focusable
 * after, marked as done with, for the same reason. */
export function keepControl(offered, { kept = () => {}, className = "action quiet" } = {}) {
  const already = ALREADY_WORDS[offered.state];
  if (already) {
    const review = offered.in_review;
    return el("p", { class: "keep keep-already" }, [
      review ? link({ view: "review", id: review.run_id }, { class: "link", text: already }) : already,
    ]);
  }
  const status = el("p", { class: "keep-status", "aria-live": "polite" });
  const button = el("button", { class: className, type: "button", text: "Keep", "aria-label": `Keep ${offered.title}` });
  let done = false;
  button.addEventListener("click", async () => {
    if (done || button.getAttribute("aria-busy") === "true") return;
    button.setAttribute("aria-busy", "true");
    await attempt(
      button,
      `keep ${offered.title}`,
      () => api("/api/gets", { method: "POST", body: JSON.stringify({ qids: [offered.qid], keep: true }) }),
      {
        then: (answer) => {
          done = true;
          const skipped = (answer.skipped || [])[0];
          button.textContent = skipped ? NOW[skipped.reason] || "Keep" : "Keeping";
          button.setAttribute("aria-label", `${button.textContent} ${offered.title}`);
          button.setAttribute("aria-disabled", "true");
          fill(status, skipped ? NOT_STARTED_WORDS[skipped.reason] : KEEPING);
          kept(answer);
        },
      },
    );
    button.removeAttribute("aria-busy");
  });
  return el("div", { class: "keep" }, [button, status]);
}
