/* Arranging a show: its works laid out small enough to see together, in the order they
 * hang, to be moved, taken out and added to, and its title and words written in place.
 *
 * `arrange({ theme, detail, themes, generation, leave })` answers the mode's
 * `node`, and `start()` for once it is on the page. `detail` is `GET /api/themes/{id}`'s answer and `leave` the address *Done* goes to.
 *
 * **One work is moved in four ways that end in the same place.** A mouse drags any
 * picture, and a finger one it has chosen, since a finger on any other scrolls the
 * page. The arrow keys go from picture to picture, and with Shift held take the
 * picture along. *Earlier* and *Later* are the same as buttons, and *Move to* takes a
 * number, which is the only way across two thousand works that is not a journey.
 *
 * **A move shows at once and is said once the server has it.** Moves made quickly are
 * sent one after another, because each is a place in the order the one before left.
 * One that fails puts back the last order the server gave and drops those behind it.
 *
 * **A theme that keeps itself in order is not moved by hand**, so nothing here moves a
 * work while one of the orders is chosen; *By hand* leaves the works where they stand.
 *
 * Choosing, taking out and archiving are `core/selecting.js`'s, as on every list. */

import { attempt, reportElsewhere } from "./acting.js";
import { api } from "./api.js";
import { fitBadge } from "./badges.js";
import { counted, listed, number } from "./counting.js";
import { GLYPHS } from "./glyphs.js";
import { factsOf } from "./label.js";
import { picture } from "./picture.js";
import { plainPress } from "./pressing.js";
import { el, fill, guard } from "./render.js";
import { go, link, setTitle } from "./router.js";
import { selectionMode } from "./selecting.js";
import { state } from "./state.js";

/* A press becomes a drag once it has gone this far, in pixels. */
const DRAGGED_PX = 5;

/* Within this much of the window's top, or of the tray, a drag scrolls the page, by at
 * most so many pixels a frame. */
const EDGE_PX = 90;
const FASTEST = 22;

const ORDINALS =
  "first second third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth twentieth".split(" ");
const COUNTS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty".split(" ");

/* A place in the order as somebody would say it: "third of eight", and in figures once
 * the words would be longer than the number is worth. */
function placed(at, many) {
  return many <= ORDINALS.length ? `${ORDINALS[at]} of ${COUNTS[many - 1]}` : `${number(at + 1)} of ${number(many)}`;
}

/* What a theme can keep itself in order by, as its page says it; by hand is null. */
export const ORDERS = { year: "By year", school: "By school", subject: "By subject" };

/* The group each work stands in, by its id, for a theme kept in order by school or
 * subject: its name, and that Ask put it there where the work's own record does not. */
export function groupsOf(arrangement) {
  const said = new Map();
  for (const group of (arrangement && arrangement.groups) || []) {
    if (!group.name) continue;
    const placed = new Set(group.placed);
    for (const id of group.work_ids) said.set(id, placed.has(id) ? `${group.name}, placed by Ask` : group.name);
  }
  return said;
}

/* The work a theme is shown by: the one chosen for it, else the first with a picture. */
export function coverOf(theme, works) {
  const shown = works.filter(hasPicture);
  return shown.find((work) => work.artwork_id === theme.cover_work_id) || shown[0] || null;
}

/* Whether there is a picture of it to show, on a page or on a wall. */
export function hasPicture(work) {
  return Boolean(work.image && work.image.available) && work.status !== "archived";
}

/* What has been changed here and is still on its way to the server, which goes on if the
 * page is left. `allKept()` answers once it has all landed or been refused, and a theme is
 * read after that, or it would be shown as it was before it was arranged. */
let going = Promise.resolve();

function keeping(promise) {
  const over = () => {};
  going = Promise.all([going, promise]).then(over, over);
  return promise;
}

export const allKept = () => going;

/* The two fields, saved as they are left. `flush()` answers once nothing is waiting to
 * be saved, and whether all of it was. */
function wording(theme, { onSaved }) {
  const at = `/api/themes/${encodeURIComponent(theme.theme_id)}`;
  const said = el("p", { class: "muted arrange-saved", role: "status" });
  const title = el("textarea", { id: "arrange-title", class: "arrange-title", rows: "1", autocomplete: "off", "data-focus-key": "arrange-title" });
  const words = el("textarea", { id: "arrange-words", class: "arrange-words", rows: "2", "data-focus-key": "arrange-words" });
  title.value = theme.name;
  words.value = theme.description || "";
  if (state.params.arrange === "title") title.setAttribute("data-arrive", "");
  let last = Promise.resolve(true);
  let sent = null;

  const grow = (field) => {
    field.style.height = "auto";
    field.style.height = `${field.scrollHeight + field.offsetHeight - field.clientHeight}px`;
  };
  // Its width decides its height, so both are looked at again whenever that changes.
  const widths = new ResizeObserver((entries) => entries.forEach(({ target }) => grow(target)));

  function save(field) {
    const wanted = { name: title.value.replace(/\s+/g, " ").trim(), description: words.value.trim() || null };
    if (!wanted.name) {
      wanted.name = title.value = theme.name;
      grow(title);
      said.textContent = `A theme needs a title, so it is still ${theme.name}.`;
    }
    const body = JSON.stringify(wanted);
    const unchanged = wanted.name === theme.name && wanted.description === (theme.description || null);
    // Nothing is unsaved, so whatever became of the last save is over: one refused and then
    // taken back is no reason to stay.
    if (unchanged && sent === null) return Promise.resolve(true);
    // On its way already: a press on *Done* leaves the field first, which saves it.
    if (unchanged || body === sent) return last;
    sent = body;
    const typed = new Map([title, words].map((each) => [each, each.value]));
    last = keeping(attempt(field, `save ${field === title ? "the title" : "the words"}`, () => api(at, { method: "POST", body }), {
      elsewhere: reportElsewhere,
      then: (saved) => {
        theme.name = saved.name;
        theme.description = saved.description;
        said.textContent = "Saved.";
        // As it was kept, which is without the spaces round it; not over what has been
        // typed since.
        for (const [each, kept] of [[title, theme.name], [words, theme.description || ""]]) {
          if (each.value === typed.get(each) && each.value !== kept) each.value = kept;
        }
        onSaved();
      },
    }).finally(() => (sent = null)));
    return last;
  }

  for (const field of [title, words]) {
    widths.observe(field);
    field.addEventListener("input", () => {
      grow(field);
      said.textContent = "";
    });
    field.addEventListener("change", () => save(field));
  }
  title.addEventListener("keydown", (event) => {
    // A title is one line, however many it is drawn on.
    if (event.key !== "Enter" || event.isComposing) return;
    event.preventDefault();
    save(title);
  });
  for (const field of [title, words]) {
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      field.value = field === title ? theme.name : theme.description || "";
      grow(field);
    });
  }
  return {
    node: el("div", { class: "arrange-wording" }, [
      el("div", { class: "arrange-field" }, [el("label", { for: "arrange-title", text: "Title" }), title]),
      el("div", { class: "arrange-field" }, [el("label", { for: "arrange-words", text: "Words on the wall" }), words]),
      said,
    ]),
    flush: () => save(document.activeElement === words ? words : title),
  };
}

export function arrange({ theme, detail, themes, generation, leave }) {
  const at = `/api/themes/${encodeURIComponent(theme.theme_id)}`;
  const read = () => api(at);

  // Each work by its id, its tile, and the order: as it is shown, and as the server
  // last gave it.
  const works = new Map();
  const tiles = new Map();
  let order = [];
  let given = [];
  let tooSmall = {};
  let groups = new Map();
  let chosen = [];
  // False while the table is being laid, when every tile added would redraw the tray.
  let laid = false;

  const said = el("p", { class: "tray-said", "aria-live": "polite" });
  const list = el("ol", { class: "light-table", "aria-label": "Works in order" });
  const none = el("p", { class: "muted arrange-none", text: "There is nothing in it yet. Add works to begin." });
  const heading = el("h1", { class: "visually-hidden", text: `Arrange ${theme.name}` });

  const shown = { theme_id: theme.theme_id, name: theme.name };
  const fields = wording(theme, {
    onSaved: () => {
      shown.name = theme.name;
      heading.textContent = `Arrange ${theme.name}`;
      setTitle(generation, theme.name);
      selection.setTotal(order.length);
    },
  });

  const selection = selectionMode({
    held: {
      themes,
      shownTheme: shown,
      filter: null,
      total: detail.works.length,
      onChange: (ids) => {
        chosen = ids;
        if (laid) settle();
      },
      onAdded: () => {},
      onArchived: () => reread(),
      onRemoved: () => {},
      afterRemoval: () => reread(),
    },
  });

  // -- the table ---------------------------------------------------------------------

  const titleOf = (id) => factsOf(works.get(id)).title;

  function tileOf(work) {
    const id = work.artwork_id;
    const box = selection.heldBox(work, { className: "table-box" });
    box.tabIndex = -1;
    const place = el("span", { class: "table-place", "aria-hidden": true });
    const marks = el("span", { class: "table-marks" });
    const frame = picture(work, { alt: "", sizes: "10rem" });
    for (const image of frame.querySelectorAll("img")) image.draggable = false;
    const face = el("label", {}, [
      box,
      el("span", { class: "table-frame" }, [frame]),
      el("span", { class: "table-caption" }, [place, el("span", { class: "table-title", text: factsOf(work).title })]),
      marks,
    ]);
    return { item: el("li", { class: "table-tile", "data-work": id }, [face]), face, box, place, marks };
  }

  /* What there is to know about a work here besides its place: that it is the cover, and
   * what a wall will make of it. */
  function marksOf(work, cover) {
    const small = tooSmall[work.artwork_id] || [];
    const group = groups.get(work.artwork_id);
    return [
      group ? el("span", { class: "table-group", text: group }) : null,
      cover && cover.artwork_id === work.artwork_id ? el("span", { class: "badge badge-cover" }, [el("span", { text: "cover" })]) : null,
      work.status === "archived" ? el("span", { class: "badge" }, [el("span", { class: "glyph", text: GLYPHS.refused, "aria-hidden": true }), el("span", { text: "archived" })]) : null,
      // With no picture there is no size to judge, and its place says there is none.
      work.image && work.image.available ? fitBadge(work) : null,
      small.length
        ? el("span", { class: "badge badge-below_minimum" }, [
            el("span", { class: "glyph", text: GLYPHS.problem, "aria-hidden": true }),
            el("span", { text: `too small for ${listed(small)}` }),
          ])
        : null,
    ];
  }

  const reread = () => guard(async () => adopt(await read()));

  /* Take the server's account of the theme, whole. */
  function adopt(answer) {
    laid = false;
    const { cover_work_id, arranged_by, holds_all } = answer.theme;
    Object.assign(theme, { cover_work_id, arranged_by, holds_all });
    tooSmall = answer.too_small_for || {};
    groups = groupsOf(answer.arrangement);
    sayOrder();
    const present = new Set(answer.works.map((work) => work.artwork_id));
    for (const [id, tile] of tiles) {
      if (present.has(id)) continue;
      tile.item.remove();
      tiles.delete(id);
      works.delete(id);
    }
    const cover = coverOf(theme, answer.works);
    for (const work of answer.works) {
      works.set(work.artwork_id, work);
      if (!tiles.has(work.artwork_id)) tiles.set(work.artwork_id, tileOf(work));
      fill(tiles.get(work.artwork_id).marks, ...marksOf(work, cover));
    }
    given = answer.works.map((work) => work.artwork_id);
    order = [...given];
    none.hidden = order.length > 0;
    selection.setTotal(order.length);
    laid = true;
    lay();
  }

  /* Put the tiles in the order and number them, moving only what is out of place. `held`
   * had the focus, which a node moved about the page loses. */
  function lay(held = document.activeElement) {
    let next = list.firstElementChild;
    order.forEach((id, index) => {
      const { item, place, box } = tiles.get(id);
      if (item === next) next = next.nextElementSibling;
      else list.insertBefore(item, next);
      const words = number(index + 1);
      if (place.textContent !== words) place.textContent = words;
      box.setAttribute("aria-description", placed(index, order.length));
    });
    if (!order.includes(current)) stand(order[0] || null);
    if (list.contains(held) && document.activeElement !== held) held.focus({ preventScroll: true });
    settle();
  }

  // One Tab stop for the whole table; the arrows go on from there.
  let current = null;
  function stand(id) {
    if (current && tiles.has(current)) tiles.get(current).box.tabIndex = -1;
    current = id;
    if (current) tiles.get(current).box.tabIndex = 0;
  }

  // -- moving ------------------------------------------------------------------------

  let sending = Promise.resolve();
  let waiting = 0;
  let run = 0;

  /* `to` is the place it ends up in, counted from nought; `control` is what a failure is
   * said beside. */
  function move(id, to, control) {
    if (theme.arranged_by) {
      said.textContent = `${theme.name} keeps itself in order. Choose By hand to move a work.`;
      return;
    }
    const from = order.indexOf(id);
    const place = Math.min(order.length - 1, Math.max(0, to));
    if (place === from) return;
    order.splice(from, 1);
    order.splice(place, 0, id);
    const held = document.activeElement;
    // The one tile first, so the rest are found where they belong.
    list.insertBefore(tiles.get(id).item, list.children[place < from ? place : place + 1] || null);
    lay(held);
    const mine = run;
    waiting += 1;
    sending = keeping(sending.then(async () => {
      if (mine !== run) return;
      let answer = null;
      const moved = await attempt(control, `move ${titleOf(id)}`, async () => {
        answer = await api(`${at}/works/${encodeURIComponent(id)}/position`, { method: "POST", body: JSON.stringify({ position: place }) });
      });
      if (mine !== run) return;
      waiting -= 1;
      if (!moved) {
        run += 1;
        waiting = 0;
        order = [...given];
        said.textContent = "";
        lay();
        return;
      }
      given = answer.works.map((work) => work.artwork_id);
      if (waiting) return;
      adopt(answer);
      said.textContent = `${titleOf(id)}, now ${placed(order.indexOf(id), order.length)}.`;
    }));
  }

  // -- the tray: what can be done with what is chosen -------------------------------------

  const one = () => (chosen.length === 1 && works.has(chosen[0]) ? chosen[0] : null);
  const name = el("p", { class: "tray-name" });
  const shift = (by, text) =>
    el("button", {
      class: "action quiet",
      type: "button",
      text,
      onclick: (event) => {
        if (event.currentTarget.getAttribute("aria-disabled") === "true") return;
        move(one(), order.indexOf(one()) + by, said);
      },
    });
  const earlier = shift(-1, "Earlier");
  const later = shift(1, "Later");
  const place = el("input", { type: "number", id: "arrange-place", min: "1", inputmode: "numeric" });
  const send = el("form", { class: "tray-place" }, [
    el("label", { for: "arrange-place", text: "Move to" }),
    place,
    el("button", { class: "action quiet", type: "submit", text: "Move" }),
  ]);
  send.noValidate = true;
  send.addEventListener("submit", (event) => {
    event.preventDefault();
    const to = Math.round(Number(place.value));
    if (!place.value || !Number.isFinite(to)) return;
    const id = one();
    move(id, to - 1, said);
    // Sent perhaps a thousand pictures away, so gone to.
    tiles.get(id).item.scrollIntoView({ block: "center" });
  });
  const coverAct = el("button", {
    class: "action quiet",
    type: "button",
    onclick: () => {
      const id = one();
      const letGo = theme.cover_work_id === id;
      return attempt(said, letGo ? "change the cover" : `make ${titleOf(id)} the cover`, () => api(at, { method: "POST", body: JSON.stringify({ name: theme.name, cover_work_id: letGo ? null : id }) }), {
        then: async (saved) => {
          theme.cover_work_id = saved.cover_work_id;
          const members = order.map((each) => works.get(each));
          const cover = coverOf(theme, members);
          for (const work of members) fill(tiles.get(work.artwork_id).marks, ...marksOf(work, cover));
          said.textContent = cover ? `${titleOf(cover.artwork_id)} is the cover.` : "";
          settle();
        },
      });
    },
  });
  const single = el("div", { class: "tray-one", role: "group", "aria-label": "Chosen work" }, [name, earlier, later, send, coverAct]);
  const done = link(leave, { class: "action", text: "Done", "data-focus-key": "arrange" });
  // What is still in a field is saved before the show is drawn from it, and one that
  // cannot be keeps its reader here, beside the reason.
  done.addEventListener(
    "click",
    (event) => {
      if (!plainPress(event)) return;
      event.preventDefault();
      Promise.all([fields.flush(), sending]).then(([saved]) => {
        if (saved && generation === state.nav) go(leave.view, leave.id, leave.params);
      });
    },
    { capture: true },
  );
  // On a phone the acts of a selection would cover the table, so they are a press away.
  const more = el("button", {
    class: "action quiet tray-more",
    type: "button",
    text: "More",
    "aria-expanded": "false",
    onclick: () => more.setAttribute("aria-expanded", tray.toggleAttribute("data-more") ? "true" : "false"),
  });
  // A finger drags only what it has chosen (`drag`), so it is told to choose first.
  const byHand = window.matchMedia("(pointer: coarse)").matches ? "Choose a picture to move it." : "Drag a picture to move it, or choose one.";
  const hint = el("p", { class: "tray-hint" });
  const tray = el("div", { class: "tray", role: "region", "aria-label": "Arrange" }, [
    said,
    single,
    el("div", { class: "tray-line" }, [hint, selection.bar, more, done]),
  ]);

  // -- what it keeps itself in order by ----------------------------------------------------

  const ordering = el("select", { id: "arrange-by", class: "fact-picker", "data-focus-key": "arrange-by" }, [
    el("option", { value: "", text: "By hand" }),
    ...Object.entries(ORDERS).map(([value, text]) => el("option", { value, text })),
  ]);
  const orderSaid = el("p", { class: "muted", role: "status" });
  ordering.addEventListener("change", () => {
    const wanted = ordering.value || null;
    // After any move still on its way, which the new order would otherwise refuse.
    sending = keeping(
      sending.then(() =>
        attempt(ordering, "change the order", () => api(at, { method: "POST", body: JSON.stringify({ name: theme.name, arranged_by: wanted }) }), {
          then: () => reread(),
        }).then((done) => {
          if (!done) sayOrder();
        }),
      ),
    );
  });

  function sayOrder() {
    ordering.value = theme.arranged_by || "";
    orderSaid.textContent = theme.arranged_by
      ? `It keeps itself in this order${theme.holds_all ? ", and works you keep join it" : ""}.`
      : "This is the order of the show.";
    hint.textContent = theme.arranged_by ? "Choose a picture to take it out or make it the cover." : byHand;
    for (const control of [earlier, later, send]) control.hidden = Boolean(theme.arranged_by);
  }

  function settle() {
    for (const [id, tile] of tiles) tile.item.toggleAttribute("data-chosen", tile.box.checked && works.has(id));
    tray.toggleAttribute("data-chosen", chosen.length > 0);
    const id = one();
    single.hidden = !id;
    if (!id) return;
    const index = order.indexOf(id);
    const title = titleOf(id);
    name.textContent = `${title}, ${placed(index, order.length)}`;
    earlier.setAttribute("aria-label", `Move ${title} earlier`);
    later.setAttribute("aria-label", `Move ${title} later`);
    earlier.setAttribute("aria-disabled", index === 0 ? "true" : "false");
    later.setAttribute("aria-disabled", index === order.length - 1 ? "true" : "false");
    place.max = String(order.length);
    if (document.activeElement !== place) place.value = String(index + 1);
    coverAct.hidden = !hasPicture(works.get(id));
    coverAct.textContent = theme.cover_work_id === id ? "Let the first picture be the cover" : "Make it the cover";
  }

  // -- keys --------------------------------------------------------------------------------

  const across = () => getComputedStyle(list).gridTemplateColumns.split(" ").length;
  const under = (node) => {
    const item = node instanceof Element && node.closest(".table-tile");
    return item && list.contains(item) ? item.dataset.work : null;
  };
  list.addEventListener("focusin", (event) => {
    const id = under(event.target);
    if (id) stand(id);
  });
  list.addEventListener("keydown", (event) => {
    const id = under(event.target);
    if (!id || event.metaKey || event.ctrlKey || event.altKey) return;
    const index = order.indexOf(id);
    const last = order.length - 1;
    const to = { ArrowLeft: index - 1, ArrowRight: index + 1, ArrowUp: index - across(), ArrowDown: index + across(), Home: 0, End: last }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    if (to < 0 || to > last) return;
    if (event.shiftKey) move(id, to, tiles.get(id).face);
    else tiles.get(order[to]).box.focus({ preventScroll: true });
    document.activeElement.closest(".table-tile").scrollIntoView({ block: "nearest" });
  });

  // -- dragging ------------------------------------------------------------------------------

  list.addEventListener("dragstart", (event) => event.preventDefault());
  list.addEventListener("pointerdown", (event) => {
    const id = under(event.target);
    if (!id || event.button !== 0 || !event.isPrimary) return;
    if (theme.arranged_by || (event.pointerType !== "mouse" && !tiles.get(id).box.checked)) return;
    drag(id, event);
  });

  function drag(id, start) {
    const ended = new AbortController();
    const { signal } = ended;
    const { item, face } = tiles.get(id);
    let point = { x: start.clientX, y: start.clientY };
    let ghost = null;
    // Where letting go would put it: before the work at this place in the order.
    let gap = null;
    let marked = null;

    const unmark = () => {
      if (marked) delete marked.dataset.drop;
      marked = null;
    };
    const over = () => {
      ghost.style.transform = `translate(${point.x}px, ${point.y}px)`;
      const target = document.elementsFromPoint(point.x, point.y).map(under).find(Boolean);
      if (!target) return;
      const { left, width } = tiles.get(target).item.getBoundingClientRect();
      const after = point.x > left + width / 2;
      gap = order.indexOf(target) + (after ? 1 : 0);
      unmark();
      // Nothing is marked beside itself, where letting go leaves it.
      if (gap === order.indexOf(id) || gap === order.indexOf(id) + 1) return;
      marked = tiles.get(target).item;
      marked.dataset.drop = after ? "after" : "before";
    };
    const scroll = () => {
      if (signal.aborted) return;
      const foot = tray.getBoundingClientRect().top;
      const near = point.y < EDGE_PX ? point.y - EDGE_PX : point.y > foot - EDGE_PX ? point.y - foot + EDGE_PX : 0;
      if (near) {
        window.scrollBy(0, (Math.max(-EDGE_PX, Math.min(EDGE_PX, near)) / EDGE_PX) * FASTEST);
        over();
      }
      requestAnimationFrame(scroll);
    };
    const lift = () => {
      const image = item.querySelector("img");
      ghost = el("div", { class: "table-ghost", "aria-hidden": true }, [image ? image.cloneNode() : el("span", { text: titleOf(id) })]);
      document.body.append(ghost);
      item.dataset.dragging = "";
      scroll();
    };
    const finish = (dropped) => {
      ended.abort();
      if (!ghost) return;
      ghost.remove();
      delete item.dataset.dragging;
      unmark();
      // The press that ends a drag is not also a press on the picture under it.
      const swallow = (event) => {
        event.preventDefault();
        event.stopPropagation();
      };
      window.addEventListener("click", swallow, { capture: true });
      setTimeout(() => window.removeEventListener("click", swallow, { capture: true }), 0);
      if (!dropped || gap === null) return;
      const from = order.indexOf(id);
      move(id, gap > from ? gap - 1 : gap, face);
    };

    window.addEventListener(
      "pointermove",
      (event) => {
        if (event.pointerId !== start.pointerId) return;
        point = { x: event.clientX, y: event.clientY };
        if (!ghost && Math.hypot(point.x - start.clientX, point.y - start.clientY) < DRAGGED_PX) return;
        if (!ghost) lift();
        over();
      },
      { signal },
    );
    window.addEventListener("pointerup", (event) => event.pointerId === start.pointerId && finish(true), { signal });
    window.addEventListener("pointercancel", (event) => event.pointerId === start.pointerId && finish(false), { signal });
    window.addEventListener("hashchange", () => finish(false), { signal });
    window.addEventListener(
      "keydown",
      (event) => {
        if (event.key === "Escape") finish(false);
      },
      { signal },
    );
  }

  // -- adding ----------------------------------------------------------------------------------

  // Adding is done where the works are, with their pictures and what narrows them beside
  // them (the owner's ruling of 2026-10-29, `ia-proposal.md`).
  const add = link({ view: "collection", params: { add_to: theme.theme_id } }, { class: "action quiet", text: "Add works" });

  // Left by the browser's Back, which asks nothing of a field: what is in it is saved. On
  // `popstate`, which comes before the `hashchange` the next page is drawn on.
  window.addEventListener("popstate", () => fields.flush(), { once: true });

  adopt(detail);
  return {
    node: el("section", { class: "arrange" }, [
      heading,
      fields.node,
      el("div", { class: "arrange-line" }, [el("div", { class: "arrange-order" }, [el("label", { for: "arrange-by", text: "Order" }), ordering, orderSaid]), add]),
      list,
      none,
      tray,
    ]),
    /* Called once the node is on the page. */
    start: () => selection.start(),
  };
}
