/* Asking the server to get works, by their Wikidata items: the one place the client does.
 *
 * **The server takes so many works in one Get and refuses a longer list whole**
 * (`MAX_ITEMS_PER_GET`, `library/services/get.py`), and a page's list can be longer than
 * that. So a long one is asked for in parts, one after another, each a Get of its own, and
 * a part that fails does not keep the ones behind it from being asked for. */

import { outcome, refused } from "./acting.js";
import { api } from "./api.js";
import { agree, counted } from "./counting.js";

const MOST_PER_GET = 50;

/* Ask for these items, into the theme `themeId` or the default, and with `keep` to take what
 * is found with no second act. Answers what became of them:
 * - `runs`: the Gets it started;
 * - `skipped`: what the server left out, each `{ qid, reason }`;
 * - `unasked`: the items of every part that failed, and `failure`, why the least certain of
 *   those did. It is said by `unaskedWords`, and the items can be asked for again.
 *
 * Throws that failure where no part was taken, as one request would. */
export async function askFor(qids, { themeId = null, keep = false } = {}) {
  const wanted = [...new Set(qids)];
  const answer = { runs: [], skipped: [], unasked: [], failure: null };
  for (let from = 0; from < wanted.length; from += MOST_PER_GET) {
    const part = wanted.slice(from, from + MOST_PER_GET);
    // The default theme is left out, and not sent as null: a run's destination is null
    // exactly when its works go there.
    const body = { qids: part, ...(themeId === null ? {} : { theme_id: themeId }), ...(keep ? { keep } : {}) };
    try {
      const { run, skipped } = await api("/api/gets", { method: "POST", body: JSON.stringify(body) });
      if (run) answer.runs.push(run);
      answer.skipped.push(...(skipped || []));
    } catch (failure) {
      answer.unasked.push(...part);
      // One refusal among them must not promise that nothing was started.
      if (!answer.failure || refused(answer.failure)) answer.failure = failure;
    }
  }
  if (answer.failure && answer.unasked.length === wanted.length) throw answer.failure;
  return answer;
}

/* What was not asked for and why, as a sentence with no capital: a refusal started nothing,
 * and no other failure can say so. */
export function unaskedWords({ unasked, failure }) {
  const works = counted(unasked.length, "work");
  if (refused(failure)) return `${works} ${agree(unasked.length, "was", "were")} not asked for: ${failure.message}`;
  return `${works} may not have been asked for: ${outcome(failure)}`;
}
