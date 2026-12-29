/* A better scan of a work already here: looked for when somebody asks, compared with the
 * picture it has, taken in its place, and gone back from.
 *
 * `GET /api/works/{id}/better-scans` says how everything stands, and every act answers with
 * the same, so this draws what the server says and remembers nothing of its own. It is
 * asked again while a search or a fetch is under way, and only then.
 *
 * **Nothing is taken without a press, and some presses come after a look.** A museum's own
 * scan of the same picture has *Take this one*. Any other has *Compare with yours…*
 * alone (`needs_comparing`), which lays the two one on another (`core/comparing.js`), and
 * the taking is in there; the server refuses it otherwise.
 *
 * **Nothing somebody is standing on is replaced under them**: the status is one node whose
 * words change only when what they say does, and the finds are drawn again only when they
 * have changed. A poll never moves the keyboard (`accessibility-spec.md`). */

import { attempt } from "./acting.js";
import { anotherPicture } from "./addresses.js";
import { api } from "./api.js";
import { pixelSize } from "./badges.js";
import { compare } from "./comparing.js";
import { counted, listed } from "./counting.js";
import { copiesOf, picture } from "./picture.js";
import { museumName } from "./providers.js";
import { el, fill } from "./render.js";

/* How long between askings, in milliseconds, and how many before it is asked seldom: a
 * search ends within a minute or two, and a fetch may wait its turn far longer. */
const ASK_AGAIN = 2000;
const PATIENCE = 60;
const ASK_SELDOM = 30_000;

const underWay = (known) => known.state === "looking" || known.scans.some((scan) => scan.progress === "coming");
const sizeOf = (known) => pixelSize(known.width, known.height);

/* What the search says of itself, in a sentence or two. */
function statusWords(known) {
  if (known.state === "looking") return "Asking the museums for a bigger scan…";
  if (known.state !== "looked") return known.note || "";
  const words = [
    known.scans.length
      ? `Found ${counted(known.scans.length, "bigger scan")}. Yours is ${sizeOf(known)}.`
      : `No scan much bigger than yours was found. Yours is ${sizeOf(known)}.`,
  ];
  if (known.left_out) words.push(`${counted(known.left_out, "bigger picture")} left out, for showing something else or not opening.`);
  if (known.silent.length) words.push(`${listed(known.silent.map(museumName))} could not be asked.`);
  return words.join(" ");
}

/* Why a scan has to be looked at beside the one that is here. */
const whyCompare = (scan) => (scan.same_picture ? "Anybody can put a picture there, so compare it before you take it." : "Arrt can't tell if it is the same picture, so compare it before you take it.");

/* What has become of a scan that was taken, or null for one that was not. */
function progressWords(scan) {
  const why = scan.detail ? `: ${scan.detail}` : ".";
  if (scan.progress === "coming") return scan.detail ? `Not here yet${why}` : "On its way. It replaces yours if it comes back whole and bigger.";
  if (scan.progress === "failed") return `It could not be fetched${why}`;
  if (scan.progress === "not_better") return "It came back no bigger than yours, or not whole, so nothing was changed.";
  return null;
}

/* The size of the picture each work was last known to hold, for as long as the app is open:
 * a scan can arrive while its page is not the one being looked at. */
const sizes = new Map();

/* Note what a work holds, and answer whether it is another picture than it was. */
function isAnother(known) {
  const size = `${known.width}×${known.height}`;
  const was = sizes.get(known.artwork_id);
  sizes.set(known.artwork_id, size);
  if (!was || was === size) return false;
  anotherPicture(known.artwork_id);
  return true;
}

/* The part of a work's page about better scans of it, `{ node, look(control) }`: its place,
 * empty until there is something to say. `work()` is the work as the page has it now, and
 * `changed()` is told when another picture is the one it holds. */
export function betterScans({ work, changed }) {
  const at = `/api/works/${encodeURIComponent(work().artwork_id)}`;
  const status = el("p", { class: "better-said", role: "status" });
  const finds = el("ul", { class: "better-finds" });
  const earlier = el("div", { class: "better-earlier" });
  const heading = el("h2", { id: "better-scans", tabindex: "-1", text: "A better scan" });
  const part = el("section", { class: "better", "aria-labelledby": "better-scans" }, [heading, status, finds, earlier]);
  const node = el("div");
  let last = null;
  let drawn = "";
  let watching = false;

  function show(known, arrived = "") {
    const replaced = isAnother(known);
    last = known;
    const appearing = part.parentNode !== node && (known.state !== "not_looked" || Boolean(known.earlier));
    if (appearing) fill(node, part);
    const words = [arrived || (replaced ? `Its new picture is here, ${sizeOf(known)}.` : ""), statusWords(known)].filter(Boolean).join(" ");
    // Kept until there is something new to say, or a poll would wipe out what just came.
    const now = JSON.stringify([known.state, known.scans, known.earlier, known.left_out, known.silent, known.width]);
    if (now !== drawn) {
      drawn = now;
      // A live region is heard only when it is there before its words are.
      if (appearing) window.setTimeout(() => (status.textContent = words), 0);
      else if (status.textContent !== words) status.textContent = words;
      fill(finds, ...known.scans.map(find));
      fill(earlier, known.earlier ? wayBack(known.earlier) : null);
    }
    if (replaced) changed();
    if (underWay(known)) watch();
  }

  /* Ask again until nothing is under way, or the page is gone. One at a time. */
  async function watch() {
    if (watching) return;
    watching = true;
    let lost = 0;
    for (let asked = 1; underWay(last); asked += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, asked < PATIENCE && !lost ? ASK_AGAIN : ASK_SELDOM));
      if (!node.isConnected) break;
      try {
        show(await api(`${at}/better-scans`));
        lost = 0;
      } catch (failure) {
        lost += 1;
        console.warn(`Better scans could not be asked after: ${failure.message}`);
      }
    }
    watching = false;
  }

  const pressed = (control, act, path, body, arrived = "") =>
    attempt(control, act, () => api(`${at}/${path}`, { method: "POST", body: JSON.stringify(body) }), {
      then: (known) => {
        show(known, arrived);
        // The control that was pressed is gone from the page, and the keyboard with it.
        if (!control.isConnected) heading.focus({ preventScroll: true });
      },
    });

  const take = (control, scan, compared) => pressed(control, `take the scan from ${museumName(scan.provider)}`, `better-scans/${encodeURIComponent(scan.key)}`, { compared });

  /* A find as the comparing dialog and the shared picture read a scan. */
  const asScan = (scan) => {
    const src = `${at}/better-scans/${encodeURIComponent(scan.key)}/picture`;
    return { image_id: scan.key, provider: scan.provider, width: scan.width, height: scan.height, copies: { src, srcset: null, large: `${src}?size=large`, full: `${src}?size=large`, pixels: null } };
  };

  function compareWithYours(control, scan) {
    const mine = work();
    const held = { image_id: "held", whose: "Yours", width: last.width, height: last.height, copies: copiesOf(mine) };
    const theirs = asScan(scan);
    compare({ work: { title: mine.title, artist: mine.artist } }, [held, theirs], { showing: theirs, trigger: control, keepWords: "Take the bigger one", keep: () => take(control, scan, true) });
  }

  function find(scan) {
    const whose = museumName(scan.provider);
    const became = progressWords(scan);
    const again = scan.progress === "failed";
    const size = pixelSize(scan.width, scan.height);
    const comparing = el("button", {
      class: scan.needs_comparing && !became ? "action" : "action quiet",
      type: "button",
      text: "Compare with yours…",
      "aria-label": `Compare the scan from ${whose} with yours`,
      "aria-haspopup": "dialog",
      onclick: () => compareWithYours(comparing, scan),
    });
    const taking = el("button", {
      class: "action",
      type: "button",
      text: again ? "Try again" : "Take this one",
      "aria-label": again ? `Try again to take the scan from ${whose}` : `Take the scan from ${whose}, ${size}`,
      onclick: () => take(taking, scan, false),
    });
    const offered = scan.progress === "offered" || again;
    return el("li", { class: "better-find" }, [
      picture({ title: scan.title, copies: asScan(scan).copies, image_width: scan.width, image_height: scan.height, image: { available: true } }, { alt: `${scan.title}, from ${whose}`, sizes: "14rem" }),
      el("div", { class: "better-words" }, [
        el("p", { class: "better-size", text: size }),
        el("p", { class: "better-whose", text: whose }),
        became ? el("p", { class: "better-became", text: became }) : null,
        !became && scan.needs_comparing ? el("p", { class: "better-became", text: whyCompare(scan) }) : null,
        offered ? el("div", { class: "better-acts" }, [scan.needs_comparing ? null : taking, comparing]) : null,
      ]),
    ]);
  }

  function wayBack(before) {
    const size = pixelSize(before.width, before.height);
    const back = el("button", {
      class: "action quiet",
      type: "button",
      text: "Go back to it",
      "aria-label": `Go back to the picture it had before, ${size}`,
      onclick: () => pressed(back, "go back to the picture it had before", "earlier-image", {}, `The picture it had before is back, ${size}.`),
    });
    return el("p", {}, [`The picture it had before, ${size}, is kept until its picture is next replaced. `, back]);
  }

  // What was found or kept already; a page that cannot ask says nothing of it, since
  // nobody has asked yet, and *Look for a better scan* says why when it is pressed.
  api(`${at}/better-scans`).then((known) => show(known), (failure) => console.warn(`Better scans could not be read: ${failure.message}`));

  return {
    node,
    look: (control) =>
      attempt(control, `look for a better scan of ${work().title}`, () => api(`${at}/better-scans`, { method: "POST" }), {
        then: (known) => {
          show(known);
          node.scrollIntoView({ block: "nearest" });
        },
      }),
  };
}
