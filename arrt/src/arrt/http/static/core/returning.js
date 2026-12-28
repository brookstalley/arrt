/* Going back to where a page was left.
 *
 * `leaving(opener)` says where a person is: how far down, and which link they are going by
 * and where in the window it stood. `putBack(place)` puts them there again as the page is
 * drawn: the link they left by under their eye, where it was, with the keyboard on it.
 *
 * **A page is drawn before all of it is there.** Its pictures are hung as their width is
 * known, and whole parts of it are asked for after it is drawn, some of them over the one
 * a person is going back to. So the page is given at once the height it had, which is what
 * lets it be scrolled there, and the place is then held while the rest comes in: the link
 * is looked for until it is there, and kept still while what is over it grows.
 *
 * **It is let go the moment anybody does anything**, or the page has stopped changing, and
 * never held past `LONGEST`. Shared by every page, because every page can be gone back to
 * and none should have to know when it has finished arriving. */

/* How long a place that is found is held after the last of the page has come, in
 * milliseconds; how long one that is not found is looked for then; and the most either is. */
const SETTLES = 1000;
const SOUGHT = 3000;
const LONGEST = 20000;

/* What a person does first: any of these, and the page is theirs. */
const ACTS = ["wheel", "touchstart", "pointerdown", "keydown"];

const page = () => document.getElementById("view");

/* Where a person is as they leave by `opener`, or by the link that has the focus. The link
 * is its address and which of the links carrying it: a card can reach one work by its
 * picture and by its title, and the one that was used is the one to go back to. */
export function leaving(opener) {
  const view = page();
  const candidate = opener || document.activeElement;
  const left = candidate && candidate.matches && candidate.matches("a[href]") && view.contains(candidate) ? candidate : null;
  const place = { scrollY: window.scrollY, height: view.offsetHeight, opened: null };
  if (left) {
    const href = left.getAttribute("href");
    place.opened = { href, index: linksTo(href).indexOf(left), top: left.getBoundingClientRect().top };
  }
  return place;
}

const linksTo = (href) => [...page().querySelectorAll("a[href]")].filter((node) => node.getAttribute("href") === href);

/* The link a page was left by, on that page drawn again. One in a list that was open then
 * and is closed now is in the list opened. */
function openedLink(opened) {
  if (!opened || !opened.href) return null;
  const same = linksTo(opened.href);
  const link = same[opened.index] || same[0] || null;
  for (let around = link && link.closest("details:not([open])"); around; around = around.parentElement.closest("details:not([open])")) around.open = true;
  return link;
}

/* The holding that is going on, if one is. */
let holding = null;

/* The page is going, or somebody has taken it: nothing is held any more. */
export function letGo() {
  if (holding) holding.end();
  holding = null;
}

/* The page being drawn is not the one that was: it has no height but its own. */
export function forgetHeight() {
  letGo();
  page().style.minHeight = "";
}

/* What lays a page out in script says so here, and is run before anybody is put back on
 * one: it would otherwise wait for the browser to measure, and the page be seen to move. */
const layouts = [];

export function laysOut(lay) {
  layouts.push(lay);
}

/* Put a person back at `place`, as `leaving` said it, on a page of which the first part has
 * just been drawn. It is scrolled now if the link they left by is there already, or the
 * page reaches as far as they were, and otherwise when `drawn` says that the rest of it is
 * there: a page that says it is loading says so at its top. `from` is what had the focus as the page began to be drawn; a person who has
 * moved it since keeps it where they put it. */
export function putBack({ scrollY, height, opened }, from) {
  letGo();
  const view = page();
  if (height) view.style.minHeight = `${height}px`;
  const began = performance.now();
  const acts = new AbortController();
  let quietSince = began;
  let drawn = false;
  let ended = false;
  let link = null;
  let at = null; // how far down the page the link is
  let tall = null; // how far down what has been drawn reaches
  let stands = window.scrollY; // where this has scrolled to

  const go = (to) => {
    window.scrollTo(0, to);
    stands = window.scrollY;
  };
  const foot = () => (view.lastElementChild ? view.lastElementChild.getBoundingClientRect().bottom + window.scrollY : 0);
  /* Look at the page again, and answer whether it is still this module's to move. */
  const place = () => {
    if (link && !link.isConnected) link = null;
    if (!link) {
      link = openedLink(opened);
      at = null;
      if (link && leftAlone(from)) link.focus({ preventScroll: true });
    }
    const reaches = foot();
    const down = link ? link.getBoundingClientRect().top + window.scrollY : null;
    const moved = link ? at === null || Math.abs(down - at) >= 1 : tall === null || Math.abs(reaches - tall) >= 1;
    at = down;
    tall = reaches;
    if (moved) {
      quietSince = performance.now();
      if (link) go(Number.isFinite(opened.top) ? down - opened.top : scrollY);
      else go(drawn || reaches > scrollY + window.innerHeight / 2 ? scrollY : 0);
      return true;
    }
    // Scrolled by something else than this, which is somebody going where they please.
    return Math.abs(window.scrollY - stands) < 2;
  };
  const watch = () => {
    if (ended) return;
    const now = performance.now();
    if (!drawn || view.querySelector("[data-waiting]")) quietSince = now;
    if (!place() || now - quietSince > (link ? SETTLES : SOUGHT) || now - began > LONGEST) letGo();
    else requestAnimationFrame(watch);
  };
  holding = {
    end() {
      ended = true;
      acts.abort();
      // The height it was given goes, all but what the window is over now: the page would
      // otherwise jump as it went.
      const bottom = window.scrollY + window.innerHeight;
      view.style.minHeight = foot() < bottom ? `${window.innerHeight - view.getBoundingClientRect().top}px` : "";
    },
  };
  for (const act of ACTS) window.addEventListener(act, letGo, { signal: acts.signal, passive: true, capture: true });
  for (const lay of layouts) lay();
  place();
  requestAnimationFrame(watch);

  return {
    /* All that the page waits for is drawn. Answers whether the link has been found. */
    drawn() {
      drawn = true;
      if (!ended && !link) {
        go(scrollY);
        place();
      }
      return Boolean(link);
    },
  };
}

/* Whether nobody has moved the focus since `from` had it: it is there still, or what had
 * it has gone. */
export function leftAlone(from) {
  const now = document.activeElement;
  return !now || now === document.body || now === page() || now === from;
}
