/* Discover — wandering from a picture to a picture.
 *
 * Nothing leads anywhere here yet, so the page says so and offers the two ways of
 * finding something that do work. */

import { el, emptyState, render } from "../core/render.js";
import { link } from "../core/router.js";

export async function viewDiscover(generation) {
  render(
    generation,
    el("h1", { text: "Wander" }),
    emptyState("One picture will lead to another from here.", "Until it does, a topic or a question finds works you do not have.", [
      link({ view: "topics" }, { class: "action", text: "Look through topics" }),
      link({ view: "ask" }, { class: "action quiet", text: "Ask for something" }),
    ]),
  );
}
