/* Where a part of a picture is drawn, and where the whole of it is: the arithmetic of
 * the band `core/part.js` draws, over plain numbers. `tests/unit/test_the_crop.py`
 * holds it for pictures and bands of every shape. */

/* A crop holding more than this much of the picture either way is no longer a part. */
const MOST = 0.62;

/* The part of a picture to fill `band` with, in the picture's own pixels:
 * `{ x, y, width, height }`.
 *
 * The server's region is a square and the band is not, so the crop is the band's
 * shape, as large in area as the region and centred on it: what was found there
 * stays in the middle of what is shown. It is let out as far as the band's own width
 * in the picture's pixels, so a modest scan is not blown up soft, though never past
 * `MOST`, and moved in from the picture's edges. */
export function cropFor(region, pixels, band) {
  const shape = band.width / band.height;
  const area = region.width * pixels.width * region.height * pixels.height;
  const most = Math.min(pixels.width * MOST, pixels.height * MOST * shape);
  const width = Math.min(Math.max(Math.sqrt(area * shape), band.width), most);
  const height = width / shape;
  const within = (centre, size, whole) => Math.min(Math.max(centre - size / 2, 0), whole - size);
  return {
    x: within((region.x + region.width / 2) * pixels.width, width, pixels.width),
    y: within((region.y + region.height / 2) * pixels.height, height, pixels.height),
    width,
    height,
  };
}

/* Where the whole picture stands in the space left for it, `{ x, y, width, height }`:
 * as large as fits, in the middle, and never larger than its own pixels. */
export function wholeIn(space, pixels) {
  const scale = Math.min(space.width / pixels.width, space.height / pixels.height, 1);
  const [width, height] = [pixels.width * scale, pixels.height * scale];
  return { x: space.x + (space.width - width) / 2, y: space.y + (space.height - height) / 2, width, height };
}
