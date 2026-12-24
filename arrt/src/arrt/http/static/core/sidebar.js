/* The sidebar behind Manage: its sections, the pages beneath them, and the
 * drawer it becomes on a phone.
 *
 * `information-architecture.md` § Direction lays the machinery out like the *arr
 * apps, and this draws it: a list of sections, each a link to its first page,
 * with the current section's other pages listed beneath it the way Sonarr and
 * Radarr list theirs. The rooms a person looks at art in are the masthead's
 * (`core/masthead.js`), and the sidebar is not drawn on them.
 *
 * **Built once, from the route table, and lit on every navigation.** Built once
 * because the System link holds the status badge, which `core/status.js` paints
 * after a fetch; a sidebar rebuilt per navigation would drop the badge and
 * redraw it a moment later on every click. Built from the table because the
 * labels then have one source, and a static copy in `index.html` is a second
 * place for the sidebar to stop matching what it navigates to.
 *
 * Mechanism only, like `router.js`: this module knows no screen, is handed the
 * table and the sections by `app.js`, and is handed `go` by the router rather
 * than importing it, so the two do not import each other.
 */

import { el, fill } from "./render.js";
import { layout, navLink } from "./sections.js";
import { paintBudget } from "./spend.js";

let sections = [];

/* Draw the sidebar. `pick(view)` is the router's `go`, plus closing the drawer. */
export function paintSidebar(table, sectionList, pick) {
  const nav = document.getElementById("sidebar");
  sections = layout(table, sectionList);
  fill(nav,
    el(
      "ul",
      {},
      sections.map(({ section, opens, listed }) =>
        el("li", { class: "section", "data-section": section.key }, [
          navLink(
            opens,
            { class: "section-link" },
            [
              el("span", { class: "glyph", text: section.glyph, "aria-hidden": true }),
              el("span", { class: "label", text: section.label }),
              // The slot `core/status.js` fills. Marked here rather than found by
              // label, so renaming the section cannot silently orphan the badge.
              section.status ? el("span", { class: "status-slot", "data-status-slot": true }) : null,
              // A count `core/awaiting.js` fills, for the section whose queue needs the curator.
              section.badge ? el("span", { class: "count-slot", "data-count-slot": section.badge }) : null,
            ],
            pick,
          ),
          listed.length
            ? el(
                "ul",
                { class: "pages" },
                listed.map(({ view, label, badge }) =>
                  el("li", {}, [
                    navLink(
                      view,
                      {},
                      [
                        el("span", { class: "label", text: label }),
                        badge ? el("span", { class: "count-slot", "data-count-slot": badge }) : null,
                      ],
                      pick,
                    ),
                  ]),
                ),
              )
            : null,
        ]),
      ),
    ),
    // What is left of this month's budget, under the sections as Sonarr puts
    // its disk space: a standing fact, read on its own and never in the way.
    el("div", { class: "budget", id: "budget" }),
  );
}

/* Mark where the curator is.
 *
 * **One link carries `aria-current`, and it is the page's own.** On a listed
 * page the section's link is lit too, as open, and marking both would tell a
 * screen reader it is on two pages. So the listed page's link is marked when
 * there is one, and the section link only when the page is the section itself. The
 * current section is shown open through `data-open`, which is styling, not
 * state a reader needs announced. */
export function lightSidebar(page) {
  const nav = document.getElementById("sidebar");
  for (const node of nav.querySelectorAll("[aria-current]")) node.removeAttribute("aria-current");
  for (const node of nav.querySelectorAll("li.section")) node.removeAttribute("data-open");
  const current = sections.find(({ opens, listed }) => opens === page || listed.some((entry) => entry.view === page));
  if (!current) return;
  // Read only where it is shown, and again on a navigation once the last read is
  // a minute old, so a figure left on screen all afternoon does not stand for
  // this month's.
  paintBudget();
  const item = nav.querySelector(`li.section[data-section="${current.section.key}"]`);
  item.setAttribute("data-open", "");
  const listed = item.querySelector(`ul.pages a[data-view="${page}"]`);
  (listed || item.querySelector("a.section-link")).setAttribute("aria-current", "page");
}

/* The phone's drawer: a menu button that shows and hides the sidebar.
 *
 * Below 40rem the stylesheet hides the sidebar unless `data-open` is set on it,
 * and shows the menu button, which is hidden everywhere else. Escape closes it
 * and focus goes back to the button, because a drawer that closes with focus
 * inside it leaves a keyboard user standing on nothing.
 *
 * **A backdrop behind it closes it on a tap.** The open drawer covers the menu
 * button, and a phone has no Escape key, so without one the only way out was to
 * pick a page. */
export function installDrawer() {
  const nav = document.getElementById("sidebar");
  const button = document.querySelector("button.menu-button");
  const backdrop = el("div", { class: "drawer-backdrop", "aria-hidden": true });
  nav.after(backdrop);
  const set = (open) => {
    button.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      nav.setAttribute("data-open", "");
      backdrop.setAttribute("data-open", "");
    } else {
      nav.removeAttribute("data-open");
      backdrop.removeAttribute("data-open");
    }
  };
  backdrop.addEventListener("click", () => {
    set(false);
    button.focus();
  });
  button.addEventListener("click", () => {
    const opening = !nav.hasAttribute("data-open");
    set(opening);
    if (opening) {
      const first = nav.querySelector("[aria-current]") || nav.querySelector("a");
      if (first) first.focus();
    }
  });
  // The budget's line is a plain link (`core/spend.js`), so the router's pick
  // never sees it: following it closes the drawer here, as every other link in
  // it does. Not closed for a modifier click, which opens a new tab and leaves
  // this page where it is.
  nav.addEventListener("click", (event) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return;
    if (event.target.closest && event.target.closest(".budget a")) set(false);
  });
  nav.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !nav.hasAttribute("data-open")) return;
    set(false);
    button.focus();
  });
  return () => set(false);
}
