/* What a person might ask for, in words made from what they have and like.
 *
 * An empty box asks somebody to know what to say. These show them, and with names
 * they know: an artist they hold, a movement they have some of, something they have
 * said they like. **Each is something Ask can do**: it knows artists and movements by
 * name, finds works like others, and answers to a mood. Pressing one only fills the
 * box, and nothing is spent until they send it (`core/asking.js`).
 *
 * Pure, so `tests/unit/test_the_moods.py` holds it under node. */

/* A mood for a room, which is true of any collection and of none. */
export const ANY_MOOD = "Quiet interiors for a pale room";

/* From how many of their artists the names are drawn, those most held first. */
const FROM = 8;

/* The first of these that starts a line which is not there yet. */
const pick = (list, chance) => list[Math.min(list.length - 1, Math.floor(chance * list.length))];

/* What to say of a picture by this artist, for a line that opens Ask. */
export function moodLike(artist) {
  return artist ? `More like ${artist}, but quieter` : ANY_MOOD;
}

/* Up to four, or `otherwise` where they have nothing yet to make them of. `artists` is
 * the artists' index, `movements` the topics index's, `affinities` what they have said
 * they like; `chance` (0 up to 1) makes one visit's differ from the last's. */
export function moods({ artists = [], movements = [], affinities = [], chance = Math.random(), otherwise = [] }) {
  const most = [...artists].sort((a, b) => b.held - a.held).slice(0, FROM).map((entry) => entry.artist.name);
  const liked = affinities.filter((each) => ["loves", "likes"].includes(each.sentiment) && ["artist", "movement"].includes(each.kind));
  const [first] = most.length ? [pick(most, chance)] : [];
  const others = most.filter((name) => name !== first);
  const second = others.length ? pick(others, chance) : null;
  const held = movements.filter((movement) => movement.label && movement.label !== movement.qid);
  const movement = held.length ? pick(held, chance).label : null;
  const taste = liked.length ? pick(liked, chance).value : null;
  const made = [
    first ? moodLike(first) : null,
    second ? `Who paints like ${second}?` : null,
    taste && taste !== first ? `Something new for somebody who likes ${taste}` : null,
    movement ? `The best of ${movement} that I do not have` : null,
  ].filter(Boolean);
  return made.length ? [...made.slice(0, 3), ANY_MOOD] : otherwise;
}
