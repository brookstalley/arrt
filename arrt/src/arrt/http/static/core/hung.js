/* What is said once something hangs on a wall, and the one press that undoes it.
 *
 * Hanging is one press where the page shows what will change (`core/hangsheet.js`,
 * `core/wallsheet.js`, `core/offer.js`), so what stands in a question's place is here: what
 * was done and when the room will show it, in one set of words wherever it was pressed, and
 * the way back (`wayBack`), which hangs what was there again, or takes down what was hung
 * where nothing was.
 *
 * `hung` is what `hang` (`core/hangsheet.js`) hands on: `{ wall, choice, build, before,
 * bare }`, the wall as it was read just before. */

import { attempt } from "./acting.js";
import { api } from "./api.js";
import { number } from "./counting.js";
import { clockTime } from "./dates.js";
import { hang } from "./hangsheet.js";
import { shownByAPlayer, whoSees } from "./hanging.js";
import { el, fill } from "./render.js";

const capital = (words) => words.charAt(0).toUpperCase() + words.slice(1);

/* When a wall dark by its hours lights again, in the household's time zone, which
 * the hours are set in. Read from the server's reading of the published feed
 * (`dark_by_schedule_until`), not worked out here from the hours, so it says what
 * the wall's Player was told. */
export function litAgain(wall) {
  return clockTime(wall.dark_by_schedule_until, wall.dark_hours ? wall.dark_hours.time_zone : null);
}

/* What was hung, and what becomes of it: `{ sentence, changes }`, `changes` being
 * whether the wall is about to show it. Works that cannot be shown are said, with why in
 * the server's own words, since a wall that quietly puts up four of a theme's
 * twelve is how a curator comes to think the rest are lost. `live` is the scene over the
 * walls, where the caller knows of one. */
export function hungSaid({ wall, choice, build }, { live = null } = {}) {
  const count = choice.artwork_ids ? choice.artwork_ids.length : null;
  const parts = [`${capital(choice.title)} ${count > 1 ? "are" : "is"} hung on ${wall.name}.`];
  const stuck = build.exclusions.length;
  if (count && stuck) {
    // Works chosen by themselves were each somebody's choice, so each reason is said.
    const why = [...new Set(build.exclusions.map((exclusion) => exclusion.detail))].join(" ");
    parts.push(count === 1 ? `It cannot be shown yet: ${why}` : `${stuck} of the ${number(count)} cannot be shown yet: ${why}`);
  } else if (stuck || !build.entries.length) parts.push(build.summary);
  if (!build.entries.length) return { sentence: parts.join(" "), changes: false };
  const scene = live && live.walls.find((entry) => entry.wall_id === wall.wall_id && !entry.cannot_show);
  if (!shownByAPlayer(wall) || wall.waiting_for) parts.push(whoSees([wall]));
  else if (wall.dark_by_schedule_until) parts.push(`The wall lights again at ${litAgain(wall)}.`);
  else if (scene) parts.push("The wall shows it when the scene ends.");
  else return { sentence: [...parts, "The wall changes when its Player next reports, usually within a minute."].join(" "), changes: true };
  return { sentence: parts.join(" "), changes: false };
}

/* The one press that undoes a hang, or null where there is nothing to undo: the same thing
 * was hung again, or which works were there could not be read. `then` is `hang`'s after
 * what was there hangs again; `taken` is told once the wall holds nothing again. */
export function wayBack({ wall, choice, before, bare }, { then, taken }) {
  if (before) {
    return el("button", {
      class: "action quiet",
      type: "button",
      text: `Put ${before.title} back`,
      "aria-label": `Put ${before.title} back on ${wall.name}`,
      onclick: (event) => hang({ control: event.currentTarget, wall, choice: before, then }),
    });
  }
  if (!bare) return null;
  const act = `take ${choice.title} down from ${wall.name}`;
  return el("button", {
    class: "action quiet",
    type: "button",
    text: "Take it down",
    "aria-label": capital(act),
    onclick: (event) =>
      attempt(event.currentTarget, act, () => api(`/api/walls/${encodeURIComponent(wall.wall_id)}/theme`, { method: "DELETE" }), { then: () => taken() }),
  });
}

/* What taking a hang down leaves: the wall's screen goes on showing its last picture until
 * something else is hung, which somebody told only "taken down" would take for a fault. */
export function takenSaid(wall) {
  return `Nothing hangs on ${wall.name} now. Its screen goes on showing what it shows until something is hung there.`;
}

/* A theme somebody has put in an order, hung on a wall that plays shuffled: that it does
 * not follow the order, and *Play in order*, which sets the wall. Null for a theme nobody
 * has arranged, whose order is only the one its works joined in, and for a wall that plays
 * in order. Whether a wall shuffles is the wall's setting and stays as it is until pressed. */
export function orderNote({ wall, choice, build }) {
  if (!choice.theme_id || !build.arranged || !build.shuffle || build.entries.length < 2) return null;
  const said = el("p", { class: "hung-order-said", role: "status", text: `You put ${choice.title} in an order, and ${wall.name} plays it shuffled.` });
  const note = el("div", { class: "hung-order" }, [
    said,
    el("button", {
      class: "action quiet",
      type: "button",
      text: "Play in order",
      "aria-label": `Play in order on ${wall.name}`,
      onclick: (event) => {
        const button = event.currentTarget;
        return attempt(
          button,
          `play in order on ${wall.name}`,
          () => api(`/api/walls/${encodeURIComponent(wall.wall_id)}/playback`, { method: "PUT", body: JSON.stringify({ shuffle: false }) }),
          {
            then: () => {
              // Not taken away: the keyboard is on it.
              button.setAttribute("aria-disabled", "true");
              button.textContent = "Playing in order";
              said.textContent = `${wall.name} plays what hangs on it in order now. Its Edit… on Walls changes that back.`;
            },
          },
        );
      },
    }),
  ]);
  return note;
}

/* What was hung, said where it was hung from, with the way back beside it: for a page that
 * is not the wall's own. Two nodes for the page to place, each always there: `said`, a live
 * region, and `acts`. `tell(hung)` fills them; `changed(hung)` is told after every change,
 * null once nothing of it hangs, to bring what the page says of the work up to date; and
 * `before()` answers the acts that stand there until something is hung, and again once it
 * has been undone. */
export function hungPlace({ changed = () => {}, before = () => [] } = {}) {
  const said = el("p", { class: "hung-said", role: "status" });
  const acts = el("div", { class: "hung-acts" });
  // The way back stands where the act stood, so a press made twice, or a key held down,
  // is one press: the second would undo the first.
  const once = (event) => {
    if (event.detail > 1) event.stopPropagation();
  };
  const held = (event) => {
    if (event.repeat && event.key === "Enter") event.preventDefault();
  };
  acts.addEventListener("click", once, { capture: true });
  acts.addEventListener("keydown", held, { capture: true });
  const say = (sentence, ...nodes) => {
    const within = acts.contains(document.activeElement);
    fill(acts, ...nodes);
    acts.hidden = !nodes.some(Boolean);
    said.textContent = "";
    // A task later, as a live region must be filled to be heard
    // (`accessibility-spec.md` § Announcement and semantics).
    setTimeout(() => (said.textContent = sentence), 0);
    // The button pressed is the one that has gone: the keyboard stays where it was.
    if (within) {
      const next = acts.querySelector("button");
      if (next) next.focus({ preventScroll: true });
      else {
        said.tabIndex = -1;
        said.focus({ preventScroll: true });
      }
    }
  };
  // Tell the page, and then see that what was said is in the window: it can come up under a
  // phone's bar in the place of a press near its foot. After the page has caught up, since
  // that moves it, and only as far as shows it.
  const caughtUp = async (hung) => {
    await changed(hung);
    // The sentence is written a task later (`say`).
    await new Promise((done) => setTimeout(done, 0));
    const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    (acts.hidden ? said : acts).scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
  };
  const tell = (hung) => {
    say(
      hungSaid(hung).sentence,
      wayBack(hung, {
        then: async (back) => {
          say(hungSaid(back).sentence, ...before());
          await caughtUp(null);
        },
        taken: async () => {
          say(takenSaid(hung.wall), ...before());
          await caughtUp(null);
        },
      }),
      orderNote(hung),
    );
    return caughtUp(hung);
  };
  const standing = before();
  fill(acts, ...standing);
  acts.hidden = !standing.length;
  return { said, acts, tell };
}
