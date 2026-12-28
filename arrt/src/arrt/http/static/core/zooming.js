/* Going into a picture that fills a stage: a wheel, a pinch, a drag, a double tap, the
 * keys and the buttons, each enlarging it about the point looked at or moving it, and none
 * taking an edge of it past the window's.
 *
 * The viewers (`core/looking.js`, `core/comparing.js`) say how large their picture is at
 * rest, how far it may be gone into and how it is drawn there. The hands are the same in
 * both, so what is learnt in one is known in the other. */

/* Screen pixels to one of the picture's, at the closest: past it, paint turns to squares. */
const CLOSEST = 2;

/* One press of + or −, and one double tap, as a multiple. */
const STEP = 1.6;
const TAP = 2.6;

/* How much of the window an arrow key moves the picture by. */
const PAN = 0.16;

/* Two taps are one double tap within this time and this distance. */
const DOUBLE_MS = 320;
const DOUBLE_PX = 28;

/* A press has become a drag once it has gone this far, in pixels. */
const DRAGGED_PX = 6;

export const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/* CSS pixels to one of the picture's, at the closest. */
export const finest = () => CLOSEST / (window.devicePixelRatio || 1);

/* The room a picture has at rest: the stage, less a margin and the bar at its foot. */
export function roomAtRest(stage, bar) {
  const [width, height] = [stage.clientWidth, stage.clientHeight];
  const margin = Math.min(width, height) * 0.04;
  return { left: margin, top: margin, width: Math.max(1, width - 2 * margin), height: Math.max(1, height - 2 * margin - bar.offsetHeight) };
}

/* Whether these buttons have anything left to do. Said rather than done with `disabled`,
 * which drops the focus of whoever is pressing + when the last press reaches the limit, and
 * the keys with it. */
export function able(acts, can) {
  for (const act of acts) act.setAttribute("aria-disabled", can ? "false" : "true");
}

/* One edge of the picture, held: centred where it is smaller than the window, and never
 * drawn past its own edge where it is larger. */
const held = (value, length, across, middle) => (length <= across ? middle - length / 2 : clamp(value, across - length, 0));

/* Put hands on `stage`, inside `dialog`, until `signal` aborts.
 *
 * - `size()` answers where the picture stands at rest, `{ left, top, width, height }` on the
 *   stage, or null while there is none to go into;
 * - `most()` how many times that size it may be drawn;
 * - `put({ zoom, x, y })` draws it so many times its size with its corner there;
 * - `acts` are the buttons, `{ closer, further, whole }`, whose reach is kept said;
 * - `aside(by)` is what an arrow key across does while the picture is whole;
 * - `dragged(from, to, event)` hears of one finger's drag as it is lifted;
 * - `scrolls()` whether what is on the stage scrolls, and so has the wheel for itself.
 *
 * `data-close` stands on the dialog while the picture is larger than at rest, and
 * `data-held` while a finger is on it. */
export function zoomable(stage, { dialog, size, most, put, acts, aside, dragged = () => {}, scrolls = () => false, signal }) {
  const place = { zoom: 1, x: 0, y: 0 };
  const zoomed = () => place.zoom > 1;

  /* Draw it where it is, once more within its limits: after anything has changed them. */
  function settle() {
    const at = size();
    if (!at) return;
    place.zoom = clamp(place.zoom, 1, most());
    if (!zoomed()) Object.assign(place, { x: at.left, y: at.top });
    else {
      place.x = held(place.x, at.width * place.zoom, stage.clientWidth, at.left + at.width / 2);
      place.y = held(place.y, at.height * place.zoom, stage.clientHeight, at.top + at.height / 2);
    }
    put({ ...place });
    dialog.toggleAttribute("data-close", zoomed());
    able([acts.further, acts.whole], zoomed());
    able([acts.closer], place.zoom < most() - 0.001);
  }

  /* Enlarge about a point of the stage, which stays where it is under the pointer. */
  function zoomTo(zoom, x, y) {
    if (!size()) return;
    const next = clamp(zoom, 1, most());
    place.x = x - ((x - place.x) * next) / place.zoom;
    place.y = y - ((y - place.y) * next) / place.zoom;
    place.zoom = next;
    settle();
  }
  const step = (by) => zoomTo(place.zoom * by, stage.clientWidth / 2, stage.clientHeight / 2);
  const closer = () => step(STEP);
  const further = () => step(1 / STEP);
  const rest = () => {
    place.zoom = 1;
    settle();
  };
  const pan = (x, y) => {
    place.x += x;
    place.y += y;
    settle();
  };

  // -- hands -----------------------------------------------------------------------------

  const fingers = new Map();
  let pressed = null;
  let tapped = null;
  const pointOf = (event) => {
    const box = stage.getBoundingClientRect();
    return { x: event.clientX - box.left, y: event.clientY - box.top };
  };
  const middle = () => {
    const points = [...fingers.values()];
    return { x: points.reduce((sum, { x }) => sum + x, 0) / points.length, y: points.reduce((sum, { y }) => sum + y, 0) / points.length };
  };
  const spread = () => {
    const [a, b] = [...fingers.values()];
    return b ? Math.hypot(a.x - b.x, a.y - b.y) : 0;
  };

  stage.addEventListener(
    "pointerdown",
    (event) => {
      // A control on the stage is pressed, and not taken for a drag.
      if (event.button !== 0 || event.target.closest("a, button")) return;
      // Kept when the pointer leaves the window mid-drag. A press a script made has no
      // pointer to keep, which is not a reason to lose the press.
      try {
        stage.setPointerCapture(event.pointerId);
      } catch (failure) {
        if (failure.name !== "NotFoundError") throw failure;
      }
      fingers.set(event.pointerId, pointOf(event));
      pressed = fingers.size === 1 ? { ...pointOf(event), moved: false } : null;
      dialog.toggleAttribute("data-held", true);
    },
    { signal },
  );
  stage.addEventListener(
    "pointermove",
    (event) => {
      if (!fingers.has(event.pointerId)) return;
      const [was, apart] = [middle(), spread()];
      fingers.set(event.pointerId, pointOf(event));
      const now = middle();
      if (pressed && Math.hypot(now.x - pressed.x, now.y - pressed.y) > DRAGGED_PX) pressed.moved = true;
      if (apart && spread()) zoomTo((place.zoom * spread()) / apart, was.x, was.y);
      if (zoomed()) pan(now.x - was.x, now.y - was.y);
    },
    { signal },
  );
  const lift = (event) => {
    if (!fingers.has(event.pointerId)) return;
    const point = pointOf(event);
    fingers.delete(event.pointerId);
    dialog.toggleAttribute("data-held", fingers.size > 0);
    if (!pressed || fingers.size || event.type === "pointercancel") return;
    if (pressed.moved) {
      dragged(pressed, point, event);
      return;
    }
    if (tapped && event.timeStamp - tapped.when < DOUBLE_MS && Math.hypot(point.x - tapped.x, point.y - tapped.y) < DOUBLE_PX) {
      tapped = null;
      if (zoomed()) rest();
      else zoomTo(TAP, point.x, point.y);
      return;
    }
    tapped = { ...point, when: event.timeStamp };
  };
  stage.addEventListener("pointerup", lift, { signal });
  stage.addEventListener("pointercancel", lift, { signal });
  stage.addEventListener(
    "wheel",
    (event) => {
      if (scrolls()) return;
      event.preventDefault();
      const point = pointOf(event);
      // A wheel that counts in lines counts in sixteens; a pinch on a trackpad arrives
      // as a wheel with Control down, in much smaller steps.
      const turned = event.deltaY * (event.deltaMode === 1 ? 16 : 1);
      zoomTo(place.zoom * Math.exp(-turned * (event.ctrlKey ? 0.011 : 0.0022)), point.x, point.y);
    },
    { signal, passive: false },
  );

  // -- keys ----------------------------------------------------------------------------------

  const across = (by) => (zoomed() ? pan(-by * PAN * stage.clientWidth, 0) : aside(by));
  const down = (by) => zoomed() && pan(0, -by * PAN * stage.clientHeight);
  const keys = {
    ArrowLeft: () => across(-1),
    ArrowRight: () => across(1),
    ArrowUp: () => down(-1),
    ArrowDown: () => down(1),
    "+": closer,
    // The same key without Shift, on most keyboards.
    "=": closer,
    "-": further,
    0: rest,
  };

  return { zoomed, settle, closer, further, rest, keys };
}
