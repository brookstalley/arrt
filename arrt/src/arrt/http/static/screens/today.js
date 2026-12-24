/* Today — what the product opens on.
 *
 * The newest work in the library in its own room, and the others that came lately,
 * hung. What to look at today is not chosen yet: nothing here says it is, and the
 * page says what it does show. */

import { api } from "../core/api.js";
import { hang } from "../core/hang.js";
import { label } from "../core/label.js";
import { look } from "../core/looking.js";
import { picture } from "../core/picture.js";
import { el, emptyState, render } from "../core/render.js";
import { room } from "../core/room.js";
import { link } from "../core/router.js";

/* How many of the newest it shows, the one in the room among them. */
const SHOWN = 13;

export async function viewToday(generation) {
  const { works } = await api(`/api/works?sort=newest&limit=${SHOWN}`);
  // A work with no picture is no way to open a page about pictures.
  const pictured = works.filter((work) => work.image && work.image.available);
  if (!pictured.length) {
    render(
      generation,
      el("h1", { text: "Today" }),
      emptyState("There is no picture to show yet.", "The newest works in your library are shown here.", [
        link({ view: "topics" }, { class: "action", text: "Find something by topic" }),
        link({ view: "ask" }, { class: "action quiet", text: "Ask for something" }),
      ]),
    );
    return;
  }
  const [first, ...rest] = pictured;
  const closely = el("button", { type: "button", class: "action", text: "Look closely", onclick: () => look(pictured, 0, { title: "Newest in your library" }) });
  render(
    generation,
    room(
      first.mat,
      [
        el("h1", { class: "visually-hidden", text: "Today" }),
        picture(first, { eager: true }),
        label(first, {
          kicker: "The newest in your library",
          acts: [closely, link({ view: "work", id: first.artwork_id }, { class: "action quiet", text: "More about it" })],
        }),
      ],
      { class: "room-work" },
    ),
    rest.length
      ? el("section", { class: "passage" }, [
          el("header", { class: "passage-head" }, [el("h2", { text: "Also new" })]),
          hang(rest, { name: "Also new" }),
        ])
      : null,
  );
}
