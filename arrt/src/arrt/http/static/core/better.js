/* A better scan of a work already here: looked for when somebody asks, compared with the
 * picture it has, taken in its place, and gone back from.
 *
 * Drawn in two places: a part of the work's own page (`betterScans`), and under an answer of
 * Ask's that looked for several works at once (`scansOf`). `GET /api/works/{id}/better-scans`
 * says how everything stands with one, and every act answers with the same, so this draws what
 * the server says and remembers nothing of its own but which picture each work had last. It is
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
import { link } from "./router.js";

/* How long between askings, in milliseconds, and how many before it is asked seldom: a
 * search ends within a minute or two, and a fetch may wait its turn far longer. */
const ASK_AGAIN = 2000;
const PATIENCE = 60;
const ASK_SELDOM = 30_000;

/* The most works one asking may name (`MAX_WORKS_ASKED` in `services/better_scans.py`). */
const NAMED_AT_ONCE = 100;

/* What is said of a search the server has none of, since it keeps them in memory: whether
 * the museums have anything bigger is then something nobody knows. */
const LOST = "The search was lost, as happens when Arrt restarts. Look again to ask the museums.";
const NO_SEARCH = "Not looked for, or the search was lost when Arrt restarted. Ask again, or look from the work's own page.";

const underWay = (known) => known.state === "looking" || known.scans.some((scan) => scan.progress === "coming");
const sizeOf = (known) => pixelSize(known.width, known.height);
const silentWords = (silent) => (silent.length ? `${listed(silent.map(museumName))} could not be asked.` : null);
const pathOf = (artworkId) => `/api/works/${encodeURIComponent(artworkId)}`;

/* What one work's search says of itself, in a sentence or two. */
function statusWords(known) {
  if (known.state === "looking") return "Asking the museums for a bigger scan…";
  if (known.state !== "looked") return known.note || "";
  return [
    known.scans.length
      ? `Found ${counted(known.scans.length, "bigger scan")}. Yours is ${sizeOf(known)}.`
      : `No scan much bigger than yours was found. Yours is ${sizeOf(known)}.`,
    known.left_out ? `${counted(known.left_out, "bigger picture")} left out, for showing something else or not opening.` : null,
    silentWords(known.silent),
  ]
    .filter(Boolean)
    .join(" ");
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

/* The picture each work was last known to hold, by its content, since two can be of one size,
 * and for as long as the app is open: a scan can arrive while its page is not the one being
 * looked at. */
const held = new Map();

/* What became of each work whose picture was replaced, or put back, in that time. */
const became = new Map();

/* Note what a work holds, and answer whether it is another picture than it was. */
function isAnother(known) {
  const was = held.get(known.artwork_id);
  if (known.content_hash) held.set(known.artwork_id, known.content_hash);
  if (!was || !known.content_hash || was === known.content_hash) return false;
  anotherPicture(known.artwork_id);
  became.set(known.artwork_id, `Its new picture is here, ${sizeOf(known)}.`);
  return true;
}

/* Ask `read` again while `active()`, telling `told` each answer, until nothing is under way
 * or `node` has left the page. Answers a function that begins it, once at a time. */
function following(node, { read, told, active }) {
  let watching = false;
  return async () => {
    if (watching) return;
    watching = true;
    let lost = false;
    for (let asked = 1; active(); asked += 1) {
      await new Promise((resolve) => window.setTimeout(resolve, asked < PATIENCE && !lost ? ASK_AGAIN : ASK_SELDOM));
      if (!node.isConnected) break;
      try {
        told(await read());
        lost = false;
      } catch (failure) {
        lost = true;
        console.warn(`Better scans could not be asked after: ${failure.message}`);
      }
    }
    watching = false;
  };
}

/* What can be done about one work's scans, `{ find(scan), wayBack(before) }`, each drawing its
 * node. `work()` is the work as it is now, as the shared pieces read one, `told(known, words)`
 * is given what each act answered, and `rest()` is where the keyboard goes when what was
 * pressed has gone. */
function acting(artworkId, { work, told, rest }) {
  const at = pathOf(artworkId);

  const pressed = (control, act, path, body, arrived = "") =>
    attempt(control, act, () => api(`${at}/${path}`, { method: "POST", body: JSON.stringify(body) }), {
      then: (known) => {
        told(known, arrived);
        if (!control.isConnected) rest().focus({ preventScroll: true });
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
    const held = { image_id: "held", whose: "Yours", width: mine.picture.width, height: mine.picture.height, copies: copiesOf(mine) };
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

  return { find, wayBack };
}

/* The part of a work's page about better scans of it, `{ node, look(control) }`: its place,
 * empty until there is something to say. `work()` is the work as the page has it now, and
 * `changed()` is told when another picture is the one it holds. */
export function betterScans({ work, changed }) {
  const artworkId = work().artwork_id;
  const at = pathOf(artworkId);
  const status = el("p", { class: "better-said", role: "status" });
  const finds = el("ul", { class: "better-finds" });
  const earlier = el("div", { class: "better-earlier" });
  const heading = el("h2", { id: "better-scans", tabindex: "-1", text: "A better scan" });
  const part = el("section", { class: "better", "aria-labelledby": "better-scans" }, [heading, status, finds, earlier]);
  const node = el("div");
  let last = null;
  let drawn = "";
  // Whether somebody has looked from this page: that a work cannot be looked for is an
  // answer, and nobody is given it before they have asked.
  let asked = false;
  // Whether what was found, or a search under way, is gone from the server.
  let forgotten = false;
  const watch = following(node, { read: () => api(`${at}/better-scans`), told: (known) => show(known), active: () => underWay(last) });
  const acts = acting(artworkId, {
    // Its size as the server last said it, which the page's own reading may not have yet.
    work: () => ({ ...work(), picture: { width: last.width, height: last.height } }),
    told: show,
    rest: () => heading,
  });

  function show(known, arrived = "") {
    const replaced = isAnother(known);
    const lost = known.state === "not_looked" && (last?.state === "not_looked" ? forgotten : Boolean(last));
    forgotten = lost;
    last = known;
    const answered = known.state !== "not_looked" && (known.state !== "cannot" || asked);
    const appearing = part.parentNode !== node && (answered || Boolean(known.earlier));
    if (appearing) fill(node, part);
    const news = arrived || (replaced ? became.get(artworkId) : "");
    // Beside a picture that has just come, only what is still there to take is worth saying.
    const words = [news, answered && (!news || known.scans.length) ? statusWords(known) : "", lost && !news ? LOST : ""].filter(Boolean).join(" ");
    // Kept until there is something new to say, or a poll would wipe out what just came.
    const now = JSON.stringify([answered, known.state, known.scans, known.earlier, known.left_out, known.silent, known.content_hash]);
    if (now !== drawn) {
      drawn = now;
      // A live region is heard only when it is there before its words are.
      if (appearing) window.setTimeout(() => (status.textContent = words), 0);
      else if (status.textContent !== words) status.textContent = words;
      fill(finds, ...known.scans.map(acts.find));
      fill(earlier, known.earlier ? acts.wayBack(known.earlier) : null);
    }
    if (replaced) changed();
    if (underWay(known)) watch();
  }

  // What was found or kept already; a page that cannot ask says nothing of it, since
  // nobody has asked yet, and *Look for a better scan* says why when it is pressed.
  api(`${at}/better-scans`).then((known) => show(known), (failure) => console.warn(`Better scans could not be read: ${failure.message}`));

  return {
    node,
    look: (control) =>
      attempt(control, `look for a better scan of ${work().title}`, () => api(`${at}/better-scans`, { method: "POST" }), {
        then: (known) => {
          asked = true;
          show(known);
          node.scrollIntoView({ block: "nearest" });
        },
      }),
  };
}

// -- several works at once ---------------------------------------------------------------------

/* How the search for all of them stands, in a sentence or two. */
function allWords(works) {
  const asked = works.filter((known) => known.state !== "cannot");
  const looked = asked.filter((known) => known.state === "looked");
  const found = looked.filter((known) => known.scans.length).length;
  if (!asked.length) return "The museums could not be asked.";
  if (asked.some((known) => known.state === "looking")) {
    return `Asking the museums about ${counted(asked.length, "work")}…${looked.length ? ` ${looked.length} done, ${found || "none"} with a bigger scan.` : ""}`;
  }
  // Only of the works a search was finished for: of the others nobody can say, and each is named below with why.
  if (!looked.length) return `What the museums have of ${asked.length === 1 ? "it" : "them"} is not known.`;
  const all = counted(looked.length, "work");
  const silent = [...new Set(looked.flatMap((known) => known.silent))];
  return [found ? `Found bigger scans of ${found} of ${all}.` : `No much bigger scan was found of ${looked.length === 1 ? "it" : `any of ${all}`}.`, silentWords(silent)].filter(Boolean).join(" ");
}

/* What is found of `works`, `[{ artwork_id, title }]`, as it comes: a block for each with
 * something to take or to go back from, and a line for the rest. A block stays where it was
 * first drawn, and a new one goes under those there. */
export function scansOf(works) {
  const status = el("p", { class: "better-said", role: "status" });
  const blocks = el("div", { class: "better-works" });
  const rest = el("div", { class: "better-rest" });
  const node = el("section", { class: "better", "aria-label": "Bigger scans" }, [status, blocks, rest]);
  const known = new Map();
  const drawn = new Map();

  const nameOf = (work) => link({ view: "work", id: work.artwork_id }, { class: "link", text: work.title });

  function blockOf(work) {
    const id = work.artwork_id;
    const name = nameOf(work);
    const said = el("p", { class: "better-became" });
    const finds = el("ul", { class: "better-finds" });
    const earlier = el("div", { class: "better-earlier" });
    const acts = acting(id, {
      work: () => ({ artwork_id: id, title: work.title, artist: null, image: { available: true }, picture: { width: known.get(id).width, height: known.get(id).height } }),
      told: (now, words) => told([now], words),
      rest: () => name,
    });
    return {
      node: el("section", { class: "better-work", "aria-label": work.title }, [el("h3", {}, [name]), said, finds, earlier]),
      said: "",
      paint(now) {
        said.textContent = became.get(id) || `Yours is ${sizeOf(now)}.`;
        fill(finds, ...now.scans.map(acts.find));
        fill(earlier, became.has(id) && now.earlier ? acts.wayBack(now.earlier) : null);
      },
    };
  }

  function told(answers, words = "") {
    for (const now of answers) {
      isAnother(now);
      if (words) became.set(now.artwork_id, words);
      known.set(now.artwork_id, now);
      if (!drawn.has(now.artwork_id) && (now.scans.length || became.has(now.artwork_id))) {
        const block = blockOf(now);
        drawn.set(now.artwork_id, block);
        blocks.append(block.node);
      }
      const block = drawn.get(now.artwork_id);
      const says = JSON.stringify([now.scans, now.earlier, now.content_hash, became.get(now.artwork_id)]);
      if (block && block.said !== says) {
        block.said = says;
        block.paint(now);
      }
    }
    const all = [...known.values()];
    const sentence = allWords(all);
    if (status.textContent !== sentence) status.textContent = sentence;
    const without = all.filter((now) => now.state === "looked" && !drawn.has(now.artwork_id));
    const unknown = new Map();
    for (const now of all) {
      const why = now.state === "not_looked" ? NO_SEARCH : now.state === "cannot" || now.state === "broke" ? now.note : null;
      if (why && !became.has(now.artwork_id)) unknown.set(why, [...(unknown.get(why) || []), now]);
    }
    const names = (some) => some.flatMap((now, at) => (at ? [at === some.length - 1 ? " and " : ", ", nameOf(now)] : [nameOf(now)]));
    const lines = JSON.stringify([without.map((now) => now.artwork_id), [...unknown].map(([note, some]) => [note, some.length])]);
    if (rest.dataset.lines !== lines) {
      rest.dataset.lines = lines;
      fill(
        rest,
        without.length && without.length < all.length ? el("p", {}, ["Nothing much bigger of ", ...names(without), "."]) : null,
        ...[...unknown].map(([note, some]) => el("p", {}, [...names(some), `: ${note}`])),
      );
    }
    if (all.some(underWay)) watch();
  }

  const read = async (some) => {
    const lots = [];
    for (let from = 0; from < some.length; from += NAMED_AT_ONCE) lots.push(some.slice(from, from + NAMED_AT_ONCE));
    const answers = await Promise.all(lots.map((lot) => api(`/api/better-scans?${new URLSearchParams(lot.map((work) => ["artwork_id", work.artwork_id]))}`)));
    return answers.flatMap((answer) => answer.works);
  };
  const waitedFor = () => [...known.values()].filter(underWay);
  const watch = following(node, { read: () => read(waitedFor()), told: (answers) => told(answers), active: () => waitedFor().length > 0 });
  status.textContent = `Asking the museums about ${counted(works.length, "work")}…`;
  read(works).then(
    (answers) => told(answers),
    (failure) => {
      console.warn(`Bigger scans could not be read: ${failure.message}`);
      status.textContent = "What the museums have could not be read just now. Each work's own page can look again.";
    },
  );
  return node;
}
