/* Ask — asking for something in words.
 *
 * One thread with Ask's agent (`core/asking.js`), which searches as it answers
 * and offers what it found (the owner, 2026-10-08). Get is a press on what it
 * offers; the Gets that starts are listed under Activity, in Queue while they
 * work and History once they end.
 *
 * A page of Discover, after Wander, which costs nothing and asks nothing of the
 * person looking (`information-architecture.md` § Navigation Structure). An
 * address of `#discover` carrying words to ask opens here (`core/route.js`). */

import { askPanel } from "../core/asking.js";
import { el, render } from "../core/render.js";
import { state } from "../core/state.js";

export async function viewAsk(generation) {
  // Words handed over from the search's "Ask about …" row, as Sonarr hands
  // its term to Add New: filled in and never sent.
  const thread = await askPanel({ term: state.params.term || "" });
  render(generation, el("h1", { text: "Ask" }), thread);
}
