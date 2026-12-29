/* Where the server gives out the picture of a work it holds: the two smaller copies, and
 * the whole of it.
 *
 * **One address, whichever picture the work holds**, which the server's own headers make
 * safe from one opening of the app to the next. Within one, a browser shows the picture it
 * already has at an address and asks nobody (measured in Chromium, 2026-12-29: a work gone back to its
 * earlier picture went on showing the other). So a work whose picture is replaced while
 * the app is open has a new address from then on, everywhere it is drawn
 * (`anotherPicture`). */

const replaced = new Map();

function at(artworkId, copy, asked = "") {
  const times = replaced.get(artworkId);
  const query = [asked, times ? `again=${times}` : ""].filter(Boolean).join("&");
  return `/api/works/${encodeURIComponent(artworkId)}/${copy}${query ? `?${query}` : ""}`;
}

/* The copy for a card, or the `large` one. */
export const thumbnailOf = (artworkId, { large = false } = {}) => at(artworkId, "thumbnail", large ? "size=large" : "");

/* The whole picture, which a browser fetches only to look closely. */
export const wholeOf = (artworkId) => at(artworkId, "picture");

/* This work holds another picture than it did. */
export function anotherPicture(artworkId) {
  replaced.set(artworkId, (replaced.get(artworkId) || 0) + 1);
}
