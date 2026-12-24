/* A person's own note on a work: a field that saves itself.
 *
 * It saves when the typing stops, when the field is left, and when the page goes out of
 * sight, and says that it has. **No word is ever lost to a save that failed.** What has
 * not reached the server is kept in this browser, written with every keystroke, until
 * the server has it: through a failed save, another page, a reload, or the browser
 * being closed. A save that failed is tried again by itself, a little longer apart each
 * time.
 *
 * **And none to another page's note.** Every save says which note it replaces, so one
 * written on another screen meanwhile is refused and not written over. Both are then in
 * sight, saving waits, and the person says which stays, or that both do.
 *
 * **The note is for this page alone** (`security-model.md` § The private note): nothing
 * else in the client reads `PUT /api/works/{id}/note` or what it answers. */

import { api } from "./api.js";
import { el } from "./render.js";

/* How long the typing rests before it is saved, and the waits between tries at a save
 * that failed. */
const REST_MS = 900;
const FIRST_RETRY_MS = 4000;
const LAST_RETRY_MS = 60000;

const HELP = "Only this page shows it. No wall, label or assistant ever does.";

/* The saves on their way, by work. */
const underway = new Map();

/* The longest a page waits for one, so a server that has stopped answering holds a
 * note up and not the page. */
const SETTLED_MS = 2000;

/* Wait for a note this browser is still sending. A page that is opened again before its
 * last words have landed would otherwise read the note from before them. */
export async function noteSettled(artworkId) {
  const sending = underway.get(artworkId);
  if (sending) await Promise.race([sending, new Promise((resolve) => setTimeout(resolve, SETTLED_MS))]);
}

/* A note as the server keeps it (`CatalogueService.set_note`): its line breaks spelled one
 * way, and no space at either end. What is space is Python's to say and not `trim`'s. */
const SPACE = "[\\t-\\r\\x1c-\\x20\\x85\\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000]+";
const ENDS = new RegExp(`^${SPACE}|${SPACE}$`, "g");

export const asStored = (words) => words.replace(/\r\n?/g, "\n").replace(ENDS, "");

/* -- the words the server does not have yet, kept in this browser --------------- */

const draftKey = (artworkId) => `arrt.note.${artworkId}`;

/* A browser that keeps nothing (a private window with storage off, or a full one)
 * throws; the note then lives in its field, as any other does. */
function kept(act) {
  try {
    return act();
  } catch (failure) {
    if (!(failure instanceof DOMException)) throw failure;
    return null;
  }
}

function readDraft(artworkId) {
  const raw = kept(() => window.localStorage.getItem(draftKey(artworkId)));
  if (!raw) return null;
  try {
    const { text, over } = JSON.parse(raw);
    return typeof text === "string" ? { text, over: over || null } : null;
  } catch (failure) {
    if (!(failure instanceof SyntaxError)) throw failure;
    return null;
  }
}

const keepDraft = (artworkId, text, over) => kept(() => window.localStorage.setItem(draftKey(artworkId), JSON.stringify({ text, over })));

/* Drop the draft, now that the server has `words`; not one that says something else, which a
 * later page of the same work wrote. */
function dropDraft(artworkId, words) {
  const draft = readDraft(artworkId);
  if (draft && draft.text === words) kept(() => window.localStorage.removeItem(draftKey(artworkId)));
}

/* What the field opens on: the server's note, and any words this browser kept that the
 * server never had. The note may have been written elsewhere since they were typed;
 * then both are shown, one after the other, and neither is thrown away.
 *
 * A save can land as its page closes, with nobody there to be told, and the note is then
 * these words, or the beginning of them. Words that begin with the whole of the note leave
 * none of it out, so they are opened on alone. */
function opensOn(server, at, draft) {
  const words = draft ? asStored(draft.text) : "";
  if (!draft || words === server) return server;
  if (draft.over === at || words.startsWith(server)) return draft.text;
  return words ? `${server}\n\n${draft.text}` : server;
}

/* The note on one work: `text` and `at`, the server's words and when it had them, null
 * for none. `artworkId` is the work's, `title` what the field is called after. */
export function noteField({ artworkId, title, text, at }) {
  let had = { text: text || "", at: at || null };
  const draft = readDraft(artworkId);

  const field = el("textarea", { id: "work-note", rows: "4", "aria-label": `Your note on ${title}`, "aria-describedby": "work-note-help", placeholder: "What made you keep it?" });
  field.value = opensOn(had.text, had.at, draft);
  // Filled when something has happened, so it is heard once for each thing that does.
  const status = el("p", { class: "note-status", role: "status" });
  const node = el("div", { class: "work-note" }, [
    el("label", { for: "work-note", text: "Your note" }),
    field,
    el("p", { class: "note-help", id: "work-note-help", text: HELP }),
    status,
  ]);

  // The note written somewhere else that this one would have replaced, while it is undecided.
  let other = null;
  // The last words sent with no answer to say whether they landed.
  let unsure = null;
  let resting = null;
  let retrying = null;
  let wait = FIRST_RETRY_MS;
  let sending = false;

  const say = (words) => {
    if (status.textContent !== words) status.textContent = words;
  };

  async function save({ leaving = false } = {}) {
    clearTimeout(resting);
    clearTimeout(retrying);
    // One at a time: two on their way at once can land in either order. And none while
    // there is another note to choose between.
    if (sending || other) return;
    const words = field.value;
    // Gone from the page, and other words kept since: a later page of this work has the note now.
    const draft = node.isConnected ? null : readDraft(artworkId);
    if (draft && draft.text !== words) return;
    if (words === had.text) {
      dropDraft(artworkId, words);
      return;
    }
    sending = true;
    const sent = api(`/api/works/${encodeURIComponent(artworkId)}/note`, { method: "PUT", body: JSON.stringify({ note: words, replaces: had.at }), keepalive: leaving });
    const landing = sent.then(
      (answer) => landed(words, answer),
      (failure) => (failure.status === 409 && failure.answer ? changed(failure.answer) : failed(failure, words)),
    );
    underway.set(artworkId, landing);
    await landing;
    if (underway.get(artworkId) === landing) underway.delete(artworkId);
  }

  function landed(words, answer) {
    sending = false;
    wait = FIRST_RETRY_MS;
    unsure = null;
    had = { text: words, at: answer.note_updated_at };
    if (field.value === words) {
      dropDraft(artworkId, words);
      say("Saved.");
      return;
    }
    // Written on while that was being sent.
    keepDraft(artworkId, field.value, had.at);
    resting = setTimeout(save, REST_MS);
  }

  /* Refused, because another note is there now: its words and when they were written, null for none. */
  function changed({ note, note_updated_at: at }) {
    sending = false;
    const there = { text: note || "", at };
    if (unsure !== null && there.text === asStored(unsure)) {
      // Nobody else's: these words, from a save whose answer never came.
      unsure = null;
      had = there;
      save();
      return;
    }
    other = el("div", { class: "note-other", role: "group", "aria-label": "Note from somewhere else" }, [
      el("p", { text: there.text ? "Written somewhere else since:" : "It was cleared somewhere else." }),
      there.text ? el("blockquote", { text: there.text }) : null,
      el("div", { class: "note-choices" }, [
        there.text && field.value.trim() ? choice("Keep both", () => `${there.text}\n\n${field.value}`, there) : null,
        choice(field.value.trim() ? "Keep mine" : "Clear it", () => field.value, there),
        choice(there.text ? "Keep the other" : "Leave it cleared", () => there.text, there),
      ]),
    ]);
    status.after(other);
    say("Not saved: this note was changed somewhere else. Yours is as you left it.");
  }

  /* One way out of two notes. `words` answers what the note is to say, read when it is
   * chosen: the field can be written in until then. */
  function choice(name, words, there) {
    const button = el("button", { type: "button", class: "action quiet", text: name });
    button.addEventListener("click", () => {
      field.value = words();
      had = there;
      other.remove();
      other = null;
      field.focus();
      say("");
      keepDraft(artworkId, field.value, had.at);
      save();
    });
    return button;
  }

  function failed(failure, words) {
    sending = false;
    if (failure.status >= 400 && failure.status < 500) {
      // Refused for what it says, so sending the same words again would be too.
      say(`Not saved. ${failure.message} Your words are still here.`);
      return;
    }
    unsure = words;
    const why = failure.unanswered ? "the server could not be reached" : "the server had a problem";
    say(`Not saved yet: ${why}. Your words are kept here, and it will try again.`);
    // Gone from the page, its words wait in this browser for the next visit.
    if (node.isConnected) retrying = setTimeout(save, wait);
    wait = Math.min(wait * 2, LAST_RETRY_MS);
  }

  field.addEventListener("input", () => {
    keepDraft(artworkId, field.value, had.at);
    // What is said while there are two notes is still so.
    if (other) return;
    say("");
    clearTimeout(resting);
    resting = setTimeout(save, REST_MS);
  });
  field.addEventListener("blur", () => save());
  const hidden = () => {
    if (!node.isConnected) document.removeEventListener("visibilitychange", hidden);
    if (document.visibilityState === "hidden") save({ leaving: true });
  };
  document.addEventListener("visibilitychange", hidden);
  window.addEventListener("online", function online() {
    if (!node.isConnected) window.removeEventListener("online", online);
    else save();
  });
  if (field.value !== had.text) {
    keepDraft(artworkId, field.value, had.at);
    resting = setTimeout(save, 0);
  } else if (draft) {
    dropDraft(artworkId, draft.text);
  }
  return node;
}
