/* Choosing a work's mat, on the room it stands in.
 *
 * Each of the wall's few ready mats and the work's own derived colour is a named
 * swatch. Choosing one turns the whole room to it at once, and nothing is recorded
 * until *Use this mat*; *Keep the current mat* turns the room back. The previous
 * colour is kept by the store, so a choice is never lost.
 *
 * **The derivation is offered only when it would change the mat**: an option that does
 * nothing is a press that teaches a person the control lies.
 *
 * ***Ask for three…* is the one choice that spends**, so it carries its tier and is the
 * only one that does. It asks the vision model for colours to try, which join the
 * swatches and preview the same way; the server keeps the offer, so a pick sends only
 * which one, and is recorded with the model's own reason. Asking again is a new paid
 * call, whose colours replace the last ones. A server with no key cannot ask, and the
 * line under it says so.
 *
 * **The choices open in the room, under the picture, and not in a dialog**: a dialog
 * lays its backdrop over the very picture the colour is being tried on. */

import { attempt } from "./acting.js";
import { api } from "./api.js";
import { counted } from "./counting.js";
import { clockTime } from "./dates.js";
import { isMatColour } from "./mat.js";
import { el, fill } from "./render.js";
import { tierMark } from "./spend.js";

/* What a mat is, in a person's words: the preset's name when it is one, else how it was
 * arrived at. The hex is the store's, and stays behind `?debug`. */
function matName(mat, presets) {
  const preset = presets.find((one) => one.hex_rgb === mat.hex_rgb);
  if (preset) return preset.label;
  if (mat.method === "derived" || mat.method === "dominant_color_fallback") return "From the picture";
  if (mat.method === "vision_model") return "Chosen by the vision model";
  if (mat.method === "manual") return "Set by hand";
  // A method this client does not know yet: said as unknown rather than passed off as
  // a person's choice.
  return "Chosen another way";
}

/* How each of an offer's colours is named among the swatches, by its index. */
const OFFER_ORDINALS = ["first", "second", "third"];

/* A mat choice as a sentence names it: its own words where it carries them, else its
 * label, lowered. */
function said(option) {
  return option.said || option.label.toLowerCase();
}

/* A colour as a small square, drawn only for a colour the catalogue would hold, since
 * it becomes a style value. */
function swatch(hex) {
  return isMatColour(hex) ? el("span", { class: "mat-swatch", style: `--swatch: ${hex}`, "aria-hidden": "true" }) : null;
}

/* The control for one work: `{ node, open(trigger) }`. `current` is the mat the room
 * already stands in, `show(hex)` turns the room to a colour (null for none), and
 * `chosen(hex)` runs once a choice is recorded. `trigger` is what the keyboard goes back
 * to when the choices fold away. */
export function matChooser(artworkId, { current, show, chosen = () => {} }) {
  const path = `/api/works/${encodeURIComponent(artworkId)}/mat`;
  const now = el("p", { class: "mat-now" });
  const body = el("div", { class: "stack" });
  const close = el("button", { class: "action quiet mat-close", type: "button", text: "Close" });
  const panel = el("div", { class: "mat-control", role: "group", "aria-label": "Choose a mat", tabindex: "-1", hidden: true }, [now, body, close]);
  const status = el("p", { class: "mat-status", "aria-live": "polite" });
  let opener = null;
  let standing = current;

  const fold = () => {
    panel.hidden = true;
    if (opener && opener.isConnected) opener.focus();
  };
  // Closed while a colour is being tried, the room goes back to the one it has.
  const leave = () => {
    show(standing);
    fold();
  };
  close.addEventListener("click", leave);
  panel.addEventListener("keydown", (event) => {
    if (event.key === "Escape") leave();
  });

  // The offer the vision model last made for this work, kept while the page is, so its
  // colours stay among the choices after one is used.
  let offered = null;

  function optionsOf(mat) {
    const options = mat.presets.map((preset) => ({ label: preset.label, hex: preset.hex_rgb, body: { preset: preset.key } }));
    if (mat.derived_hex_rgb && (!mat.current || mat.current.hex_rgb !== mat.derived_hex_rgb)) {
      options.push({ label: "From the picture", hex: mat.derived_hex_rgb, body: { derive: true } });
    }
    for (const candidate of offered ? offered.candidates : []) {
      const which = OFFER_ORDINALS[candidate.index] || "next";
      options.push({
        label: `Model's ${which} colour`,
        // How a sentence names it, where the bare label would read clipped.
        said: `the model's ${which} colour`,
        hex: candidate.hex_rgb,
        body: { offer_id: offered.offer_id, index: candidate.index },
        // The model's words, set as text: they come from outside.
        reason: candidate.reason,
        lifted: candidate.lifted_from !== null,
      });
    }
    return options;
  }

  function paint(mat) {
    standing = mat.current ? mat.current.hex_rgb : null;
    let choice = null;
    const use = el("button", { class: "action mat-use", type: "button", text: "Use this mat" });
    const keep = el("button", { class: "action quiet mat-keep", type: "button", text: "Keep the current mat" });
    const previewing = el("p", { class: "mat-previewing", "aria-live": "polite" });
    const confirm = el("div", { class: "row mat-confirm", hidden: true }, [use, keep]);
    const buttons = optionsOf(mat).map((option) => {
      const isCurrent = standing === option.hex;
      const button = el("button", { class: "action quiet mat-option", type: "button", disabled: isCurrent, "aria-pressed": "false" }, [
        swatch(option.hex),
        el("span", { text: isCurrent ? `${option.label} (current)` : option.label }),
      ]);
      button.addEventListener("click", () => {
        choice = option;
        for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
        show(option.hex);
        previewing.textContent = [
          `Showing ${said(option)}.`,
          option.reason || "",
          option.lifted ? "The model chose darker; this is the darkest mat the walls show." : "",
        ].filter(Boolean).join(" ");
        confirm.hidden = false;
      });
      return button;
    });
    keep.addEventListener("click", () => {
      choice = null;
      for (const button of buttons) button.setAttribute("aria-pressed", "false");
      show(standing);
      previewing.textContent = "";
      confirm.hidden = true;
      // The button pressed is gone with the question it answered.
      const first = buttons.find((button) => !button.disabled);
      if (first) first.focus();
    });
    use.addEventListener("click", async () => {
      const option = choice;
      if (!option) return;
      await attempt(use, `use ${said(option)} as the mat`, () => api(path, { method: "POST", body: JSON.stringify(option.body) }), {
        then: (next) => {
          paint(next);
          show(standing);
          chosen(standing);
          fold();
          status.textContent = `The mat is now ${said(option)}. The walls showing it are sent the new colour.`;
        },
      });
    });
    now.textContent = mat.current ? `Its mat now: ${matName(mat.current, mat.presets)}.` : "No mat has been chosen for it yet.";
    fill(body, el("div", { class: "row mat-options" }, buttons), previewing, confirm, askForThree(mat, buttons));
  }

  function askForThree(mat, buttons) {
    const estimate = mat.candidates_estimate;
    const cost = tierMark(estimate.tier);
    cost.id = "mat-ask-cost";
    const line = !estimate.available
      ? estimate.note
      : offered
        ? `The model's colours can be used until ${clockTime(offered.expires_at)}. Asking again is a new call.`
        : "Asks the vision model for three colours to try. Nothing is kept until you use one.";
    const ask = el("button", {
      class: "action quiet mat-ask",
      type: "button",
      text: "Ask for three…",
      disabled: !estimate.available,
      "aria-describedby": "mat-ask-cost mat-ask-line",
    });
    ask.addEventListener("click", async () => {
      await attempt(ask, "ask the vision model for three mat colours", () => api(`${path}/candidates`, { method: "POST" }), {
        then: (offer) => {
          const before = buttons.length - (offered ? offered.candidates.length : 0);
          offered = offer;
          paint(mat);
          const first = body.querySelectorAll(".mat-option")[before];
          if (first) first.focus();
          status.textContent = `The vision model offered ${counted(offer.candidates.length, "colour")}. Choose one to see it round the picture.`;
        },
      });
    });
    return el("div", { class: "stack mat-ask-row" }, [
      el("div", { class: "row" }, [ask, cost]),
      el("p", { class: "mat-ask-line", id: "mat-ask-line", text: line }),
    ]);
  }

  async function open(trigger) {
    opener = trigger;
    status.textContent = "";
    now.textContent = "Reading its mats…";
    fill(body);
    panel.hidden = false;
    // The person asked for this, and the first choice is not here yet: the keyboard
    // waits on the panel, and goes on to the choice unless it has been moved since.
    panel.focus();
    let mat;
    try {
      mat = await api(path);
    } catch (failure) {
      now.textContent = "The mats could not be read just now. Close this and open it again to try.";
      return;
    }
    if (!panel.isConnected || panel.hidden) return;
    paint(mat);
    const first = body.querySelector(".mat-option:not(:disabled)");
    if (first && document.activeElement === panel) first.focus();
  }

  return { node: el("div", { class: "mat-place" }, [panel, status]), open };
}
