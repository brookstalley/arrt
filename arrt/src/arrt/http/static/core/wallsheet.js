/* *Hang…*: the walls of the house, each drawn with the works on it, where pressing one
 * hangs them there.
 *
 * **Pressing a wall is the answer.** Each says before it is pressed what a question used to
 * ask: what hangs there now, how large the work would be on it, and where nobody would see
 * it. So nothing is asked after, and what was there is one press from being back
 * (`core/hung.js`). A theme's own page still asks (`core/hanging.js`): it changes several
 * walls in one act, takes down as well as puts up, and is where a theme of hundreds is hung.
 *
 * **In `core/` because the act is not one page's**: a work's page, Wander, Today and any
 * selection on a list hang through it (`hangOnAWall`), and an offer to hang a picture just
 * kept (`core/offer.js`) opens it for its other walls. */

import { readFirst } from "./acting.js";
import { api } from "./api.js";
import { counted } from "./counting.js";
import { openPanel } from "./editing.js";
import { shownByAPlayer, wallsNow, whoSees } from "./hanging.js";
import { hang, hungNow } from "./hangsheet.js";
import { el } from "./render.js";
import { covers, hungAs, tooSmallFor } from "./wallpicture.js";

/* A work as a wall is drawn with it: its picture's size and its mat colours beside it. */
export async function drawable(artworkId) {
  const { work, original, mat_colors } = await api(`/api/works/${encodeURIComponent(artworkId)}`);
  return { ...work, original, mat_colors };
}

/* What hangs on a wall now, as a sentence. The name comes last, since a theme's or a
 * work's can be any words at all. Works chosen by themselves hang under a made-up name that
 * means nothing to anybody, so one hung alone is called by its title, and several are
 * counted, as Walls counts them. */
export async function hangsThere(wall) {
  if (!wall.theme) return "Nothing hangs there now.";
  if (!wall.theme.hidden) return `Hanging there now: ${wall.theme.name}.`;
  const now = await hungNow(wall);
  if (!now) return "Something hangs there now, and what it is could not be read.";
  const { length } = now.artwork_ids;
  return `Hanging there now: ${length === 1 ? now.title : `a selection of ${counted(length, "work")}`}.`;
}

/* The walls of the house as they are now, each with what hangs on it in words (`there`), for
 * a page about to offer them. */
export async function wallsToHangOn() {
  const walls = await wallsNow();
  return Promise.all(walls.map(async (wall) => ({ ...wall, there: await hangsThere(wall) })));
}

/* Whether the wall takes a picture of this shape: false when it is outside the shapes the
 * wall was told to show, and nothing hung there would put it up. */
export function takesShape(work, wall) {
  const { width, height } = work.original || work.picture || {};
  if (!width || !height) return true;
  const across = width / height;
  const said = (shape) => {
    const [w, h] = String(shape).split(":").map(Number);
    return w > 0 && h > 0 ? w / h : null;
  };
  const tallest = wall.tallest ? said(wall.tallest) : null;
  const widest = wall.widest ? said(wall.widest) : null;
  // The bounds are the wall's, and a picture at one is inside it: a hair's room for the
  // rounding of the words they are said in.
  return !(tallest && across < tallest * 0.995) && !(widest && across > widest * 1.005);
}

/* What is worth saying of the work on that wall before it is hung, or null: said where the
 * drawing shows it, in the order they matter. */
export function warnings(work, wall) {
  if (!takesShape(work, wall)) return `It would not show there: ${wall.name} shows ${wall.shapes}.`;
  if (tooSmallFor(work, wall)) return "Small for this wall: it fills less than half of the space inside the mat.";
  return null;
}

/* Whether somebody in the room would see it: a Player shows the wall, and is set up. */
export const hasScreen = (wall) => shownByAPlayer(wall) && !wall.waiting_for;

/* The walls in the order they suit a picture: one with a screen before one without, one
 * that takes its shape before one that does not, then the one it would be largest on. */
export function suiting(work, walls) {
  const fit = (wall) => (hasScreen(wall) ? 4 : 0) + (takesShape(work, wall) ? 2 : 0) + covers(work, wall);
  return [...walls].sort((one, other) => fit(other) - fit(one));
}

/* The sheet. `choice` is what is hung (`hang`, `core/hangsheet.js`), `work` the one work
 * of it that is drawn, `walls` as `wallsToHangOn` gives them, `lead` a sentence over the
 * walls, and `onHung` `hang`'s `then`, called once the sheet has closed.
 *
 * **It opens on the wall**, not on *Cancel*: hanging is what the sheet was opened for, it
 * puts back with one press, and Escape leaves. A panel starts at *Close* (`openPanel`)
 * because most hold something harder to undo. */
export function openWallSheet({ choice, work, walls, lead = null, onHung }) {
  const many = Boolean(choice.artwork_ids && choice.artwork_ids.length > 1);
  let hanging = false;
  const press = async (control, wall) => {
    // One press at a time: a second would hang over the first, and the way back would then
    // lead to the wrong one.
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
  const one = (wall) => {
    const now = wall.there;
    // Of several, each has its own size and shape, and only one is drawn.
    const warned = many ? null : warnings(work, wall);
    const unseen = hasScreen(wall) ? null : whoSees([wall]);
    return el("li", {}, [
      el(
        "button",
        {
          class: "wall-choice",
          type: "button",
          "aria-label": [`Hang ${choice.title} on ${wall.name}.`, now, warned, unseen].filter(Boolean).join(" "),
          onclick: (event) => press(event.currentTarget, wall),
        },
        [
          work ? hungAs(work, wall) : null,
          el("span", { class: "wall-choice-name", text: wall.name }),
          el("span", { class: "wall-choice-now", text: now }),
          warned ? el("span", { class: "wall-choice-warned", text: warned }) : null,
          unseen ? el("span", { class: "wall-choice-now", text: unseen }) : null,
        ].filter(Boolean),
      ),
    ]);
  };
  const said = [
    lead,
    `Press a wall to hang ${many ? "them" : "it"} there. One more press puts back what was there.`,
    many && work ? `Each is drawn with the first of the ${counted(choice.artwork_ids.length, "work")}.` : null,
  ]
    .filter(Boolean)
    .join(" ");
  const sheet = openPanel({
    title: walls.length === 1 ? `Hang ${choice.title} on ${walls[0].name}` : `Hang ${choice.title}${walls.length ? " on…" : ""}`,
    lead: walls.length ? said : [lead, `There is no wall to hang ${many ? "them" : "it"} on yet.`].filter(Boolean).join(" "),
    body: walls.length ? [el("ul", { class: "wall-choices" }, (work ? suiting(work, walls) : walls).map(one))] : [],
    closeLabel: "Cancel",
  });
  sheet.dialog.classList.add("hang-sheet");
  const first = sheet.body.querySelector(".wall-choice");
  if (first) {
    // A key still held from the press that opened the sheet must not hang anything.
    sheet.body.addEventListener("keydown", (event) => {
      if (event.repeat && event.key === "Enter") event.preventDefault();
    });
    first.focus();
  }
  return sheet;
}

/* *Hang…* on a work or a selection: the walls and the work drawn on them are read when it
 * is pressed, never from an earlier paint, since what hangs on each is part of the answer.
 *
 * `artworkIds` are hung in the order given and `title` is what a sentence calls them.
 * `leftOut` is how many of the ticked cannot be shown, said first so the sheet never claims
 * more than the act will do. `then` is `hang`'s, handed what was hung and the way back.
 *
 * `wallId`: the wall the works were chosen for, when the selection was started from that
 * wall (`screens/walls.js`, *Choose works*). Then it is the one wall offered, as the server
 * has it at this moment; one no longer recorded is said, and the others are offered. */
export async function hangOnAWall({ control, artworkIds, title, leftOut = 0, then, wallId = null }) {
  const read = await readFirst(`hang ${title}`, control, `hang ${title}`, async () => {
    // Without its picture the walls are still walls, and can still be hung on.
    const drawn = drawable(artworkIds[0]).catch((failure) => console.warn(`The walls are shown bare: ${failure.message}`));
    const [walls, work] = await Promise.all([wallsToHangOn(), drawn]);
    return { walls, work };
  });
  if (!read) return;
  const chosenFor = wallId ? read.walls.find((wall) => wall.wall_id === wallId) : null;
  const said = [
    leftOut ? `Left out, as they cannot be shown (no picture yet, or archived): ${counted(leftOut, "work")}.` : null,
    // Said before any choice, so somebody who chose works for a wall is never handed
    // another without being told why.
    wallId && !chosenFor ? "The wall these were chosen for is no longer recorded." : null,
  ].filter(Boolean);
  openWallSheet({ choice: { artwork_ids: artworkIds, title }, work: read.work, walls: chosenFor ? [chosenFor] : read.walls, lead: said.join(" ") || null, onHung: then });
}
