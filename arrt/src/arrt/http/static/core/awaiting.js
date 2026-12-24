/* How many works wait for a verdict, beside *New arrivals*, and how many are
 * wanted, beside *Wanted*.
 *
 * *New arrivals* is the one queue that needs the curator (`ia-proposal.md` § The
 * map), so its link in Collection's line carries the count: a quiet figure, not
 * a badge, because what waits is something to look at and not a fault. A number
 * alone carries no meaning to a screen reader, so the link's accessible name
 * says what is counted.
 *
 * Read again after every navigation and after every verdict, the two moments the
 * count can change from here. */

import { api } from "./api.js";
import { counted, number } from "./counting.js";
import { el, fill } from "./render.js";

export async function paintAwaiting() {
  const slots = document.querySelectorAll("[data-count-slot='awaiting']");
  if (!slots.length) return;
  let waiting = 0;
  try {
    waiting = (await api("/api/runs?awaiting=true")).awaiting_works || 0;
  } catch (failure) {
    // A count that could not be read shows nothing rather than a wrong number;
    // New arrivals itself reports the failure when the curator opens it. Said in
    // the console, so "could not count" is not silently "nothing waits".
    console.warn(`The New arrivals count could not be read: ${failure.message}`);
    waiting = 0;
  }
  for (const slot of slots) {
    const link = slot.closest("a");
    const label = link.querySelector(".label") || link.firstChild;
    const name = label ? label.textContent : "";
    fill(slot, waiting ? el("span", { class: "arrivals-count", text: number(waiting) }) : null);
    if (waiting) link.setAttribute("aria-label", `${name}: ${counted(waiting, "work")} waiting`);
    else link.removeAttribute("aria-label");
  }
}

/* How many works are wanted, on the Wanted section's link.
 *
 * The section is always shown, as in every *arr app (`ia-proposal.md` § Rulings
 * 2026-10-07, ruling 5), and counted only when something is wanted: a zero says
 * nothing a curator acts on. */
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
