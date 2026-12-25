/* Get: the one acquiring act, on any selection of works the library does not hold.
 *
 * Ruling 3 of `ia-proposal.md` dissolved Add New into this: a curator who has found
 * works on the Artist page or the results page ticks them and gets them, and a work's
 * own page gets that one. Each work is named by its Wikidata item, which is what the
 * server asks the image sources by.
 *
 * **The page stays where it is.** Getting takes minutes, so the control says what
 * started, in its live region, with a link to the run; Queue lists it too. A held
 * row offers no tick box, because the library already has it, so the only skips the
 * curator hears about are the server's: an item already being got, or one Wikidata
 * does not have.
 *
 * **Every Get names where its accepted works go**, beside the button that
 * starts it (in the dialog a selection's *Get N works…* opens): *Add to*,
 * the default theme first and selected, then every other theme, then *New
 * theme…* (`build-plan-topics-and-destinations.md`, the owner's rulings of
 * 2026-10-02). A caller's name that is no theme yet, such as a Topic page's
 * topic, is offered just before *New theme…*, as "<name> (new theme)", and
 * chosen. The default sends no
 * `theme_id`, so a run's destination is null
 * exactly when its works go to the default. A new theme is created by the
 * client's own `POST /api/themes` before the Get starts, never by the Get: the
 * binding that starts a Get does not branch on whether its theme exists.
 *
 * **Except on Ask's work card** (the owner, 2026-10-09): there a Get goes to
 * the default theme with no *Add to* and no tier beside it, since a poster has
 * no room for either and a Get is free. Where the works went is still said, in
 * the sentence a Get leaves. */

import { api } from "./api.js";
import { agree, counted, number } from "./counting.js";
import { attempt } from "./acting.js";
import { openPanel } from "./editing.js";
import { askFor, unaskedWords } from "./gets.js";
import { el, fill } from "./render.js";
import { tierMark } from "./spend.js";
import { link } from "./router.js";

/* The select's values for *New theme…* and for a caller's name that is no theme
 * yet. Theme ids are UUIDs, and the default theme's option has the empty value,
 * so neither can collide with these, or these with each other. */
const NEW_THEME = "new";
const OFFERED = "offered";

/* Ids for the label-to-control pairs, unique however many controls a page has. */
let controls = 0;

/* Two names for one theme, by the rule that a name already taken joins that
 * theme: the curator's spacing and capitals are not a second theme. */
function sameName(one, other) {
  return one.trim().toLowerCase() === other.trim().toLowerCase();
}

/* *Add to*: where the accepted works of a Get go.
 *
 * `defaultName` is a caller's suggestion, such as a Topic page's topic. Given,
 * the theme of that name is selected if there is one (the owner's ruling: a
 * name that is already a theme joins it), and otherwise the name is offered as
 * an option of its own, "<name> (new theme)", and selected. Not given, the
 * default theme is selected. *New theme…* is for some other name, so its field
 * starts empty and is shown only while *New theme…* is chosen; like it, the
 * field follows the select in reading and tab order, and is not focused for
 * the curator, since a select fires its change as the keyboard moves through it.
 *
 * `resolve()` answers `{ themeId, name }` for the Get about to start: a null
 * `themeId` for the default, which the request then leaves out. An offered or
 * typed name is created here, first, and stays selected, so a second Get from
 * the same control joins it rather than making another. */
function destinationControl({ defaultName = null } = {}) {
  controls += 1;
  const pickerId = `get-into-${controls}`;
  const nameId = `get-into-name-${controls}`;
  const picker = el("select", { id: pickerId }, [el("option", { value: "", text: "Reading themes…" })]);
  const name = el("input", { type: "text", id: nameId, autocomplete: "off" });
  const naming = el("div", { class: "field", hidden: true }, [el("label", { for: nameId, text: "New theme's name" }), name]);
  let themes = [];
  // The caller's name while it is no theme: offered until it is made.
  let offered = null;
  const showNaming = () => {
    naming.hidden = picker.value !== NEW_THEME;
  };
  picker.addEventListener("change", showNaming);

  const option = (theme) => el("option", { value: theme.is_default ? "" : theme.theme_id, text: theme.name });
  const paint = () => {
    const fallback = themes.find((theme) => theme.is_default);
    fill(
      picker,
      // With no default, a Get left here joins no theme, and the option says so.
      fallback ? option(fallback) : el("option", { value: "", text: "No theme (none is the default)" }),
      ...themes.filter((theme) => !theme.is_default).map(option),
      offered ? el("option", { value: OFFERED, text: `${offered} (new theme)` }) : null,
      el("option", { value: NEW_THEME, text: "New theme…" }),
    );
  };

  const loaded = api("/api/themes").then((listing) => {
    themes = listing.themes.map((placement) => placement.theme);
    const taken = defaultName ? themes.find((theme) => sameName(theme.name, defaultName)) : null;
    if (defaultName && !taken) offered = defaultName;
    paint();
    if (taken) picker.value = taken.is_default ? "" : taken.theme_id;
    if (offered) picker.value = OFFERED;
    showNaming();
  });
  // The server's reason is said when the Get is pressed, beside the Get,
  // since `resolve` awaits this. Caught here as well, so the select does not go
  // on saying it is reading and a listing nobody has asked about yet is not an
  // unhandled rejection.
  loaded.catch(() => fill(picker, el("option", { value: "", text: "The themes could not be read" })));

  /* The theme by this name, made first if there is none, then selected. Once
   * made, the offered name is a theme like any other and is no longer offered. */
  async function intoNamed(wanted) {
    const taken = themes.find((theme) => sameName(theme.name, wanted));
    if (taken) {
      picker.value = taken.is_default ? "" : taken.theme_id;
      showNaming();
      return { themeId: taken.is_default ? null : taken.theme_id, name: taken.name };
    }
    const created = await api("/api/themes", { method: "POST", body: JSON.stringify({ name: wanted }) });
    themes.push(created);
    if (offered && sameName(offered, created.name)) offered = null;
    paint();
    picker.value = created.theme_id;
    showNaming();
    return { themeId: created.theme_id, name: created.name };
  }

  async function resolve() {
    await loaded;
    if (picker.value === OFFERED) return intoNamed(offered);
    if (picker.value === NEW_THEME) return intoNamed(name.value);
    if (picker.value === "") {
      const fallback = themes.find((theme) => theme.is_default);
      return { themeId: null, name: fallback ? fallback.name : null };
    }
    const chosen = themes.find((theme) => theme.theme_id === picker.value);
    return { themeId: chosen.theme_id, name: chosen.name };
  }

  return {
    node: el("div", { class: "row get-into" }, [
      el("div", { class: "field" }, [el("label", { for: pickerId, text: "Add to" }), picker]),
      naming,
    ]),
    resolve,
  };
}

/* The default theme, with nothing to choose: `resolve()` as `destinationControl`'s
 * answers for its first option. The themes are read when the Get is pressed, and
 * one that cannot read them starts nothing, as the control's does. */
function defaultDestination() {
  return {
    node: null,
    async resolve() {
      const listing = await api("/api/themes");
      const fallback = listing.themes.map((placement) => placement.theme).find((theme) => theme.is_default);
      return { themeId: null, name: fallback ? fallback.name : null };
    },
  };
}

/* Why the server left an item out, as a clause after "N works" or "1 work". The keys
 * are `SkipReason`'s values, held to it by the vocabulary test. */
export const SKIP_WORDS = {
  held: ["is already in your collection", "are already in your collection"],
  being_got: ["is already being got", "are already being got"],
  in_review: ["is already waiting for review", "are already waiting for review"],
  not_found: ["is not a work Wikidata has", "are not works Wikidata has"],
  kept: ["was waiting for review, and is yours now", "were waiting for review, and are yours now"],
};

/* What a Get did, in a few sentences: what started and into which theme, what was
 * left out, and what the server was not asked for. `into` is the theme's name, or
 * null when no theme is the default and the Get named none. */
export function getSentence(asked, outcome, into) {
  const { runs, skipped, unasked } = outcome;
  const started = asked - skipped.length - unasked.length;
  const lead = runs.length ? `Getting ${counted(started, "work")} into ${into || "no theme"}.` : "Nothing was started.";
  const reasons = Object.keys(SKIP_WORDS)
    .map((reason) => [reason, skipped.filter((entry) => entry.reason === reason).length])
    .filter(([, count]) => count > 0)
    .map(([reason, count]) => `${number(count)} ${agree(count, ...SKIP_WORDS[reason])}`);
  return [lead, reasons.length ? `Left out: ${reasons.join("; ")}.` : null, unasked.length ? unaskedWords(outcome) : null].filter(Boolean).join(" ");
}

/* Ask for these items, into the theme `destination` resolves to, and show what
 * happened in `status`, a live region. `started` runs once the Get has answered
 * and before the keyboard moves to the sentence: a dialog the Get was asked
 * from closes there, so its handing focus back to its opener does not take the
 * keyboard from the sentence. */
async function getAndSay(qids, status, destination, { started = () => {} } = {}) {
  const into = await destination.resolve();
  const outcome = await askFor(qids, { themeId: into.themeId });
  started();
  const { runs } = outcome;
  const opens = (run, at) => link({ view: "get", id: run.run_id }, { class: "link", text: runs.length === 1 ? "Open the Get" : `Open Get ${at + 1} of ${runs.length}` });
  fill(status, el("span", { text: getSentence(qids.length, outcome, into.name) }), ...runs.flatMap((run, at) => [" ", opens(run, at)]));
  status.focus();
  return outcome;
}

function aStatus() {
  return el("p", { class: "muted get-status", "aria-live": "polite", tabindex: "-1" });
}

/* A selection of registry works and the control that gets them.
 *
 * `box(qid, title)` makes the tick box for one row; `node` is the control:
 * *Get 3 works…*, disabled while nothing is ticked, and the sentence a Get
 * leaves. It sits in the page's toolbar with the rest of the selection's acts
 * (`core/selecting.js`), so *Add to* and the tier are in the dialog it opens,
 * whose button is the Get, as *Add to theme…*'s are: in a toolbar that sticks
 * while the list scrolls, a picker and its name field took rows of the screen.
 * A Get clears the ticks of what it asked for, since those works are now being got, and
 * leaves the rest ticked to be asked for again. `defaultName` is
 * passed on to *Add to*. `onChange` is told how many are ticked whenever that
 * changes, including when a Get clears them, so the selection around this
 * control counts them without keeping a second copy of the ticks. */
export function getSelection({ defaultName = null, onChange = () => {} } = {}) {
  const chosen = new Map();
  const status = aStatus();
  const destination = destinationControl({ defaultName });
  // Quiet: it opens the choice and commits nothing; the dialog's Get does.
  const opener = el("button", { class: "action quiet get-open", type: "button", "aria-haspopup": "dialog" });
  const button = el("button", { class: "action get-confirm", type: "button" });
  let panel = null;
  const settle = () => {
    opener.disabled = chosen.size === 0;
    opener.textContent = chosen.size ? `Get ${counted(chosen.size, "work")}…` : "Get…";
    button.disabled = chosen.size === 0;
    button.textContent = chosen.size ? `Get ${counted(chosen.size, "work")}` : "Get";
    onChange(chosen.size);
  };
  // Cancel and Escape leave the keyboard on the opener: the platform's dialog
  // hands focus back to what opened it as it closes.
  opener.addEventListener("click", () => {
    panel = openPanel({
      title: `Get ${counted(chosen.size, "work")}`,
      // Free by construction: a Get has no model phase, and the image sources
      // it asks charge nothing (`api-contract.md` § `POST /api/gets`).
      body: [destination.node, tierMark("free")],
      actions: [button],
      closeLabel: "Cancel",
      onClose: () => (panel = null),
    });
  });
  button.addEventListener("click", () => {
    const qids = [...chosen.keys()];
    attempt(button, `get ${counted(qids.length, "work")}`, async () => {
      button.disabled = true;
      try {
        const { unasked } = await getAndSay(qids, status, destination, { started: () => panel && panel.close() });
        for (const [qid, box] of chosen) {
          if (unasked.includes(qid)) continue;
          box.checked = false;
          chosen.delete(qid);
        }
      } finally {
        settle();
      }
    });
  });
  settle();
  return {
    node: el("div", { class: "row get-control" }, [opener, status]),
    box(qid, title) {
      const box = el("input", { type: "checkbox", "aria-label": `Select ${title} to get` });
      box.addEventListener("change", () => {
        if (box.checked) chosen.set(qid, box);
        else chosen.delete(qid);
        settle();
      });
      return box;
    },
  };
}

/* *Get this work*, for the page of one work the library does not hold. `bare`
 * is Ask's card: into the default theme, with no *Add to* and no tier. `quiet`, beside
 * a *Keep*, which is then the page's one filled act. */
export function getOne(qid, { defaultName = null, bare = false, quiet = false } = {}) {
  const status = aStatus();
  const destination = bare ? defaultDestination() : destinationControl({ defaultName });
  const button = el("button", { class: quiet ? "action quiet" : "action", type: "button", text: "Get this work" });
  button.addEventListener("click", () =>
    attempt(button, "get this work", async () => {
      button.disabled = true;
      try {
        const outcome = await getAndSay([qid], status, destination);
        // Got once, it stays got: a second press would only be skipped as being got.
        button.disabled = outcome.runs.length > 0;
      } catch (failure) {
        button.disabled = false;
        throw failure;
      }
    }),
  );
  return el("div", { class: "row get-control" }, [destination.node, button, bare ? null : tierMark("free"), status]);
}
