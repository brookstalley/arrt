/* Several scans of one work, each in the same place as the last, filling the screen.
 *
 * `compare(card, scans, options)` opens on the scan showing. **They lie one on another**,
 * drawn to one size and moved and enlarged together, so changing between two changes
 * nothing but the picture: the eye is left on one spot of the paint and sees only what is
 * different there. Two pictures side by side ask it to remember one while it looks at the
 * other, which it does badly.
 *
 * *Swap* goes between two. Held, by a finger or by C, it shows the other for as long as it
 * is held; pressed, it stays there. The scan it goes to is the one looked at last.
 *
 * `core/looking.js` looks into one picture and through several works: it starts each afresh
 * and never shows one larger than it is. Here a small scan is drawn as large as a large one
 * on purpose, since how soft it is there is what somebody is looking for. So the two share
 * how they look (`styles/pieces.css`) and not how they work.
 *
 * Every listener belongs to one `AbortController` and ends with it, on closing and on any
 * navigation. */

import { ANOTHER_PICTURE } from "./badges.js";
import { GLYPHS } from "./glyphs.js";
import { calledOf } from "./label.js";
import { museumName } from "./providers.js";
import { copiesOf } from "./picture.js";
import { el, fill } from "./render.js";
import { setRoom } from "./room.js";
import { asWork, besideWords, sizeWords, takenOf } from "./reproductions.js";

/* Screen pixels to one of the finest scan's, at the closest, and one press of + or −. */
const CLOSEST = 2;
const STEP = 1.6;
/* One double tap, as a multiple, within this time and this distance. */
const TAP = 2.6;
const DOUBLE_MS = 320;
const DOUBLE_PX = 28;
/* How much of the window an arrow key moves the picture by. */
const PAN = 0.16;
/* *Swap* let go sooner than this was pressed and not held. */
const HELD_MS = 280;

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/* `showing` is the scan to open on, `looks` what each looks like by id (`scanStrip`),
 * `keep(scan)` keeps the work by the one showing, `left(scan)` is told which that was on
 * closing, and `trigger` takes the focus back. */
export function compare(card, scans, { showing, looks = new Map(), keep, left = () => {}, trigger = document.activeElement }) {
  const ended = new AbortController();
  const { signal } = ended;
  const taken = takenOf(scans);
  let at = Math.max(0, scans.indexOf(showing));
  // What Swap goes to first: the one Arrt would take, or the next along.
  let other = taken && taken !== scans[at] ? scans.indexOf(taken) : (at + 1) % scans.length;
  let navigated = false;
  let size = null;
  const place = { zoom: 1, x: 0, y: 0 };

  // -- what is on the screen ---------------------------------------------------------------

  const button = (text, name, act) => {
    const node = el("button", { type: "button", class: "looking-act", "aria-label": name === text ? null : name, title: name === text ? null : name, text });
    if (act) node.addEventListener("click", act, { signal });
    return node;
  };
  const words = el("div", { "aria-live": "polite" });
  const hint = el("p", { class: "comparing-hint", text: "Hold Swap to see the other, and let go to come back." });
  const choices = scans.map((scan, index) => button(String(index + 1), `Scan ${index + 1}, ${museumName(scan.provider)}`, () => choose(index)));
  const swap = button("Swap", "Swap with the other scan", null);
  const closer = button("+", "Closer", () => step(STEP));
  const further = button("−", "Further away", () => step(1 / STEP));
  const whole = button("Whole", "Whole picture", () => rest());
  const keeping = button("Keep this one", "Keep this one", () => finish(true));
  const close = button("Close", "Close", () => finish(false));
  keeping.classList.add("comparing-keep");
  close.classList.add("looking-close");

  const layers = scans.map((scan) => {
    const work = asWork(card, scan);
    const copies = copiesOf(work);
    const layer = { scan, pixels: copies && copies.pixels, node: null };
    if (!copies) {
      layer.node = el("div", { class: "comparing-layer comparing-absent" }, [el("p", { text: "No picture of this scan" })]);
      return layer;
    }
    layer.node = el("img", { class: "comparing-layer", alt: `${calledOf(work)}, from ${museumName(scan.provider)}`, draggable: "false" });
    layer.node.addEventListener("load", () => {
      // What came, and not what the museum says it holds: the two part where only a
      // smaller copy is given out.
      layer.pixels = { width: layer.node.naturalWidth, height: layer.node.naturalHeight };
      fit();
    });
    layer.node.addEventListener("error", () => {
      const absent = el("div", { class: "comparing-layer comparing-absent" }, [el("p", { text: "The picture could not be loaded." })]);
      layer.node.replaceWith(absent);
      layer.node = absent;
      layer.pixels = null;
      paint();
      fit();
    });
    layer.node.src = copies.large;
    return layer;
  });
  const paintwork = el("div", { class: "comparing-paint" }, layers.map(({ node }) => node));
  const stage = el("div", { class: "looking-stage" }, [paintwork]);
  const bar = el("div", { class: "looking-bar" }, [
    el("div", { class: "looking-label" }, [words, hint]),
    el("div", { class: "looking-acts" }, [
      el("div", { class: "looking-group", role: "group", "aria-label": "Scans" }, [...choices, swap]),
      el("div", { class: "looking-group" }, [further, whole, closer]),
      keeping,
      close,
    ]),
  ]);
  const dialog = el("dialog", { class: "looking comparing", "aria-label": `Scans of ${calledOf(asWork(card, null))}` }, [el("div", { class: "looking-frame" }, [stage, bar])]);

  /* Which scan is on top, and what is said of it. */
  function paint() {
    layers.forEach((layer, index) => {
      layer.node.toggleAttribute("data-shown", index === at);
      layer.node.setAttribute("aria-hidden", index === at ? "false" : "true");
    });
    choices.forEach((choice, index) => choice.setAttribute("aria-pressed", index === at ? "true" : "false"));
    const scan = scans[at];
    const against = taken || scans[0];
    const beside = scan === against ? "" : besideWords(looks.get(scan.image_id), looks.get(against.image_id));
    fill(
      words,
      el("p", { class: "comparing-whose" }, [
        el("strong", { text: museumName(scan.provider) }),
        scan === taken ? el("span", { class: "scan-taken" }, [el("span", { "aria-hidden": true, text: ` ${GLYPHS.picked} ` }), "Arrt would take this one"]) : null,
      ]),
      el("p", { class: "comparing-facts", text: [sizeWords(scan, scans), beside, scan.shows_picture === false ? ANOTHER_PICTURE : ""].filter(Boolean).join(". ") }),
    );
  }

  function choose(index) {
    if (index === at || index < 0 || index >= scans.length) return;
    other = at;
    at = index;
    paint();
  }

  // -- where they are ----------------------------------------------------------------------------

  /* The room they have at rest: the window, less a margin and the bar. */
  const clear = () => {
    const [width, height] = [stage.clientWidth, stage.clientHeight];
    const margin = Math.min(width, height) * 0.04;
    return { left: margin, top: margin, width: Math.max(1, width - 2 * margin), height: Math.max(1, height - 2 * margin - bar.offsetHeight) };
  };
  const finest = () => CLOSEST / (window.devicePixelRatio || 1);
  /* As close as the finest of them has paint to show. */
  const most = () => Math.max(1, ...layers.filter(({ pixels, across }) => pixels && across).map(({ pixels, across }) => (pixels.width * finest()) / across));

  /* Every scan made to fit the same room, one centre under them all. */
  function fit() {
    const room = clear();
    size = { width: 0, height: 0 };
    for (const layer of layers) {
      const shape = layer.pixels ? layer.pixels.width / layer.pixels.height : 1;
      layer.across = Math.min(room.width, room.height * shape);
      layer.tall = layer.across / shape;
      size.width = Math.max(size.width, layer.across);
      size.height = Math.max(size.height, layer.tall);
    }
    for (const { node, across, tall } of layers) {
      node.style.width = `${across}px`;
      node.style.height = `${tall}px`;
      node.style.left = `${(size.width - across) / 2}px`;
      node.style.top = `${(size.height - tall) / 2}px`;
    }
    size.left = room.left + (room.width - size.width) / 2;
    size.top = room.top + (room.height - size.height) / 2;
    put();
  }

  const held = (value, length, across, middle) => (length <= across ? middle - length / 2 : clamp(value, across - length, 0));

  function put() {
    if (!size) return;
    place.zoom = clamp(place.zoom, 1, most());
    if (place.zoom === 1) Object.assign(place, { x: size.left, y: size.top });
    else {
      place.x = held(place.x, size.width * place.zoom, stage.clientWidth, size.left + size.width / 2);
      place.y = held(place.y, size.height * place.zoom, stage.clientHeight, size.top + size.height / 2);
    }
    paintwork.style.transform = `translate(${place.x}px, ${place.y}px) scale(${place.zoom})`;
    dialog.toggleAttribute("data-close", place.zoom > 1);
    // Said rather than done with `disabled`, which drops the focus of whoever is
    // pressing + when the last press reaches the limit.
    for (const act of [further, whole]) act.setAttribute("aria-disabled", place.zoom > 1 ? "false" : "true");
    closer.setAttribute("aria-disabled", place.zoom < most() - 0.001 ? "false" : "true");
  }

  /* Enlarge about a point of the window, which stays where it is under the pointer. */
  function zoomTo(zoom, x, y) {
    if (!size) return;
    const next = clamp(zoom, 1, most());
    place.x = x - ((x - place.x) * next) / place.zoom;
    place.y = y - ((y - place.y) * next) / place.zoom;
    place.zoom = next;
    put();
  }
  const step = (by) => zoomTo(place.zoom * by, stage.clientWidth / 2, stage.clientHeight / 2);
  const rest = () => {
    place.zoom = 1;
    put();
  };
  const pan = (x, y) => {
    place.x += x;
    place.y += y;
    put();
  };

  // -- swapping: held or pressed ---------------------------------------------------------------------

  let since = null;
  const down = () => {
    if (since !== null) return;
    since = performance.now();
    choose(other);
  };
  const up = () => {
    if (since === null) return;
    const long = performance.now() - since > HELD_MS;
    since = null;
    if (long) choose(other);
  };
  swap.addEventListener(
    "pointerdown",
    (event) => {
      if (event.button !== 0) return;
      down();
    },
    { signal },
  );
  // Wherever the finger is by then, or the window it was let go outside of.
  window.addEventListener("pointerup", up, { signal });
  window.addEventListener("pointercancel", up, { signal });
  window.addEventListener("blur", up, { signal });
  // Enter, Space, or a screen reader's press, which no pointer came before.
  swap.addEventListener("click", (event) => event.detail === 0 && choose(other), { signal });

  // -- hands ---------------------------------------------------------------------------------------------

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
      if (event.button !== 0) return;
      try {
        stage.setPointerCapture(event.pointerId);
      } catch (failure) {
        // A press a script made has no pointer to keep, which is no reason to lose it.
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
      if (pressed && Math.hypot(now.x - pressed.x, now.y - pressed.y) > 6) pressed.moved = true;
      if (apart && spread()) zoomTo((place.zoom * spread()) / apart, was.x, was.y);
      if (place.zoom > 1) pan(now.x - was.x, now.y - was.y);
    },
    { signal },
  );
  const lift = (event) => {
    if (!fingers.has(event.pointerId)) return;
    const point = pointOf(event);
    fingers.delete(event.pointerId);
    dialog.toggleAttribute("data-held", fingers.size > 0);
    if (!pressed || pressed.moved || fingers.size || event.type === "pointercancel") return;
    if (tapped && event.timeStamp - tapped.when < DOUBLE_MS && Math.hypot(point.x - tapped.x, point.y - tapped.y) < DOUBLE_PX) {
      tapped = null;
      if (place.zoom > 1) rest();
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
      event.preventDefault();
      const point = pointOf(event);
      // A wheel that counts in lines counts in sixteens; a pinch on a trackpad arrives
      // as a wheel with Control down, in much smaller steps.
      const turned = event.deltaY * (event.deltaMode === 1 ? 16 : 1);
      zoomTo(place.zoom * Math.exp(-turned * (event.ctrlKey ? 0.011 : 0.0022)), point.x, point.y);
    },
    { signal, passive: false },
  );

  // -- keys ---------------------------------------------------------------------------------------------------

  const across = (by) => (place.zoom > 1 ? pan(-by * PAN * stage.clientWidth, 0) : choose((at + by + scans.length) % scans.length));
  const along = (by) => place.zoom > 1 && pan(0, -by * PAN * stage.clientHeight);
  const keys = {
    ArrowLeft: () => across(-1),
    ArrowRight: () => across(1),
    ArrowUp: () => along(-1),
    ArrowDown: () => along(1),
    "+": () => step(STEP),
    // The same key without Shift, on most keyboards.
    "=": () => step(STEP),
    "-": () => step(1 / STEP),
    0: rest,
    c: down,
    k: () => finish(true),
  };
  dialog.addEventListener(
    "keydown",
    (event) => {
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      const scan = /^[1-9]$/.test(key) ? Number(key) : 0;
      if (!scan && !Object.hasOwn(keys, key)) return;
      event.preventDefault();
      // Not the page's, whose keys are the same letters.
      event.stopPropagation();
      if (event.repeat && (key === "c" || key === "k")) return;
      if (scan) choose(scan - 1);
      else keys[key]();
    },
    { signal },
  );
  dialog.addEventListener("keyup", (event) => event.key.toLowerCase() === "c" && up(), { signal });

  // -- opening and closing ----------------------------------------------------------------------------------------

  let kept = false;
  function finish(keepIt) {
    kept = keepIt;
    dialog.close();
  }
  const watched = new ResizeObserver(() => fit());
  window.addEventListener(
    "hashchange",
    () => {
      navigated = true;
      dialog.close();
    },
    { signal },
  );
  dialog.addEventListener("close", () => {
    ended.abort();
    watched.disconnect();
    dialog.remove();
    if (navigated) return;
    if (trigger && trigger.isConnected) trigger.focus();
    left(scans[at]);
    if (kept) keep(scans[at]);
  });

  setRoom(dialog, null);
  document.body.append(dialog);
  dialog.showModal();
  paint();
  fit();
  watched.observe(stage);
  watched.observe(bar);
  swap.focus();
  return dialog;
}
