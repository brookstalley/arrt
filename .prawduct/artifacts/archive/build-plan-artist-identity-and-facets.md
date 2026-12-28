---
artifact: build-plan
version: 1
scope: artist-identity-and-facets
branch: feature/artist-identity-and-facets
base: develop
working-branches: []
partition: two delegates in parallel, Chunks 01 and 02, each in an isolated worktree; the coordinator integrates on this branch and runs the heavy suites. Chunk 03 waited for the owner's palette ruling (2026-12-14) and is built by the coordinator in this worktree.
depends_on:
  - artifact: data-model
  - artifact: project-preferences
last_validated: null
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: artists linked by the server, and the Artworks rail's empty facets (#252, #165)

## What this plan is

The owner, 2026-12-14, choosing from the ranked list of server-side UX work: "1. Yes we have to get that" (#252,
new artists stay unlinked until the matcher is hand-run) and "2. Also important" (#165, the Artworks rail's artist
and palette facets are always empty), "Let's get those two using subagents".

## Goals

- **Response taken:** proceed, citing the two issues, with the open questions each leaves answered below as the
  coordinator's inferences, except palette's vocabulary, which is asked (Chunk 03).
- **#252's goal:** an artist the Library holds is linked to its Wikidata item without anyone running a command, so
  the Artist page, search and *Similar artists* work for it (UX review finding 8). Ruling 7's rules stand unchanged:
  `data-model.md` § Registry identity, and `IdentityService`'s docstring.
  `[DECISION: the matcher runs in the server, on the topic sweep's thread, before each topic pass | the sweep is
  already the one background reader of Wikidata, is nudged on every acceptance and every QID change, and a QID
  matched before the topic pass gives the work its artist's movements in the same pass | coordinator's call]`
  `[DECISION: a pass asks the registry again about an unmatched artist or work only when what it would ask with has
  changed (name, years, the QIDs of its works, its source identifiers) or the sweep's interval has passed | an artist
  left ambiguous or unknown would otherwise cost a name search on every nudge, which is every acceptance |
  coordinator's call]`
  `[DECISION: python -m arrt.identify stays, as the way to read the full report of what could not be matched | it is
  still the only place the ambiguous and undated names are listed; its docstring says the server now does the
  matching | coordinator's call]`
  `[DECISION: no new owner question for the issue's second open question | a Get already carries the work's QID into
  acceptance as the curator's (discovery.py `_accept`), and the matcher's first rule (the one creator of an
  artist's matched works) then links the artist on the next pass | coordinator's call, by reading the code]`
- **#165's goal:** every facet kind the rail can offer has values from a real catalogue, or a recorded reason it
  does not. The rail already hides a kind with no values (`collection.js` `facetRail`), so this is about filling
  them, not hiding them.
  `[DECISION: the artist facet is derived at read time from each work's artist, not written as work_facets rows |
  rows would be a second copy of artworks.artist_id to keep current across renames, merges, reassignment and
  servers with no Wikidata; a derivation cannot go stale | coordinator's call]`
  `[DECISION: the artist facet's value is the artist's display name and its value_qid the artist's QID; it is
  sourced, from the catalogue | two artists with one display name share a rail value, accepted at household
  scale | coordinator's call]`
- **Out of scope:** surfacing the matcher's ambiguous and undated artists anywhere but the hand-run report; facets
  from museum fields or a model (#135); smart playlists.

## Chunks

### Chunk 01: the server links artists and works to Wikidata (#252)

- **Type:** code
- **Delegate:** an Opus-class subagent, isolated worktree
- **What:** run `IdentityService`'s matching on the topic sweep's thread before each topic pass, with memory of what
  was asked so an unchanged unmatched artist or work is asked again only after the interval. Ruling 7's rules and
  the curator's word stand exactly as now. Each pass logs at INFO what it matched and what stayed open, as the
  topic pass does. A pass that cannot reach Wikidata writes nothing and does not stop the topic pass.
- **Deliverables:** `arrt/src/arrt/library/services/identity.py`, `arrt/src/arrt/library/services/topic_sweep.py`,
  `arrt/src/arrt/services/container.py`, `arrt/src/arrt/identify/__main__.py`, `arrt/tests/unit/test_identity.py`,
  `arrt/tests/unit/test_topic_sweep.py`, `.prawduct/artifacts/data-model.md` (§ Registry identity: who runs the
  matcher)
- **Done when:** a test through the sweep shows an artist accepted after start linked by the next pass with no
  command run, and its movements written in that same pass; a curator's QID and a curator's "none" are untouched;
  an unchanged ambiguous artist is not asked again within the interval and is asked once its name or years change;
  Wikidata unreachable leaves the topic pass running. Each new check has fail-first evidence. The curation suite's
  tests for these files pass on the pool.

- **Changed at the boundary review, 2026-12-14:** the paired code review found that a registry failing part way
  through the artists' name searches discarded every artist already decided, so a registry throttling at the same
  point each pass would never link anyone (#252's own failure); that a shutdown waited on every remaining search; and
  that a curator's artist QID, checked before a network call and written after it, could duplicate one the matcher
  wrote meanwhile. `[DECISION: decided artists are written and remembered before the failure is raised; `match` takes
  a stop check, asked before each name search; the curator's write re-checks under the store's lock | the earlier
  "accepted, bounded at household scale" was the coordinator's call, and the throttling case makes the bound false |
  coordinator's call]`

### Chunk 02: the artist facet, derived from the catalogue (#165, artist half)

- **Type:** code
- **Delegate:** an Opus-class subagent, isolated worktree
- **What:** every read of facets the Artworks rail and the Work page make sees one `artist` facet per work that has
  an artist: value the artist's name, `value_qid` the artist's QID, `sourced`, from the Library. It is never
  written to `work_facets`, so the writes (`record_facet`, `replace_sourced_facets`, removing a facet by id) never
  see it. Library › Topics must not list artists as topics. Taste's artist affinities must match it wherever taste
  reads a work's facets. *(Found at the build, 2026-12-14: nothing matches taste affinities against a work's facets;
  `taste.py` reads affinities by kind only. Every read of facets goes through `sqlite.py` `_FACETS`, so a future
  matcher sees the artist facet. Nothing to wire now.)*
- **Deliverables:** `arrt/src/arrt/persistence/sqlite.py`, `arrt/src/arrt/library/services/catalogue.py`,
  `arrt/tests/unit/test_work_facets.py`, `.prawduct/artifacts/data-model.md` (§ WorkFacet: the derived artist facet)
- **Done when:** `/api/works` returns artist facet values with counts, and filtering by one narrows the grid to that
  artist's works; a work reassigned to another artist moves in the counts with no write to `work_facets`; Topics
  lists no artist; removing a facet and a topic pass's replace never touch the derived row. Each new check has
  fail-first evidence. The curation suite's tests for these files pass on the pool, and the browser test for the
  Artworks rail.

### Chunk 03: the palette facet, computed from the image (#165, palette half)

- **Type:** code
- **Built by:** the coordinator, in this worktree (one chunk; the context a brief would carry was already gathered)
- **Ruling:** the owner, 2026-12-14: the free offline approach first, then see how it does
  (`.prawduct/owner-rulings.md`).
  `[DECISION: a palette is named in a fixed vocabulary of fifteen words: eleven colour names (Red, Orange, Yellow,
  Green, Blue, Purple, Pink, Brown, Black, White, Grey, the basic colour terms of English) and four of character
  (Dark, Light, Muted, Vivid) | words a curator says and the taste side can match; a closed set keeps the rail short
  and every value countable | coordinator's call]`
  `[DECISION: a colour name is a work's when it covers a tenth of the picture (a neutral, Black, White or Grey, a
  quarter), at most four, commonest first; a white or flat margin around the picture is trimmed before counting |
  judged by eye on the 40 distinct works of the owner's local catalogue copy, where Grey on every other work made it
  useless as a filter and photographs' white margins read as colour | coordinator's call]`
  `[DECISION: computed from the presentation master, when preparation makes one or finds the work has none from this
  rule; a startup backfill queues every work with a master and no palette | the master is the image every wall shows,
  preparation already owns knowing when it changed, and the queue already backfills masters the same way | coordinator's
  call]`
  `[DECISION: rows are `inferred`, with the rule as `source_note`, replacing the rule's own earlier rows only |
  `inferred` is what a source did not publish; the note says which rule, so a new rule is a new note | coordinator's
  call]`
- **What:** a pure-Pillow rule turns a work's master into palette values; `PreparationService` writes them as the
  work's palette whenever it makes a master or finds none from this rule; `AcquisitionQueue.owe_palettes` queues
  works with a master and no palette at startup. A master that cannot be read for a palette fails nothing: the wall
  does not need it, and it is owed again next start.
- **Deliverables:** `arrt/src/arrt/library/acquisition/palette.py`, `arrt/src/arrt/library/services/catalogue.py`
  (`replace_inferred_facets`), `arrt/src/arrt/persistence/catalogue.py` and `arrt/src/arrt/persistence/sqlite.py`
  (`works_owing_a_palette`), `arrt/src/arrt/library/acquisition/preparation.py`,
  `arrt/src/arrt/library/acquisition/queue.py`, `arrt/src/arrt/services/container.py`, their tests, and
  `.prawduct/artifacts/data-model.md` § WorkFacet.
- **Done when:** the rule names known colours and characters correctly on constructed images, and every value it
  can give is in the vocabulary; preparing a work writes its palette, preparing again writes nothing, remaking its
  master recomputes it; another source's or model's palette rows are untouched; an unreadable master
  leaves preparation succeeding; the startup backfill queues exactly the works owed. Each new check has fail-first
  evidence. `/api/works` returns palette values on the local catalogue copy.
- **Product check, 2026-12-14:** the server started on a scratch copy of the local catalogue with no model key made
  40 masters and read 40 palettes (0 unreadable, nothing spent); `/api/works` offered 14 palette values with counts,
  and `?palette=Red` returned the 7 works with red fields.
- **Accepted, not built:** a new rule must withdraw the old rule's rows itself. A work whose every rule value it
  already carried from another source writes no row of the rule's, and is read again at each start (a free read).

### Integration and review

- **Critic mode:** chunk review on each delegate's merged result, then `cumulative` at the boundary.
- **Heavy runs (coordinator only):** the governance, curation and contract suites and the browser suite on the pool,
  once, on the integrated branch.
