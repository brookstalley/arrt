/* A part of a picture, close enough to be a puzzle, and then the whole of it.
 *
 * `part({ work, region })` answers one element: a wide band filled by the part the
 * server chose (`library/services/detail.py`), with a card on it. *Show me the
 * whole* draws back to the whole picture in one movement, or in none where the
 * person has asked for less, and only then says what it is.
 *
 * **Nothing gives the picture away before that**: its name is not on the page in any
 * form, a link or a title or a name for a screen reader among them, until it is
 * asked for. The way back afterwards is the same button, so the keyboard never
 * loses its place.
 *
 * `cropFor` and `wholeIn` are the arithmetic, and pure. */

import { calledOf, label } from "./label.js";
import { look } from "./looking.js";
import { copiesOf } from "./picture.js";
import { el, fill } from "./render.js";
import { room, setRoom } from "./room.js";
import { link } from "./router.js";

/* What the part is called until the picture is named. */
const UNNAMED = "A part of a picture in your collection";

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

/* The band, or null when the picture has no size to work from. */
export function part({ work, region }) {
  const copies = copiesOf(work);
  if (!copies || !copies.pixels) return null;
  const { pixels } = copies;
  // What the large copy has across, against what the band asks of it.
  const large = pixels.width * Math.min(1, 1536 / Math.max(pixels.width, pixels.height));
  let whole = false;
  let sharp = false;

  const image = el("img", { alt: UNNAMED, loading: "lazy", decoding: "async", src: copies.large });
  const stage = el("div", { class: "part-stage" }, [image]);
  const words = el("div", { class: "part-words", "aria-live": "polite" }, [el("p", { text: "Look for a moment first." })]);
  const turn = el("button", { type: "button", class: "action", text: "Show me the whole" });
  const acts = el("div", { class: "label-acts" }, [turn]);
  const card = el("div", { class: "part-card on-paper" }, [words, acts]);
  const node = room(work.mat, [stage, card], { class: "part" });

  /* The picture is laid out where the whole of it goes, and moved from there to
   * where the part fills the band: the one movement is the undoing of that. */
  const place = () => {
    const band = { width: stage.clientWidth, height: stage.clientHeight };
    if (!band.width || !band.height) return;
    const beside = getComputedStyle(card).position === "absolute" ? card.offsetLeft + card.offsetWidth : 0;
    const margin = Math.min(band.width, band.height) * 0.06;
    const rest = wholeIn(
      { x: beside + margin, y: margin, width: band.width - beside - 2 * margin, height: band.height - 2 * margin },
      pixels,
    );
    const crop = cropFor(region, pixels, band);
    const scale = band.width / crop.width;
    Object.assign(image.style, {
      left: `${rest.x}px`,
      top: `${rest.y}px`,
      width: `${rest.width}px`,
      height: `${rest.height}px`,
      transform: whole
        ? "none"
        : `translate(${-crop.x * scale - rest.x}px, ${-crop.y * scale - rest.y}px) scale(${(pixels.width * scale) / rest.width})`,
    });
    if (!sharp && image.complete && image.naturalWidth && pixels.width * scale * (window.devicePixelRatio || 1) > large * 1.05) sharpen();
  };

  /* The full picture, put in the large copy's place once it is ready to be drawn:
   * the same picture at the same size, so nothing is seen but the edges. Without
   * it the large copy stays, which is the picture all the same. */
  const sharpen = async () => {
    sharp = true;
    const full = new Image();
    full.src = copies.full;
    try {
      await full.decode();
    } catch {
      return;
    }
    image.src = copies.full;
  };

  const show = (asked) => {
    whole = asked;
    node.toggleAttribute("data-whole", whole);
    turn.textContent = whole ? "Back to the part" : "Show me the whole";
    if (whole && !card.hasAttribute("data-named")) {
      card.setAttribute("data-named", "");
      image.alt = calledOf(work);
      fill(words, label(work, { heading: "h3", sentences: 0 }));
      turn.classList.add("quiet");
      acts.prepend(link({ view: "work", id: work.artwork_id }, { class: "action", text: "More about it" }));
    }
    place();
  };
  turn.addEventListener("click", () => show(!whole));
  // For a hand on a mouse or a screen; the button is the keyboard's.
  stage.addEventListener("click", () => (whole ? look([work], 0, { trigger: turn }) : show(true)));
  image.addEventListener("load", place);
  // A band with no picture in it is not a puzzle.
  image.addEventListener("error", () => node.dispatchEvent(new CustomEvent("partabsent")), { once: true });
  setRoom(node, work.mat);
  new ResizeObserver(place).observe(stage);
  return node;
}
