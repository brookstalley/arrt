/* The names of Today's passages, written from what the server found the works share.
 *
 * The server sends a thread as a kind and a value (`services/today.py`, `Thread`):
 * a decade, a colour, a subject, a movement, a medium. The value is a word from a
 * catalogue, so a template alone would print "Three of landscape painting". Each kind
 * here knows the words that come up and how a person would say them, and has a form
 * that is still a sentence for one it has never met.
 *
 * **A headline claims no more than the thread does.** Works "with green running
 * through them" have green in them; "the same green" would be a guess.
 *
 * Pure functions over plain values, held by `tests/unit/test_the_headlines.py`,
 * which reads every kind and the awkward values. */

import { number } from "./counting.js";

const UNITS = [
  "no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
  "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen",
];
const TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"];

/* A whole number below ten thousand in words, "a hundred and fifty". Beyond that
 * the figures are easier to read. */
export function spelled(count) {
  if (!Number.isInteger(count) || count < 0 || count > 9999) return number(count);
  if (count < 20) return UNITS[count];
  if (count < 100) return [TENS[Math.floor(count / 10)], count % 10 ? UNITS[count % 10] : ""].filter(Boolean).join("-");
  const large = count >= 1000 ? 1000 : 100;
  const many = Math.floor(count / large);
  const rest = count % large;
  const said = `${many === 1 ? "a" : spelled(many)} ${large === 1000 ? "thousand" : "hundred"}`;
  if (!rest) return said;
  return `${said}${rest < 100 ? " and" : ""} ${rest >= 100 && rest < 200 ? `one ${spelled(rest).slice(2)}` : spelled(rest)}`;
}

/* A count at the start of a sentence: "Four", and figures above ten. */
export function opened(count) {
  return count <= 10 ? capital(spelled(count)) : number(count);
}

const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/* What a group of works is called: "pictures", unless one of them is a thing a
 * person could walk round. */
const SOLID = /\b(bronze|marble|limestone|sandstone|alabaster|terracotta|plaster|porcelain|stoneware|earthenware|ceramic|steel|iron|textile|tapestry|sculpture|statue)\b/i;

function pictures(works) {
  return works.some((work) => SOLID.test(work.medium || "")) ? "works" : "pictures";
}

/* -- when ------------------------------------------------------------------------ */

function fromADecade(count, decade, works) {
  // "The 1900s" is a decade to a catalogue and a century to everybody else.
  const century = /^(\d\d)00s$/.exec(decade);
  if (century) return `${count} ${pictures(works)} made between ${century[1]}00 and ${century[1]}09`;
  return `${count} ${pictures(works)} from the ${decade}`;
}

/* -- colour ---------------------------------------------------------------------- */

/* The whole of a picture's character, rather than one colour in it. */
const CHARACTERS = {
  dark: (count, what) => `${count} dark ${what}`,
  light: (count, what) => `${count} pale ${what}`,
  muted: (count, what) => `${count} ${what} in quiet colours`,
  vivid: (count, what) => `${count} ${what} in bright colours`,
};

/* The ones a picture has a good deal of before the server counts them. */
const NEUTRALS = new Set(["black", "white", "grey"]);

function inAColour(count, colour, works) {
  const said = colour.toLowerCase();
  const character = Object.hasOwn(CHARACTERS, said) ? CHARACTERS[said] : null;
  if (character) return character(count, pictures(works));
  return NEUTRALS.has(said) ? `${count} that make much of ${said}` : `${count} with ${said} running through them`;
}

/* -- what of --------------------------------------------------------------------- */

/* The subjects and kinds of picture that come up most, as they are said. */
const SUBJECTS = {
  portrait: "portraits",
  portraiture: "portraits",
  "self-portrait": "self-portraits",
  landscape: "landscapes",
  "landscape art": "landscapes",
  "landscape painting": "landscapes",
  "still life": "still lifes",
  "still life painting": "still lifes",
  cityscape: "of the city",
  city: "of the city",
  seascape: "of the sea",
  marine: "of the sea",
  "marine art": "of the sea",
  "marine painting": "of the sea",
  sea: "of the sea",
  ocean: "of the sea",
  coast: "from the coast",
  beach: "at the beach",
  countryside: "from the country",
  street: "of the street",
  forest: "in the forest",
  night: "at night",
  evening: "at evening",
  morning: "in the morning",
  winter: "of winter",
  spring: "of spring",
  summer: "of summer",
  autumn: "of autumn",
  sunset: "at sunset",
  sunrise: "at sunrise",
  sky: "of the sky",
  sun: "with the sun in them",
  moon: "with the moon in them",
  nude: "nudes",
  nudity: "nudes",
  "abstract art": "abstracts",
  abstraction: "abstracts",
  abstract: "abstracts",
  "genre art": "of everyday life",
  "genre painting": "of everyday life",
  "genre scene": "of everyday life",
  "everyday life": "of everyday life",
  "daily life": "of everyday life",
  mythology: "from myth",
  "mythological painting": "from myth",
  "history painting": "of history",
  "religious art": "of faith",
  "religious painting": "of faith",
  religion: "of faith",
  "animal art": "with animals in them",
  "animal painting": "with animals in them",
  "human figure": "with people in them",
  figure: "with people in them",
  person: "with people in them",
  human: "with people in them",
  people: "with people in them",
  children: "with children in them",
  allegory: "allegories",
  caricature: "caricatures",
  interior: "of rooms",
  "interior view": "of rooms",
  architecture: "of buildings",
};

/* What cannot be counted, so it takes no "a": "with snow in them". */
const UNCOUNTED = new Set(
  (
    "hair snow water rain fog mist smoke fire ice grass sand light shadow darkness lightning foliage vegetation " +
    "fruit food bread wine meat fish jewellery jewelry clothing drapery furniture money hay wheat ivy sheep cattle " +
    "livestock poultry text writing music tennis"
  ).split(" "),
);

/* What is thought or felt and not seen: a picture is about it. */
const THOUGHTS = new Set(
  (
    "love death war peace time grief sorrow solitude loneliness melancholy motherhood childhood old_age poverty work labour labor " +
    "faith justice freedom fear anger joy hope memory dream dreams sleep violence friendship marriage family slavery exile " +
    "politics history science nature travel racism feminism sexuality revolution vanity mortality resurrection temptation"
  ).split(" "),
);

/* A named thing said with "the" before it, by what it ends or begins with. */
const THE = [
  /\b(Sea|Ocean|River|Tower|Mountains|Alps|Revolution|Empire|Family|Supper|Trinity|Virgin|Virgin Mary|Annunciation|Crucifixion|Nativity|Resurrection|Civil War|Bible|Moon|Netherlands|United States|United States of America|United Kingdom)$/,
  /^(Adoration|Annunciation|Assumption|Baptism|Battle|Birth|Burial|Coronation|Crucifixion|Death|Descent|Entombment|Execution|Fall|Feast|Flight|Judg(e)?ment|Kingdom|Lamentation|Marriage|Martyrdom|Massacre|Presentation|Rape|Raising|Resurrection|Sacrifice|Siege|Statue|Storming|Temptation|Triumph|Wedding) (of|from|into|on|at) /,
];

/* A catalogue's label longer than this is a description, not a name. */
const LONGEST = 48;

function ofASubject(count, subject) {
  const said = subject.toLowerCase();
  if (Object.hasOwn(SUBJECTS, said)) return `${count} ${SUBJECTS[said]}`;
  // An item nobody has named, or one named at length.
  if (/^Q\d+$/.test(subject) || subject.length > LONGEST) return `${count} on one subject`;
  if (/^\p{Lu}/u.test(subject)) return `${count} pictures of ${THE.some((shape) => shape.test(subject)) ? "the " : ""}${subject}`;
  if (THOUGHTS.has(said.replaceAll(" ", "_"))) return `${count} about ${subject}`;
  // "Street art", "group portrait", "hunting scene": a kind of picture, not a thing in one.
  if (/ (art|photography)$/.test(said)) return `${count} pieces of ${subject}`;
  if (/ (painting|portrait|scene|view|study|landscape)$/.test(said)) return `${count} ${manyOf(subject)}`;
  // Many already, but "a bus", "a cross", "an iris".
  if (UNCOUNTED.has(said) || /[^siu]s$/.test(said)) return `${count} with ${subject} in them`;
  return `${count} with ${/^([aeio]|u(?!ni|s)|hour|heir)/.test(said) ? "an" : "a"} ${subject} in them`;
}

const manyOf = (name) => (/[^aeiou]y$/.test(name) ? `${name.slice(0, -1)}ies` : `${name}s`);

/* -- whose ----------------------------------------------------------------------- */

/* A movement said with "the" before it: a school, a group, an age. One already
 * carrying an article of its own ("De Stijl", "Der Blaue Reiter") takes none. */
const THE_MOVEMENT =
  /(^(bauhaus|baroque|nabis)$|\b(renaissance|school|movement|group|brotherhood|secession|salon|academy|golden age|circle|avant-garde|enlightenment)$|^(school|group|society|circle|academy|salon|official salon) of )/i;
const ARTICLED = /^(the|les|le|la|die|der|das|de|el|gli|i) /i;

function inAMovement(count, movement) {
  if (movement.length > LONGEST + 12) return `${count} from one movement`;
  return `${count} ways into ${THE_MOVEMENT.test(movement) && !ARTICLED.test(movement) ? "the " : ""}${movement}`;
}

/* -- how made -------------------------------------------------------------------- */

const MEDIA = {
  watercolor: "watercolours",
  watercolour: "watercolours",
  pastel: "pastels",
  fresco: "frescoes",
  collage: "collages",
  woodcut: "woodcuts",
  etching: "etchings",
  engraving: "engravings",
  drypoint: "drypoints",
  aquatint: "aquatints",
  mezzotint: "mezzotints",
  lithograph: "lithographs",
  lithography: "lithographs",
  screenprint: "screenprints",
  linocut: "linocuts",
  photograph: "photographs",
  photography: "photographs",
  poster: "posters",
  painting: "paintings",
  drawing: "drawings",
  print: "prints",
  sculpture: "sculptures",
  mosaic: "mosaics",
  mural: "murals",
  tapestry: "tapestries",
  bronze: "bronzes",
  ceramic: "in clay",
  graphite: "in pencil",
  textile: "in cloth",
  canvas: "on canvas",
  paper: "on paper",
  panel: "on panel",
  wood: "on wood",
  cardboard: "on cardboard",
  copper: "on copper",
  silk: "on silk",
};

/* The words a museum begins a medium with, in capitals only for being first. */
const MATERIAL = /^(oil|tempera|acrylic|gouache|encaustic|ink|charcoal|chalk|pencil|crayon|marble|glass|mixed|enamel|gold|silver|casein|gelatin|etching|woodcut|lithograph|watercolou?r|pastel|graphite)\b/i;

function inAMedium(count, medium) {
  const said = medium.toLowerCase();
  if (Object.hasOwn(MEDIA, said)) return `${count} ${MEDIA[said]}`;
  if (medium.length > LONGEST) return `${count} made the same way`;
  if (/(print|cut|type|graph)$/.test(said)) return `${count} ${manyOf(medium)}`;
  return `${count} in ${MATERIAL.test(medium) ? medium.charAt(0).toLowerCase() + medium.slice(1) : medium}`;
}

/* -- the two ---------------------------------------------------------------------- */

export const THREAD_WORDS = {
  decade: fromADecade,
  palette: inAColour,
  subject: ofASubject,
  movement: inAMovement,
  medium: inAMedium,
};

/* What a thread of `works` is called, or null for a kind this has no words for, and
 * then there is no passage: a wall of works with nothing said of them is a riddle. */
export function threadHeadline({ kind, value }, works) {
  const words = Object.hasOwn(THREAD_WORDS, kind) ? THREAD_WORDS[kind] : null;
  const said = String(value ?? "").trim();
  return words && said ? words(opened(works.length), said, works) : null;
}

/* "A hundred years old this year". */
export function anniversaryHeadline(years) {
  return `${capital(spelled(years))} years old this year`;
}
