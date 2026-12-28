/* Logs — the server's newest log lines, since it started, newest first.
 *
 * **Under System, as Sonarr's and Radarr's System › Logs are**
 * (`information-architecture.md` § The *arr layout), and shown without
 * `?debug`, as theirs is: a line's time, level, where it came from, its event
 * and its message. The fields each line carried beyond those are debug's
 * (ruling 1 of 2026-10-11).
 *
 * **What is here is what the journal holds**, formatted by the server's own
 * formatter, so every URL's query string is already cut. The server keeps the
 * newest lines in memory only, without the access line of a request it
 * answered (the page's own requests would otherwise be most of it); the
 * container's own output keeps every one, and the page says so.
 *
 * The level is an address (`#logs?level=WARNING`), a link per choice, as
 * History's kinds are, so a narrowed page is one a person can keep.
 *
 * TEXT IS SET WITH textContent, NEVER innerHTML — the rule is at `core/render.js`.
 * A line's message can carry words from outside (a museum's error text), and
 * is only ever text.
 */

import { api } from "../core/api.js";
import { table } from "../core/badges.js";
import { counted, number } from "../core/counting.js";
import { stamp } from "../core/dates.js";
import { DEBUG } from "../core/debug.js";
import { el, emptyState, render } from "../core/render.js";
import { link } from "../core/router.js";
import { state } from "../core/state.js";

/* The narrowings offered, lowest level first: each shows its level and those above. */
const LEVELS = [
  { key: "", label: "Everything" },
  { key: "WARNING", label: "Warnings and errors" },
  { key: "ERROR", label: "Errors" },
];

/* A level as a person reads it. */
const LEVEL_WORDS = { DEBUG: "Debug", INFO: "Info", WARNING: "Warning", ERROR: "Error", CRITICAL: "Critical" };

function levelFilter(current) {
  const item = (each) =>
    el("li", {}, [
      link({ view: "logs", params: { level: each.key } }, { class: "link", text: each.label, "aria-current": each === current ? "page" : null }),
    ]);
  return el("ul", { class: "log-levels", "aria-label": "Show" }, LEVELS.map(item));
}

/* What a line carried beyond its columns, in a disclosure: debug's alone. */
function fieldsCell(line) {
  const fields = line.fields && typeof line.fields === "object" ? line.fields : {};
  if (!Object.keys(fields).length) return "—";
  return el("details", { class: "raw-details" }, [
    el("summary", { text: "Fields" }),
    el("pre", { class: "log-fields", text: JSON.stringify(fields, null, 2) }),
  ]);
}

function lineRow(line) {
  const row = [
    el("time", stamp(line.time)),
    LEVEL_WORDS[line.level] || line.level,
    line.logger,
    line.event || "—",
    line.message,
  ];
  return DEBUG ? [...row, fieldsCell(line)] : row;
}

export async function viewLogs(generation) {
  const current = LEVELS.find((each) => each.key === (state.params.level || "")) || LEVELS[0];
  const query = current.key ? `?level=${encodeURIComponent(current.key)}` : "";
  const reading = await api(`/api/system/logs${query}`);
  const lines = Array.isArray(reading.lines) ? reading.lines : [];
  const headers = ["Time", "Level", "Component", "Event", "Message", ...(DEBUG ? ["Fields"] : [])];
  render(
    generation,
    el("h1", { text: "Logs" }),
    el("p", {
      class: "page-facts",
      text: `${counted(reading.held, "line")} since this server started, at most the newest ${number(reading.capacity)}.`,
    }),
    el("p", {
      class: "muted",
      text: "Kept in memory, so a restart starts them again. A request this server answered is not listed; one it refused or failed is. The container's own output keeps every line.",
    }),
    levelFilter(current),
    lines.length
      ? table(`${counted(lines.length, "line")}${current.key ? ` at ${current.label.toLowerCase()}` : ""}, newest first.`, headers, lines.map(lineRow), {
          stacked: true,
        })
      : emptyState(
          current.key ? `Nothing at ${current.label.toLowerCase()} has been logged since this server started.` : "Nothing has been logged since this server started.",
        ),
    reading.unformatted
      ? el("p", { class: "muted", text: `${counted(reading.unformatted, "line")} could not be kept here; the container's output has them.` })
      : null,
  );
}
