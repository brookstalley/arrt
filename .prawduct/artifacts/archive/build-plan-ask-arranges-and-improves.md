---
artifact: build-plan
version: 1
scope: ask-arranges-and-improves
branch: feature/ask-arranges-and-improves
base: develop
working-branches: []
last_validated: 2026-12-29
depends_on:
  - artifact: agents-and-memory
  - artifact: upgrades
  - artifact: api-contract
  - artifact: data-model
governed_by:
  - artifact: architecture
    dispositions:
      - "the Library/Programming seam (in-transition; interim rule: Programming imports only the facade) → conforms: a theme's order is Programming's, made from facts the facade hands over as plain data; the scan search is the Library's and learns nothing of walls"
      - "the manifest is the only channel to a Player, and a field a Player needs is a contract change → conforms: an arranged theme reaches a Player as an order of works, which the feed already carries"
  - artifact: data-model
    dispositions:
      - "identity is never a source URL → conforms: a better scan is a new source of the same work"
      - "a work is distinct from an image of it → conforms: taking a better scan replaces the Original and nothing else of the work"
      - "derived artifacts are regenerated, never transported → conforms: the master is remade from the new Original"
      - "a picture fetched from outside is kept under ART_ROOT/pictures → conforms: scans being compared use the look's previews, which are kept there"
  - artifact: security-model
    dispositions:
      - "text from outside reaches the page as text → conforms"
      - "Ask's one write is taste → conforms: it gains reads, a proposal that writes nothing, and a free question to the museums; every change is the curator's press"
  - artifact: experience-vision
    dispositions:
      - "rule 9, words a model wrote are marked as such → conforms: works Ask placed are marked as its placing, on the card and on the theme's page"
partition: serial, by one builder. Chunks 02 and 03 share the arranging rule, 04 and 05 share the scan search, and 03 and 05 both edit Ask's prompt and its thread.
lifecycle: completed
archived: 2026-12-29
released_in: v0.14.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: Ask answers where art comes from, arranges the collection, and finds better scans

Builds the small part of #177 the owner asked for on 2026-12-29; #178 stays parked.

## Goals

- **Response taken:** proceed, citing the owner's request and three answers of 2026-12-29 (`.prawduct/owner-rulings.md`).
- **The four questions are answered**, measured on Ask's real model by `arrt/tests/eval/ask.py`: where art comes from; art
  like Warhol's by people working now; the collection arranged by year, by theme or by school; which works are not at their
  best, and better scans of them.
- **Before (2026-12-29, one run each, $0.02 in all):** the sources were refused it; it named eleven artists after Warhol,
  mostly his own generation, and no work; it knew the right order and could not make it; and it answered resolution from
  the wrong list, calling works with no picture the only trouble.
- `[DECISION: no card for a priced search | the baseline reaches living artists through Wikidata, so instructions are
  enough; a Get by intent keeps its own page and price | builder's, from measurement]`
- `[DECISION: "scene" is answered with a theme | a scene here is one work per wall held for a while; what was described is a
  theme with an order | builder's]`
- `[DECISION: a theme may keep itself in order by year, by school or by subject, and the order is remade from the works'
  facts whenever one changes | the owner's "yes keep it up to date". Facts often arrive minutes after a work does, so
  placing it once on arrival would leave it at the end for good | owner's, the mechanism builder's]`
- `[DECISION: a theme Ask arranges holds the whole collection and goes on holding it: each work accepted later joins it once,
  as each joins the default theme, a work whose Get named another theme included | it was asked for as "my collection". A work taken out by hand
  stays out | builder's]`
- `[DECISION: groups stand in the order of their works' middle year, works in a group by year, undated works last in theirs, and
  works in no group last of all | one rule for both groupings, and a show that moves forward in time | builder's]`
- `[DECISION: a recorded school beats Ask's placing; for subjects Ask's placing beats the record | a school is a fact somebody
  published. The subjects recorded are what a picture depicts ("biplane", "watch", "Leda"): 22 different ones among 15 of
  the owner's 61 works, which group nothing | builder's]`
- `[DECISION: an arranged theme refuses a move by hand, saying how to end the arrangement | ending it silently would lose the
  order the curator asked for, and keeping a hand-placed work in it would be undone by the next change | builder's]`
- `[DECISION: hanging an arranged theme sets that wall to play in order | shuffling it would throw away the one thing it is for.
  It stays the wall's own setting, shown on its page and changeable there | told to the owner, not objected to]`
- `[DECISION: a better scan is one whose long edge is at least a fifth longer than the held one's | measured 2026-12-29 on 21
  works: the real gains were 3.0 and 2.0 times, the two not worth a fetch 1.12 and 1.08 | builder's]`
- `[DECISION: a scan is taken on one press when its source is a museum's own and it matches the image held; any other is shown
  beside the held one first, and the server refuses it unless told the curator compared them | the owner's ruling | owner's]`
- `[DECISION: whatever replaces a complete image, the replaced one is kept until the next replacement, and going back swaps
  the two | one step of undo, for one extra file a work. The new image gets its own file, so the row changes hands in one
  transaction and no crash leaves a row naming other bytes | builder's]`
- `[DECISION: what a search for better scans found is kept in memory, as a look's answers are | asking again is free; a restart
  forgets it | builder's]`

## What the new stored facts must answer

`themes.arranged_by`: how does this theme order itself, if it does? `themes.holds_all`: does a newly accepted work join?
`theme_memberships.placed_in`: which group did Ask put this work in, for this theme only? `replaced_originals`, one row a work:
what did this work hold before, from which source, how big, and where is the file? The acquisition queue's `better_only`:
may this fetch replace the held image only with a bigger one? All are additions, so an older release opens the file and
ignores them, and the catalogue's shape generation does not move.

## Chunks

### Chunk 01: 3tears 0.102, where art comes from, and artists working now

**Type:** code
**Foreign API:** 3tears

- **What:** the 3tears packages move from 0.65.0 to 0.102.0. Ask may read `source_plugins`, and is told how to answer where art comes
  from, and how to answer "like X, but modern" with living artists and works of theirs.
- **Deliverables:** `arrt/pyproject.toml`, `arrt/uv.lock`, `arrt/src/arrt/ask/prompt.py`, `arrt/src/arrt/ask/agent.py`,
  `.prawduct/artifacts/ask-agent-findings.md`, `.prawduct/artifacts/api-contract.md`.
- **Tests:** every action in scope has its line in the curator's words; the eval's checks for the two questions.
- **Done when:** 0. verify-api: `create_chat_model`, `StreamingResponse` and `create_web_search_tool` read in 0.102.0's source and
  Ask's own suites green on it; 1. the two evaluation requests pass; 2. the curation suite passes.

### Chunk 02: a theme that keeps itself in order

**Type:** code · **Critic mode:** final
**Exposed API:** `art_theme` and `/api/themes`

- **What:** `arranged_by`, `holds_all` and `placed_in`; the rule that turns facts into an order; the order remade when a work's facts
  change, when works join, and at start; the theme page saying how it is ordered and changing it; hanging one sets the wall to
  play in order.
- **Deliverables:** new `arrt/src/arrt/programming/arranging.py`, `arrt/src/arrt/programming/themes.py`,
  `arrt/src/arrt/programming/display.py`, `arrt/src/arrt/library/facade.py`, `arrt/src/arrt/library/events.py`,
  `arrt/src/arrt/library/services/catalogue.py`, `arrt/src/arrt/persistence/records.py`, `arrt/src/arrt/persistence/sqlite.py`,
  `arrt/src/arrt/http/routes/themes.py`, `arrt/src/arrt/http/models.py`, `arrt/src/arrt/mcp/tools.py`,
  `arrt/src/arrt/mcp/bindings.py`, `arrt/src/arrt/http/static/screens/theme.js`, `.prawduct/artifacts/data-model.md`,
  `.prawduct/artifacts/api-contract.md`, `.prawduct/artifacts/information-architecture.md`.
- **Tests:** the rule on its own (each order, ties, undated, unplaced, a work in several schools, Ask's placing against a
  record's); through the running server, a work accepted later whose year arrives after it takes its place in the feed of a wall
  hanging the theme; a hand move refused; an older file opened.
- **Done when:** the above pass, and the theme page's browser tests.

### Chunk 03: Ask proposes the arrangement, and the curator makes it

**Type:** code
**Visual change:** yes

- **What:** `art_theme(action='propose')`, which writes nothing and answers with the groups, how many works are in each, and the
  works it could not place; Ask's card, which makes the theme on a press and then offers to hang it.
- **Deliverables:** `arrt/src/arrt/mcp/tools.py`, `arrt/src/arrt/mcp/bindings.py`, `arrt/src/arrt/ask/prompt.py`,
  `arrt/src/arrt/ask/agent.py`, `arrt/src/arrt/ask/cards.py`, `arrt/src/arrt/http/static/core/asking.js`,
  `arrt/src/arrt/http/static/app.css`, `.prawduct/artifacts/security-model.md`, `.prawduct/artifacts/api-contract.md`.
- **Tests:** a scripted model's reply carries the proposal it made last; the card makes that theme and hangs it, in a browser; what
  is proposed is what is made.
- **Done when:** the above pass, and the three arranging evaluation requests.

### Chunk 04: a better scan of a work already held

**Type:** code · **Critic mode:** final
**Exposed API:** `art_scans` and `/api/works/{id}/better-scans`

- **What:** ask the image sources about held works; judge what is found against the image held; take one through the acquisition
  queue; keep the replaced image, and go back to it.
- **Deliverables:** new `arrt/src/arrt/library/services/better_scans.py`, `arrt/src/arrt/library/services/look.py`,
  `arrt/src/arrt/library/acquisition/service.py`, `arrt/src/arrt/library/acquisition/queue.py`,
  `arrt/src/arrt/library/services/catalogue.py`, `arrt/src/arrt/persistence/records.py`, `arrt/src/arrt/persistence/sqlite.py`,
  `arrt/src/arrt/services/container.py`, new `arrt/src/arrt/http/routes/better_scans.py`, `arrt/src/arrt/http/models.py`,
  `arrt/src/arrt/mcp/tools.py`, `arrt/src/arrt/mcp/bindings.py`, `arrt/src/arrt/http/static/screens/work.js`,
  new `arrt/src/arrt/http/static/core/better.js` and `core/addresses.js`,
  `.prawduct/artifacts/upgrades.md`, `.prawduct/artifacts/data-model.md`, `.prawduct/artifacts/api-contract.md`.
- **Changed while building:** a tool of its own, `art_scans`, since four more actions took `art_catalogue`'s description past the
  2,048 bytes a client reads. A held picture's address is made in one module (`core/addresses.js`), and changes when the picture
  does: a browser went on showing the picture replaced.
- **Tests:** a smaller, a partial and a different picture each leave the held image alone; a museum's match is taken on one press and
  a contributor's is refused without the comparison; going back restores the bytes; a failed fetch changes nothing; the mat stays.
- **Done when:** the above pass, and the work page's browser tests.

### Chunk 05: Ask says which works are not at their best, and offers what it found

**Type:** cumulative-final
**Visual change:** yes

- **What:** Ask can list the works too small to fill a wall (a Player never enlarges one, so it hangs small), start the search for better scans and say what it found; its card shows progress
  and each find, with the press or the comparison. The whole evaluation is run and recorded.
- **Deliverables:** `arrt/src/arrt/ask/prompt.py`, `arrt/src/arrt/ask/agent.py`, `arrt/src/arrt/ask/cards.py`,
  `arrt/src/arrt/mcp/bindings.py`, `arrt/src/arrt/http/static/core/asking.js`, `arrt/tests/eval/ask.py`,
  `arrt/tests/eval/test_ask_requests.py`, `.prawduct/artifacts/ask-agent-findings.md`,
  `.prawduct/artifacts/agents-and-memory.md`, new `.prawduct/changes/ask-arranges-and-improves.md`.
- **Changed while building:** the list is `art_scans`' `small`, and the card asks `GET /api/better-scans` for several works at
  once. `core/better.js` draws both places. From the whole evaluation: Ask is told which actions are open to it, a reply with
  nothing readable in it is asked for again, placings take a short `ref`, and an answer that repeats its card fails its check.
- **Changed by the boundary review (2026-12-29, 8 blocking):** a Retry in Activity keeps the scan it was pressed for; a work
  that leaves an arranged theme leaves the rest in order; a work archived when a theme of everything was made joins it when
  restored (`theme_removals` is what keeps out one taken out by hand); the held picture is prepared before another is
  fetched from a source somebody named; the card asks in lots of 100; an answer given beside a tool call ends the reply, once the model has been asked again and had nothing to add; a lost search is said to be lost;
  and a page that draws itself again leaves the keyboard where it was. The placing rules moved from the MCP binding to
  `programming/arranging.py`, where `Proposal` says what is left to place.
- **Tests:** the card in a browser, with a search under way, a find to press, a find to compare, and nothing found.
- **Done when:** every evaluation request passes within the $2 the owner allowed; all suites pass; the boundary review is clean;
  #177 says what is built and what is left.
