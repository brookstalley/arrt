/* Looking closely: one work, or a run of them, filling the screen.
 *
 * `look(works, index, { title })` opens a viewer over the page, on the work's own
 * room. The picture is the whole of it: a wheel, a pinch, a double tap or the
 * buttons go into the paint at the point looked at, a drag moves over it, and the
 * edges stop at the picture's own. The arrow keys go from work to work, and move
 * over the picture instead once it is larger than the screen.
 *
 * **It never shows more than there is.** A picture is enlarged to two screen pixels
 * for each of its own and no further, where paint turns to squares. It opens on the
 * large thumbnail, which the page usually holds already, and takes the full copy
 * when somebody goes in (`GET /api/works/{id}/picture`). Whatever the reason that
 * copy does not come, the thumbnail stays and the limit is the thumbnail's.
 *
 * **A native `<dialog>`, for the reasons `core/confirm.js` gives**: the page behind
 * is inert, Escape closes it, and focus stays in. Everything a key does a button
 * does. The buttons fade while a mouse rests, so the picture is left alone, and
 * never for a keyboard, a finger, or somebody who has asked for less motion.
 *
 * **A run may open and close with a card** (`opening`, `closing`), as a show does: a
 * page of the caller's own in the picture's place, on a room of its own. One with
 * either has ends, so it stops at them where a plain run goes round, and a slideshow
 * comes to rest on the closing card.
 *
 * Every listener and timer belongs to one `AbortController` and ends with it, on
 * closing and on any navigation. */

import { calledOf, label } from "./label.js";
import { noPicture } from "./badges.js";
import { copiesOf, holdsTo } from "./picture.js";
import { el, fill } from "./render.js";
import { setRoom } from "./room.js";
import { able, clamp, finest, roomAtRest, zoomable } from "./zooming.js";

/* How long each work stays when the pictures change by themselves: the time a
 * person gives a picture in a gallery (`experience-vision.md` § Evidence). */
const EACH_MS = 21_000;

/* How long a mouse rests before the buttons fade. */
const REST_MS = 3_000;

/* A finger that crosses this much of the window sideways has turned to the next work. */
const SWIPE = 0.14;

let open = null;

/* `works` in the order to go through them, `index` the one to open on, `title` what
 * they are together (a theme's name), `trigger` what the focus goes back to: the
 * control pressed, unless a caller knows better.
 *
 * `opening` and `closing` are cards before the first work and after the last, each
 * `{ mat, name, draw }`: the room it stands in, what it is announced as, and
 * `draw({ next, close })`, which answers its node and is asked again each time it is
 * shown. A viewer with an opening card opens on it, unless `index` names a work. */
export function look(works, index = null, { title = null, trigger = document.activeElement, opening = null, closing = null } = {}) {
  if (!works.length) return null;
  if (open) open.close();

  const ended = new AbortController();
  const { signal } = ended;
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  // Where a run with cards begins and ends, a card counted one place outside the works.
  const ends = Boolean(opening || closing);
  const first = opening ? -1 : 0;
  const last = closing ? works.length : works.length - 1;
  let at = clamp(index ?? first, first, last);
  let navigated = false;

  // The picture showing: its element, its size on the screen at rest, and how many
  // pixels it has.
  let image = null;
  let size = null;
  let pixels = null;
  let copies = null;
  let full = null;

  // -- what is on the screen ---------------------------------------------------

  const button = (text, name, act) => {
    const node = el("button", { type: "button", class: "looking-act", "aria-label": name === text ? null : name, title: name === text ? null : name, text });
    node.addEventListener("click", act, { signal });
    return node;
  };
  const several = works.length > 1 || ends;
  const count = el("span", { class: "looking-count" });
  const words = el("div", { class: "looking-label", "aria-live": "polite" });
  const closer = button("+", "Closer", () => hands.closer());
  const further = button("−", "Further away", () => hands.further());
  const whole = button("Whole", "Whole picture", () => hands.rest());
  const labelled = button("Label", "Label", () => setLabelled(words.hidden));
  labelled.classList.add("looking-into");
  const alone = button("Slideshow", "Slideshow", () => setAlone(!running()));
  const wide = button("Full screen", "Full screen", () => fullScreen());
  const back = button("←", "Previous", () => turn(-1));
  const forward = button("→", "Next", () => turn(1));
  const close = button("Close", "Close", () => dialog.close());
  close.classList.add("looking-close");
  const stage = el("div", { class: "looking-stage" });
  const bar = el("div", { class: "looking-bar" }, [
    words,
    el("div", { class: "looking-acts" }, [
      several ? el("div", { class: "looking-group" }, [back, count, forward]) : null,
      el("div", { class: "looking-group looking-into" }, [further, whole, closer]),
      el("div", { class: "looking-group" }, [labelled, several ? alone : null, document.fullscreenEnabled ? wide : null]),
      close,
    ]),
  ]);
  // Full screen is asked of this and not of the dialog, which may not be: a browser
  // refuses to make a `<dialog>` full screen.
  const frame = el("div", { class: "looking-frame" }, [stage, bar]);
  const dialog = el("dialog", { class: "looking", "aria-label": title || "Looking closely" }, [frame]);

  // -- where the picture is ------------------------------------------------------

  const most = () => Math.max(1, (pixels.width * finest()) / size.width);

  function fit() {
    if (!image || !pixels) return;
    const room = roomAtRest(stage, bar);
    const scale = Math.min(room.width / pixels.width, room.height / pixels.height, finest());
    size = { width: pixels.width * scale, height: pixels.height * scale };
    size.left = room.left + (room.width - size.width) / 2;
    size.top = room.top + (room.height - size.height) / 2;
    image.style.width = `${size.width}px`;
    image.style.height = `${size.height}px`;
    hands.settle();
  }

  const hands = zoomable(stage, {
    dialog,
    size: () => (pixels ? size : null),
    most,
    put({ zoom, x, y }) {
      image.style.transform = `translate(${x}px, ${y}px) scale(${zoom})`;
      // Also at rest, on a screen so fine that the thumbnail alone would be stretched
      // past the limit.
      if (zoom > 1 || size.width > image.naturalWidth * finest()) fetchFull();
    },
    acts: { closer, further, whole },
    aside: turn,
    dragged(from, to, event) {
      const across = to.x - from.x;
      const sideways = Math.abs(across) > 2 * Math.abs(to.y - from.y);
      if (event.pointerType === "touch" && !hands.zoomed() && sideways && Math.abs(across) > SWIPE * stage.clientWidth) turn(across < 0 ? 1 : -1);
    },
    // A long card does.
    scrolls: () => dialog.hasAttribute("data-card"),
    signal,
  });

  // -- the pictures ----------------------------------------------------------------

  function show(next) {
    at = ends ? clamp(next, first, last) : (next + works.length) % works.length;
    if (ends) {
      able([back], at > first);
      able([forward], at < last);
    }
    const card = at < 0 ? opening : at === works.length ? closing : null;
    // What has the focus may be about to go, and with it every key: a card's own
    // control, or one for a picture as a card comes.
    const held = document.activeElement;
    const leaving = stage.contains(held) || Boolean(card && held.closest(".looking-into"));
    if (full) full.src = "";
    full = null;
    size = null;
    hands.rest();
    dialog.toggleAttribute("data-card", Boolean(card));
    if (card) showCard(card);
    else showWork(works[at]);
    if (leaving) forward.focus();
  }

  /* A card in the picture's place. It is not one of the works, so it has no number, no
   * label and nothing to go into, and the controls for those are put away. */
  function showCard(card) {
    setRoom(dialog, card.mat);
    count.textContent = "";
    fill(words, el("p", { class: "visually-hidden", text: card.name }));
    image = null;
    pixels = null;
    copies = null;
    dialog.removeAttribute("data-close");
    fill(stage, el("div", { class: "looking-card" }, [card.draw({ next: () => turn(1), close: () => dialog.close() })]));
    able([alone], card !== closing);
    if (card === closing) setAlone(false);
    else ahead(0);
    again();
  }

  /* Ask for a work's picture before it is turned to, so it does not open on an empty room. */
  function ahead(index) {
    const next = copiesOf(works[index]);
    if (next) new Image().src = next.large;
  }

  function showWork(work) {
    setRoom(dialog, work.mat);
    count.textContent = `${at + 1} of ${works.length}`;
    fill(words, label(work, { kicker: title, sentences: 0, links: false }));
    able([alone], true);
    copies = copiesOf(work);
    if (!copies) return absent(noPicture(work.image && work.image.note));
    pixels = copies.pixels;
    const drawn = el("img", { class: "looking-picture", alt: calledOf(work), draggable: "false", referrerpolicy: "no-referrer" });
    image = drawn;
    drawn.addEventListener("load", () => {
      if (image !== drawn) return;
      if (!pixels) pixels = { width: drawn.naturalWidth, height: drawn.naturalHeight };
      fit();
    });
    drawn.src = copies.large;
    holdsTo(drawn, [copies.src], stage, {
      gone: () => image === drawn && absent(el("p", { text: "The picture could not be loaded." })),
    });
    fill(stage, drawn);
    fit();
    if (works.length > 1 && !(ends && at === works.length - 1)) ahead((at + 1) % works.length);
    return again();
  }

  function absent(node) {
    image = null;
    size = null;
    pixels = null;
    fill(stage, el("div", { class: "looking-absent" }, [node]));
    able([closer, further, whole], false);
    again();
  }

  /* The full copy, asked for once somebody goes in and put in the thumbnail's
   * place when all of it is here. */
  function fetchFull() {
    if (full || !copies || !image.naturalWidth) return;
    const whose = image;
    const copy = new Image();
    full = copy;
    copy.referrerPolicy = "no-referrer";
    copy.src = copies.full;
    copy.decode().then(
      () => {
        if (image !== whose || full !== copy) return;
        pixels = { width: copy.naturalWidth, height: copy.naturalHeight };
        copy.className = whose.className;
        copy.alt = whose.alt;
        copy.draggable = false;
        copy.dataset.full = "";
        copy.style.cssText = whose.style.cssText;
        whose.replaceWith(copy);
        image = copy;
        hands.settle();
      },
      () => {
        if (image !== whose || full !== copy) return;
        // No full copy, for whatever reason: what is on the screen is all there is.
        pixels = { width: whose.naturalWidth, height: whose.naturalHeight };
        fit();
      },
    );
  }

  function turn(by) {
    if (!several || (ends && clamp(at + by, first, last) !== at + by)) return;
    show(at + by);
  }

  // -- by itself, the label, the full screen -------------------------------------------

  let timer = null;
  const running = () => alone.getAttribute("aria-pressed") === "true";

  /* Start this work's time again, whatever brought it here. */
  function again() {
    clearTimeout(timer);
    if (!running()) return;
    timer = setTimeout(() => {
      // Somebody looking into a picture, or at another tab, is not to lose it.
      if (hands.zoomed() || document.hidden) again();
      else turn(1);
    }, EACH_MS);
  }

  function setAlone(on) {
    if (on && closing && at === last) return;
    alone.setAttribute("aria-pressed", on ? "true" : "false");
    // Not read out every few seconds: the changes are the machine's, not theirs.
    words.setAttribute("aria-live", on ? "off" : "polite");
    again();
  }

  function setLabelled(on) {
    if (dialog.hasAttribute("data-card")) return;
    words.hidden = !on;
    labelled.setAttribute("aria-pressed", on ? "true" : "false");
    fit();
  }

  function fullScreen() {
    if (!document.fullscreenEnabled) return;
    if (document.fullscreenElement) document.exitFullscreen();
    // Refused where the browser wants a press it did not see; the viewer is as
    // large as the window either way.
    else frame.requestFullscreen().catch(() => {});
  }

  // -- the buttons fade while a mouse rests -----------------------------------------------

  let resting = null;
  function wake(mouse) {
    clearTimeout(resting);
    dialog.removeAttribute("data-resting");
    if (!mouse || calm.matches) return;
    resting = setTimeout(() => {
      if (!bar.matches(":hover") && !bar.querySelector(":focus-visible")) dialog.setAttribute("data-resting", "");
    }, REST_MS);
  }

  dialog.addEventListener("pointermove", (event) => wake(event.pointerType === "mouse"), { signal });
  dialog.addEventListener("pointerdown", (event) => wake(event.pointerType === "mouse"), { signal });

  // -- keys ----------------------------------------------------------------------------------

  const keys = {
    ...hands.keys,
    l: () => setLabelled(words.hidden),
    f: fullScreen,
  };
  dialog.addEventListener(
    "keydown",
    (event) => {
      wake(false);
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const key = event.key.length === 1 ? event.key.toLowerCase() : event.key;
      if (!Object.hasOwn(keys, key)) return;
      event.preventDefault();
      keys[key]();
    },
    { signal },
  );

  // -- opening and closing ------------------------------------------------------------------------

  const watched = new ResizeObserver(() => {
    // What a card keeps clear of.
    stage.style.setProperty("--foot", `${bar.offsetHeight}px`);
    fit();
  });
  // Any address the browser goes to, by a link, Back or the bar, is a page this is
  // not over.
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
    clearTimeout(timer);
    clearTimeout(resting);
    watched.disconnect();
    if (full) full.src = "";
    if (document.fullscreenElement) document.exitFullscreen();
    dialog.remove();
    if (open === dialog) open = null;
    // Said here and not left to the browser, for `core/enlarge.js`'s reason. Not
    // after a navigation, whose own focus is the new page's.
    if (!navigated && trigger && trigger.isConnected) trigger.focus();
  });

  setAlone(false);
  document.body.append(dialog);
  dialog.showModal();
  open = dialog;
  setLabelled(true);
  watched.observe(stage);
  watched.observe(bar);
  show(at);
  // An opening card is read from its first words, however long it is.
  (stage.querySelector("a, button") || close).focus({ preventScroll: true });
  return dialog;
}
