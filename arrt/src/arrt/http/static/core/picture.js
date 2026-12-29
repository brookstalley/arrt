/* A work's picture, at its own shape, sized before it arrives.
 *
 * `picture(work)` answers a `.picture` frame: the image in the copy that suits
 * the width it is drawn at, a name for it, and an honest line in its place when
 * there is none or no copy of it will load (`holdsTo`). **The frame has the picture's shape before
 * the picture is here** (`--shape`, from the size the server says it is), so
 * nothing on the page moves when it lands; one whose size nobody has said takes
 * its shape as it loads, unless a page that drew it already has seen it (`work.shape`,
 * `core/met.js`).
 *
 * `copiesOf(work)` is where each copy of a work's picture is, for this and for the
 * viewer (`core/looking.js`): the library's own, the one Commons holds of a work the
 * library does not, or the ones a caller names itself (`work.copies`, in the same
 * shape), as a scan nobody has decided on is neither (`core/reproductions.js`).
 *
 * `standsForIt(work)` is whether a work Wikidata lists has a picture to put up alone, for
 * its topic or its artist or as a way in. */

import { thumbnailOf, wholeOf } from "./addresses.js";
import { noPicture } from "./badges.js";
import { calledOf } from "./label.js";
import { el, fill } from "./render.js";

/* The longest edge of the library's two smaller copies, in pixels (`thumbnails.py`),
 * and of the largest, which a browser fetches only to look closely. */
const SMALL = 480;
const LARGE = 1536;
const FULL = 7680;

/* The widths Commons draws a picture at; it answers any other with the next one
 * up, so asking for these and no others is what keeps two screens sharing one
 * download. */
const COMMONS = [330, 500, 960, 1280];
const COMMONS_FULL = 3840;

/* A picture's size in pixels as the server says it, or null. */
function pixelsOf(work) {
  const size = work.picture || { width: work.image_width, height: work.image_height };
  return size.width > 0 && size.height > 0 ? { width: size.width, height: size.height } : null;
}

/* Width over height, or null where nobody has said. */
export function shapeOf(work) {
  const pixels = pixelsOf(work);
  return pixels ? pixels.width / pixels.height : work.shape || null;
}

/* Where each copy of a work's picture is: `{ large, full, srcset, src, pixels }`,
 * or null when there is no picture. `pixels` is the size of the full copy, null
 * where nobody has said. */
export function copiesOf(work) {
  if (work.copies) return work.copies;
  const pixels = pixelsOf(work);
  if (typeof work.image === "string") {
    const at = (width) => `${work.image}?width=${width}`;
    return {
      src: at(COMMONS[1]),
      srcset: COMMONS.map((width) => `${at(width)} ${width}w`).join(", "),
      large: at(COMMONS.at(-1)),
      full: at(COMMONS_FULL),
      pixels: pixels && within(pixels, COMMONS_FULL, pixels.width),
    };
  }
  if (!work.artwork_id || !work.image || !work.image.available) return null;
  const small = thumbnailOf(work.artwork_id);
  const large = thumbnailOf(work.artwork_id, { large: true });
  return {
    src: small,
    // A copy is so many pixels on its longer edge, and `srcset` counts across: a
    // picture whose shape nobody has said is counted as if it were a wide one.
    srcset: `${small} ${pixels ? within(pixels, SMALL).width : SMALL}w, ${large} ${pixels ? within(pixels, LARGE).width : LARGE}w`,
    large,
    full: wholeOf(work.artwork_id),
    pixels: pixels && within(pixels, FULL),
  };
}

/* Whether Wikidata's picture of a work may stand by itself for the topic or the artist it is
 * one of. **Only one that was looked into and has nothing against it** (`image_doubted`
 * false): one that may be of something else, or that nobody could look into yet (null), is
 * drawn in its own place in a list and nowhere larger. */
export const standsForIt = (work) => Boolean(work.image) && work.image_doubted === false;

/* A picture's size once it is made to fit a longest edge; never enlarged. */
export function within(pixels, longest, edge = Math.max(pixels.width, pixels.height)) {
  const scale = Math.min(1, longest / edge);
  return { width: Math.round(pixels.width * scale), height: Math.round(pixels.height * scale) };
}

/* `sizes` is how wide it will be drawn, as `<img sizes>` says it, so the browser
 * can choose a copy; `alt` its name, empty where words beside it in the same link
 * already say it; `eager` for the one picture a page opens on; `under` the address of a
 * smaller copy the browser has already, which stands in until this one is here. */
export function picture(work, { sizes = "(max-width: 52rem) 100vw, 60vw", alt = calledOf(work), eager = false, under = null } = {}) {
  const frame = el("span", { class: "picture" });
  const copies = copiesOf(work);
  if (!copies) {
    frame.classList.add("picture-absent");
    fill(frame, noPicture(work.image && work.image.note));
    return frame;
  }
  const shape = shapeOf(work);
  if (shape) {
    takeShape(frame, shape);
    // Never drawn wider than it is: a small scan stays small and sharp.
    if (copies.pixels) frame.style.setProperty("--across", `${copies.pixels.width}px`);
  }
  const image = el("img", {
    alt,
    loading: eager ? "eager" : "lazy",
    decoding: "async",
    fetchpriority: eager ? "high" : null,
    // Commons is told nothing about the page that asked.
    referrerpolicy: "no-referrer",
    sizes,
    srcset: copies.srcset,
    src: copies.src,
  });
  image.addEventListener("load", () => {
    if (!shape) takeShape(frame, image.naturalWidth / image.naturalHeight);
  });
  holdsTo(image, [copies.src, under], frame, {
    gone: () => {
      frame.classList.add("picture-absent");
      fill(frame, el("span", { class: "no-picture", text: "The picture could not be loaded" }));
    },
    back: () => {
      frame.classList.remove("picture-absent");
      fill(frame, image);
    },
  });
  fill(frame, image, shape && under ? standingIn(under, image) : null);
  return frame;
}

/* How long after a copy would not load it is asked for again, in milliseconds. What stops
 * one is most often a server that was busy for a moment. */
const AGAIN = [5000, 30_000, 120_000];

/* Keep a picture on the page when the copy asked for will not load: the first of `others`
 * that does stands in for it, and the one asked for is tried again behind it and put back
 * once the whole of it is here, so the change is not seen. `place` is what holds the image
 * and stays on the page. `gone()` is told when no copy loads, and `back()`, where it is
 * given, when one has come after that. */
export function holdsTo(image, others, place, { gone, back = null }) {
  const wanted = { sizes: image.sizes, srcset: image.getAttribute("srcset"), src: image.getAttribute("src") };
  const refused = new Set();
  let absent = false;
  let turn = 0;
  let waiting = false;
  const at = (src) => new URL(src, document.baseURI).href;

  const later = () => {
    if (waiting || turn >= AGAIN.length || (absent && !back)) return;
    waiting = true;
    window.setTimeout(() => {
      waiting = false;
      if (!place.isConnected) return;
      const copy = new Image();
      copy.referrerPolicy = "no-referrer";
      // Its width on the page may have changed since, and with it which copy suits.
      copy.sizes = image.sizes || wanted.sizes;
      if (wanted.srcset) copy.srcset = wanted.srcset;
      copy.src = wanted.src;
      copy.decode().then(
        () => {
          refused.clear();
          if (wanted.srcset) image.srcset = wanted.srcset;
          image.src = wanted.src;
          if (absent) back();
          absent = false;
        },
        () => later(),
      );
    }, AGAIN[turn]);
    turn += 1;
  };

  image.addEventListener("error", () => {
    refused.add(at(image.currentSrc || image.src));
    later();
    const next = others.find((src) => src && !refused.has(at(src)));
    if (next) {
      image.removeAttribute("srcset");
      image.src = next;
      return;
    }
    absent = true;
    gone();
  });
}

/* The smaller copy, over the place of the larger until that can be drawn. An image of its
 * own and not a background: the browser has an image it is already showing at once, and
 * goes back to Commons for a background, telling it what page it is for. */
function standingIn(src, image) {
  const copy = el("img", { class: "picture-under", src, alt: "", "aria-hidden": true, referrerpolicy: "no-referrer" });
  const done = () => copy.remove();
  image.addEventListener("load", () => image.decode().then(done, done));
  copy.addEventListener("error", done);
  return copy;
}

function takeShape(frame, shape) {
  frame.style.setProperty("--shape", String(shape));
}
