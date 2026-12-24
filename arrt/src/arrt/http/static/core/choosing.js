/* Choosing works by their pictures: the collection, newest first, with a search over
 * it, for the two dialogs that put works into a theme (*New theme…*, *Add works…*).
 *
 * `chooser({ held, onChange })` answers its node and `chosen()`, the ids in the order
 * they were chosen, which is the order they join in; each says its place in that
 * order. What was chosen stays chosen while the search changes what is showing.
 *
 * Each picture is a checkbox under its own label, so a finger, a mouse, a keyboard
 * and a screen reader all press the same thing. A work already in the theme is shown
 * and cannot be chosen again. */

import { attempt, outcome } from "./acting.js";
import { api, fetchWorksPage } from "./api.js";
import { counted, number } from "./counting.js";
import { openPanel } from "./editing.js";
import { factsOf } from "./label.js";
import { picture } from "./picture.js";
import { el, fill } from "./render.js";

/* How long typing rests before the search is asked, in milliseconds. */
const SETTLED_MS = 220;

/* How near the end of the list comes before the next page is asked for, in pixels. */
const NEAR_PX = 500;

export function chooser({ held = new Set(), onChange = () => {} } = {}) {
  const order = [];
  const tiles = new Map();
  let asked = 0;
  let taken = 0;
  let reading = false;
  let ended = false;
  let watcher = null;

  const search = el("input", { type: "search", id: "choose-search", autocomplete: "off" });
  const said = el("p", { class: "muted choosing-said", "aria-live": "polite" });
  const list = el("ul", { class: "choices", "aria-label": "Works in your collection" });
  const more = el("button", { class: "action quiet", type: "button", text: "Show more", onclick: () => next() });
  const foot = el("div", { class: "row choosing-more", hidden: true }, [more]);
  const node = el("div", { class: "choosing" }, [
    el("div", { class: "field" }, [el("label", { for: "choose-search", text: "Search your collection" }), search]),
    said,
    list,
    foot,
  ]);

  function mark() {
    for (const [id, tile] of tiles) {
      const place = order.indexOf(id);
      tile.place.textContent = place < 0 ? "" : number(place + 1);
      tile.item.toggleAttribute("data-chosen", place >= 0);
    }
    onChange([...order]);
  }

  function tileOf(work) {
    const id = work.artwork_id;
    const inIt = held.has(id);
    const { title, artist } = factsOf(work);
    const box = el("input", { type: "checkbox", disabled: inIt });
    box.checked = inIt || order.includes(id);
    const place = el("span", { class: "choice-place", "aria-hidden": true });
    box.addEventListener("change", () => {
      if (box.checked) order.push(id);
      else order.splice(order.indexOf(id), 1);
      mark();
    });
    const item = el("li", { class: "choice" }, [
      el("label", {}, [
        box,
        el("span", { class: "choice-frame" }, [picture(work, { alt: "", sizes: "10rem" }), place]),
        el("span", { class: "choice-title", text: title }),
        artist ? el("span", { class: "choice-by", text: artist }) : null,
        inIt ? el("span", { class: "choice-by", text: "Already in it" }) : null,
      ]),
    ]);
    tiles.set(id, { item, place });
    return item;
  }

  async function next() {
    if (reading || ended) return;
    reading = true;
    const mine = asked;
    const words = search.value.trim();
    try {
      const page = await fetchWorksPage(words, null, words ? null : "newest", {}, taken);
      if (mine !== asked) return;
      if (!taken) {
        tiles.clear();
        fill(list);
      }
      taken += page.works.length;
      ended = !page.truncated || !page.works.length;
      list.append(...page.works.filter((work) => !tiles.has(work.artwork_id)).map(tileOf));
      mark();
      said.textContent = page.total ? counted(page.total, "work") : words ? `Nothing in your collection matches “${words}”.` : "Your collection has nothing in it yet.";
      more.textContent = "Show more";
      foot.hidden = ended;
      reading = false;
      watch();
    } catch (failure) {
      if (mine !== asked) return;
      said.textContent = `Your collection could not be read: ${outcome(failure)}`;
      // Asked again by a press and not by the scroll, which would ask without end.
      if (watcher) watcher.disconnect();
      more.textContent = "Try again";
      foot.hidden = false;
      reading = false;
    }
  }

  /* The next page as its end comes near, watched again after each: a page too short to
   * push the end away would otherwise be the last. */
  function watch() {
    if (watcher) watcher.disconnect();
    if (foot.hidden || !node.isConnected) return;
    watcher = new IntersectionObserver((entries) => entries.some((entry) => entry.isIntersecting) && next(), {
      root: node.closest(".panel-dialog-body"),
      rootMargin: `${NEAR_PX}px`,
    });
    watcher.observe(foot);
  }

  let typing = null;
  search.addEventListener("input", () => {
    clearTimeout(typing);
    typing = setTimeout(() => {
      asked += 1;
      taken = 0;
      ended = false;
      reading = false;
      next();
    }, SETTLED_MS);
  });
  next();

  return { node, search, chosen: () => [...order] };
}

/* *Add works…*: the chooser in a dialog, and the act that puts what was chosen at the
 * end of the theme. `then` is told how many joined. */
export function openAddWorks({ theme, held, then }) {
  const add = el("button", {
    class: "action",
    type: "button",
    text: "Add",
    disabled: true,
    onclick: () => {
      const chosen = choosing.chosen();
      return attempt(
        add,
        `add ${counted(chosen.length, "work")} to ${theme.name}`,
        () => api(`/api/themes/${encodeURIComponent(theme.theme_id)}/works/bulk`, { method: "POST", body: JSON.stringify({ artwork_ids: chosen }) }),
        {
          then: ({ added }) => {
            panel.close();
            return then(added);
          },
        },
      );
    },
  });
  const choosing = chooser({
    held,
    onChange: (chosen) => {
      add.disabled = !chosen.length;
      add.textContent = chosen.length ? `Add ${counted(chosen.length, "work")}` : "Add";
    },
  });
  const panel = openPanel({ title: `Add works to ${theme.name}`, closeLabel: "Cancel", body: [choosing.node], actions: [add] });
  panel.dialog.classList.add("choosing-dialog");
  return panel;
}
