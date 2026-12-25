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

import { api } from "../core/api.js";
import { askPanel, EXAMPLES } from "../core/asking.js";
import { moods } from "../core/moods.js";
import { el, render } from "../core/render.js";
import { state } from "../core/state.js";

export async function viewAsk(generation) {
  // Words handed over from the search's "Ask about …" row, as Sonarr hands
  // its term to Add New: filled in and never sent.
  const thread = await askPanel({ term: state.params.term || "", examples: await suggestions() });
  render(generation, el("header", { class: "page-head" }, [el("h1", { text: "Ask" })]), thread);
}

/* A few things to ask, made of what they have and like. Read from the library and
 * never from a model; a part that cannot be read is made do without. */
async function suggestions() {
  const quietly = (path, part) => api(path).then(part, () => []);
  const [artists, movements, affinities] = await Promise.all([
    quietly("/api/artists", (answer) => answer.artists),
    quietly("/api/topics", (answer) => (answer.kinds.find((group) => group.kind === "movement") || { topics: [] }).topics),
    quietly("/api/affinities", (answer) => answer.affinities),
  ]);
  return moods({ artists, movements, affinities, otherwise: EXAMPLES });
}
