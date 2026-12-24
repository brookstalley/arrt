/* The picture somebody has just made theirs, on a wall of theirs, with one press to hang it.
 *
 * A Keep ends here (`core/keeping.js`): the work matted as it would hang, on the wall that
 * suits it best, drawn as Walls draws that wall, with what hangs there now said beside it.
 * *Hang it* hangs it, and the same place then holds the press that puts back what was there
 * (`core/hung.js`).
 *
 * **It is made once, where the Keep was pressed, and asks nothing.** It never takes the
 * keyboard and covers nothing: it stands after the control on a label or in a list, and
 * under the whole row in a hang of pictures (`hangBeneath`), where a drawing of a wall has
 * room to be one. A second offer on a page takes the first one's place, unless somebody is
 * in the middle of it: keeping several pictures in a row is ordinary, and a stack of walls
 * would push the pictures away.
 *
 * Nothing is offered where nobody would see it: with no wall, or none a Player shows, or
 * none that takes a picture of this shape. The work is theirs all the same, and says so. */

import { hangBeneath } from "./hang.js";
import { wallsNow } from "./hanging.js";
import { hang, hungNow } from "./hangsheet.js";
import { hungPlace } from "./hung.js";
import { el, fill } from "./render.js";
import { hangsThere, hasScreen, openWallSheet, suiting, takesShape, warnings } from "./wallsheet.js";
import { hungAs } from "./wallpicture.js";

/* The offer standing on the page, and what takes it away. */
let standing = null;

const engaged = (node) => node.contains(document.activeElement) || node.matches(":hover");

/* The offer of one work, from its dossier (`GET /api/works/{id}`): `{ node, wall }`, or null
 * where there is no wall to offer. `changed(hung)` is told when it is hung, and with null
 * when that has been undone; `focusKey` is *Hang it*'s, on a page that is drawn again; and
 * `others` is false where the page has a way to the other walls of its own. `tell(hung)`
 * says here what such a way hung. */
export async function offerOf(detail, { changed = () => {}, focusKey = null, others = true } = {}) {
  const work = { ...detail.work, original: detail.original, mat_colors: detail.mat_colors };
  const walls = await wallsNow();
  const [best] = suiting(work, walls.filter((wall) => hasScreen(wall) && takesShape(work, wall)));
  if (!best) return null;
  const choice = { artwork_ids: [work.artwork_id], title: work.title };

  let wall = best;
  const drawing = el("div", { class: "offer-drawing" });
  const where = el("p", { class: "offer-where" });
  const now = el("p", { class: "offer-now" });
  const warned = el("p", { class: "offer-warned" });
  const draw = (on, there) => {
    wall = on;
    fill(drawing, hungAs(work, wall));
    where.textContent = `On ${wall.name}`;
    now.textContent = there;
    warned.textContent = warnings(work, wall) || "";
  };
  const onHung = (hung) => {
    draw(hung.wall, "");
    return place.tell(hung);
  };
  const hangIt = () => {
    const button = el("button", { class: "action", type: "button", text: "Hang it", "aria-label": `Hang ${work.title} on ${wall.name}`, "data-focus-key": focusKey });
    button.addEventListener("click", async () => {
      if (button.getAttribute("aria-busy") === "true") return;
      button.setAttribute("aria-busy", "true");
      await hang({ control: button, wall, choice, then: onHung });
      button.removeAttribute("aria-busy");
    });
    return button;
  };
  const elsewhere = () =>
    others && walls.length > 1
      ? el("button", {
          class: "action quiet",
          type: "button",
          text: "Another wall…",
          "aria-haspopup": "dialog",
          "aria-label": `Hang ${work.title} on another wall…`,
          onclick: () => openWallSheet({ choice, work, walls: walls.filter((other) => other.wall_id !== wall.wall_id), onHung }),
        })
      : null;
  const place = hungPlace({
    before: () => [hangIt(), elsewhere()].filter(Boolean),
    changed: async (hung) => {
      await changed(hung);
      if (hung) return;
      // Undone, the offer stands as it did, over what the wall now holds.
      const fresh = (await wallsNow()).find((one) => one.wall_id === wall.wall_id);
      if (fresh) draw(fresh, await thereNow(fresh));
    },
  });
  draw(best, await thereNow(best));
  const node = el("section", { class: "offer", "aria-label": `Hang ${work.title}` }, [
    drawing,
    el("div", { class: "offer-words" }, [where, now, warned, place.said, place.acts]),
  ]);
  return { node, wall: best, tell: onHung };
}

/* What hangs on the wall now, by name: the one picture where one was hung by itself, which
 * is how most offers taken before this one were. */
async function thereNow(wall) {
  if (!wall.theme || !wall.theme.hidden) return hangsThere(wall);
  const now = await hungNow(wall);
  if (!now) return hangsThere(wall);
  return `Hanging there now: ${now.title}.`;
}

/* Put the offer where the Keep was pressed: `beside` is its control. Answers the offer, or
 * null where nothing was offered. `others` is `offerOf`'s. */
export async function offerBeside(beside, detail, { others = true } = {}) {
  const offer = await offerOf(detail, { others });
  if (!offer || !beside.isConnected) return null;
  if (standing && standing.node.isConnected && !engaged(standing.node)) standing.away();
  const away = hangBeneath(beside, offer.node);
  if (!away) beside.after(offer.node);
  standing = { node: offer.node, away: away || (() => offer.node.remove()) };
  return offer;
}
