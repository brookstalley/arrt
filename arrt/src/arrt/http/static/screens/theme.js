/* Themes — a few pictures made into a show, with a name and a reason.
 *
 * `#theme` is every theme, each a poster: its cover on its own mat, its title set
 * large. `#theme/<id>` is one, and opens as the way in to an exhibition does: the
 * cover's room, the title, the words on the wall, and then the works in the order they
 * hang. *Walk through* goes round it full screen, *Hang on…* puts it on a wall, and
 * *Arrange* (`#theme/<id>?arrange=…`, `core/arranging.js`) is where it is made.
 *
 * **The collection itself is not a show anybody made.** *All works*, the theme an
 * install begins with, is presented as what it is: plainly, on the page's own paper,
 * its works unnumbered, and with no invitation to write about it. It is known by that
 * name, which is all that marks it, so giving it another makes a show of it.
 *
 * **The theme's own answer is all the show waits for.** Where it hangs and which theme
 * is the default come from the listing, filled in when they arrive, and the walls are
 * asked for when somebody hangs it; neither being slow or refused holds up a picture.
 * *Arrange* does wait for the listing, whose themes its works can be added to, and goes
 * on without them when it fails. */

import { attempt, readFirst, reportElsewhere } from "../core/acting.js";
import { api } from "../core/api.js";
import { allKept, arrange, coverOf, groupsOf, hasPicture, ORDERS } from "../core/arranging.js";
import { chooser } from "../core/choosing.js";
import { confirmAct } from "../core/confirm.js";
import { counted, listed, number } from "../core/counting.js";
import { openPanel } from "../core/editing.js";
import { hang, hangMore } from "../core/hang.js";
import { hangOnWalls } from "../core/hanging.js";
import { hungSaid, orderNote } from "../core/hung.js";
import { look } from "../core/looking.js";
import { picture } from "../core/picture.js";
import { wallLinks } from "../core/places.js";
import { el, emptyState, fill, render } from "../core/render.js";
import { room, setRoom } from "../core/room.js";
import { backRow, go, link, notFound, refresh, setTitle } from "../core/router.js";
import { state } from "../core/state.js";
import { actionMenu } from "../core/toolbar.js";
import { hungAs, tooSmallFor } from "../core/wallpicture.js";
import { wallsToHangOn } from "../core/wallsheet.js";

/* What an install calls the theme every kept work joins (`persistence/migrations.py`,
 * `DEFAULT_THEME_NAME`): `tests/unit/test_the_whole_collection.py` holds the two alike. */
const WHOLE_COLLECTION = "All works";
const isWhole = (theme) => theme.name.toLowerCase() === WHOLE_COLLECTION.toLowerCase();

/* How many of a long show's works are hung at a time, and how near their end comes, in
 * pixels, before the next are. */
const AT_ONCE = 60;
const NEAR_PX = 1200;

/* How tall the rows of a show stand, in rem: larger than a list's, since these were
 * chosen to be looked at. */
const TALL = 22;

/* What a theme is called until its maker calls it something. */
const UNNAMED = "Untitled";

const pathOf = (themeId) => `/api/themes/${encodeURIComponent(themeId)}`;

export async function viewTheme(themeId, generation) {
  if (themeId) await oneTheme(themeId, generation);
  else await themeIndex(generation);
}

/* A title at the size it can bear: a short one very large, a long one smaller, and none
 * so large that its longest word is broken (`styles/theme.css`). */
function sized(node, title) {
  const longest = Math.max(...title.split(/\s+/).map((word) => [...word].length), 1);
  node.style.setProperty("--longest", String(longest));
  node.dataset.length = title.length <= 16 ? "short" : title.length <= 34 ? "medium" : title.length <= 70 ? "long" : "longest";
  return node;
}

/* Whether a work joins it by being kept. */
const joinedBy = (theme) => theme.is_default || theme.holds_all;

/* Said on both pages, because it is about where kept works go rather than about either. */
function noDefaultNote(placements) {
  // One that holds the whole collection takes in what is kept too.
  if (!placements.length || placements.some(({ theme }) => joinedBy(theme))) return null;
  return el("p", {
    class: "muted no-default",
    text: "No theme is the default, so works you keep join no theme. Make one the default to have them land there.",
  });
}

/* -- every theme ---------------------------------------------------------------- */

async function themeIndex(generation) {
  const { themes: placements } = await api("/api/themes");
  const shows = placements.filter(({ theme }) => !isWhole(theme));
  const whole = placements.filter(({ theme }) => isWhole(theme));
  const opener = el("button", { class: "action quiet", type: "button", text: "New theme…", "aria-haspopup": "dialog", onclick: () => newTheme(placements) });

  render(
    generation,
    el("header", { class: "page-head" }, [el("h1", { text: "Themes" }), indexFacts(placements), opener]),
    shows.length
      ? el("ul", { class: "posters" }, shows.map((placement) => poster(placement, generation)))
      : emptyState(
          "No themes yet.",
          "A theme is a few pictures and a reason to see them together. Begin with the pictures, or with a name.",
        ),
    ...whole.map(wholeCollection),
    noDefaultNote(placements),
  );
}

/* How many there are and which is the default. That none is, the note under them says. */
function indexFacts(placements) {
  const chosen = placements.find(({ theme }) => theme.is_default);
  const facts = [counted(placements.length, "theme"), chosen ? `${chosen.theme.name} is the default` : null];
  return el("p", { class: "page-facts", text: facts.filter(Boolean).join(" · ") });
}

/* What a poster and the collection's own line both say under a title: how many works,
 * whether kept works join it, and where it hangs, each wall a link. */
function lineOf({ theme, hanging_on: walls, work_count: count, picture_ids: pictured }) {
  return [
    count ? counted(count, "work") : "Nothing in it yet",
    count && !pictured.length ? " · no pictures yet" : null,
    joinedBy(theme) ? " · Works you keep join it" : null,
    ...(walls.length ? [" · Hanging on ", ...wallLinks(walls)] : []),
  ];
}

/* One theme as its poster. The title is its link and its one Tab stop, and the whole
 * poster is under it for a pointer.
 *
 * The listing names the cover and not its colour, so the poster stands on a plain ground
 * until the work itself has been read, and keeps it if that never comes. */
function poster(placement, generation) {
  const { theme, picture_ids: pictured } = placement;
  const coverId = theme.cover_work_id || pictured[0] || null;
  const face = el("div", { class: "poster-picture", "aria-hidden": true }, [
    coverId ? picture({ artwork_id: coverId, title: theme.name, image: { available: true } }, { alt: "", sizes: "(max-width: 52rem) 90vw, 24rem" }) : null,
  ]);
  const node = el("li", { class: "poster", "data-theme": theme.theme_id }, [
    el("h2", { class: "poster-title" }, [sized(link({ view: "theme", id: theme.theme_id }, { text: theme.name }), theme.name)]),
    face,
    el("p", { class: "poster-line" }, lineOf(placement)),
  ]);
  setRoom(node, null);
  if (coverId) {
    api(`/api/works/${encodeURIComponent(coverId)}`).then(
      ({ work }) => generation === state.nav && setRoom(node, work.mat),
      // Its colour is all that is lost, and the poster already stands without it.
      () => {},
    );
  }
  return node;
}

/* The whole collection, under the shows and unlike them: a line, and a few of its works. */
function wholeCollection(placement) {
  const { theme, picture_ids: pictured } = placement;
  return el("section", { class: "whole-collection", "data-theme": theme.theme_id }, [
    el("div", {}, [
      el("h2", {}, [link({ view: "theme", id: theme.theme_id }, { text: theme.name })]),
      el("p", { class: "muted" }, lineOf(placement)),
    ]),
    pictured.length
      ? el("div", { class: "whole-pictures", "aria-hidden": true }, pictured.map((id) => picture({ artwork_id: id, title: "", image: { available: true } }, { alt: "", sizes: "8rem" })))
      : null,
  ]);
}

/* *New theme…*: a name and some pictures, either first and either alone. Pictures with no
 * name are kept under one that can be written over, and the new theme opens on it. */
function newTheme(placements) {
  const taken = new Set(placements.map(({ theme }) => theme.name));
  const name = el("input", { type: "text", id: "new-theme-name", autocomplete: "off" });
  const create = el("button", { class: "action", type: "button", text: "Create", onclick: () => make() });
  const choosing = chooser({
    onChange: (chosen) => (create.textContent = chosen.length ? `Create with ${counted(chosen.length, "work")}` : "Create"),
  });
  const panel = openPanel({
    title: "New theme",
    closeLabel: "Cancel",
    body: [el("div", { class: "field" }, [el("label", { for: "new-theme-name", text: "Name" }), name]), choosing.node],
    actions: [create],
  });
  panel.dialog.classList.add("choosing-dialog");
  name.focus();

  function unnamed() {
    for (let at = 1; ; at += 1) {
      const next = at === 1 ? UNNAMED : `${UNNAMED} ${at}`;
      if (!taken.has(next)) return next;
    }
  }

  async function make() {
    const chosen = choosing.chosen();
    const given = name.value.trim();
    const wanted = given || (chosen.length ? unnamed() : "");
    let made = null;
    const done = await attempt(create, wanted ? `create ${wanted}` : "create the theme", async () => {
      made = await api("/api/themes", { method: "POST", body: JSON.stringify({ name: wanted }) });
    });
    if (!done) return;
    // The theme is there whatever becomes of this, so it is opened, and a failure said
    // where the page it opens on will not clear it.
    if (chosen.length) {
      await attempt(null, `add ${counted(chosen.length, "work")} to ${wanted}`, () => api(`${pathOf(made.theme_id)}/works/bulk`, { method: "POST", body: JSON.stringify({ artwork_ids: chosen }) }), {
        elsewhere: reportElsewhere,
      });
    }
    panel.close();
    go("theme", made.theme_id, given ? {} : { arrange: "title" });
  }
}

/* -- one theme ---------------------------------------------------------------------- */

async function oneTheme(themeId, generation) {
  await allKept();
  const listing = api("/api/themes").then(
    ({ themes }) => themes,
    () => null,
  );
  let detail;
  try {
    detail = await api(pathOf(themeId));
  } catch (failure) {
    if (failure.status !== 404 && failure.status !== 400) throw failure;
    detail = null;
  }
  // The address outlives the theme, and a selection hanging on a wall is not one
  // anybody can open.
  if (!detail || detail.theme.hidden) {
    render(generation, ...notFound(null, "Nothing here has this address. It was most likely deleted."));
    return;
  }
  setTitle(generation, detail.theme.name);
  if (state.params.arrange) {
    const placements = (await listing) || [];
    const arranging = arrange({
      theme: detail.theme,
      detail,
      themes: placements.map(({ theme }) => ({ theme_id: theme.theme_id, name: theme.name })),
      generation,
      leave: addressed(themeId, null),
    });
    render(generation, backRow(), arranging.node);
    if (generation === state.nav) arranging.start();
    return;
  }
  showTheme(detail, listing, generation);
}

/* This theme's address with the arranging on (what to begin with: `order`, `title` or
 * `words`) or off, and whatever page it was opened from kept. */
function addressed(themeId, arranging) {
  const { arrange: _, ...rest } = state.params;
  return { view: "theme", id: themeId, params: arranging === null ? rest : { ...rest, arrange: arranging } };
}

function showTheme(detail, listing, generation) {
  const { theme, works } = detail;
  const whole = isWhole(theme);
  const groups = groupsOf(detail.arrangement);
  const cover = coverOf(theme, works);
  const pictured = works.filter(hasPicture);
  const where = el("span");
  const note = el("div");
  const facts = el("p", { class: "show-facts page-facts theme-facts" }, [
    works.length ? counted(works.length, "work") : "Nothing in it yet",
    theme.arranged_by ? ` · In order ${ORDERS[theme.arranged_by].toLowerCase()}` : null,
    joinedBy(theme) ? " · Works you keep join it" : null,
    where,
  ]);

  const hanging = el("button", { class: "action quiet", type: "button", text: "Hang on…", "aria-describedby": "show-title", "aria-haspopup": "dialog", onclick: () => hangSomewhere(hanging, theme) });
  const walk = el("button", { class: "action", type: "button", text: "Walk through", "aria-describedby": "show-title", onclick: () => through() });
  const add = link({ view: "collection", params: { add_to: theme.theme_id } }, { class: "action", text: "Add works", "aria-describedby": "show-title" });
  const through = (index = null) => walkThrough({ theme, works, pictured, cover: cover || {}, whole, trigger: walk, hanging, index });
  const menu = el("span", { class: "show-more-acts" }, [moreActs(theme, [])]);
  const acts = el("div", { class: "show-acts" }, [
    pictured.length ? walk : works.length ? null : add,
    hanging,
    link(addressed(theme.theme_id, "order"), { class: "action quiet", text: "Arrange", "aria-describedby": "show-title", "data-focus-key": "arrange" }),
    menu,
  ]);
  const told = el("div", { class: "show-hung" }, [el("p", { class: "hung-said", role: "status" })]);
  const title = sized(el("h1", { id: "show-title", class: "show-title", text: theme.name }), theme.name);
  const words = theme.description
    ? el("p", { class: "theme-description show-words", text: theme.description })
    : whole
      ? null
      : link(addressed(theme.theme_id, "words"), { class: "show-invitation", text: "Write a few words for the wall", "data-focus-key": "arrange-words" });

  let entrance;
  if (whole) {
    entrance = [backRow(), el("header", { class: "whole-head" }, [title, words, facts, acts, told])];
  } else {
    const hung = cover && picture(cover, { eager: true, sizes: "(max-width: 52rem) 90vw, 45vw" });
    if (hung) {
      // The picture is the way in too, to a pointer; the button beside it says so.
      hung.classList.add("picture-opens");
      hung.addEventListener("click", () => through());
    }
    entrance = [
      room(
        cover && cover.mat,
        [
          backRow(),
          el("div", { class: hung ? "show-entrance" : "show-entrance show-bare" }, [
            el("div", { class: "show-name" }, [title]),
            hung ? el("div", { class: "show-cover" }, [hung]) : null,
            el("div", { class: "show-said" }, [words, acts, told, facts]),
          ]),
        ],
        { class: "show" },
      ),
    ];
  }
  render(
    generation,
    ...entrance,
    works.length
      ? el("section", { class: whole ? "show-works show-whole" : "show-works" }, [
          el("h2", { class: "visually-hidden", text: whole ? "Works" : "Works, in order" }),
          ...inPages(works, generation, { height: TALL, numbered: !whole, name: whole ? "Works" : "Works in order", why: (work) => remark(work, detail.too_small_for || {}, groups.get(work.artwork_id)) }),
        ])
      : null,
    note,
  );

  listing.then((placements) => {
    if (!placements || generation !== state.nav) return;
    const here = placements.find((entry) => entry.theme.theme_id === theme.theme_id);
    const walls = here ? here.hanging_on : [];
    if (walls.length) {
      fill(where, " · Hanging on ", ...wallLinks(walls));
      // Not from under somebody who has opened it already.
      if (!menu.contains(document.activeElement)) fill(menu, moreActs(theme, walls));
    }
    fill(note, noDefaultNote(placements));
  });
}

/* What is worth knowing about a work before it hangs, where there is something: the group
 * it stands in, and what keeps it off a wall or small on one. */
function remark(work, tooSmall, group = null) {
  const small = tooSmall[work.artwork_id] || [];
  const doubt = work.status === "archived" ? "Archived, so no wall shows it" : small.length ? `Too small for ${listed(small)}` : null;
  return [group, doubt].filter(Boolean).join(" · ") || null;
}

/* A show's works as a hang, a page at a time: the rest as its end nears, or by *Show
 * more*, which a keyboard and a screen reader can reach. As many as were up when the
 * page was left are up when Back returns to it, so it can be returned to the same place. */
function inPages(works, generation, options) {
  const remembered = Number((window.history.state && window.history.state.loaded) || 0);
  let up = Math.min(works.length, Math.max(AT_ONCE, remembered));
  const wall = hang(works.slice(0, up), options);
  if (up === works.length) return [wall];

  const count = el("p", { class: "muted", "aria-live": "polite" });
  const foot = el("div", { class: "show-more-row" }, [count, el("button", { class: "action quiet", type: "button", text: "Show more", onclick: () => more() })]);
  const say = () => (count.textContent = `${number(up)} of ${number(works.length)} shown`);
  const watcher = new IntersectionObserver(
    (entries) => {
      if (generation !== state.nav) watcher.disconnect();
      else if (entries.some((entry) => entry.isIntersecting)) more();
    },
    { rootMargin: `0px 0px ${NEAR_PX}px 0px` },
  );
  const more = () => {
    const from = up;
    up = Math.min(works.length, up + AT_ONCE);
    hangMore(wall, works.slice(from, up));
    window.history.replaceState({ ...(window.history.state || {}), loaded: up }, "");
    say();
    // Watched afresh, since a foot that stays in sight has nothing more to report.
    watcher.disconnect();
    if (up < works.length) watcher.observe(foot);
    else foot.remove();
  };
  say();
  watcher.observe(foot);
  return [wall, foot];
}

/* -- walking through ------------------------------------------------------------------ */

/* The show, full screen: its title card, each work with its label, and a card to end on.
 * The collection has neither card, being nobody's show. */
function walkThrough({ theme, works, pictured, cover, whole, trigger, hanging, index }) {
  if (whole) return look(pictured, index ?? 0, { title: theme.name, trigger });
  const left = works.length - pictured.length;
  const act = (text, onclick, quiet = true) => el("button", { type: "button", class: quiet ? "action quiet" : "action", text, onclick });
  const card = (children) => el("div", { class: "room show-card" }, children);
  const title = () => sized(el("h2", { class: "show-title", text: theme.name }), theme.name);
  return look(pictured, index, {
    title: theme.name,
    trigger,
    opening: {
      mat: cover.mat,
      name: theme.name,
      draw: ({ next }) =>
        card([title(), theme.description ? el("p", { class: "show-words", text: theme.description }) : null, el("div", { class: "show-acts" }, [act("Begin", next, false)]), el("p", { class: "show-facts", text: counted(pictured.length, "work") })]),
    },
    closing: {
      mat: cover.mat,
      name: `That was ${theme.name}`,
      draw: ({ close }) =>
        card([
          title(),
          el("p", { class: "show-words", text: seen(pictured.length, left) }),
          el("div", { class: "show-acts" }, [
            act(
              "Hang on…",
              () => {
                close();
                hangSomewhere(hanging, theme);
              },
              false,
            ),
            act("Walk through again", () => walkThrough({ theme, works, pictured, cover, whole, trigger, hanging, index: null })),
            act("Back to the theme", close),
          ]),
        ]),
    },
  });
}

function seen(many, left) {
  if (!left) return many === 1 ? "You have seen the one work in it." : `You have seen all ${number(many)} works.`;
  return `You have seen ${number(many)} of its ${counted(many + left, "work")}. ${left === 1 ? "The other has" : `The other ${number(left)} have`} no picture to show.`;
}

/* -- hanging, and the acts behind ⋯ ------------------------------------------------------- */

/* *Hang on…*: with one wall, and the theme not on it, the question is asked at once;
 * otherwise the walls are offered, ticked where it hangs. Both read as it is pressed, so
 * the answer is the house as it is now and not as it was when the page was drawn. */
async function hangSomewhere(control, theme) {
  const read = await readFirst(`hang ${theme.theme_id}`, control, `hang ${theme.name}`, () => Promise.all([wallsToHangOn(), api("/api/themes"), api(pathOf(theme.theme_id))]));
  if (!read) return;
  const [walls, listing, { works }] = read;
  const pictured = works.filter(hasPicture);
  const shown = coverOf(theme, works);
  const against = (wall) => {
    const small = pictured.filter((work) => tooSmallFor(work, wall)).length;
    if (!small) return null;
    const many = small === pictured.length ? (small === 1 ? "Its one work is" : `All ${number(small)} of its works are`) : `${number(small)} of its works ${small === 1 ? "is" : "are"}`;
    return `${many} small there: less than half of the space inside the mat.`;
  };
  const here = listing.themes.find((entry) => entry.theme.theme_id === theme.theme_id);
  const hung = new Set((here ? here.hanging_on : []).map((wall) => wall.wall_id));
  const { nav } = state;
  const change = (hangOn, takeDownFrom) =>
    hangOnWalls({
      control,
      themeId: theme.theme_id,
      themeName: theme.name,
      hangOn,
      takeDownFrom,
      against,
      then: async (done, now) => {
        await refresh();
        if (nav === state.nav) tellHung(now);
      },
    });
  if (walls.length === 1 && !hung.size) {
    await change(walls, []);
    return;
  }
  const boxes = walls.map((wall) => {
    const id = `hang-on-${wall.wall_id}`;
    const box = el("input", { type: "checkbox", id, checked: hung.has(wall.wall_id) });
    // What a tick would change, and what is against it: heard with the box, read under it.
    const words = [hung.has(wall.wall_id) ? null : wall.there, against(wall)].filter(Boolean).join(" ");
    const said = words ? el("p", { class: "wall-tick-said", id: `${id}-said`, text: words }) : null;
    if (said) box.setAttribute("aria-describedby", said.id);
    const drawing = shown ? hungAs(shown, wall) : null;
    // The picture is a larger place to press, to a pointer; the box is the control.
    if (drawing) drawing.addEventListener("click", () => box.click());
    const row = el("li", { class: "wall-tick" }, [drawing, el("div", { class: "check-row" }, [box, el("label", { for: id, text: wall.name })]), said]);
    return { wall, box, row };
  });
  const panel = openPanel({
    title: `Hang ${theme.name}`,
    lead: walls.length ? "Tick the walls it should hang on. A wall left unticked has it taken down." : null,
    closeLabel: "Cancel",
    body: walls.length
      ? [el("fieldset", { class: "hang-walls" }, [el("legend", { class: "visually-hidden", text: "Walls" }), el("ul", { class: "wall-choices" }, boxes.map(({ row }) => row))])]
      : [el("p", { class: "muted", text: "There are no walls, so nothing can be hung. A wall is added on Walls." })],
    actions: walls.length
      ? [
          el("button", {
            class: "action",
            type: "button",
            text: "Hang",
            onclick: async () => {
              const changed = boxes.filter(({ wall, box }) => box.checked !== hung.has(wall.wall_id));
              panel.close();
              if (!changed.length) return;
              await change(
                changed.filter(({ box }) => box.checked).map(({ wall }) => wall),
                changed.filter(({ box }) => !box.checked).map(({ wall }) => wall),
              );
            },
          }),
        ]
      : [],
  });
  panel.dialog.classList.add("hang-sheet");
}

/* What was hung and when each wall shows it, under the acts it was hung with; and, of a
 * theme somebody has put in an order, which of those walls will not follow it. */
function tellHung(hung) {
  const place = document.querySelector("#view .show-hung");
  if (!place || !hung.length) return;
  const said = place.querySelector(".hung-said");
  place.append(...hung.map(orderNote).filter(Boolean));
  setTimeout(() => (said.textContent = hung.map((each) => hungSaid(each).sentence).join(" ")), 0);
}

/* The rarer acts. *Make this the default* is not offered on the default, whose mark
 * moves only by making another one it. */
function moreActs(theme, walls) {
  return actionMenu({
    label: `More acts on ${theme.name}`,
    items: [
      theme.is_default
        ? null
        : {
            label: "Make this the default",
            act: (control) => attempt(control, `make ${theme.name} the default`, () => api(`${pathOf(theme.theme_id)}/default`, { method: "POST" }), { then: () => refresh() }),
          },
      walls.length
        ? {
            label: `Take down from ${listed(walls.map((wall) => wall.name))}…`,
            act: (control) => takeDown(control, theme, walls),
          }
        : null,
      { label: "Delete…", act: (control) => remove(control, theme) },
    ].filter(Boolean),
  });
}

/* The walls as they are now, since who sees a wall change is said of them. */
async function takeDown(control, theme, from) {
  const hung = new Set(from.map((wall) => wall.wall_id));
  const read = await readFirst(`take down ${theme.theme_id}`, control, `take ${theme.name} down`, () => api("/api/walls"));
  if (!read) return;
  const walls = read.walls.filter((wall) => hung.has(wall.wall_id));
  await hangOnWalls({ control, themeId: theme.theme_id, themeName: theme.name, hangOn: [], takeDownFrom: walls, then: () => refresh() });
}

/* Deleting a theme, the one act here with no way back, so it is asked. A theme is a
 * grouping and its works outlive it, which the question says: somebody who believes the
 * pictures go too would hesitate over nothing, and one who does not know the grouping is
 * gone for good would not hesitate at all. How many it holds is read as it is asked.
 *
 * A theme hanging anywhere is refused, in the server's words and beside ⋯; nothing here
 * guesses at the refusal, which another tab could have made wrong a moment ago. */
async function remove(control, theme) {
  const act = `delete ${theme.name}`;
  const read = await readFirst(act, control, act, () => api(pathOf(theme.theme_id)));
  if (!read) return;
  const held = read.works.length;
  const confirmed = await confirmAct({
    title: `Delete ${theme.name}?`,
    consequence: held
      ? `The ${number(held)} ${held === 1 ? "work it holds stays" : "works it holds stay"} in your collection. Only the grouping goes, and it cannot be brought back.`
      : "It holds no works. The grouping cannot be brought back.",
    confirmLabel: "Delete",
  });
  if (!confirmed) return;
  await attempt(control, act, () => api(pathOf(theme.theme_id), { method: "DELETE" }), { then: () => go("theme") });
}
