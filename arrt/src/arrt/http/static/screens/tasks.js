/* Tasks — the jobs this server runs on its own: when each last ran, how long
 * it took, what it did, and when it runs next.
 *
 * **Under System, as Sonarr's and Radarr's System › Tasks are**
 * (`information-architecture.md` § The *arr layout). **Read-only**: theirs
 * has a button to run a task now, and this page has none, because a job here
 * may spend or fetch, and starting one is an act with rules of its own.
 *
 * A job is listed once it starts, so a deployment that runs no backup lists
 * none. What each pass did is the server's sentence; a failed one says why.
 *
 * TEXT IS SET WITH textContent, NEVER innerHTML — the rule is at `core/render.js`.
 */

import { api } from "../core/api.js";
import { table } from "../core/badges.js";
import { inWords, readable, stamp } from "../core/dates.js";
import { GLYPHS } from "../core/glyphs.js";
import { el, emptyState, render } from "../core/render.js";

/* How a pass ended, in a glyph and a word: never the colour or the glyph alone. */
const OUTCOMES = {
  ok: { glyph: GLYPHS.good, word: "Done", className: "task-ok" },
  failed: { glyph: GLYPHS.problem, word: "Failed", className: "task-failed" },
};

function lastRun(task) {
  if (task.running_since) return el("span", {}, ["Running since ", el("time", stamp(task.running_since))]);
  if (task.last_started_at) return el("time", stamp(task.last_started_at));
  return "Not run yet";
}

function took(task) {
  if (task.last_seconds === null || task.last_seconds === undefined) return null;
  return task.last_seconds < 1 ? "Under a second" : inWords(task.last_seconds);
}

function outcome(task) {
  const said = OUTCOMES[task.last_outcome];
  if (!said) return task.running_since ? "Running" : null;
  return el("span", { class: `task-outcome ${said.className}` }, [el("span", { "aria-hidden": "true", text: `${said.glyph} ` }), said.word]);
}

function nextRun(task) {
  if (!task.next_due_at) return "None due";
  // A job something can wake (an acceptance, a nudge) runs by then at the latest.
  return task.wakes_early ? `By ${readable(task.next_due_at)}` : readable(task.next_due_at);
}

export async function viewTasks(generation) {
  const answer = await api("/api/system/tasks");
  const tasks = Array.isArray(answer.tasks) ? answer.tasks : [];
  render(
    generation,
    el("h1", { text: "Tasks" }),
    el("p", {
      class: "muted",
      text: "The jobs this server runs on its own, since it started. Nothing here starts one.",
    }),
    tasks.length
      ? table(
          "Each background job: when it last ran, how it went, and when it runs next.",
          ["Task", "When it runs", "Last run", "Took", "Outcome", "What it did", "Next run"],
          tasks.map((task) => [task.title, task.schedule, lastRun(task), took(task), outcome(task), task.last_detail, nextRun(task)]),
          { stacked: true },
        )
      : emptyState("No background job runs on this server.", "Each starts with the server when its deployment asks for it: the backup when BACKUP_DIR is set, for one."),
  );
}
