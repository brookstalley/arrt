/* Where a hang breaks its rows, and how a line of works is spaced: the arithmetic
 * of `core/hang.js`, over plain numbers.
 *
 * Apart from it, as `core/route.js` is from the router, because it touches no page:
 * `tests/unit/test_the_hang.py` runs it under node over shapes nobody would think
 * to put on a test's page. */

/* How far over the height asked for a filled row may stand. */
export const MOST = 1.35;

/* Break pictures into rows: `shapes` are widths over heights, `width` the wall's.
 * Answers `[{ from, to, height, full }]`, `to` past the end, `full` whether the row
 * fills the width.
 *
 * Each way of breaking them is scored by how far its rows stand from the height
 * asked for, as a paragraph is set by how loose its lines are, and the best is
 * taken: breaking at the first row that fits leaves the last picture alone under
 * a full wall. The last row is filled only where that keeps it near the height
 * asked for. */
export function rowsOf(shapes, width, { gap, height }) {
  const count = shapes.length;
  const cost = new Array(count + 1).fill(Infinity);
  const next = new Array(count);
  cost[count] = 0;
  for (let from = count - 1; from >= 0; from -= 1) {
    let sum = 0;
    for (let to = from + 1; to <= count; to += 1) {
      sum += shapes[to - 1];
      const stands = (width - gap * (to - from - 1)) / sum;
      if (stands <= 0) break;
      let here = null;
      if (stands <= height * MOST) here = { height: stands, full: true, cost: Math.log2(stands / height) ** 2 };
      else if (to === count) here = { height, full: false, cost: 0.3 * (1 - height / stands) ** 2 };
      if (here && here.cost + cost[to] < cost[from]) {
        cost[from] = here.cost + cost[to];
        next[from] = { from, to, height: here.height, full: here.full };
      }
      // Further pictures only make the row shorter still.
      if (here && stands < height / 2) break;
    }
    // A wall too narrow for even its gaps: one to a row, rather than none at all.
    if (!next[from]) {
      next[from] = { from, to: from + 1, height, full: false };
      cost[from] = cost[from + 1];
    }
  }
  const rows = [];
  for (let at = 0; at < count; at = rows.at(-1).to) rows.push(next[at]);
  return rows;
}

/* Hang pictures on centre lines: each has the same area, so none is made more
 * important than another by its shape. Answers one `{ width, height, drop, before,
 * after }` a picture: `drop` is the space over it that brings its middle to the
 * line, `before` and `after` what it keeps clear beside it. Where the pictures are
 * too few to fill the line they stand further apart, up to twice the gap, and the
 * rest of the wall is left at the end; the last on a line takes that up, which is
 * also what stops the next line's first from climbing into it. */
export function lineOf(shapes, width, { gap, each, tallest }) {
  const abreast = Math.max(1, Math.floor((width + gap) / (each + gap)));
  const lines = Math.ceil(shapes.length / abreast);
  const places = [];
  for (let line = 0; line < lines; line += 1) {
    // Shared out evenly, so five hang as three and two and never as four and one.
    const from = Math.round((line * shapes.length) / lines);
    const own = shapes.slice(from, Math.round(((line + 1) * shapes.length) / lines));
    const roots = own.map(Math.sqrt);
    const fills = (width - gap * (own.length - 1)) / roots.reduce((sum, root) => sum + root, 0);
    // One to a line on a phone is as wide as the phone, whatever its shape.
    const side = Math.min(fills, tallest * Math.min(...roots));
    const heights = roots.map((root) => side / root);
    const tall = Math.max(...heights);
    const spare = width - gap * (own.length - 1) - roots.reduce((sum, root) => sum + root * side, 0);
    const apart = own.length > 1 ? Math.min(gap, spare / (own.length - 1)) : 0;
    own.forEach((shape, at) =>
      places.push({
        width: side * roots[at],
        height: heights[at],
        drop: (tall - heights[at]) / 2,
        before: at ? apart : 0,
        after: at === own.length - 1 ? spare - apart * at : 0,
      }),
    );
  }
  return places;
}
