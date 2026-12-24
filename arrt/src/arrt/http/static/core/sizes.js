/* How big a work really is, and where that puts it on one long wall: the arithmetic
 * of `core/scale.js`, in centimetres, over plain works.
 *
 * Apart from it because it touches no page, as `core/rows.js` is from the hang:
 * `tests/unit/test_the_sizes.py` runs it under node over works nobody would think to
 * put on a test's page. */

/* The height of the line works are hung on, middle to middle: a standing person's
 * eye, and what galleries hang to. */
export const CENTRE = 150;

/* A work so tall that its middle on the line would put its foot in the floor is
 * raised until this much wall shows under it. */
export const SKIRTING = 15;

/* The least and the most wall drawn. A collection of small pictures is still seen on
 * a wall a person could stand at, and one enormous work does not shrink the rest to
 * stamps: it runs on up out of sight. */
const LOW = 320;
const HIGH = 480;
const ABOVE = 25;

/* How far a picture's shape may be from the size recorded, as a ratio, and still be a
 * picture of just the work. A frame, a mount or a wall behind it takes it further. */
const SAME = 1.12;

/* Under this height a thing that stands is stood on a plinth, its middle on the line. */
const KNEE = 90;

const near = (a, b) => Math.abs(Math.log(a / b)) <= Math.log(SAME);

/* What sculptors and potters make things of, and the words for something made to hang
 * flat. A work stands on the floor only where its medium has one of the first and none
 * of the second: "Oil on copper" is a painting, and so is anything in doubt. */
const SOLID =
  /\b(bronze|marble|plaster|terra ?cotta|stoneware|earthenware|porcelain|ceramics?|limestone|sandstone|alabaster|granite|soapstone|steel|brass|iron|wood|clay|stone|ivory|jade|basalt)\b/i;
const FLAT =
  /\b(oils?|tempera|acrylics?|encaustic|gouache|water ?colou?rs?|inks?|pastels?|charcoal|crayon|pencil|graphite|chalk|paint\w*|print\w*|\w*prints?|wood ?blocks?|woodcuts?|wood engraving|engraving|etching|litho\w*|serigraph\w*|drypoint|aquatint|mezzotint|photo\w*|gelatin|albumen|negative|paper|canvas\w*|panels?|\w*board|silk|linen|cotton|wool|tapestry|textile|enamel|mosaic|fresco|reliefs?|frieze|tiles?|window|glass|collage|parchment|vellum|leaf|scroll|screen)\b/i;

export function stands(medium) {
  return Boolean(medium) && SOLID.test(medium) && !FLAT.test(medium);
}

/* How wide and tall to draw a work and how far off the floor, in centimetres:
 * `{ width, height, foot, plinth }`, or null where nobody has said how big it is.
 * `shape` is its picture's width over its height, null without one.
 *
 * **A picture is never drawn larger than the work.** Where its shape is the shape of
 * the size recorded it is given exactly that size. Where it is not, there is something
 * round the work in it, and it is fitted inside the size; a thing that stands keeps
 * its height, because what is round it is the air on either side. */
export function realSize({ height_cm: tall, width_cm: wide, medium }, shape = null) {
  let height = tall > 0 ? tall : null;
  let width = wide > 0 ? wide : null;
  if (!height && !width) return null;
  const solid = stands(medium);
  if (!height || !width) {
    if (!shape) return null;
    if (height) width = height * shape;
    else height = width / shape;
  } else if (shape && !near(shape, width / height)) {
    if (near(shape, height / width)) [width, height] = [height, width];
    else if (solid) width = height * shape;
    else if (shape > width / height) height = width / shape;
    else width = height * shape;
  }
  if (solid) {
    const plinth = height < KNEE ? Math.max(0, CENTRE - height / 2) : 0;
    return { width, height, foot: plinth, plinth };
  }
  return { width, height, foot: Math.max(SKIRTING, CENTRE - height / 2), plinth: 0 };
}

/* How much wall to draw above the floor, for works standing this high. */
export function wallFor(sizes) {
  const tallest = sizes.reduce((most, { foot, height }) => Math.max(most, foot + height), 0);
  return Math.min(HIGH, Math.max(LOW, tallest + ABOVE));
}

/* The golden ratio's fraction: its multiples never bunch, however many are taken. */
const APART = 0.618033988749895;

/* The order to hang works in so that big and small stand side by side all along the
 * wall: `sizes` in, places in `sizes` out. The smallest is first and the biggest
 * beside it; after them small and big go on taking turns, and each half is walked in
 * steps, so no stretch of wall is all giants. The same works always hang the same way. */
export function mixed(sizes) {
  const ranked = sizes.map((_, at) => at).sort((a, b) => sizes[a].width * sizes[a].height - sizes[b].width * sizes[b].height || a - b);
  const half = Math.ceil(ranked.length / 2);
  const stepped = (ranks) =>
    ranks
      .map((rank, at) => ({ rank, turn: (at * APART) % 1 }))
      .sort((a, b) => a.turn - b.turn)
      .map(({ rank }) => rank);
  const small = stepped(ranked.slice(0, half));
  const big = stepped(ranked.slice(half).reverse());
  return small.flatMap((rank, at) => (at < big.length ? [rank, big[at]] : [rank]));
}

/* Where each work starts along the wall and how much of it is its own, given the
 * least a work's words need and the gap between two: `{ starts, slots, end }`, in the
 * unit `widths` are in. */
export function alongTheWall(widths, { from, least, gap }) {
  const starts = [];
  const slots = widths.map((width) => Math.max(width, least));
  let at = from;
  for (const slot of slots) {
    starts.push(at);
    at += slot + gap;
  }
  return { starts, slots, end: at };
}

/* Which works a stretch of wall has any of: `[from, to)`, by halving, since there may
 * be thousands and this is asked as it scrolls. */
export function between({ starts, slots }, left, right) {
  const first = (test) => {
    let low = 0;
    let high = starts.length;
    while (low < high) {
      const middle = (low + high) >> 1;
      if (test(middle)) high = middle;
      else low = middle + 1;
    }
    return low;
  };
  return [first((at) => starts[at] + slots[at] >= left), first((at) => starts[at] > right)];
}
