/* The sections of the product, and the pages in each, read from the route table.
 *
 * Shared by the two things that draw them: the masthead's links and each front
 * section's line of pages (`core/masthead.js`), and the sidebar behind Manage
 * (`core/sidebar.js`). One reading of the table, so the two cannot disagree
 * about which page a section opens on. */

import { el } from "./render.js";

/* The page each section's own link opens, and which pages it lists.
 *
 * A section's link opens its first page in table order. A page whose label is
 * the section's own label *is* that link and is not listed again: Walls under
 * Walls, the Settings index under Settings. Every other page is listed, which is
 * why Works, Artists, Themes and New arrivals are Collection's, and Status sits
 * under System as it does in Sonarr. */
export function layout(table, sections) {
  const pages = Object.entries(table).filter(([, entry]) => entry.page);
  return sections.map((section) => {
    const own = pages.filter(([, entry]) => entry.section === section.key);
    if (!own.length) throw new Error(`The ${section.label} section has no page in the route table.`);
    return {
      section,
      opens: own[0][0],
      listed: own
        .filter(([, entry]) => entry.page !== section.label)
        .map(([view, entry]) => ({ view, label: entry.page, badge: entry.badge })),
    };
  });
}

/* A link that navigates through the router rather than only through the address.
 *
 * A real `href`, so a page opens in a new tab or is copied like any other link.
 * The click still goes through `pick` (the router's `go`), because following a
 * link to the address already showing fires no `hashchange`, and clicking the
 * page you are on must still return it to its unfiltered state. */
export function navLink(view, attrs, children, pick) {
  return el(
    "a",
    {
      href: `#${view}`,
      "data-view": view,
      ...attrs,
      onclick: (event) => {
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey || event.button !== 0) return;
        event.preventDefault();
        pick(view);
      },
    },
    children,
  );
}
