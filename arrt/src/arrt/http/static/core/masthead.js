/* The masthead: the product's name, the four rooms, the search, and the way to Manage.
 *
 * `information-architecture.md` § Direction gives the product two frames. **The
 * front of the house** is laid out for someone looking at art: this masthead,
 * each section's pages on a quiet second line under it, and nothing else round
 * the page. **Manage** is the machinery, laid out like the *arr apps: the same
 * masthead over the sidebar (`core/sidebar.js`), whose pages it opens.
 *
 * `data-frame` on the body says which is showing, and the stylesheet does the
 * rest (`styles/frame.css`), so no screen draws a frame or knows which it is in.
 *
 * Built once from the route table and lit on every navigation, as the sidebar is
 * and for its reason: the New arrivals count is painted into a link here after a
 * fetch, and a link rebuilt per navigation would drop it on every click. */

import { el, fill } from "./render.js";
import { ROOM_CHANGED, wearRoom } from "./room.js";
import { layout, navLink } from "./sections.js";

let sections = [];

/* Draw the four links, each section's line of pages, and Manage's address.
 * `pick(view)` is the router's `go`; `manage` the page Manage opens. */
export function paintMasthead(table, sectionList, { pick, manage }) {
  sections = layout(table, sectionList.filter((section) => section.front));
  fill(
    document.getElementById("front"),
    el(
      "ul",
      {},
      sections.map(({ section, opens }) =>
        el("li", {}, [navLink(opens, { "data-section": section.key }, [el("span", { class: "label", text: section.label })], pick)]),
      ),
    ),
  );
  fill(
    document.getElementById("section-lines"),
    ...sections
      .filter(({ listed }) => listed.length)
      .map(({ section, listed }) =>
        el("nav", { class: "section-line", "data-section": section.key, "aria-label": `${section.label} pages`, hidden: true }, [
          el(
            "ul",
            {},
            listed.map(({ view, label, badge }) =>
              el("li", {}, [
                navLink(
                  view,
                  {},
                  [
                    el("span", { class: "label", text: label }),
                    // The slot `core/awaiting.js` fills.
                    badge ? el("span", { class: "count-slot", "data-count-slot": badge }) : null,
                  ],
                  pick,
                ),
              ]),
            ),
          ),
        ]),
      ),
  );
  const link = document.getElementById("manage");
  link.href = `#${manage}`;
  link.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
    event.preventDefault();
    pick(manage);
  });
  watchForRooms();
}

/* Show the frame a page belongs in, and mark where in it the curator is.
 *
 * `page` is the listed page the screen belongs to, `front` which frame that is,
 * and `index` whether the screen is that page itself rather than something opened
 * from it. A section's pages are listed on its pages only: on a Work, the way
 * back is the breadcrumb, and a row of siblings would be a second answer to
 * where one is.
 *
 * **One link carries `aria-current="page"`, and it is the page's own.** The
 * section above it is marked `true`, "the current one of these", so a screen
 * reader is never told it is on two pages.
 *
 * Answers whether the frame changed. */
export function lightMasthead({ page, front, index }) {
  const frame = front ? "front" : "manage";
  const changed = document.body.dataset.frame !== frame;
  document.body.dataset.frame = frame;
  const header = document.querySelector("header.masthead");
  for (const node of header.querySelectorAll("[aria-current]")) node.removeAttribute("aria-current");
  for (const line of header.querySelectorAll(".section-line")) line.hidden = true;
  if (!front) {
    document.getElementById("manage").setAttribute("aria-current", "true");
    return changed;
  }
  const current = sections.find(({ opens, listed }) => opens === page || listed.some((entry) => entry.view === page));
  if (!current) return changed;
  const listed = current.listed.some((entry) => entry.view === page);
  header.querySelector(`#front a[data-section="${current.section.key}"]`).setAttribute("aria-current", index && !listed ? "page" : "true");
  if (!listed || !index) return changed;
  const line = header.querySelector(`.section-line[data-section="${current.section.key}"]`);
  line.hidden = false;
  line.querySelector(`a[data-view="${page}"]`).setAttribute("aria-current", "page");
  return changed;
}

/* The masthead stands in the room the page opens on.
 *
 * A page whose first element is a `.room` (`core/room.js`) begins with that
 * room, and the masthead over it takes its ground and its ink. Watched for
 * rather than asked of each screen, so a screen declares it by what it draws and
 * cannot forget to say so, or to take it back. The observer runs before the
 * browser paints, so the two are never seen in different colours. */
function watchForRooms() {
  const view = document.getElementById("view");
  const wear = () => {
    const first = view.firstElementChild;
    wearRoom(document.querySelector("header.masthead"), first && first.classList.contains("room") ? first : null);
  };
  new MutationObserver(wear).observe(view, { childList: true });
  view.addEventListener(ROOM_CHANGED, wear);
  wear();
}
