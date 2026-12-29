/* The scans found of one work, as pictures to choose between.
 *
 * `asWork(card, scan)` is a scan as the shared pieces take a work, so a picture nobody
 * has decided on is drawn, hung and looked into as any other is. `scanStrip` lays
 * several side by side at one height, each with what is different about it: whose it is,
 * how large, and its colour beside the one Arrt would take.
 *
 * **What is said of the colour is measured**, from the pictures themselves, because two
 * reproductions of one painting differ in it more than in anything else and no museum
 * says so. It is only ever said of one beside another: which is true to the painting
 * nobody here can know. */

import { api } from "./api.js";
import { ANOTHER_PICTURE, pixelSize } from "./badges.js";
import { GLYPHS } from "./glyphs.js";
import { calledOf } from "./label.js";
import { picture, within } from "./picture.js";
import { museumName } from "./providers.js";
import { el, fill } from "./render.js";

/* The longest edges of the two copies the server keeps of a scan (`pictures.py`). */
const SMALL = 480;
const LARGE = 2048;

/* Whose a scan is, in words: the museum's, or `whose` for one that is no museum's to name,
 * as the picture a work already has. */
export const whoseOf = (scan) => scan.whose || museumName(scan.provider);

/* Where each copy of a scan's picture is, as `copiesOf` answers it, or null. A scan that is
 * not a candidate's says where its own are (`copies`). */
function copiesOfScan(scan) {
  if (scan && scan.copies) return scan.copies;
  if (!scan || !scan.preview_available) return null;
  const at = `/api/candidate-images/${encodeURIComponent(scan.image_id)}/preview`;
  const large = `${at}?size=large`;
  const pixels = scan.width && scan.height ? { width: scan.width, height: scan.height } : null;
  return {
    src: at,
    srcset: `${at} ${pixels ? within(pixels, SMALL).width : SMALL}w, ${large} ${pixels ? within(pixels, LARGE).width : LARGE}w`,
    large,
    full: large,
    pixels: pixels && within(pixels, LARGE),
  };
}

/* The work a card is about, pictured by one of its scans. One no copy came of is pictured
 * by the picture that was pressed, as Commons has it (`registry_image`), with the doubt there
 * may be of that one. */
export function asWork(card, scan) {
  const { work, date_created: made, medium, registry_image: pressed, instances_surviving: standing } = card;
  const byThePressed = !standing && Boolean(pressed);
  return {
    title: work.title,
    artist: work.artist,
    date_created: made,
    medium,
    copies: copiesOfScan(scan),
    image_width: scan && scan.width,
    image_height: scan && scan.height,
    image: byThePressed ? pressed : { available: false, note: scan ? scan.preview_note : null },
    image_doubted: byThePressed && card.registry_image_doubted,
  };
}

/* The scans of a work somebody can still choose, in the server's order, and what it
 * said of the rest (`GET /api/candidates/{id}/images`). */
export async function readScans(workId) {
  const listing = await api(`/api/candidates/${encodeURIComponent(workId)}/images`);
  return { listing, scans: listing.instances.filter((scan) => !scan.rejected) };
}

// -- what is different about each ---------------------------------------------------------

const areaOf = (scan) => (scan.width && scan.height ? scan.width * scan.height : null);

/* How large a scan is, beside the others: its pixels, and what they come to. */
export function sizeWords(scan, scans) {
  const size = pixelSize(scan.width, scan.height);
  if (!size) return "Nobody says how large";
  if (scan.fit && scan.fit.verdict === "below_minimum") return `${size}, smaller than your walls like`;
  const areas = scans.map(areaOf).filter(Boolean);
  const largest = areas.length > 1 && areaOf(scan) === Math.max(...areas) && Math.min(...areas) < areaOf(scan);
  return largest ? `${size}, the largest` : size;
}

/* How far apart two pictures have to be before a difference is said, in CIELAB's units,
 * where about 2 is the least an eye sees side by side. */
const LIGHTER = 4;
const WARMER = 3.5;
const REDDER = 3.5;
const STRONGER = 5;
/* The average colourfulness below which a picture is black and white. */
const GREY = 2.5;
/* And in shape, as a share of it. */
const CROPPED = 0.03;

const toLinear = (value) => (value / 255 <= 0.04045 ? value / 255 / 12.92 : ((value / 255 + 0.055) / 1.055) ** 2.4);
const toLab = (share) => (share > 216 / 24389 ? Math.cbrt(share) : (share * (24389 / 27) + 16) / 116);

/* A loaded picture's average colour, `{ light, red, warm, strength }` in CIELAB, or null
 * where the browser will not let it be read. Read small: an average needs no more. */
export function colourOf(image) {
  const edge = 48;
  const canvas = document.createElement("canvas");
  canvas.width = edge;
  canvas.height = edge;
  const context = canvas.getContext("2d", { willReadFrequently: true });
  let data;
  try {
    context.drawImage(image, 0, 0, edge, edge);
    data = context.getImageData(0, 0, edge, edge).data;
  } catch (failure) {
    if (failure.name !== "InvalidStateError" && failure.name !== "SecurityError") throw failure;
    return null;
  }
  const sum = { light: 0, red: 0, warm: 0, strength: 0 };
  for (let at = 0; at < data.length; at += 4) {
    const [r, g, b] = [toLinear(data[at]), toLinear(data[at + 1]), toLinear(data[at + 2])];
    const x = toLab((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.9505);
    const y = toLab(0.2126 * r + 0.7152 * g + 0.0722 * b);
    const z = toLab((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.089);
    const [red, warm] = [500 * (x - y), 200 * (y - z)];
    sum.light += 116 * y - 16;
    sum.red += red;
    sum.warm += warm;
    sum.strength += Math.hypot(red, warm);
  }
  const count = data.length / 4;
  return { light: sum.light / count, red: sum.red / count, warm: sum.warm / count, strength: sum.strength / count };
}

/* One scan's look beside another's, in a few words: at most the two differences that
 * show most, then whether its edges are elsewhere. */
export function besideWords(one, other) {
  if (!one || !other || !one.colour || !other.colour) return "";
  const { colour } = one;
  const from = other.colour;
  const words = [];
  if (colour.strength < GREY && from.strength >= GREY) words.push("black and white");
  else {
    const apart = [
      [colour.light - from.light, LIGHTER, "lighter", "darker"],
      [colour.warm - from.warm, WARMER, "warmer", "cooler"],
      [colour.red - from.red, REDDER, "redder", "greener"],
      [colour.strength - from.strength, STRONGER, "stronger in colour", "paler in colour"],
    ]
      .map(([by, least, more, less]) => ({ share: Math.abs(by) / least, word: by > 0 ? more : less }))
      .filter(({ share }) => share >= 1)
      .sort((a, b) => b.share - a.share);
    words.push(...apart.slice(0, 2).map(({ word }) => word));
  }
  if (one.shape && other.shape && Math.abs(one.shape / other.shape - 1) > CROPPED) words.push("cropped differently");
  if (!words.length) return "Much the same colour";
  const said = words.join(", ");
  return said.charAt(0).toUpperCase() + said.slice(1);
}

/* The scan Arrt would take, or null when it would take none without being told to. */
export const takenOf = (scans) => scans.find((scan) => scan.is_selected) || null;

// -- side by side -----------------------------------------------------------------------------

/* The scans of `card` in a row, one height, each a button that puts it on the wall above.
 * `showing` is the scan there now; `choose(scan)` is told of a press. Answers
 * `{ node, show(scan), looks }`: `looks` is each scan's measured look by id, which fills
 * as the pictures arrive. */
export function scanStrip(card, scans, { showing, choose }) {
  const taken = takenOf(scans);
  // What the others are beside: the one Arrt would take, or the first.
  const against = taken || scans[0];
  const looks = new Map();
  const tiles = scans.map((scan) => {
    const frame = picture(asWork(card, scan), { alt: "", sizes: "14rem", eager: true });
    const colour = el("span", { class: "scan-colour" });
    const button = el("button", { type: "button", class: "arrival-scan", "aria-pressed": scan === showing ? "true" : "false" }, [
      frame,
      el("span", { class: "scan-whose", text: whoseOf(scan) }),
      el("span", { class: "scan-size", text: sizeWords(scan, scans) }),
      colour,
      scan.shows_picture === false ? el("span", { class: "scan-another", text: ANOTHER_PICTURE }) : null,
      scan === taken ? el("span", { class: "scan-taken" }, [el("span", { "aria-hidden": true, text: `${GLYPHS.picked} ` }), "Arrt would take this one"]) : null,
    ]);
    button.addEventListener("click", () => choose(scan));
    return { scan, button, frame, colour };
  });

  /* Each at its own shape, and all of them as tall as the widest allows. */
  const shapes = new Map(scans.map((scan) => [scan, scan.width && scan.height ? scan.width / scan.height : 1]));
  const shaped = () => {
    for (const { scan, button, frame } of tiles) {
      button.style.setProperty("--shape", String(shapes.get(scan)));
      frame.style.setProperty("--shape", String(shapes.get(scan)));
    }
    node.style.setProperty("--widest", String(Math.max(...shapes.values())));
  };

  const compared = () => {
    for (const { scan, colour } of tiles) if (scan !== against) colour.textContent = besideWords(looks.get(scan.image_id), looks.get(against.image_id));
  };
  const node = el("div", { class: "arrival-strip", role: "group", "aria-label": `Scans of ${calledOf(asWork(card, null))}` }, tiles.map(({ button }) => button));
  shaped();
  for (const { scan, frame } of tiles) {
    const image = frame.querySelector("img");
    if (!image) continue;
    const measure = () => {
      const shape = image.naturalWidth / image.naturalHeight;
      looks.set(scan.image_id, { colour: colourOf(image), shape });
      // The picture's, where a museum's record of its size is of something else.
      shapes.set(scan, shape);
      shaped();
      compared();
    };
    if (image.complete && image.naturalWidth) measure();
    else image.addEventListener("load", measure, { once: true });
  }

  return {
    looks,
    node,
    show(scan) {
      for (const tile of tiles) tile.button.setAttribute("aria-pressed", tile.scan === scan ? "true" : "false");
    },
  };
}

/* The strip's place while its scans are being read: as many as there will be, so nothing
 * under them moves when they come. */
export function stripWaiting(count) {
  const place = el("div", { class: "arrival-strip", "aria-hidden": true });
  fill(place, ...Array.from({ length: count }, () => el("span", { class: "arrival-scan" }, [el("span", { class: "picture" }), el("span", { class: "scan-whose", text: "\u00a0" }), el("span", { class: "scan-size", text: "\u00a0" }), el("span", { class: "scan-colour", text: "\u00a0" })])));
  return place;
}
