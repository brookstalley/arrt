/* What is known already of a work or a person whose page is about to open.
 *
 * A tile has a picture, a title, a maker and a year on it, and the page it opens may wait
 * seconds for Wikidata before it can say as much. So a link says what it was showing
 * (`known`, `core/router.js`), it is kept here by the id its page has, and the page opens
 * on it at once and fills in the rest.
 *
 * **In memory only, and never the last word**: the page still asks, and what it is told
 * stands over what a tile said. Nothing here outlives the client or reaches an address, so
 * a page opened from a bookmark finds nothing and says that it is waiting. */

/* The most that are kept: a long wander, and every way back along it. */
const MOST = 200;

const met = new Map();

/* Keep what is known of `id`, over what was known before. */
export function remember(id, what) {
  if (!id || !what) return;
  const before = met.get(id);
  met.delete(id);
  met.set(id, { ...before, ...what });
  if (met.size > MOST) met.delete(met.keys().next().value);
}

/* What is known of `id`, or null. */
export function recall(id) {
  return met.get(id) || null;
}

/* A work that is not held, as its page can open on it, from the tile it was pressed in:
 * `image` is the tile's own, when it has one. **Its shape is kept and its size is not.**
 * What the browser has measured is a small copy, and a picture is never drawn past the size
 * it is said to have. */
export function asShown(work, image = null, shape = null) {
  const seen = image && image.complete && image.naturalWidth ? image : null;
  return {
    ...work,
    shape: shape || (seen ? seen.naturalWidth / seen.naturalHeight : null),
    // The copy that is here already, to stand in the picture's place until the large one is.
    under: seen ? seen.currentSrc : null,
  };
}
