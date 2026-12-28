/* How many works are wanted, on the Wanted section's link.
 *
 * The section is always shown, as in every *arr app (`ia-proposal.md` § Rulings
 * 2026-10-07, ruling 5), and counted only when something is wanted: a zero says
 * nothing a curator acts on. A number alone carries no meaning to a screen reader, so
 * the link's accessible name says what is counted.
 *
 * Read again after every navigation and after every act that can change it from here.
 *
 * **It is the only count in the navigation.** *New arrivals* has none: what waits there
 * is art to look at, which may wait for ever, and a number beside it asks to be brought
 * to nothing. */

import { api } from "./api.js";
import { counted } from "./counting.js";
import { el, fill } from "./render.js";

export async function paintWanted() {
  const slots = document.querySelectorAll("[data-count-slot='wanted']");
  if (!slots.length) return;
  let wanted = 0;
  try {
    wanted = (await api("/api/wanted")).works.length;
  } catch (failure) {
    // No count rather than a zero: "nothing is wanted" is not known. Wanted
    // itself reports the failure.
    console.warn(`The Wanted count could not be read: ${failure.message}`);
    return;
  }
  for (const slot of slots) {
    const link = slot.closest("a");
    fill(slot, wanted ? el("span", { class: "awaiting-count", text: String(wanted) }) : null);
    if (wanted) link.setAttribute("aria-label", `Wanted: ${counted(wanted, "work")} wanted`);
    else link.removeAttribute("aria-label");
  }
}
