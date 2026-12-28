/* A work's size in words, in the units this household says sizes in.
 *
 * The setting is `label_units`, which the label beside a wall is set in too, so a work
 * is one size wherever it is said: on its label here, beside a person, on the wall
 * drawn to scale. `learnUnits(settings)` takes the server's list of settings, when the
 * client starts and wherever they are read again; until then it is centimetres, which
 * is what sizes are kept in.
 *
 * Imports nothing, so `node` can run it. */

const ONE_PLACE = new Intl.NumberFormat("en-US", { maximumFractionDigits: 1 });
const CM_PER_INCH = 2.54;

const METRIC = { size: (cm) => ONE_PLACE.format(cm), called: "cm", visitor: "1.7 m" };
const IMPERIAL = { size: (cm) => ONE_PLACE.format(cm / CM_PER_INCH), called: "in", visitor: "5 ft 7 in" };

let said = METRIC;

export function learnUnits(settings) {
  const setting = (settings || []).find((one) => one.key === "label_units");
  if (setting) said = setting.value === "imperial" ? IMPERIAL : METRIC;
}

/* The size as a museum gives it, height before width, or whichever half is known;
 * null when neither is. */
export function sizeWords(height, width) {
  if (height && width) return `${said.size(height)} × ${said.size(width)} ${said.called}`;
  if (height) return `${said.size(height)} ${said.called} high`;
  if (width) return `${said.size(width)} ${said.called} wide`;
  return null;
}

/* How tall the visitor drawn beside a work is (`core/visitor.js`). */
export const visitorWords = () => said.visitor;
