/* One part of a page that arrives by itself: its name, and a place that is held for it.
 *
 * Whole parts of a page about one work are asked after the page is drawn, and some take
 * seconds. Each has its name at once and its room kept (`data-waiting`), so nothing
 * under it moves when it comes, and one that fails says so in its own place and leaves
 * the rest alone. The sentence it waits with is a live region, so what became of it is
 * heard as well as seen. */

import { el, fill } from "./render.js";

/* `heading` is its name, `line` a few words beside it, `waiting` what it says until it
 * has come. Answers `{ node, put(...nodes), say(words) }`: `put` is what came, `say` a
 * sentence in its place. */
export function passage(id, heading, { line = null, waiting = null } = {}) {
  const said = el("p", { class: "passage-said", role: "status", text: waiting });
  const place = el("div", { class: "passage-place" });
  const node = el("section", { class: "passage", "aria-labelledby": id, "data-waiting": waiting ? "" : null }, [
    el("header", { class: "passage-head" }, [el("h2", { id, text: heading }), line ? el("p", { text: line }) : null]),
    said,
    place,
  ]);
  const settle = (words) => {
    node.removeAttribute("data-waiting");
    if (said.textContent !== words) said.textContent = words;
  };
  return {
    node,
    put(...nodes) {
      settle("");
      fill(place, ...nodes);
    },
    say(words) {
      settle(words);
      fill(place);
    },
  };
}
