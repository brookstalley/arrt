/* *Hang something else*: a sheet of pictures over a wall, where pressing one hangs it.
 *
 * **Pressing is the whole act**, as it is on the sheet of walls that a work opens
 * (`core/wallsheet.js`). They opened that wall's own sheet and pressed a picture, so a
 * second question would ask what they have just answered; what stands in its
 * place is a way back, offered beside what was done (`core/hung.js`). Only a theme's own
 * page asks first (`core/hanging.js`), which changes several walls at once.
 *
 * **The way back is read before the hang, not after.** A theme can always be
 * hung again by its name. Works chosen for a wall cannot: the server keeps such a
 * selection only while a wall hangs it, so which works they were is asked for
 * first, and hanging them again is how they are put back. */

import { attempt } from "./acting.js";
import { api } from "./api.js";
import { noPicture } from "./badges.js";
import { counted } from "./counting.js";
import { openPanel } from "./editing.js";
import { putUp, wallsNow } from "./hanging.js";
import { factsOf } from "./label.js";
import { el, fill } from "./render.js";
import { link } from "./router.js";
import { framedFor, smallPicture, tooSmallFor } from "./wallpicture.js";

/* How many works the sheet opens with, and how many a search shows. */
const LATEST = 12;
const FOUND = 24;

/* How long typing must pause before the collection is searched. */
const PAUSE_MS = 250;

/* A thing that can hang on a wall: `{ theme_id, title }` for a theme, or
 * `{ artwork_ids, title }` for works chosen by themselves. `title` is what a
 * sentence calls it. */
const themeChoice = (theme) => ({ theme_id: theme.theme_id, title: theme.name });
export const worksChoice = (works) => ({
  artwork_ids: works.map((work) => work.artwork_id),
  title: works.length === 1 ? factsOf(works[0]).title : `the ${counted(works.length, "work")}`,
});

/* What hangs on the wall now, as a choice that would hang it again; null when
 * nothing does, or when the works of a selection could not be read. */
export async function hungNow(wall) {
  if (!wall.theme) return null;
  if (!wall.theme.hidden) return themeChoice(wall.theme);
  try {
    const { works } = await api(`/api/themes/${encodeURIComponent(wall.theme.theme_id)}`);
    return works.length ? worksChoice(works) : null;
  } catch {
    return null;
  }
}

/* Hang `choice` on `wall`, having pressed `control`. The wall is read again as it is
 * pressed, since a sheet or an offer can stand open while somebody else hangs something.
 * `then` is handed `{ wall, choice, build, before, bare }`: the wall as it was read, what
 * the server built (its manifest), what was there before to put back, and whether that was
 * nothing at all. */
export function hang({ control, wall: shown, choice, then }) {
  let wall = shown;
  let before = null;
  return attempt(
    control,
    `hang ${choice.title} on ${shown.name}`,
    async () => {
      wall = (await wallsNow()).find((each) => each.wall_id === shown.wall_id);
      if (!wall) throw new Error("it is no longer recorded; reload the page");
      const was = await hungNow(wall);
      const again = was && was.theme_id && was.theme_id === choice.theme_id;
      const build = choice.theme_id
        ? await putUp(choice.theme_id, wall)
        : await api(`/api/walls/${encodeURIComponent(wall.wall_id)}/selection`, { method: "POST", body: JSON.stringify({ artwork_ids: choice.artwork_ids }) });
      before = again ? null : was;
      return build;
    },
    { then: (build) => then({ wall, choice, build, before, bare: !wall.theme }) },
  );
}

/* The sheet for one wall. `themes` are the themes as the index lists them;
 * `onHung` is `hang`'s `then`, called once the sheet has closed. */
export function openHangSheet({ wall, themes, onHung }) {
  let hanging = false;
  const press = async (control, choice) => {
    // One press at a time: a second would be hung over the first, and the way
    // back would then lead to the wrong one.
    if (hanging) return;
    hanging = true;
    await hang({
      control,
      wall,
      choice,
      then: (hung) => {
        sheet.close();
        return onHung(hung);
      },
    });
    hanging = false;
  };
  const sheet = openPanel({
    title: `Hang on ${wall.name}`,
    closeLabel: "Cancel",
    body: [themesPart(wall, themes, press), worksPart(wall, press)],
  });
  sheet.dialog.classList.add("hang-sheet");
  return sheet;
}

/* One picture to press: what it is called, a line under it, and what is against it. */
function choiceButton({ wall, title, note, now = false, warned = null, shown, onPress }) {
  return el("li", {}, [
    el("button", { class: "hang-choice", type: "button", "aria-label": `Hang ${title} on ${wall.name}${[note, warned].filter(Boolean).map((words) => `, ${words}`).join("")}`, onclick: (event) => onPress(event.currentTarget) }, [
      shown,
      el("span", { class: "hang-choice-title", text: title }),
      note ? el("span", { class: `hang-choice-note${now ? " hang-choice-now" : ""}`, text: note }) : null,
      warned ? el("span", { class: "hang-choice-note hang-choice-warned", text: warned }) : null,
    ]),
  ]);
}

/* The themes, each by its cover. The one hanging is among them and can be
 * pressed: hanging it again is how a wall catches up with a change to a work it
 * shows (`information-architecture.md` § Flow 6). */
function themesPart(wall, themes, press) {
  const cover = (placement) => {
    const id = placement.theme.cover_work_id || placement.picture_ids[0];
    return el("span", { class: "hang-choice-cover" }, [
      id ? smallPicture(id, { loading: "lazy" }) : noPicture(),
    ]);
  };
  return el("section", { class: "hang-themes" }, [
    el("h3", { text: "A theme" }),
    themes.length
      ? el(
          "ul",
          { class: "hang-choices" },
          themes.map((placement) => {
            const now = Boolean(wall.theme && wall.theme.theme_id === placement.theme.theme_id);
            return choiceButton({
              wall,
              title: placement.theme.name,
              note: now ? "hanging now" : placement.work_count ? counted(placement.work_count, "work") : "no works yet",
              now,
              shown: cover(placement),
              onPress: (control) => press(control, themeChoice(placement.theme)),
            });
          }),
        )
      : el("p", { class: "muted" }, [el("span", { text: "No theme has been created yet. " }), link({ view: "theme" }, { text: "Create a theme" })]),
  ]);
}

/* One work by itself: the latest to arrive, then whatever is searched for. Only
 * works with a picture, since a wall can show no other. Each is drawn in the wall's own
 * frame, so one that would be small there is seen to be, and says so. */
function worksPart(wall, press) {
  const inputId = `hang-find-${wall.wall_id}`;
  const query = el("input", { id: inputId, type: "search", placeholder: "Title or artist", autocomplete: "off" });
  const found = el("ul", { class: "hang-choices hang-works", "aria-label": "Works" });
  const said = el("p", { class: "muted hang-found", role: "status" });
  let asked = 0;
  let pause = null;

  async function look() {
    clearTimeout(pause);
    asked += 1;
    const mine = asked;
    const words = query.value.trim();
    let page;
    try {
      page = await api(`/api/works?status=accepted&limit=${words ? FOUND : LATEST}${words ? `&q=${encodeURIComponent(words)}` : "&sort=newest"}`);
    } catch (failure) {
      if (mine === asked) said.textContent = `The collection could not be searched: ${failure.message}`;
      return;
    }
    // An answer to words since typed over is not the answer to these.
    if (mine !== asked) return;
    const works = page.works.filter((work) => work.image && work.image.available);
    fill(
      found,
      ...works.map((work) => {
        const { title, artist } = factsOf(work);
        return choiceButton({
          wall,
          title,
          note: artist,
          warned: tooSmallFor(work, wall) ? "small for this wall" : null,
          shown: el("span", { class: "hang-choice-work" }, [framedFor(work, wall, { alt: "", loading: "lazy" })]),
          onPress: (control) => press(control, worksChoice([work])),
        });
      }),
    );
    if (!words) said.textContent = works.length ? "" : "No work in your collection has a picture yet.";
    else if (!works.length) said.textContent = `Nothing with a picture matches “${words}”.`;
    else said.textContent = page.total > page.works.length ? `The first ${counted(works.length, "work")} that match. Add a word to find fewer.` : `${counted(works.length, "work")} found.`;
  }

  query.addEventListener("input", () => {
    clearTimeout(pause);
    pause = setTimeout(look, PAUSE_MS);
  });
  query.addEventListener("keydown", (event) => {
    if (event.key !== "Enter") return;
    event.preventDefault();
    look();
  });
  look();
  return el("section", { class: "hang-one" }, [
    el("h3", { text: "Or a single work" }),
    el("div", { class: "field" }, [el("label", { for: inputId, text: "Search your collection" }), query]),
    said,
    found,
  ]);
}
