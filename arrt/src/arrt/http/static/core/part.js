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
 * Which part fills the band, and where the whole then stands, is `core/crop.js`. */

import { cropFor, wholeIn } from "./crop.js";
import { calledOf, label } from "./label.js";
import { look } from "./looking.js";
import { copiesOf } from "./picture.js";
import { el, fill } from "./render.js";
import { room, setRoom } from "./room.js";
import { link } from "./router.js";

/* What the part is called until the picture is named. */
const UNNAMED = "A part of a picture in your collection";

/* The band, or null when the picture has no size to work from. */
export function part({ work, region }) {
  const copies = copiesOf(work);
  if (!copies || !copies.pixels) return null;
  const { pixels } = copies;
  // What the large copy has across. The full one is worth fetching where the band asks
  // for more than that and it has more to give.
  const large = pixels.width * Math.min(1, 1536 / Math.max(pixels.width, pixels.height));
  let whole = false;
  let sharp = pixels.width <= large;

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
    if (!sharp && image.complete && image.naturalWidth && pixels.width * scale * (window.devicePixelRatio || 1) > large) sharpen();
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
