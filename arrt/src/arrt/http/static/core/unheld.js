/* The room for a picture the library does not hold.
 *
 * A held work comes with its mat; one met through Wikidata comes with an address on
 * Commons, whose pixels a page may show and may not read. So the room it is drawn in
 * is the neutral one, and `roomFromPicture(work, frame)` asks the server for the mat
 * the picture would have, **once the picture itself is there**: the colour is the
 * second thing to arrive and nothing waits for it.
 *
 * **It is the picture's own frame that says whether the answer is still wanted.** A
 * room outlives its pictures (Wander's does), so an answer whose frame has left the
 * page turns no room; it is kept on the work, and the next visit opens in it. */

import { api } from "./api.js";
import { setRoom } from "./room.js";

/* `frame` is `picture(work)`, standing in a room or about to. */
export function roomFromPicture(work, frame) {
  // A work that has a mat is standing in it, and an image that is not an address is the library's own.
  if (work.mat || !work.qid || typeof work.image !== "string") return;
  const image = frame.querySelector("img");
  const ask = async () => {
    let answer;
    try {
      answer = await api(`/api/registry/works/${encodeURIComponent(work.qid)}/mat`);
    } catch { // prawduct:allow prawduct/broad-except -- the room it stands in is a room: a colour that did not come is nothing to tell anyone
      return;
    }
    if (!answer.mat) return;
    work.mat = answer.mat;
    const around = frame.isConnected && frame.closest(".room");
    if (around) setRoom(around, work.mat);
  };
  if (image.complete && image.naturalWidth) ask();
  else image.addEventListener("load", ask, { once: true });
}
