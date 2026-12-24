/* Works at their real sizes, on one long wall with somebody standing in front of it.
 *
 * `wallAtScale(works, options)` answers `{ node, works, moves, hang(along) }`: `works`
 * in the order they hang, `moves` its two buttons, for the page to put among its own,
 * and `hang` to be called once the node is on the page, since how many pixels a
 * centimetre is comes from how tall the wall is there.
 *
 * **Everything on it is to one scale**: the works, the person and the height of the
 * wall (`core/sizes.js` has the arithmetic and says where each one goes). Its words are
 * on the floor in front of it, where they stay the size words are, so a picture that
 * is a stamp on the wall is still found by its name and pressed anywhere from the one
 * to the other.
 *
 * **Only what is near is drawn**, so two thousand works are as quick as twenty: the
 * wall is as long as it would be, and works are hung a screen ahead and taken down
 * behind. The one with the keyboard on it stays up wherever the wall is scrolled to.
 *
 * It scrolls by touch, trackpad and its two buttons; Tab goes from work to work, and so
 * do the arrow keys, Home and End. */

import { agree, counted } from "./counting.js";
import { factsOf } from "./label.js";
import { picture, shapeOf } from "./picture.js";
import { el, fill } from "./render.js";
import { link } from "./router.js";
import { alongTheWall, between, mixed, realSize, wallFor } from "./sizes.js";

/* Between two works, and the least of the wall one work has, for its words: rem. */
const GAP = 3;
const LEAST = 8;

/* How far past the window works are hung, in windows. */
const AHEAD = 1;

/* Somebody 170 cm tall, from behind: a coat, one hand in its pocket, the weight on one
 * leg. The drawing's units are centimetres. */
const PERSON = { wide: 62, tall: 170 };
const PERSON_PATH =
  "M30.8 1.4C36 1.2 39.7 4.9 39.8 10.4C39.9 14.4 39.4 17.4 38.2 20C37.5 21.5 36.6 22.4 35.8 22.9" +
  "C35.6 24.4 36 25.4 37.2 26C39.6 27.2 43 28 46.4 29.4C50.4 31 52.2 34 53.1 38.4C54.5 45.4 55.5 55 56 65" +
  "C56.4 74 56.3 82 55.7 89.4C55.6 93.4 55.2 97.4 53.6 99.4C52.4 100.8 50.8 100 50.4 98L49.8 95" +
  "C50.4 107 50.9 119 51.1 129C47 130.2 43.4 130.8 42.7 130.8C42.7 140 42.6 149 42.6 156C42.6 159.4 43.4 161.6 45.2 163.4" +
  "C47.6 165.6 50 166.8 50.4 168.6C50.5 169.6 49.8 170 48.8 170L40 170C38 170 37.2 169 37.2 167" +
  "C37.3 160 36.4 152 35.7 146C35 140.6 34.5 136 34.2 131.4L30.7 131.4C30.4 140 30 148 29.5 156" +
  "C29.3 160 29.5 164 29.5 167.4C29.5 169.2 28.7 170 27.1 170L18.9 170C17.1 170 16.5 169 16.9 167.4" +
  "C17.5 165 18.9 163 19.1 160C19.3 152 19.1 141 18.9 131C15.6 130.6 12.4 130 10.6 129.2C11 117 11.8 105 13 93.4" +
  "C10 91 7 86 6 79.4C5 72 6 60.4 7.4 50C8.4 43 9.2 37.8 10.6 34.6C12 31.6 15 29.8 18.6 28.4C21.4 27.3 23.6 26.8 24.8 26" +
  "C25.8 25.3 26 24.2 25.8 22.9C24.6 22.4 23.4 21.6 22.6 19.8C21.6 17.4 21.2 14.2 21.3 10.6C21.5 5.2 25.2 1.6 30.8 1.4Z" +
  "M15.4 55C14.4 62 13.6 69 13.6 74.6C13.7 79 14.3 82 15.2 84C16.4 75 16.6 64 15.4 55ZM47.4 55C48.8 66 49.6 78 49.7 92" +
  "C48.4 80 47.2 67 47.4 55Z";

function visitor() {
  const node = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  node.setAttribute("viewBox", `0 0 ${PERSON.wide} ${PERSON.tall}`);
  node.setAttribute("class", "scale-visitor");
  node.setAttribute("aria-hidden", "true");
  const outline = document.createElementNS("http://www.w3.org/2000/svg", "path");
  outline.setAttribute("d", PERSON_PATH);
  outline.setAttribute("fill-rule", "evenodd");
  node.append(outline);
  return node;
}

/* The works that cannot be hung to scale, said rather than left out in silence. */
function unmeasured(count, all) {
  if (!count) return null;
  const words =
    count === all
      ? "Nobody has recorded how big any of these are, so none can be shown at its real size."
      : `${counted(count, "work")} ${agree(count, "is", "are")} not here, because nobody has recorded how big ${agree(count, "it is", "they are")}.`;
  return el("p", { class: "scale-unmeasured", text: words });
}

/* `opens(work)` is the address a work opens; `onAlong(px)` is told where the wall has
 * been scrolled to. */
export function wallAtScale(all, { opens = (work) => ({ view: "work", id: work.artwork_id }), onAlong = () => {} } = {}) {
  const measured = all.map((work) => ({ work, size: realSize(work, shapeOf(work)) })).filter(({ size }) => size);
  const hung = mixed(measured.map(({ size }) => size)).map((at) => measured[at]);
  const note = unmeasured(all.length - hung.length, all.length);
  if (!hung.length) return { node: el("div", { class: "scale" }, [note]), works: [], moves: [], hang: () => {} };

  const high = wallFor(hung.map(({ size }) => size));
  const list = el("ul", { "aria-label": "Works at their real sizes" });
  const person = visitor();
  const floor = el("div", { class: "scale-floor" });
  const run = el("div", { class: "scale-run" }, [floor, person, list]);
  const wall = el("div", { class: "scale-wall", role: "group", "aria-label": "One long wall" }, [run]);
  const back = el("button", { class: "action quiet scale-move", type: "button", "aria-label": "Back along the wall", title: "Back along the wall", text: "←" });
  const on = el("button", { class: "action quiet scale-move", type: "button", "aria-label": "Further along the wall", title: "Further along the wall", text: "→" });
  const node = el("div", { class: "scale" }, [wall, note]);

  const calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  const drawn = new Map();
  let places = null;
  let scale = 0;
  let clear = 0;
  let laidFor = "";
  let waiting = false;
  let resting = null;

  /* -- where everything is ------------------------------------------------------- */

  function measure() {
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    const inset = parseFloat(getComputedStyle(run).paddingInlineStart) || 0;
    scale = floor.offsetTop / high;
    // The person walks along with the wall, so works start past them and are brought to
    // rest clear of them.
    clear = inset + PERSON.wide * scale + GAP * rem;
    places = alongTheWall(
      hung.map(({ size }) => size.width * scale),
      { from: clear, least: LEAST * rem, gap: GAP * rem },
    );
    run.style.width = `${places.end - GAP * rem + inset}px`;
    wall.style.scrollPaddingInline = `${clear}px ${GAP * rem}px`;
    person.style.width = `${PERSON.wide * scale}px`;
    person.style.height = `${PERSON.tall * scale}px`;
    person.style.marginTop = `${floor.offsetTop - PERSON.tall * scale}px`;
  }

  function place(item, at) {
    const { width, height, foot, plinth } = hung[at].size;
    const { style } = item;
    style.left = `${places.starts[at]}px`;
    style.width = `${places.slots[at]}px`;
    style.setProperty("--wide", `${width * scale}px`);
    style.setProperty("--tall", `${height * scale}px`);
    style.setProperty("--foot", `${foot * scale}px`);
    style.setProperty("--plinth", `${plinth * scale}px`);
  }

  function hangOne(at) {
    const { work, size } = hung[at];
    const { title, artist, size: recorded } = factsOf(work);
    const item = el("li", { "data-artwork": work.artwork_id, "aria-setsize": hung.length, "aria-posinset": at + 1 }, [
      link(opens(work), { class: "scale-link" }, [
        el("span", { class: "scale-work" }, [picture(work, { alt: "", sizes: `${Math.ceil(size.width * scale)}px` })]),
        size.plinth ? el("span", { class: "scale-plinth" }) : null,
        el("span", { class: "scale-words" }, [
          el("span", { class: "scale-title", text: title }),
          artist ? el("span", { class: "visually-hidden", text: `, ${artist}, ` }) : null,
          el("span", { class: "scale-size", text: recorded }),
        ]),
      ]),
    ]);
    place(item, at);
    return item;
  }

  /* -- what is drawn --------------------------------------------------------------- */

  const heldAt = () => [...drawn].find(([, item]) => item.contains(document.activeElement));

  function draw() {
    const wide = wall.clientWidth;
    const [from, to] = between(places, wall.scrollLeft - AHEAD * wide, wall.scrollLeft + (1 + AHEAD) * wide);
    // The next work each way as well, however far off it is, for the keyboard.
    const wanted = new Set();
    for (let at = Math.max(0, from - 1); at < Math.min(hung.length, to + 1); at += 1) wanted.add(at);
    const held = heldAt();
    if (held) for (const at of [held[0] - 1, held[0], held[0] + 1]) if (hung[at]) wanted.add(at);
    for (const [at, item] of drawn) {
      if (wanted.has(at)) continue;
      item.remove();
      drawn.delete(at);
    }
    // In the wall's own order, and never moving one that is up: moving what has the
    // keyboard would take the keyboard off it.
    let before = list.firstChild;
    for (const at of [...wanted].sort((a, b) => a - b)) {
      const up = drawn.get(at);
      if (up) {
        before = up.nextSibling;
        continue;
      }
      const item = hangOne(at);
      list.insertBefore(item, before);
      drawn.set(at, item);
    }
  }

  function settle() {
    waiting = false;
    if (!wall.isConnected) return;
    draw();
    // Not disabled, which would take the keyboard off the button that got here.
    back.setAttribute("aria-disabled", String(wall.scrollLeft <= 1));
    on.setAttribute("aria-disabled", String(wall.scrollLeft >= wall.scrollWidth - wall.clientWidth - 1));
  }

  /* Told once it has come to rest, and before a work on it is opened: a browser refuses
   * an address its page rewrites on every frame. */
  const rested = () => {
    clearTimeout(resting);
    if (wall.isConnected) onAlong(wall.scrollLeft);
  };

  function hang(along = 0) {
    const first = places ? between(places, wall.scrollLeft + clear, Infinity)[0] : null;
    const past = first === null || !places.starts.length ? 0 : (wall.scrollLeft + clear - places.starts[first]) / scale;
    laidFor = `${wall.clientWidth} ${wall.clientHeight}`;
    measure();
    for (const [at, item] of drawn) place(item, at);
    // A window made wider or narrower keeps the work that was being looked at.
    wall.scrollLeft = first === null ? along : places.starts[Math.min(first, hung.length - 1)] + past * scale - clear;
    settle();
  }

  /* -- moving along it ----------------------------------------------------------------- */

  const move = (left) => wall.scrollTo({ left, behavior: calm.matches ? "auto" : "smooth" });

  /* Bring a work clear of the person and of the window's edge: its start, when it is
   * too wide to be seen whole. */
  function show(at) {
    const start = places.starts[at] - clear;
    const end = places.starts[at] + places.slots[at] + GAP * 8 - wall.clientWidth;
    if (wall.scrollLeft > start || end >= start) move(start);
    else if (wall.scrollLeft < end) move(end);
  }

  function goTo(at) {
    const to = Math.min(hung.length - 1, Math.max(0, at));
    if (!drawn.has(to)) {
      wall.scrollLeft = places.starts[to] - clear;
      draw();
    }
    drawn.get(to).querySelector("a").focus({ preventScroll: true });
  }

  wall.addEventListener("scroll", () => {
    clearTimeout(resting);
    resting = setTimeout(rested, 200);
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(settle);
  });
  wall.addEventListener("click", rested, { capture: true });
  wall.addEventListener("focusin", (event) => {
    const held = heldAt();
    // Not for a press: the wall would move from under the finger between down and up.
    if (!held || !event.target.matches(":focus-visible")) return;
    draw();
    show(held[0]);
  });
  wall.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    const held = heldAt();
    if (!held) return;
    const to = { ArrowRight: held[0] + 1, ArrowLeft: held[0] - 1, Home: 0, End: hung.length - 1 }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    goTo(to);
  });
  back.addEventListener("click", () => move(wall.scrollLeft - (wall.clientWidth - clear)));
  on.addEventListener("click", () => move(wall.scrollLeft + (wall.clientWidth - clear)));

  new ResizeObserver(() => {
    if (places && wall.clientWidth && laidFor !== `${wall.clientWidth} ${wall.clientHeight}`) hang();
  }).observe(wall);

  return { node, works: hung.map(({ work }) => work), moves: [back, on], hang };
}
