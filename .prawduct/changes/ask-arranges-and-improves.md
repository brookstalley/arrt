---
schema: 1
type: feature
scope: ask-arranges-and-improves
date: 2026-12-29
title: Ask says where art comes from, arranges the collection, and finds better scans of works too small for a wall
closes: []
---

Ask answers four questions it could not: where art can come from, art like an artist's by people working now, the
collection arranged by year, school or theme, and which works are too small for a wall and what the museums have that is
bigger. It proposes, and the curator presses: an arrangement comes as a card that makes the theme and hangs it, and each
bigger scan as a find to take or to compare.

- **A theme can keep itself in order**, by year, by school or by subject. A theme Ask arranges holds the whole collection
  and goes on holding it, but for a work taken out by hand. Hanging one sets that wall to play in order.
- **A work held can have a bigger scan looked for**, from its page (*More › Look for a better scan*) or by Ask. A museum's
  own scan of the same picture is taken on one press; any other is compared first, which the server insists on. What comes
  back replaces the picture only if it is whole and bigger, and the picture replaced is kept to go back to.
- **3tears moves from 0.65.0 to 0.102.0.** Importing its models now loads `asyncpg`, which Arrt does not use.
- **A reply with nothing readable in it is asked for again**, up to the step limit, which is now 12.
- **Retry in Activity fetches from the source that failed** when somebody had named one for a work that has a picture.
- **A page that draws itself again keeps the keyboard where it was**, caret and all.

## Consumer note

- **MCP:** a new tool, `art_scans` (`small`, `status`, `look`, `take`, `go_back`). `art_theme` gains `propose`, and
  `create` and `update` take `arranged_by`; `create` and `propose` take `placings`, by a work's `artwork_id` or the `ref`
  that `propose` lists it by.
- **HTTP:** `GET /api/better-scans`, `/api/works/{id}/better-scans` and `/api/works/{id}/earlier-image` are new, and
  `/api/themes` carries how a theme is ordered. An arranged theme refuses a move by hand and says how to end the arrangement.
- **The catalogue** gains columns on `themes`, `theme_memberships` and `acquisition_queue` and the tables
  `replaced_originals` and `theme_removals`. An older release opens the file and ignores them; its shape generation does not move.
- **Disk:** a work whose picture is replaced keeps the one before, one file a work.
- No change to the contract with Arrt Player.
