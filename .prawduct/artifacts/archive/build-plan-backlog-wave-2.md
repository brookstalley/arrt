---
artifact: build-plan
version: 1
scope: backlog-wave-2
branch: fix/backlog-wave-2
base: develop
working-branches: []
last_validated: null
depends_on:
  - artifact: architecture
  - artifact: data-model
  - artifact: player-contract
  - artifact: api-contract
  - artifact: source-plugins
  - artifact: security-model
  - artifact: observability-strategy
  - artifact: operational-spec
  - artifact: nonfunctional-requirements
  - artifact: information-architecture
  - artifact: accessibility-spec
  - artifact: design-direction
  - artifact: procurement-corpus
  - artifact: wikidata-findings
  - artifact: openrouter-api-findings
  - artifact: project-preferences
governed_by:
  - artifact: architecture
    dispositions:
      - "operation logic lives only in the service layer; MCP and HTTP are thin → conforms: every new act (04's dark hours, 09's commentary and mat offer, 10's system reads, 11's claimed-hosts reading) is one service method with an HTTP and an MCP binding over it; 02 moves the hand-copied narrowing list into one service helper, and pins the MCP theme option to the HTTP shape with a test both surfaces run, which is the 2026-10-05 amendment's second route (issue #204 is the one it named)"
      - "the Player makes only the requests `contract/routes.json` names → conforms: no route is added to or moved in `contract/routes.json`; contract 1.4.0 adds one optional heartbeat key, corpus and schedule vectors, and prose"
      - "a display device renders its own label, and the label travels as metadata → conforms: 03 changes only label text the server sends and the corpus that measures it; layout and the measurers stay the Player's, filed in its repository"
      - "the Library/Programming seam (one-way imports, remote-shaped facade, no new cross-seam foreign key, change carried by events) → conforms: 04's two columns are on Programming's own walls table and reference nothing; the household time zone reaches Programming as a callable the container injects, as `label_units` does, never an import; 09's new `work.label_changed` is announced through `library/events.py` after commit, which is rule 4; no chunk adds a foreign key, and `tests/preferences/test_seam_foreign_keys.py` and `tests/preferences/test_seam_imports.py` hold that"
  - artifact: data-model
    dispositions:
      - "identity is never a source URL → conforms: 05 and 06 identify a holder's record by its own id and compare titles and makers through phase 2; a URL is only where a record is read"
      - "a work is distinct from an image of it → conforms: 07's P6243 files are more instances of one work, merged with its P18 by file title"
      - "per-device runtime state never lives in the catalogue → conforms: 01's receipt instant is written into the heartbeat files under the art root, not the catalogue; 04's dark hours are a wall's configuration, set by the curator, not a device's state"
      - "derived artifacts are regenerated, never transported → inapplicable because no chunk adds or moves a derived artifact"
      - "a picture Arrt fetches from outside is kept under `ART_ROOT/pictures/`, and only the store fetches → conforms: 05 and 06's `fetch_preview` methods are one call to the interface-1.9 `read_preview`, the store stays their only caller (`arrt/tests/unit/test_only_the_store_fetches_previews.py`); 11's backfill reads records through each plugin's `Reader`, never a preview"
  - artifact: security-model
    dispositions:
      - "text from outside reaches the page as text; an outside image or link only from a named host or a checked id → conforms: 01's panel problem, 10's log lines and 11's hosts are set as text, and 11 builds no link from a host; `tests/preferences/test_external_text.py` reads every new script"
      - "§ Source plugins names the hosts each plugin asks and reads → conforms after 05 and 06, which each add a paragraph for their plugins; 07's P6243 query goes to the Commons API host already listed"
  - artifact: observability-strategy
    dispositions:
      - "one JSON object per line, each with its event → conforms: every new log site names an event (`client.clock_skew`, `wall.clock_skew`, `household.neighbour_failed`, `catalogue.commentary_set`, the backfill's per-plugin summary); 10's log ring formats through `JsonFormatter`, so what the page shows is what the journal holds"
  - artifact: nonfunctional-requirements
    dispositions:
      - "spend ceilings are provider-enforced, never application-enforced → conforms: 09's mat offer is a paid call with a shown estimate and a recorded spend, refused by nothing but the provider; 12 corrects the search price an estimate is built from and refuses nothing"
  - artifact: procurement-corpus
    dispositions:
      - "discovery is never shown a held-out artist → conforms: 05, 06 and 07's module docstrings and 12's phase-1 prompt name no Part B artist; `tests/preferences/test_held_out_artists.py` reads all of `arrt/src`, so a leak there fails by name; recorded fixtures under `arrt/tests` are not scanned and do not reach a model"
      - "a source that reads pages treats a page it does not recognise as 'could not be asked' → conforms: each new plugin has the gap-5 test (a 200 that is not the expected page)"
      - "a photograph or installation view of a work is its image; another work is never attached in its place → conforms: 07 offers a P6243 file whatever its framing, and 282's wording stops presenting a P18 as a compared museum record; it re-ranks nothing"
  - artifact: operational-spec
    dispositions:
      - "§ Backup and Restore (a backup is restored from) → conforms after 08, which tests the writer through `__main__` with non-default values and on a damaged file; the restore test is unchanged"
  - artifact: information-architecture
    dispositions:
      - "the curation surface is laid out like the *arr apps → conforms: 10 puts About at the end of System › Status, where Sonarr and Radarr put it, and Logs and Tasks under System as theirs are; 11 adds a section to Settings › Sources, not a page; `tests/preferences/test_screen_tables.py` holds the new rows"
      - "navigation is a link; an act is a button → conforms: 09's Edit… and Ask for three… are buttons; 10's two pages are reached by sidebar links"
  - artifact: accessibility-spec
    dispositions:
      - "WCAG 2.1 AA on the curation browser, colour never the sole carrier of state → conforms: every changed screen is keyboard-reachable with labelled fields, read by the coordinator's UX walk (Chunk 13)"
      - "the e-paper label is legible at standing distance → conforms: 03 adds the real worst cases the Player's measurers must meet; re-taking the quoted figures is the Player's, on the panel's machine"
  - artifact: design-direction
    dispositions:
      - "the stylesheet is the source of truth for token values → conforms: any rule 09, 10 or 11 adds to `arrt/src/arrt/http/static/app.css` uses existing tokens (`arrt/tests/unit/test_design_tokens.py`)"
  - artifact: project-preferences
    dispositions:
      - "a found problem is fixed, not filed → conforms: this wave is that preference applied to the rest of the open backlog, on the owner's word"
      - "delegation policy (feature tests only, fail-first proof for every new check, plan refs that resolve) → conforms: every chunk names its ceiling and asks for the failing output; `prawduct-hook verify-chunk-refs` is run on each chunk before dispatch"
      - "a released contract minor is additive → conforms: 1.4.0 adds an optional key with must-not-refuse invalid fixtures, two corpus records, a schedule vector if one is missing, and prose; the one changed answer is the client heartbeat's `too_large` row, whose status and body are unchanged and whose `means` says the server now remembers a too-large report from a known client, recorded under § Releases"
      - "the two planes agree on the key a heartbeat's instant is reported under → conforms: `reported_at` stays required and validated; 01's `received_at` is a key the server writes into its own stored copy, never read from or sent on the wire, and `arrt/tests/contract/test_heartbeat_key.py` is unchanged"
      - "catch specific exceptions; a broad catch carries its pragma and reason → conforms: 04's per-neighbour catch is the one broad catch added, with `prawduct:allow prawduct/broad-except` and its reason, and a mutation of it is shown caught"
      - "no hardcoded deployment values → conforms: 04 sets no default time zone, and 08 and 10 add no address; `tests/preferences/test_deployment_values.py` reads every changed file"
      - "each plane's tests live in its `tests/` → conforms: every new test is under `arrt/tests/`, `contract/tests/` or the root's `tests/`"
partition: "delegated, one wave. Chunks 01-12 are twelve build delegates, each in its own isolated worktree reset to fix/backlog-wave-2. Opus-class, high effort, for 01 and 03-10 and 12 (contract, programming, acquisition, foreign APIs or a paid path); Sonnet-class, high effort, for 02 and 11, which are fully specified. Files are disjoint except these seams, each region with one owner: (1) `contract/` and `.prawduct/artifacts/player-contract.md`: 01 owns `contract/schemas/client-heartbeat.v1.schema.json`, its fixtures, `contract/fixtures/index.json`, `contract/transport.json` and the contract's § The heartbeat and § Transport; 03 owns `contract/vectors/label-corpus.json`, `contract/tests/test_label_corpus.py` and § The manifest's label; 04 owns `contract/vectors/schedule.json`, § Time and § Scenes; only Chunk 13 edits `contract/pyproject.toml`, § Releases, § What a Player does at 1.4.0 and `contract/released/`. (2) `arrt/src/arrt/services/container.py`, `arrt/src/arrt/__main__.py`, `arrt/src/arrt/app.py`: 04 (the time-zone callable), 08 (one receipt path, the backup writer's construction, the healthz docstring), 10 (the periodic loops and the task board), 11 (the backfill command), 12 (one comment). (3) `arrt/src/arrt/persistence/backup.py`: 01 (the receipt reader), 08 (one receipt-path function), 10 (the loop). (4) `arrt/src/arrt/http/models.py`, `arrt/src/arrt/http/routes/`, `arrt/src/arrt/http/api.py` and `arrt/tests/unit/test_route_table.py`: each chunk its own models and handlers; 01 owns `HeartbeatOut` and `BackupOut` whole, including the backup sentence 08 would otherwise reword; 02 and 09 share `arrt/src/arrt/http/routes/works.py` (02 the facet shape, 09 the new handlers); 04, 09 and 10 append to the registration order. (5) `arrt/src/arrt/mcp/bindings.py` and `arrt/src/arrt/mcp/tools.py`: 01, 02, 04, 09, 10, 11, each its own handlers and dispatch rows; the last to merge trims to `DESCRIPTION_BUDGET_BYTES` if the tool descriptions outgrow it. (6) `arrt/src/arrt/persistence/sqlite.py`, `arrt/src/arrt/persistence/durable.py`, `arrt/src/arrt/persistence/records.py`: 01 (the ORDER BY renderer, `BackupReading`), 02 (the artist order, `define_function`'s arity), 04 (the walls columns and record); no chunk adds a migration step. (7) `arrt/src/arrt/http/static/`: 01 `screens/clients.js`, 04 `screens/walls.js`, 08 one sentence of `screens/health.js`, 09 `screens/work.js`, 10 `app.js`, the new screens and the About section appended to `screens/health.js`, 11 `screens/sources.js`; `arrt/src/arrt/http/static/app.css`, `arrt/tests/browser/payloads.py` and `arrt/tests/browser/conftest.py` append-only. (8) `arrt/src/arrt/config.py` and `.env.example`: 09 (the mat offer's estimate) and 12 (the search price and the engine's reason); `.env.example` also 04, 06 and 08, each its own commented lines. (9) the plugin enumerations (`arrt/pyproject.toml` entry points, `arrt/tests/unit/test_source_plugins.py`, `arrt/tests/integration/test_startup.py`, `arrt/tests/live/test_corpus_finds_through_the_plugins.py`, `arrt/tests/unit/test_persistence_boundary.py`, `arrt/tests/unit/test_heresay_sources.py`), `docs/source-inventory.md`, `docs/source-plugins.md`, `.prawduct/artifacts/source-plugins.md` and `.prawduct/artifacts/security-model.md` § Source plugins: 05 and 06 append, 07 and 12 write the interface history. (10) `arrt/src/arrt/library/sources/plugin.py`, `arrt/src/arrt/library/discovery/images.py`, `arrt/src/arrt/library/discovery/phase_two.py`: 07 owns `API_VERSION` (1, 10), `FoundImage`'s two new fields and `_confidence`/`_rationale`; 12 adds `Finder.list_works` under 1.10. (11) `arrt/Dockerfile`: 08 owns the stages; 10 adds one build argument. `arrt/pyproject.toml` and `arrt/uv.lock`: 04 adds `tzdata`; 05 and 06 add entry points. (12) `arrt/src/arrt/library/services/catalogue.py`: 02 (the listing's narrowing), 09 (`set_commentary`). `arrt/src/arrt/programming/display.py`: 04, and 09 only if a label-only change is not republished. (13) `arrt/tests/unit/test_surface_parity.py`: 01, 02, 09, 11 each add their own test. (14) artifacts: `.prawduct/artifacts/information-architecture.md`, `.prawduct/artifacts/api-contract.md`, `.prawduct/artifacts/data-model.md`, `.prawduct/artifacts/observability-strategy.md`, `.prawduct/artifacts/operational-spec.md`, `.prawduct/artifacts/architecture.md`, `.prawduct/artifacts/accessibility-spec.md`, `.prawduct/artifacts/nonfunctional-requirements.md`, each chunk its own rows or sections. Merge order on fix/backlog-wave-2: 02, 01, 03, 07, 05, 06, 12, 04, 08, 10, 09, 11, with three hard constraints (07 before 12 for the interface bump, 08 before 10 for the Dockerfile and backup.py, 05 before 06 for the enumerations) and the rest by readiness; a builder whose branch conflicts is sent back to merge the wave branch into its own. The coordinator integrates, runs the heavy suites, the live probes by hand, the image suite and the Critic, cuts contract-v1.4.0 only on the owner's word, and owns Chunk 13."
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: backlog wave 2, the items that built on wave 1

## What this plan is

Wave 1 (`build-plan-backlog-wave-1.md`, change record `.prawduct/changes/backlog-wave-1.md`) built the 27
items that depended on nothing else and said wave 2 would be drawn when it merged: "the heartbeat and contract
items, the catalogue listing, the new source plugins, the browser features, the deployment debts". This is that
wave. Its scope is the coordinator's: twenty-eight issues. The triage reports of 2026-12-22 are in the gitignored
`.ux-walk/backlog-2026-12-22/triage/` of the main checkout, with the issue bodies in `issues/`; a delegate's
worktree does not carry them, so each brief gives their absolute path.

Every file path and line below was re-read on fix/backlog-wave-1 at 34ee0ba2. Wave 1's review fixes landed after
that commit, in acquisition (`direct.py`, `transport.py`, `queue.py`, `tiles.py`), the registry's inception reading,
dedup's credit split and the evaluation harness; a builder whose chunk reads one of those reads it as it is now. Where a triage line had moved or a
claim was no longer true, the chunk says so under **Stale in the triage**. Line numbers are today's, for finding
the place; a builder scopes a change by what the code is, not by its line.

| Chunk | Issues | Title | Model, effort |
|---|---|---|---|
| 01 | #97, #475, #315, #458 | Players' reports: one observed reading, dated by receipt; a panel's problem; a refused report | Opus-class, high |
| 02 | #204, #211, #135 | Catalogue listing: one narrowing list, Artworks by surname, `facet_id` gone | Sonnet-class, high |
| 03 | #141, #385 | Label corpus: the real worst cases, and an untitled work's title | Opus-class, high |
| 04 | #439, #425 | Programming: the household pass tidied; a wall's dark hours | Opus-class, high |
| 05 | #235, #228 | Sources: the Cleveland Museum of Art and the V&A | Opus-class, high |
| 06 | #231, #227 | Sources: the Smithsonian's art museums and Europeana | Opus-class, high |
| 07 | #221, #282, #140 | Commons reproductions, an honest Commons rationale, a makerless record's culture | Opus-class, high |
| 08 | #186 (all but (d) and the loop's double log), #433 | Deployment: the backup writer's debts and the image's test stage | Opus-class, high |
| 09 | #126, #379 | Work page: commentary written; three mat colours offered | Opus-class, high |
| 10 | #320, #186 (d) and (h)'s double log | System: About, Logs and Tasks, on one periodic loop | Opus-class, high |
| 11 | #457, #214, #454 | Sightings on the Sources screen; Hearsay backfill | Sonnet-class, high |
| 12 | #210, #150 | Discovery: an artist at a gallery; the OpenRouter drift reconciled | Opus-class, high |
| 13 | — | Integration, contract 1.4.0, the boundary review (the coordinator's) | — |

## Goals

- **Response taken:** proceed, citing the issues, under the owner's "Just go big" and "Yes to all" of 2026-12-22
  (`.prawduct/owner-rulings.md`). Each builder starts from its triage entry, re-checked against the tree as this plan
  records it, not from the issue text.
- **Product:** the household's server tells the truth about its Players and its hours, and reaches more art. A Pi
  that boots with a stale clock is dated by when it was heard; a panel that will not open says why; the office wall
  has dark hours its feed honours; four more open museum collections are searched; Commons offers every
  reproduction of a work and says what it compared; the curator can write a work's label line, ask for three mat
  colours, read the server's logs and tasks, and see where no reader reaches.
- **Architecture, what must hold:** thin bindings and the four seam rules (`architecture.md` § Direction). The
  contract changes of this wave release as **one** `arrt-contract` minor, 1.4.0, tag `contract-v1.4.0`, cut only on
  the owner's word (every earlier tag was: `owner-rulings.md` 2026-11-13 and 2026-11-25). The wave can merge before
  the tag: 1.3.0 merged on 2026-11-20 and was tagged on 2026-11-25. The source-plugin interface moves to 1.10,
  additively, once, owned by Chunk 07. The catalogue's shape generation stays 1: no chunk adds a migration step,
  and the only new columns (04's) are widened onto older files as `mat_mode` and the aspect bounds were.
- **Constraints:** a delegate runs feature tests only (`project-preferences.md` § Workflow, `Delegate
  verification`). Every new or rewritten check comes back with its failing output against today's code or a
  deliberate re-break, naming the input that trips it (`Delegation`, rule 2). A test is a contract: where an item
  changes behaviour an existing test encodes, its setup may change and its assertions may not be weakened, and the
  report says which and why. **No builder spends money.** The only requests to the outside a builder may make are
  the free ones named in Chunks 05, 06 and 07, each counted; every `live_*` marker is run by the coordinator, by
  hand. Nothing here reaches a television, a panel or the NAS.
- **Tradeoffs accepted:**
  - #425 makes the feed honest about dark hours; a screen going dark needs arrt-player#35 and the Pi, and a Frame
    keeps its last picture until it can be switched off. Revisit when arrt-player#35 lands.
  - #141's re-taken legibility figures are Arrt Player's, on the panel's machine.
  - #379's paid re-measure (`llm_eval`) and #210's end-to-end run (a paid phase 1 against a live gallery) are the
    owner's to order; both are proven here offline. #210's Artlogic `list_works` lives in the private `arrt-sources`
    repository, so until that ships the new interface method has no implementation in production.
  - #454's real run sends museum traffic and is the operator's, on the NAS, dry run first.
  - The Smithsonian and Europeana plugins decline until the owner registers their free keys.
  - #150's per-request price for the other search engines was not re-measured; the 2026-12-22 run measured the
    pinned engine only.
  - #186(e)'s health probe in the homelab's monitoring, and whether anything on the NAS acts on `unhealthy`, are
    the homelab repository's.
  - #135's remaining ask, a model inferring facets, is a paid path with an open owner question; it leaves this wave
    as a new narrow issue the coordinator files (Chunk 13).
  - #320's Tasks page is read-only; *Run now* is not built.
  - Twelve delegates on one branch is one review of a large diff, as in wave 1, and one blocking finding holds the
    wave.
- **What I would do differently (the advisor's position):** two items are larger than one delegate should carry
  beside another. Europeana (#227) is the first plugin that reads arbitrary holders' hosts and judges titles in many
  languages; if Chunk 06 runs long, ship the Smithsonian and move Europeana to wave 3 rather than hold the wave. #320
  carries #186(d), the periodic-loop extraction, because Tasks is cheaper on one loop than on five hooks; if Chunk 10
  runs long, Logs can leave it. I would not add to this wave.
- **Decisions made in this plan** (each the coordinator's inference from the triage and the product's other
  choices, none an owner's ruling; the owner can veto any):
  - `[DECISION: #97 makes Observation the base of HeartbeatReading and BackupReading, each keeping its own describe() and a read-only reported_at or completed_at, and gives HeartbeatOut and BackupOut an ObservedOut base, so the wire is byte-identical | the timestamp's name on the wire is what the browser reads; inheritance gives Observation.absent callers | user can veto/override]`
  - `[DECISION: #475 writes a server-owned received_at into each stored heartbeat file, overwriting any a Player sent, ages both heartbeats by it when present and by reported_at otherwise, dates a showing by it, and logs client.clock_skew or wall.clock_skew once per episode when the two differ by more than 120 s; reported_at stays required; display_state.since stays the Player's | a key in the file, not its mtime, survives copies and keeps every seeded test file reading as it does; the label rule's 30-minute hold runs on the Player's own clock | user can veto/override]`
  - `[DECISION: #315's key is problem, an optional non-empty string of at most 500 characters on each label_outputs item, absent when the panel is fine; null and malformed values are invalid fixtures with server_must_refuse false, and the server drops the key and keeps the report; no new player state and no problem on display outputs | settings_url set the absent-never-null style in 1.2.0, and a Player's wording must not cost it its outputs | user can veto/override]`
  - `[DECISION: #458(a) outputs do not survive a refusal: the four readers in clients.py read through heard(), so a refused Player reads as one that has not reported its outputs | heard()'s docstring already argues it; assignment then behaves one way | user can veto/override]`
  - `[DECISION: #458(b) remembers a too-large client heartbeat as a refused report only when its token names a client; 413 stays the answer whatever the token; the wall heartbeat remembers nothing; transport.json's client too_large row says so and rides 1.4.0's § Releases | an unattributable report cannot be remembered; status and body are unchanged, so nothing a Player does changes | user can veto/override]`
  - `[DECISION: #458(c) exports one ORDER BY renderer from persistence/durable.py and sqlite.py calls it | two renderers of one grammar drift | user can veto/override]`
  - `[DECISION: #204 builds every listing's WorkQuery in one private CatalogueService helper and pins the MCP theme option to ThemeOptionOut with check_parity; matching_ids stays | works_filter needs the base set before the listing, so the copied narrowing list is the defect, not the method | user can veto/override]`
  - `[DECISION: #211 orders Artworks by a deterministic SQL function surname_fold(name, family_name) registered through define_function (given an arity), with artists.surname_key calling the same function; unattributed last, then the folded whole name, then title and id; no stored column | no migration or backfill, and it cannot drift from the Artists index | user can veto/override]`
  - `[DECISION: #135 drops facet_id from WorkFacetOut and keeps CatalogueService.remove_facet; the issue closes and a new item carries model-inferred facets with the owner's question | nothing reads the field, and re-adding a field is additive | user can veto/override]`
  - `[DECISION: #141 takes the triage's option b (real worst cases as the server sends them, through label_of and for_label) and changes for_label's fallback to return only the first part, so no dimension string carries a newline; the multi-line record puts its break in the field a real catalogue row carries one in, commentary if none is found | it matches the docstring, and the parts after the first are dropped in the read case already | user can veto/override]`
  - `[DECISION: #385 records that an untitled work's title is the empty string; the server never invents "Untitled" | a real title can be "Untitled", and the NGA source already sends "" | user can veto/override]`
  - `[DECISION: #439 refuses a neighbour whose rebuild raises anything, as a ServiceError refuses it, logging household.neighbour_failed at ERROR with its wall id, and the curator's own change is still written | a neighbour's failure must not cost the curator's act | user can veto/override]`
  - `[DECISION: #425 adds TIME_ZONE as a household Setting (IANA name, env-lockable like LABEL_UNITS) with no default: saving dark hours is refused, naming the setting, until it is set, and dark hours set before the zone was removed are not applied and Walls says why | a NAS container runs in UTC, and a silent default would darken the office at midday | user can veto/override]`
  - `[DECISION: #425 stores one daily span per wall as two nullable TEXT columns dark_from and dark_until (HH:MM, local), both or neither, widened onto older files with no migration step and no shape-generation rise; equal ends are refused; a start after its end crosses midnight; the cycle continues after a gap; scenes are clipped at feed-build time in one function shared by the scene layer and staging; no per-weekday table, no "skip tonight", no new vocabulary word | an older release ignoring the columns lights the wall at night, which is the behaviour before the feature, not a misread row (persistence/file.py's rule); an override stays one more builder input later | user can veto/override]`
  - `[DECISION: #425 adds the tzdata package as a runtime dependency | inferred, not measured: the image is debian bookworm-slim with a uv-managed Python, neither of which is known to carry a zone database, so zoneinfo would find no zone in the container | user can veto/override]`
  - `[DECISION: the builders of 05, 06 and 07 make the free measurement requests their chunks name, each counted and logged in the findings artifact, where the triage had the coordinator make them | the coordinator's scope for this wave; a builder measuring before it writes the client is the Foreign API rule, and a request list with a count is reviewable | user can veto/override]`
  - `[DECISION: no per-plugin build plan; this plan is the plan for each new plugin, and each gets its *-api-findings.md artifact | one plan per scope tag (planning methodology) | user can veto/override]`
  - `[DECISION: #235 fetches Cleveland's print JPEG, not its TIFF, and reports the print's size; no local copy of its open-data dump | 3,400 px clears the floor by far; a dump would need the daily-refresh machinery | user can veto/override]`
  - `[DECISION: #228 searches paintings, prints, drawings, watercolours, posters and photographs, photographs kept unless the measured 2D counts say otherwise; it ships even if IIIF tops out near 2,500 px | above the floor, and 20th-century prints and posters are on the owner's taste | user can veto/override]`
  - `[DECISION: #231 includes Cooper Hewitt filtered to prints, drawings and posters, declines without SMITHSONIAN_API_KEY, and its live probe uses the public DEMO_KEY | posters and drawings are wall art; a skipped probe turns the drift job red | user can veto/override]`
  - `[DECISION: #227 filters reusability=open and not by size, declines without EUROPEANA_API_KEY (never api2demo in production), sends the key in a header if the measured API takes one, adds a by-item finder only if one free count shows Wikidata's Europeana property common on items with no P18, and its live probe uses the public api2demo | the placeholder ruling values small images of named works; a key in a URL would be told to Hearsay whole | user can veto/override]`
  - `[DECISION: #140 and #282 add FoundImage.culture (default None) and FoundImage.from_registry (default False) as plugin interface 1.10; a culture keyed equal to the asked artist scores CONFIDENT, otherwise UNATTRIBUTED_RECORD as today; no culture Artist is minted | a culture in artist would make phase 2 refuse Moche culture against Moche; minting needs a migration and #143 | user can veto/override]`
  - `[DECISION: #282 says what Commons compared in the rationale only ("the picture Wikidata's item gives for this work (P18), on Wikimedia Commons; no museum record was compared") and records the reproduction research in wikidata-findings.md; no ranking change and no client change in this wave | the issue scopes re-ranking out; the card's wording is the server's | user can veto/override]`
  - `[DECISION: #221 asks Commons' CirrusSearch for haswbstatement:P6243=<item> in the file namespace, at most 10, merged with P18 by file title (P18 first), each through the existing raster, width and rights checks, framed and installation photographs offered | no OAuth, the same host; fidelity ranking is #177's | user can veto/override]`
  - `[DECISION: #186(d), the periodic helper, and (h)'s double log move to Chunk 10 with #320; the helper is arrt/src/arrt/periodic.py with no persistence or library imports, and it reports each pass to the task board | Tasks then needs one hook, not five, and the four loops are edited once | user can veto/override]`
  - `[DECISION: #186(e) corrects healthz's docstring to say Docker marks the container unhealthy and nothing here restarts it; no autoheal from this repository | the restart policy restarts on exit only; acting on unhealthy is the homelab's | user can veto/override]`
  - `[DECISION: #433 guards the image's pytest ignore set against .testament.toml's curation selection with a governance test, keeping the Dockerfile literal; the devcontainer comment names no module list, and a guard derives the set of node-using modules | a list in a comment goes stale, as it already has (five modules now, the comment names three) | user can veto/override]`
  - `[DECISION: #126 puts a quiet Edit… in the Work page's toolbar opening one Commentary field with a help line and a live count; the server trims, turns empty into none, refuses over 280 characters by name, writes through update_artwork, journals catalogue.commentary_set and announces work.label_changed | the owner's 2026-10-29 rule waits Edit… for a setting, and this is the first; commentary is the curator's own line, not source metadata | user can veto/override]`
  - `[DECISION: #379 asks a second prompt for three distinct {hex, reason} candidates, each through the existing lightness floor, keeps the offer in memory for 30 minutes under an offer_id, records the spend, and records a pick as vision_model with the server's own reason and model; the estimate is a configured bound shown as a tier; no re-ask inside an offer | the first-preparation prompt's measured accuracy stays untouched; provenance cannot be forged by a client; a restart costs a re-ask, the honest price of no table | user can veto/override]`
  - `[DECISION: #320 puts About as the last section of System › Status, read from a new GET /api/system/about, showing the version, ARRT_COMMIT from a new build argument ("not recorded" when absent), uptime, the Python version, the contract and plugin-interface versions, and ART_ROOT only under ?debug; Logs is an in-memory ring of 2,000 records formatted by JsonFormatter, shown without ?debug with raw fields under it; Tasks is read-only; MCP gets about, logs and tasks actions on art_display, beside status | Sonarr and Radarr put About there; Docker keeps stdout; the tool count stays | user can veto/override]`
  - `[DECISION: #214 stores every page a run cites, claimed or not, leaves hosts() as it is, and adds a second list, claimed (host, plugin, works), to the same route and MCP action; rows from before the change fill from new runs only | one question from the person choosing the next reader, and an additive answer | user can veto/override]`
  - `[DECISION: #457 is a section at the end of Settings › Sources, shown without ?debug, hosts and counts only, with no link built from a host | no route or sidebar entry; the security constraint keeps work pages out of the browser | user can veto/override]`
  - `[DECISION: #454 is python -m arrt heresay backfill [--dry-run] [--limit N] [--pace SECONDS]: every source row's URL once, archived works included, Wikidata entities excluded, a 2 s per-host pace by default or the strictest published limit in the findings artifacts, idempotent by a new Outbox.has_fetch read, never failing on one URL, and following the existing HERESAY_SEND | the record is a fact about the world, not a taste; sending is already the owner's switch | user can veto/override]`
  - `[DECISION: #210 adds a required, possibly empty galleries array [{artist, page_url}] to phase 1's strict schema, keeps only entries whose page_url is one of the run's citations, asks Finder.list_works(page, artist) only of a plugin that claims the page, takes title and artist from the holder's record, bounds it at 24 works a target and 3 targets a run, marks a listed work in its rationale and as source-confirmed, and stores no new candidate field | strict structured outputs require every property, so optional means empty; a rationale needs no migration | user can veto/override]`
  - `[DECISION: #150 sets DEFAULT_SEARCH_COST_USD to 0.005, the measured per-request fee on the pinned engine, keeps parallel pinned, and rewrites the pin's reason: it stops a model change silently changing the search back-end, and its price advantage per request is no longer measured | the 2026-12-22 probe measured 0.005 flat across result counts; the quality half still held, and the cheap-one probe still passed on total spend | user can veto/override]`
  - `[DECISION: #150's truncation: no automatic retry; phase 1's failure message stops blaming the output reservation when the cut answer is a runaway (a long unbroken run of whitespace or one string never closed), and says a re-run is the remedy; openrouter-api-findings.md records the rate | a retry would make the shown estimate a bound the run can exceed; three of three measured cuts were runaways well short of the reservation (inferred from where each cut fell, see Chunk 12), so a bigger reservation buys nothing | user can veto/override]`
- **Level:** High for 01-03, 05, 07-09 and 11. Medium for 04, 06, 10 and 12: 04 is the first local-time
  arithmetic on the server and crosses a DST night; 06 meets two APIs nobody here has measured and one of them
  spans many holders' hosts; 10 moves four background loops at once; 12 changes a paid schema whose behaviour is
  only proven offline. What raises each: 04's DST property test written and red before `schedule()` changes; 06's
  findings artifacts written before any client code; 10's four loops' existing shutdown and wedge tests green on
  the helper before Tasks is wired; 12's recorded completions include a runaway and a galleries answer.

## Verification strategy

Each builder proves its items with the narrowest run its chunk names and returns fail-first output for every new
check. The coordinator, on the merged head: the governance, curation and contract suites after each group of
merges that touches them (contract changes run all five, `project-preferences.md`); the browser suite once, after
the last static chunk; the `image` suite once, after 04 and 08, on the pool under the owner secret; the full
`testament run` at the boundary. By hand and free: each new plugin's `live_museum` test, the Art Institute and
Commons shape tests 07 extends. Beyond tests: the server started once on a scratch `ART_ROOT` with `TIME_ZONE` set,
a wall given dark hours, and its published feed read for the gap; and the UX walk (`docs/ux-walkthrough.md`) of
every changed screen.

## Chunks

### Chunk 01: one observed reading, dated by receipt; a panel's problem; a refused report (#97, #475, #315, #458)

- **Type:** code
- **What:** in this order, because #475 changes the reading #97 reshapes.
  1. **#97.** `Observation` (`arrt/src/arrt/observations.py`) becomes the base of `HeartbeatReading`
     (`arrt/src/arrt/programming/manifest/heartbeat.py`) and `BackupReading` (`arrt/src/arrt/persistence/records.py`,
     built in `arrt/src/arrt/persistence/backup.py`'s `read`). `HeartbeatOut` and `BackupOut` share an `ObservedOut`
     base; `arrt/src/arrt/http/routes/health.py` projects both through one helper; the MCP walls projection in `_wall_status` is pinned
     to `HeartbeatOut` by `check_parity`. A test adds a field to the base and finds it on both Out models, red with
     one projection dropping it.
  2. **#475.** On receipt the server writes `received_at` into the stored file, in
     `arrt/src/arrt/programming/clients.py` `record_heartbeat` and `arrt/src/arrt/programming/reports.py`
     `record_heartbeat`; `observations.observe` gains a way to be dated by that key, falling back to `reported_at`;
     `_record_showing` dates a showing by the receipt. The skew log is one line per episode. One sentence in the
     contract's § The heartbeat says the server ages a report by its receipt and reads `reported_at` to tell a
     clock fault. Tests drive both heartbeats with a Player clock a week behind.
  3. **#315.** The optional `problem` key in `client-heartbeat.v1`, two valid fixtures (a panel that would not
     open; `connected: true` with no usable area) and invalid ones (not text, empty, over the bound, null), each
     `server_must_refuse: false`, and their index rows. The server reads it in `_label_output`, drops a bad one and
     keeps the report, and carries it through `ReportedLabelOutput`, `ReportedLabelOutputOut`, `OutputState` and
     `OutputStateOut`, MCP `list_clients`, and the panel's row on Settings › Clients, as text.
  4. **#458.** (a) `_unconfirmed`, `_label_notice`, `_require_output` and `_record_place` read through `heard()`;
     a test assigns a wall to an output after a refusal. (b) `BoundedRoute` (`arrt/src/arrt/http/player.py`), for
     `POST /client/heartbeat` only, resolves the bearer token without the body and, when it names a client, calls
     `ClientService.refused(...)` naming the size; the client `too_large` row's `means` in `contract/transport.json`
     and § Transport say so. (c) `_ordering` in `arrt/src/arrt/persistence/sqlite.py` calls the renderer
     `arrt/src/arrt/persistence/durable.py` exports.
- **Stale in the triage:** `BackupReading` is at `records.py:1081`, not 1011-1051; `HeartbeatOut` and `BackupOut`
  are at `models.py:1354` and `:1386`; the MCP walls projection is at `bindings.py:1589-1597`, and a client's
  heartbeat is projected a fourth time in `_client_view_fields` (a `ClientHeartbeatReading`, out of #97's scope);
  `ReportedLabelOutputOut` is at `models.py:1154`; `_ordering` is at `sqlite.py:798`. The contract's prose file is
  `.prawduct/artifacts/player-contract.md`; `contract/player-contract.md` is a symlink to it.
- **Deliverables:** `arrt/src/arrt/observations.py`, `arrt/src/arrt/programming/manifest/heartbeat.py`,
  `arrt/src/arrt/programming/client_heartbeat.py`, `arrt/src/arrt/programming/clients.py`,
  `arrt/src/arrt/programming/reports.py`, `arrt/src/arrt/programming/player_state.py`,
  `arrt/src/arrt/persistence/records.py` (`BackupReading` only), `arrt/src/arrt/persistence/backup.py` (`read`
  only), `arrt/src/arrt/persistence/sqlite.py` (`_ordering` only), `arrt/src/arrt/persistence/durable.py` (the
  renderer only), `arrt/src/arrt/http/player.py`, `arrt/src/arrt/http/models.py` (`HeartbeatOut`, `BackupOut` whole,
  the reported-output shapes), `arrt/src/arrt/http/routes/health.py` (the two projections only),
  `arrt/src/arrt/http/routes/clients.py`, `arrt/src/arrt/mcp/bindings.py` (`_wall_status`, `_list_clients`,
  `_client_view_fields`), `arrt/src/arrt/http/static/screens/clients.js`,
  `contract/schemas/client-heartbeat.v1.schema.json`, new fixtures under `contract/fixtures/client-heartbeat.v1/valid/`
  and `contract/fixtures/client-heartbeat.v1/invalid/`, `contract/fixtures/index.json`, `contract/transport.json`,
  `.prawduct/artifacts/player-contract.md` (§ The heartbeat and § Transport only), `arrt/tests/unit/test_observations.py`,
  `arrt/tests/unit/test_surface_parity.py` (its own tests), `arrt/tests/unit/test_clients.py`,
  `arrt/tests/unit/test_showings.py`, `arrt/tests/unit/test_player_state.py`, `arrt/tests/unit/test_durable.py`,
  `arrt/tests/contract/test_client_surface.py`, `arrt/tests/contract/test_transport_table.py`,
  `arrt/tests/browser/test_the_clients.py`, `.prawduct/artifacts/observability-strategy.md`,
  `.prawduct/artifacts/api-contract.md` (the clients and health rows), `.prawduct/artifacts/architecture.md` (one
  line beside the observed-document decision, if it has an entry)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit, contract and integration files
  above; `--suite contract --` `contract/tests/test_schemas_and_fixtures.py` `contract/tests/test_transport.py`
  `contract/tests/test_released.py`; `--suite browser -- arrt/tests/browser/test_the_clients.py`; the two client
  guards `arrt/tests/unit/test_browser_reads_retry.py` and `arrt/tests/unit/test_client_vocabulary.py`; `--suite
  governance -- tests/preferences`; ruff, black and `uv run mypy` in `arrt/`, and ruff and black in `contract/`.
- **Not the builder's:** the contract's version and § Releases (Chunk 13); Arrt Player sending `problem` (filed in
  its repository by the coordinator).
- **Done when:** a wall heartbeat and a client heartbeat stamped a week behind read as young and are dated by
  receipt, red before; a field added to the observed base reaches both Out models, red with one dropped; the two
  valid `problem` fixtures pass and each invalid one is refused by the schema while the server keeps the report;
  a too-large report with a known client's token is on the client's refused record and one with no token is not;
  the batch and per-work reads order alike; `test_released.py` passes, so 1.3.0's fixtures and routes still hold.

### Chunk 02: one narrowing list, Artworks by surname, `facet_id` gone (#204, #211, #135)

- **Type:** code
- **What:**
  1. **#204.** `list_artworks`, `matching_ids` and `matching_ids_in_order` in
     `arrt/src/arrt/library/services/catalogue.py` build their `WorkQuery` through one helper. The MCP theme option
     in `arrt/src/arrt/mcp/bindings.py` is pinned to `ThemeOptionOut`. An acceptance test, on both
     `GET /api/works` and `art_catalogue(action='list')`, holds the rail's theme counts to the grid with a facet and
     `q` beside a theme, red with `matching_ids` dropping `q`, one narrowing per case. Read
     `arrt/tests/integration/test_clean_up_facet_routes.py` first; it may hold the HTTP half already. The read race
     between the base set and the page stays, said in the commit.
  2. **#211.** `surname_fold` in `arrt/src/arrt/persistence/folding.py` with `GENERATIONAL_SUFFIXES`;
     `artists.surname_key` calls it; `define_function` in `arrt/src/arrt/persistence/durable.py` takes an arity (and
     the store's Protocol, if it declares it); `_WORKS_ORDERS[WorkOrder.ARTIST]` in
     `arrt/src/arrt/persistence/sqlite.py` orders by it. The `sort` description in `arrt/src/arrt/mcp/tools.py` says
     "by surname". A parametrised test holds the two screens to one order ("Zoe Abbott" before "Anna Young", "Hans
     Holbein the Younger" under H), red on today's order.
  3. **#135.** `facet_id` leaves `WorkFacetOut` and `_facet` in `arrt/src/arrt/http/routes/works.py`;
     `remove_facet` stays. One line in `data-model.md` § WorkFacet; `api-contract.md` if it lists the field.
- **Stale in the triage:** `_facet` emits `facet_id` at `works.py:360`, not 414; the artist order is
  `sqlite.py:633-640`, not 628-636; the `sort` description is `tools.py:110`, not 72-77. `grep facet_id` over
  `arrt/tests` finds only `arrt/tests/unit/test_work_facets.py`, which calls the service, not the route.
- **Deliverables:** `arrt/src/arrt/library/services/catalogue.py` (the three listing methods only),
  `arrt/src/arrt/library/services/artists.py`, `arrt/src/arrt/persistence/folding.py`,
  `arrt/src/arrt/persistence/durable.py` (`define_function` only), `arrt/src/arrt/persistence/sqlite.py` (the artist
  order and the function's registration only), `arrt/src/arrt/services/conformance.py` (if the Protocol changes),
  `arrt/src/arrt/mcp/bindings.py` (the theme option only), `arrt/src/arrt/mcp/tools.py` (the `sort` wording only),
  `arrt/src/arrt/http/models.py` (`WorkFacetOut` only), `arrt/src/arrt/http/routes/works.py` (`_facet` only),
  `arrt/tests/unit/test_surface_parity.py` (its own test), `arrt/tests/unit/test_surname_order.py`,
  `arrt/tests/integration/test_clean_up_facet_routes.py`, `.prawduct/artifacts/api-contract.md` (the works rows),
  `.prawduct/artifacts/information-architecture.md` (the Artworks sort row), `.prawduct/artifacts/data-model.md`
  (§ WorkFacet, one line)
- **Builder runs:** `testament run --json=summary --suite curation --` the files above and
  `arrt/tests/unit/test_client_vocabulary.py`; `--suite browser --` the Artworks sort test as a check (find it by
  grep for `sort` under `arrt/tests/browser/`); `--suite governance -- tests/preferences`; ruff, black, `uv run
  mypy` in `arrt/`.
- **Not the builder's:** closing #135 and filing the model-inference item (Chunk 13).
- **Done when:** the acceptance test is red with `q` dropped from `matching_ids` and with one facet dropped; the
  surname test is red on today's order; `grep -rn facet_id arrt/src/arrt/http arrt/src/arrt/mcp` returns nothing.

### Chunk 03: the real worst cases, and an untitled work's title (#141, #385)

- **Type:** code
- **What:**
  1. **#385.** § The manifest's label says an untitled work's `title` is `""`. The `anonymous` record gains
     `"title": ""`; `KNOWN_UNSENDABLE` is removed from `contract/tests/test_label_corpus.py`. A server-side test
     sends a work with an empty title through `label_of` and gets `""`. The builder greps
     `.prawduct/artifacts/accessibility-spec.md` for figures quoted against `anonymous` and records what it found.
  2. **#141.** `for_label` (`arrt/src/arrt/library/dimensions.py`) returns only the first part on its fallback,
     with a test of `'30 cm × 40 cm\nFrame: 50 × 60 cm'`, red today. A `wright-panels` record carries the Wright
     row's title and medium verbatim and its dimensions as `for_label` sends them; a `multi-line` record carries a
     break in the field a real row carries one in (grep the catalogue rows in `all.json`; commentary if none).
     `arrt/tests/contract/test_label_corpus.py` checks each record's verbatim fields against `all.json` through the
     server's own label functions; the corpus's `_about` says which fields of which records are verbatim.
- **Stale in the triage:** the untitled title on the wire is at `arrt/src/arrt/library/sources/nga.py:629`, not
  :651.
- **Deliverables:** `contract/vectors/label-corpus.json`, `contract/tests/test_label_corpus.py`,
  `.prawduct/artifacts/player-contract.md` (§ The manifest's label only), `arrt/src/arrt/library/dimensions.py`,
  `arrt/tests/unit/test_dimensions.py`, `arrt/tests/contract/test_label_corpus.py`,
  `.prawduct/artifacts/accessibility-spec.md` (a pointer only)
- **Builder runs:** `testament run --json=summary --suite contract -- contract/tests/test_label_corpus.py
  contract/tests/test_released.py`; `--suite curation -- arrt/tests/unit/test_dimensions.py
  arrt/tests/contract/test_label_corpus.py`; `--suite governance -- tests/preferences`; ruff and black in both
  projects, `uv run mypy` in `arrt/`.
- **Not the builder's:** Arrt Player's half (copy the records into its corpus, count a newline as a row break in
  its four measurers, a raster case, re-take the figures on the panel's machine, check no empty title row is
  drawn), filed by the coordinator; the version and § Releases (Chunk 13).
- **Done when:** the fallback test and the verbatim check are each red on today's code; no record in the corpus is
  one the server could not send.

### Chunk 04: the household pass tidied; a wall's dark hours (#439, #425)

- **Type:** code
- **Visual change:** yes
- **What:** #439 first, then #425 on top of it, one builder, because both edit the household pass in
  `arrt/src/arrt/programming/feeds.py` and `arrt/src/arrt/programming/schedule.py`.
  1. **#439.** `_Household.build_neighbour` refuses a neighbour for any exception, logged; a test where only a
     neighbour's publish raises; `_rebuild_beside` returns its `_Held` instead of appending to `beside.held`;
     `household_pass`'s `free()` takes `movable_walls`' answer; stale docstrings and test comments about id order
     corrected, and `beside`/`held` renamed where they mean two things. Items 2, 6 and 7 of the issue are re-checked
     in place. The coordinator runs the mutation sweep over the new catch.
  2. **#425.** `TIME_ZONE` is a `Setting` in `arrt/src/arrt/library/setting_declarations.py`, validated by
     `zoneinfo`, with `tzdata` added to `arrt/pyproject.toml` and `arrt/uv.lock`; the container hands Programming a
     callable for it, as it does `label_units`. A wall's dark hours are two columns on `walls`, set through one
     service act beside `set_playback`, with `PUT`-style HTTP and `art_display(action='set_dark_hours')` bindings.
     `schedule()` ends a slot at a dark start and resumes the cycle at the dark end, each night's span computed in
     local time across the horizon, so a DST night is a nine- or eleven-hour gap with its local edges right; `Keep`
     puts no slot inside a gap, and carries on from the work the wall was going to open on if that is a member of the
     theme or was asked for by name. Scenes are clipped in one function the scene layer and staging share. Walls shows
     "Dark by schedule until 07:00", read from the published feed at now; the wall's settings form shows the hours,
     the zone they are read in, and for a Frame wall that it keeps its last picture through them. The contract's
     § Time stops saying the server computes local time (it does not today) and says a Player that can darken its
     screen does so in a gap and one that cannot keeps showing the last work; § Scenes gains the clipping sentence;
     `contract/vectors/schedule.json` gains a dark gap crossing midnight on a DST night if no vector already covers
     it. `.env.example` documents `TIME_ZONE` commented out (`tests/preferences/test_example_env_locks_nothing.py`).
- **Stale in the triage:** the triage calls the two columns "a migration". In this store an added nullable column
  is widened onto older files by the schema script (`boundary-patterns.md` § Catalogue schema), as `mat_mode` and
  the aspect bounds were, and `arrt/src/arrt/persistence/file.py` raises the shape generation only for a step or a removal, or an
  addition older code would misread. So: no step in `arrt/src/arrt/persistence/migrations.py`, generation stays 1.
  The triage did not see that the image carries no zone database (the `tzdata` decision above).
- **Deliverables:** `arrt/src/arrt/programming/feeds.py`, `arrt/src/arrt/programming/schedule.py`,
  `arrt/src/arrt/programming/scenes.py`, `arrt/src/arrt/programming/walls.py`, `arrt/src/arrt/programming/display.py`,
  `arrt/src/arrt/programming/display_state.py` (the Walls reading, if it lives there),
  `arrt/src/arrt/library/setting_declarations.py`, `arrt/src/arrt/services/container.py` (the time-zone callable
  only), `arrt/src/arrt/persistence/sqlite.py` (the walls table and its reads and writes only),
  `arrt/src/arrt/persistence/records.py` (the `Wall` record only), `arrt/src/arrt/http/routes/walls.py`,
  `arrt/src/arrt/http/models.py` (the wall shapes only), `arrt/src/arrt/http/api.py` (its rows only),
  `arrt/src/arrt/mcp/tools.py` and `arrt/src/arrt/mcp/bindings.py` (the dark-hours action only),
  `arrt/src/arrt/http/static/screens/walls.js`, `arrt/pyproject.toml` (`tzdata` only), `arrt/uv.lock`, `.env.example`
  (the `TIME_ZONE` lines only), `contract/vectors/schedule.json`, `.prawduct/artifacts/player-contract.md` (§ Time
  and § Scenes only), `arrt/tests/unit/test_schedule.py`, `arrt/tests/unit/test_major_2_feed.py`,
  `arrt/tests/unit/test_scenes.py`, `arrt/tests/unit/test_feed_publisher.py`, `arrt/tests/unit/test_catalogue_store.py`
  (the pinned schema lists the two columns), `arrt/tests/system/test_migration_chain.py` (an older catalogue opens
  with both columns null), `arrt/tests/unit/test_route_table.py` (its rows only), `arrt/tests/browser/test_the_walls.py`,
  `arrt/tests/browser/test_editing_a_wall.py`, `arrt/tests/browser/test_general_settings.py`,
  `.prawduct/artifacts/data-model.md` (§ Wall settings), `.prawduct/artifacts/information-architecture.md` (the Walls
  and General rows, held by `tests/preferences/test_screen_tables.py`), `.prawduct/artifacts/api-contract.md` (the
  walls rows), `.prawduct/operator-verification.md` (one entry: the zone and the office wall's 21:00-07:00 set on the
  deployment)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit and system files above, with
  `arrt/tests/unit/test_browser_reads_retry.py` and `arrt/tests/unit/test_client_vocabulary.py`; `--suite contract --
  contract/tests/test_vectors.py contract/tests/test_released.py`; `--suite browser --` the three browser files;
  `--suite governance -- tests/preferences`; ruff, black, `uv run mypy` in `arrt/`; ruff and black in `contract/`.
- **Not the builder's:** the image build that proves `tzdata` resolves a zone in the container (the coordinator's
  `image` run); setting the office wall's hours (the operator, after deploy); arrt-player#35; the version and
  § Releases (Chunk 13).
- **Done when:** the neighbour test is red with the catch narrowed back to `ServiceError`; a property test over
  zones and dates holds every dark span's local edges, including a spring-forward and a fall-back night, red with
  the span computed in UTC; a scene overlapping dark hours is clipped alike in staging and live; saving dark hours
  with no zone set is refused by name; an older catalogue opens and reads both columns as null.

### Chunk 05: the Cleveland Museum of Art and the V&A (#235, #228)

- **Type:** code
- **Foreign API:** the Cleveland Museum of Art's open-access API; the V&A's collections API v2 and its IIIF image
  server
- **What:** two plugins on interface 1.9, each by the template in the C-sources triage report § What a new built-in
  source plugin consists of (a module with measured shapes in its docstring, `claims`, a client on
  `context.transport` with no redirect followed, a `Finder`, `fetch_preview` as one `read_preview` call with the
  plugin's host predicate, a `Reader`, `tells`, `_create`, `PLUGIN`), recorded fixtures with falsifying members, a
  unit test on `httpx.MockTransport`, a `live_museum` drift test, a findings artifact, and every enumeration. Neither
  needs a key, so each joins `test_startup.py`'s searchers.
- **Measurement before code (the builder's, free, no key):** at most **10 requests to Cleveland** (a search for a
  named CC0 painting by artist and title; a search answering empty; one in-copyright record, to see what its images
  hold; one record of another artist with a near title; one record by accession, for the reader; one not-found;
  one `Range: bytes=0-65535` read each of a `print` and a `web` JPEG to check the stated sizes; one record by an
  accession a Wikidata item states). At most **12 requests to the V&A** (a search for a named 2D work; one for a
  near title by another maker; one 3D object, to prove the type filter; one object with no image; two records; two
  `info.json` files, one of the largest; one full-size IIIF image request, `Range`-bounded, to confirm the declared
  size; one `page_size=1` count per object type). Each request is listed in the findings artifact with its date,
  status and what the code relies on; the fixtures are those answers, a falsifying member edited by hand and marked
  so. Chosen examples name no Part B artist.
- **Deliverables:** new `arrt/src/arrt/library/sources/cleveland.py`, new `arrt/src/arrt/library/sources/vam.py`,
  new `arrt/tests/fixtures/cleveland/`, new `arrt/tests/fixtures/vam/`,
  new `arrt/tests/unit/test_cleveland_source.py`, new `arrt/tests/unit/test_vam_source.py`,
  new `arrt/tests/live/test_cleveland_shapes_are_still_real.py`, new `arrt/tests/live/test_vam_shapes_are_still_real.py`,
  new `.prawduct/artifacts/cleveland-api-findings.md`, new `.prawduct/artifacts/vam-api-findings.md`,
  `arrt/pyproject.toml` (two entry points), `arrt/tests/unit/test_source_plugins.py`,
  `arrt/tests/integration/test_startup.py`, `arrt/tests/live/test_corpus_finds_through_the_plugins.py`,
  `arrt/tests/unit/test_persistence_boundary.py`, `arrt/tests/unit/test_heresay_sources.py`,
  `docs/source-plugins.md`, `docs/source-inventory.md`, `.prawduct/artifacts/security-model.md` (§ Source plugins,
  two paragraphs), `.prawduct/artifacts/source-plugins.md` (the built-ins list only)
- **Builder runs:** `cd arrt && uv sync --group dev --group browser` (the entry points need the installed
  metadata); `testament run --json=summary --suite curation --` the two new unit files and the enumeration tests
  above, with `arrt/tests/unit/test_only_the_store_fetches_previews.py` and `arrt/tests/unit/test_preview_reads.py`;
  `--suite governance -- tests/preferences`; ruff, black, `uv run mypy` in `arrt/`.
- **Not the builder's:** running the two `live_museum` tests (the coordinator, once, by hand: "live check n/n");
  the mutation sweep over each new module (the coordinator); `.github/known-blocked.json`.
- **Done when:** 0. verify-api: the requests above made and recorded, before any client code. 1. Each plugin's
  unit test covers every `claims` refusal, the gap-5 page, not-found as "holds nothing", another artist refused
  through phase 2, a small image, another host refused, and the reader's locator, each red with its guard removed.
  2. The parametrised preview tests of wave 1 pass with the two new entry points installed.

### Chunk 06: the Smithsonian's art museums and Europeana (#231, #227)

- **Type:** code
- **Foreign API:** the Smithsonian Open Access API (api.data.gov key); Europeana's Search and Record APIs, and the
  image hosts its records name
- **What:** two keyed plugins by the same template as Chunk 05, each declining with a reason naming its variable
  (`SMITHSONIAN_API_KEY`, `EUROPEANA_API_KEY`), documented commented out in `.env.example`, its decline reason in
  `test_startup.py`. Smithsonian reads the API, never the museums' pages (they sit behind a challenge), maps a
  object page id on the Smithsonian's site to its content record, and reads an original's size by a bounded head read. Europeana
  reads `edmIsShownBy`, the creator's reading order through `arrt/src/arrt/library/sources/names.py`, the title variant asked for or
  English or the first, `dataProvider` as holder; its previews and size reads go through `read_preview` and
  `check_fetchable` with the open-host predicate the owner ruled on 2026-10-06; its reader answers
  `FetchLocator.direct(...)`, which the fetch re-checks on every hop. Each `tells` answers `None` for any URL
  carrying a key. Each live probe uses the public demo key (`DEMO_KEY`, `api2demo`), so the weekly drift job never
  skips it.
- **Measurement before code (the builder's, free, demo keys only):** at most **12 requests to the Smithsonian with
  `DEMO_KEY`**, paced inside its published hourly limit (a search per art unit for a named work; one non-art unit
  hit; one non-CC0 record; two content records; five `Range` heads of originals; one object page id resolved
  through the content route; whether the key is accepted in a header). At most **16 requests to Europeana with
  `api2demo`** (three or four searches for named works on open licences, one with a title only in German; one
  search answering zero; the record of each hit; a `Range: bytes=0-65535` head of `edmIsShownBy` on three holder
  hosts, one answering 3xx, its `Location` recorded and not followed; one record under 1,000 px; one near title by
  another maker; one record with a title in a non-Latin script; one count of the Finnish National Gallery's records,
  for #237's coverage question; header versus query-parameter key). Plus at most **one Wikidata SPARQL count** of
  items carrying Europeana's item property and no P18, to settle the by-item finder. Recorded as in Chunk 05.
  Private-address and redirect-to-private members are synthesised from recorded answers.
- **Deliverables** (Europeana was measured and not built, § Decisions made mid-build, so its findings are its only file):
  new `arrt/src/arrt/library/sources/smithsonian.py`, new `arrt/tests/fixtures/smithsonian/`,
  new `arrt/tests/unit/test_smithsonian_source.py`, new `arrt/tests/live/test_smithsonian_shapes_are_still_real.py`,
  new `.prawduct/artifacts/smithsonian-api-findings.md`, new `.prawduct/artifacts/europeana-api-findings.md`,
  `.env.example` (the two keys, commented), and the same enumerations as Chunk 05: `arrt/pyproject.toml`,
  `arrt/tests/unit/test_source_plugins.py`, `arrt/tests/integration/test_startup.py`,
  `arrt/tests/live/test_corpus_finds_through_the_plugins.py`, `arrt/tests/unit/test_persistence_boundary.py`,
  `arrt/tests/unit/test_heresay_sources.py`, `docs/source-plugins.md`, `docs/source-inventory.md`,
  `.prawduct/artifacts/security-model.md` (§ Source plugins), `.prawduct/artifacts/source-plugins.md` (the built-ins
  list only)
- **Builder runs:** as Chunk 05, over its own files.
- **Not the builder's:** the production keys (the owner registers them and sets them in the homelab's
  environment); the live tests run by hand; the mutation sweeps; closing #237 on Europeana's coverage number.
- **Done when:** 0. verify-api: the requests above made and recorded before any client code, including which
  key placement each API takes. 1. As Chunk 05's, plus: with no key each plugin declines naming its variable, and a
  search URL carrying a key is told as `None`, each red with the check removed. 2. Europeana refuses a preview or
  size read whose redirect leads to a private address, on a synthesised answer.

### Chunk 07: Commons reproductions, an honest Commons rationale, a makerless record's culture (#221, #282, #140)

- **Type:** code
- **Foreign API:** the Commons MediaWiki API (keyless); the Art Institute's API (no request needed, see below)
- **What:** one builder, because all three edit `FoundImage` and phase 2's `_confidence`/`_rationale`.
  1. **Interface 1.10.** `API_VERSION` in `arrt/src/arrt/library/sources/plugin.py` becomes (1, 10); `FoundImage`
     (`arrt/src/arrt/library/discovery/images.py`) gains `culture: str | None = None` and `from_registry: bool =
     False`; the interface history in `docs/source-plugins.md` and `.prawduct/artifacts/source-plugins.md` records
     1.10. A 1.9 plugin loads unchanged, in a test.
  2. **#221.** Commons' finder adds one CirrusSearch query for `haswbstatement:P6243=<item>` in the file namespace,
     bounded at 10, merged with P18 by file title, each through the existing checks; the module docstring stops
     saying it searches by title for nothing.
  3. **#282.** A Commons instance is `from_registry=True`; `_rationale` says what was compared for such an instance
     and for a P6243 file. The research: does a P18 file's structured data state P6243 = the work, and does its
     `extmetadata` carry a faithful-reproduction mark? Recorded in `wikidata-findings.md` § Commons, with how many of
     the sample each separated.
  4. **#140.** `artist_display` joins the Art Institute plugin's `_FIELDS` and `_SOURCE_FIELDS`; with no
     `artist_title`, its first line is the record's `culture`; `_confidence` scores a culture keyed equal to the
     asked artist CONFIDENT; `_rationale` says "records it as Moche, with no named maker". A `live_museum` shape case
     joins `arrt/tests/live/test_artic_shapes_are_still_real.py`.
- **Measurement before code (the builder's, free, keyless, batched):** at most **8 requests to the Commons API**:
  the P6243 search for two works (one with two P6243 files, one with none) to record #221's fixtures; then, for
  #282's sample of about 30 P18 files including known room shots, their `imageinfo` with `extmetadata` and their
  structured data, batched 50 titles or ids to a request. The User-Agent names the tool and this public repository,
  with no personal contact. **No Art Institute request:** `museum-label-findings.md` § Where each source puts the
  maker already records `artist_display` from the public API; the fixture is built from those recorded values and
  marked so, and the live case is the coordinator's.
- **Stale in the triage:** #140's triage puts `culture` at interface 1.9 and #210's at 1.8 → 1.9; wave 1 took 1.9
  (`read_preview`, `check_fetchable`), so this wave's additions are 1.10. `_FIELDS` is at `artic.py:105` and the
  artist line at `:812`. `UNATTRIBUTED_RECORD` is `phase_two.py:108`, `_confidence` `:535`, `_rationale` `:629`.
- **Deliverables:** `arrt/src/arrt/library/sources/plugin.py` (`API_VERSION` and its history),
  `arrt/src/arrt/library/sources/__init__.py` (if it re-exports the new fields' types),
  `arrt/src/arrt/library/discovery/images.py`, `arrt/src/arrt/library/discovery/phase_two.py` (`_confidence`,
  `_rationale`), `arrt/src/arrt/library/sources/commons.py`, `arrt/src/arrt/library/sources/artic.py`,
  new fixtures under `arrt/tests/fixtures/commons/` and `arrt/tests/fixtures/artic/`, `arrt/tests/unit/test_commons_source.py`,
  `arrt/tests/unit/test_artic_client.py`, `arrt/tests/unit/test_artic_browse.py`, `arrt/tests/unit/test_phase_two_engine.py`,
  `arrt/tests/unit/test_source_plugins.py` (the 1.9 plugin test only), `arrt/tests/live/test_artic_shapes_are_still_real.py`,
  `arrt/tests/live/test_commons_shapes_are_still_real.py`, `.prawduct/artifacts/wikidata-findings.md` (§ Commons),
  `.prawduct/artifacts/artic-api-findings.md`, `.prawduct/artifacts/source-plugins.md` (the interface history),
  `docs/source-plugins.md` (the interface history)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit files above with
  `arrt/tests/unit/test_preview_reads.py`; `--suite governance -- tests/preferences`; ruff, black, `uv run mypy` in
  `arrt/`.
- **Not the builder's:** the two live shape tests run by hand (the coordinator); any change to the Work page's card.
- **Done when:** 0. verify-api: the Commons requests made and recorded. 1. A recorded double gives two P6243 files
  for one work and none for another, merged with P18 once each; a rationale for a Commons instance no longer says
  it matched a record, red today; "Moche culture" asked against a makerless record of the Moche is CONFIDENT and
  another culture is not, each red before. 2. A plugin declaring 1.9 loads.

### Chunk 08: the backup writer's debts and the image's test stage (#186 but (d) and the loop's double log, #433)

- **Type:** code
- **What:**
  1. **#186**, in this order. (c) one `receipt_path(art_root)` in `arrt/src/arrt/persistence/backup.py`, used by
     `arrt/src/arrt/__main__.py` and `arrt/src/arrt/services/container.py`, with a test that the health reading finds what the writer wrote.
     (a) the writer's construction proven with non-default `BACKUP_KEEP` and interval: a system test with the
     server as a process counting generations, or the construction factored into a function `__main__` calls and
     tested; red with the setting ignored. (b) `_require_intact` on a deliberately damaged SQLite copy raises
     `BackupFailed` naming the integrity check, red with the check removed. (e) `healthz`'s docstring corrected.
     (f) the Dockerfile's "only place it writes" comment names `/backups` too. (g) `deploy/nas/compose.example.yaml`'s
     chunk citation dropped. (h, image) curl and uv leave the app stage: a build stage holds them, and the app stage
     copies the Python, the environment and the dezoomify binary from it; the healthcheck and the command already
     use `python`. (i) "the images can all be fetched again" corrected where it is not true (`arrt/src/arrt/http/static/screens/health.js`'s
     one sentence; `BackupOut`'s docstring goes to Chunk 01, which rewrites that class); the overlay-network
     sentences that still describe the deployment as reached over one are reworded, after a whole-repo grep with no
     `--include`, leaving dated history and `security-model.md`'s amendment as they are.
  2. **#433.** pytest in the test stage gets `--basetemp` and removes it in the same layer, keeping
     `/tmp/results.xml`; `image.yml`'s "Fail if nothing actually ran" steps run only when their build succeeded,
     checked against `tests/test_default_suite_ci_scope.py`; the test-stage comment says the image's suite is
     stricter than the pool's; the devcontainer's comment names no module list, and a guard derives the node-using
     modules; a governance test holds the image's `--ignore` set to `.testament.toml`'s curation selection.
- **Stale in the triage:** `CatalogueBackup(...)` is at `__main__.py:459-466`, the container's receipt path at
  `container.py:541`, `start_acquisition_queue` at `queue.py:1499`; the Dockerfile's pytest line is `:129`, its
  comment `:118`, "only place it writes" `:147`, the app stage `:137`; `image.yml` has two assert steps (`:84`,
  `:134`), not one; the node-using test modules are five (`test_clock_owner.py` joined in wave 1), not four; the
  architecture's overlay line is `:1781`; wave 1 already reworded `security-model.md`'s login and remote-access
  amendment, and the live overlay sentences left are at `:113-114`, `:134`, `:555` and `:791`.
- **Deliverables:** `arrt/src/arrt/persistence/backup.py` (`receipt_path` only), `arrt/src/arrt/__main__.py` (the
  backup writer's construction only), `arrt/src/arrt/services/container.py` (the receipt path only),
  `arrt/src/arrt/app.py` (`healthz`'s docstring only), `arrt/src/arrt/http/static/screens/health.js` (the one
  sentence only), `arrt/tests/unit/test_backup_writer.py`, a test under `arrt/tests/system/` or
  `arrt/tests/integration/test_startup.py`, `arrt/Dockerfile`, `.devcontainer/Dockerfile`,
  `.github/workflows/image.yml`, `tests/test_default_suite_ci_scope.py`, `tests/preferences/test_test_image.py`,
  `deploy/nas/compose.example.yaml`, `.env.example` (the overlay line only), `.prawduct/artifacts/api-contract.md`,
  `.prawduct/artifacts/architecture.md`, `.prawduct/artifacts/operational-spec.md`,
  `.prawduct/artifacts/security-model.md` (the overlay sentences only)
- **Builder runs:** `testament run --json=summary --suite curation --` `arrt/tests/unit/test_backup_writer.py` and
  its new test; `--suite browser -- arrt/tests/browser/test_the_health_panel.py` with the two client guards;
  `--suite governance --` `tests/test_default_suite_ci_scope.py` `tests/preferences`; ruff, black, `uv run mypy` in
  `arrt/`; ruff and black at the root.
- **Not the builder's:** building the image (the coordinator's `testament run --json --suite image`, under the owner
  secret); the homelab's health probe and whether anything restarts an unhealthy container; whether the start-up
  backup serves as the pre-deploy backup (the homelab runbook's); `.prawduct/project-state.yaml`.
- **Done when:** (a), (b) and (c) each red once against a re-break; the ignore-set guard red with one directory
  added to the Dockerfile's ignores; the node-module guard red with a sixth module added; the whole-repo grep for
  "fetched again" and "overlay network" is in the report with what was left and why.

### Chunk 09: commentary written; three mat colours offered (#126, #379)

- **Type:** code
- **Visual change:** yes
- **What:** #126 first: it adds the toolbar's Edit… and the event.
  1. **#126.** `CatalogueService.set_commentary(artwork_id, text | None)`; `WorkChange.LABEL_CHANGED =
     "work.label_changed"` in `arrt/src/arrt/library/events.py`; Programming's subscriber republishes the walls
     hanging the work (edit `arrt/src/arrt/programming/display.py` only if a label-only change is not republished today, and prove
     it is); `POST /api/works/{id}/commentary` answering `WorkDetailOut`; `art_catalogue(action='set_commentary')`;
     the Work page's Edit… dialog through `arrt/src/arrt/http/static/core/editing.js` and the commentary shown under the facts when set. An
     integration test sets a commentary and finds it in the wall's `GET /manifest` with a changed ETag. The IA's Work
     row gains Edit…, its states, a Vocabulary entry for Commentary, and § Boundaries says the curator's own label
     line is not source metadata; `data-model.md` and `accessibility-spec.md`'s "nothing writes it yet" notes close.
  2. **#379.** `MAT_CANDIDATES_PROMPT` and `MAT_CANDIDATES_SCHEMA` in `arrt/src/arrt/library/acquisition/mat.py`;
     `PreparationService.offer_mat_candidates(artwork_id)` recording its spend; `GET
     /api/works/{id}/mat/candidates/estimate` (free, a tier from `MAT_CANDIDATES_ESTIMATE_USD` in
     `arrt/src/arrt/config.py`) and `POST /api/works/{id}/mat/candidates`; `SetWorkMat` takes `{offer_id, index}`;
     MCP `art_catalogue(action='mat_candidates')` and the mat setter taking an offer; *Ask for three…* in the mat
     control, carrying its tier, disabled with a line when no key is set; the candidates join the option row and
     preview through `paint`. Tests use a stand-in model.
- **Deliverables:** `arrt/src/arrt/library/services/catalogue.py` (`set_commentary` only),
  `arrt/src/arrt/library/events.py`, `arrt/src/arrt/programming/display.py` (only if needed, `on_work_changed`),
  `arrt/src/arrt/library/acquisition/mat.py`, `arrt/src/arrt/library/acquisition/preparation.py`,
  `arrt/src/arrt/config.py` (the estimate only), `.env.example` (its line only), `arrt/src/arrt/http/routes/works.py`
  (the new handlers only), `arrt/src/arrt/http/models.py` (its shapes only), `arrt/src/arrt/http/api.py` (its rows
  only), `arrt/src/arrt/mcp/tools.py`, `arrt/src/arrt/mcp/bindings.py` (its actions only),
  `arrt/src/arrt/http/static/screens/work.js`, `arrt/src/arrt/http/static/core/editing.js` (if it needs a textarea
  form), `arrt/src/arrt/http/static/app.css`, `arrt/tests/unit/test_route_table.py` (its rows only),
  `arrt/tests/unit/test_surface_parity.py` (its own tests), `arrt/tests/unit/test_library_events.py`,
  `arrt/tests/unit/test_mat_engine.py`, new `arrt/tests/unit/test_work_commentary.py`,
  new `arrt/tests/unit/test_mat_candidates.py`, an integration test of the manifest under `arrt/tests/integration/`,
  `arrt/tests/browser/test_the_mat.py`, `arrt/tests/browser/test_the_work_page.py`,
  new `arrt/tests/browser/test_editing_a_work.py`, `.prawduct/artifacts/information-architecture.md` (the Work row,
  § Boundaries, § Vocabulary), `.prawduct/artifacts/api-contract.md` (the works rows),
  `.prawduct/artifacts/data-model.md` (the commentary note), `.prawduct/artifacts/accessibility-spec.md` (the
  commentary note), `.prawduct/artifacts/ia-proposal.md` (a pointer)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit and integration files above with
  `arrt/tests/unit/test_browser_reads_retry.py`, `arrt/tests/unit/test_client_vocabulary.py` and
  `arrt/tests/contract/test_mcp_surface.py`; `--suite browser --` the three browser files; `--suite governance --
  tests/preferences`; ruff, black, `uv run mypy` in `arrt/`.
- **Not the builder's:** #379's paid `llm_eval` re-measure (the owner's to order); any call to a model.
- **Done when:** the manifest test is red with the event not announced; a client-supplied reason or model is
  ignored on a pick, red if `SetWorkMat` reads provenance from the body; a below-floor candidate is clamped; 281
  characters are refused by name; the MCP descriptions still fit `DESCRIPTION_BUDGET_BYTES`.

### Chunk 10: About, Logs and Tasks, on one periodic loop (#320, #186 (d) and (h)'s double log)

- **Type:** code
- **Visual change:** yes
- **What:**
  1. **#186(d) and (h).** `arrt/src/arrt/periodic.py` runs a job on an interval with the stop, join and wedge
     handling the four loops copy today; `start_backups`, `start_scheduler`, `start_topic_sweep` and
     `start_acquisition_queue` move onto it, each loop's existing shutdown and wedge tests green throughout; the loop
     logs a job's known failure types once, quietly, and keeps `log.exception` for the unexpected.
  2. **#320 About.** `GET /api/system/about` and its section at the end of System › Status; `ARG ARRT_COMMIT` in
     the Dockerfile's app stage, read at runtime, "not recorded" when absent.
  3. **#320 Logs.** A bounded ring handler in `arrt/src/arrt/logs.py`, thread-safe, formatted by `JsonFormatter`
     so `scrub` has run; `GET /api/system/logs?level=&limit=`; System › Logs, newest first, with a level filter, text
     set through `el`, "since this server started".
  4. **#320 Tasks.** A `TaskBoard` service the periodic helper reports each pass to (started, ended, outcome, next
     due), and the Hearsay sender's loop reports to as well; `GET /api/system/tasks`; System › Tasks, read-only.
  5. MCP `art_display(action='about'|'logs'|'tasks')`; IA rows and the *arr precedent for each page;
     `observability-strategy.md` records the ring.
- **New execution context:** none is added, but four loops change hands and a logging sink is added. The brief
  states for each how the cross-cutting concerns land (the planning guide's new-structural-context prompt; this repository keeps no list of them): the sink must not
  block a logging call, and a failing task-board write must never stop a job.
- **Deliverables:** new `arrt/src/arrt/periodic.py`, new `arrt/src/arrt/services/tasks.py`,
  new `arrt/src/arrt/http/routes/system.py`, new `arrt/src/arrt/http/static/screens/logs.js`,
  new `arrt/src/arrt/http/static/screens/tasks.js`, `arrt/src/arrt/http/static/app.js`,
  `arrt/src/arrt/http/static/screens/health.js` (the About section only), `arrt/src/arrt/http/static/app.css`,
  `arrt/src/arrt/logs.py`, `arrt/src/arrt/persistence/backup.py` (`start_backups` only),
  `arrt/src/arrt/library/services/scheduler.py` (`start_scheduler` only), `arrt/src/arrt/library/services/topic_sweep.py`
  (`start_topic_sweep` only), `arrt/src/arrt/library/acquisition/queue.py` (`start_acquisition_queue` only),
  `arrt/src/arrt/library/heresay/sender.py` (its loop only), `arrt/src/arrt/services/container.py` (the loops and
  the board only), `arrt/src/arrt/__main__.py` (the same), `arrt/src/arrt/app.py` (the start instant only),
  `arrt/src/arrt/http/api.py` (its rows only), `arrt/src/arrt/http/models.py` (its shapes only),
  `arrt/src/arrt/mcp/tools.py` and `arrt/src/arrt/mcp/bindings.py` (its three actions only), `arrt/Dockerfile` (the
  build argument only), new `arrt/tests/unit/test_periodic.py`, new `arrt/tests/unit/test_task_board.py`,
  new `arrt/tests/unit/test_log_ring.py`, `arrt/tests/unit/test_backup_writer.py` (the loop's tests only),
  `arrt/tests/unit/test_scheduler.py`, `arrt/tests/unit/test_route_table.py` (its rows only),
  new `arrt/tests/browser/test_the_system_pages.py`, `arrt/tests/browser/test_the_sidebar.py`,
  `.prawduct/artifacts/information-architecture.md` (the System rows and § The *arr layout),
  `.prawduct/artifacts/observability-strategy.md` (the ring), `.prawduct/artifacts/api-contract.md` (the system rows)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit files above, every existing test of
  the four loops (find them by grep for each `start_*` name under `arrt/tests/`), the two client guards and
  `arrt/tests/contract/test_mcp_surface.py`; `--suite browser --` the two browser files and
  `arrt/tests/browser/test_the_health_panel.py`; `--suite governance -- tests/preferences`; ruff, black, `uv run mypy`
  in `arrt/`.
- **Not the builder's:** the private deploy script passing `ARRT_COMMIT` (the homelab's; noted for the owner); a
  *Run now* control.
- **Done when:** each loop's shutdown and wedge tests pass on the helper and one is shown red with the helper's join
  removed; a known backup failure is logged once, red at twice; the ring holds its bound and drops the oldest; a
  task that raised shows its outcome; the sidebar test lists the two new pages.

### Chunk 11: sightings on the Sources screen; Hearsay backfill (#457, #214, #454)

- **Type:** code
- **Visual change:** yes
- **What:**
  1. **#214.** `SightingService.record` (`arrt/src/arrt/library/services/sightings.py`) stores every page; `hosts()`
     keeps its meaning; `claimed_short()` groups open works whose page an installed plugin claims by host and plugin;
     `GET /api/sightings/hosts` and `art_review(action='sighting_hosts')` carry `claimed`; data-model gains the Q43
     sibling; `source-plugins.md` § Sightings and `api-contract.md` say it fills from new runs only.
  2. **#457.** A section at the end of Settings › Sources (`arrt/src/arrt/http/static/screens/sources.js`) reading the route: *Pages no
     source reads*, host and count, most first, and the `claimed` list beside it; a muted line with no rows.
  3. **#454.** `python -m arrt heresay backfill`, loading the plugins as the server does with the tap over the
     deployment's outbox, walking every source row's URL once, pacing per host, skipping a URL the outbox holds a
     fetch for (`Outbox.has_fetch`, with an index on the URL if the outbox's schema lacks one), and printing read,
     told, not told, gone and failed per plugin; `--dry-run` fetches nothing. Tests on the existing stand-ins
     (`arrt/tests/heresay_museum.py`, `arrt/tests/heresay_service.py`) show a first run telling N and a rerun with
     changed inputs telling only the new, an archived work included, a declined plugin's URL counted as not told, and
     the pace held on a fake clock.
- **Deliverables:** `arrt/src/arrt/library/services/sightings.py`, `arrt/src/arrt/http/routes/candidates.py` (the
  sightings handler only), `arrt/src/arrt/http/models.py` (`SightingHostsOut` only), `arrt/src/arrt/mcp/bindings.py`
  (`_sighting_hosts` only), `arrt/src/arrt/http/static/screens/sources.js`, `arrt/src/arrt/library/heresay/command.py`,
  new `arrt/src/arrt/library/heresay/backfill.py`, `arrt/src/arrt/__main__.py` (the command's dispatch only),
  `arrt/src/arrt/persistence/heresay_outbox.py`, `arrt/tests/unit/test_sightings.py`,
  `arrt/tests/unit/test_surface_parity.py` (its own test), `arrt/tests/unit/test_heresay_command.py`,
  new `arrt/tests/unit/test_heresay_backfill.py`, `arrt/tests/browser/test_the_sources_page.py`,
  `.prawduct/artifacts/data-model.md` (the sightings questions), `.prawduct/artifacts/api-contract.md` (the
  sightings row), `.prawduct/artifacts/source-plugins.md` (§ Sightings), `.prawduct/artifacts/information-architecture.md`
  (the Sources row), `.prawduct/artifacts/operational-spec.md` (the backfill line and a runbook step)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit files above with the two client
  guards; `--suite browser -- arrt/tests/browser/test_the_sources_page.py`; `--suite governance -- tests/preferences`;
  ruff, black, `uv run mypy` in `arrt/`.
- **Not the builder's:** running the backfill against anything real (the operator, on the NAS, dry run first).
- **Done when:** the claimed reading is red with claimed pages not stored; the rerun test is red with
  `has_fetch` not consulted; the Sources section shows hosts as text and builds no link.

### Chunk 12: an artist at a gallery; the OpenRouter drift reconciled (#210, #150)

- **Type:** code
- **What:**
  1. **#150 first,** because it is small and the estimate tests it moves are read by #210's runner tests.
     `DEFAULT_SEARCH_COST_USD` is 0.005; the comments beside it and beside `DEFAULT_DISCOVERY_SEARCH_ENGINE` in
     `arrt/src/arrt/config.py`, and in `arrt/src/arrt/__main__.py` beside the engine, say what was measured on
     2026-12-22 and why the engine stays pinned; `.env.example`'s price and worked example follow; the estimate tests
     that read the default move with it, and a test asserts the default from the findings' recorded figure rather
     than a second literal; `openrouter-api-findings.md` records the 2026-12-22 measurement beside the 2026-08-02 one
     (left as history) and the truncation rate; `nonfunctional-requirements.md` § Cost Constraints follows.
     Phase 1's failure message (`arrt/src/arrt/library/discovery/phase_one.py`) tells a runaway from a long list, with
     recorded completions of each, red today.
  2. **#210.** Phase 1's schema and prompt gain `galleries`; `Finder.list_works(page, artist)` joins the interface
     under 1.10 (after Chunk 07 merges); the engine and runner turn listed works into candidate works bounded as
     decided, judged by phase 2 as any found image; a fake plugin in `arrt/tests/fixtures/plugins/` lists works from
     a recorded page. The prompt names no Part B artist.
- **The measurements this chunk reads:** `.ux-walk/backlog-2026-12-22/eval/live-api-150.log` (the paid probes of
  2026-12-22: the per-request fee 0.005 at one and ten results; the recency probe cut on `length` at 8,000 tokens,
  "line 2275 column 1 (char 5017)"), and `openrouter-api-findings.md` § What the discovery run found, which already
  records the 152-run evaluation of the same day: the default cut its answer off in 3 of 57 runs, each a string
  never closed or an empty answer, and the per-run records are in
  `.ux-walk/backlog-2026-12-22/eval/discovery-eval.jsonl` (median output about 2,000 tokens). That the cuts were
  runaways is inferred from where each fell, far short of what 8,000 tokens spell; nobody read the cut text. The
  builder adds the 2026-12-22 probe measurement to the findings beside the run's section and does not restate the
  run's table.
- **Stale in the integration notes:** they say the recency probe stopped at `max_output_tokens=2000`; the log and
  the test (`arrt/tests/live/test_openrouter_shapes_are_still_real.py`, the recency probe's `build_engine(...,
  max_output_tokens=8000, ...)`) show 8,000. The 2,000 belongs to the other probes.
- **Deliverables:** `arrt/src/arrt/config.py` (the search price and the engine's comment only), `.env.example` (the
  search lines only), `arrt/src/arrt/__main__.py` (the one comment only), `arrt/src/arrt/library/discovery/phase_one.py`,
  `arrt/src/arrt/library/discovery/engine.py`, `arrt/src/arrt/library/sources/plugin.py` (`Finder.list_works` and
  its history line only), `arrt/src/arrt/library/sources/loading.py` (if routing needs it),
  `arrt/src/arrt/library/services/runner.py`, `arrt/src/arrt/library/services/discovery.py`,
  `arrt/tests/unit/test_config.py`, `arrt/tests/unit/test_phase_one_engine.py`, `arrt/tests/unit/test_discovery_runner.py`,
  `arrt/tests/unit/test_openrouter_client.py`, `arrt/tests/integration/test_discovery_tool.py`,
  `arrt/tests/eval/test_discovery_scoring.py` (a comment), `arrt/tests/fixtures/phase_one_proposals.json`,
  a fake plugin under `arrt/tests/fixtures/plugins/`, `.prawduct/artifacts/openrouter-api-findings.md`,
  `.prawduct/artifacts/nonfunctional-requirements.md` (§ Cost Constraints only), `.prawduct/artifacts/source-plugins.md`
  and `docs/source-plugins.md` (the `list_works` line), `.prawduct/artifacts/data-model.md` (a listed work's
  rationale, if it records rationales)
- **Builder runs:** `testament run --json=summary --suite curation --` the unit and integration files above;
  `--suite governance -- tests/preferences`; ruff, black, `uv run mypy` in `arrt/`.
- **Not the builder's:** any paid call, the `live_api` probes and the `llm_eval` tests; the private repository's
  `list_works` for Artlogic (filed there by the coordinator); the end-to-end proof against a live gallery.
- **Done when:** the runaway message is red on today's text for a recorded runaway and unchanged for a recorded
  long list; a run whose citation is a gallery page with no titles proposes that gallery's listed works from the
  fake plugin, capped at 24, and a `page_url` that is not a citation is dropped by name; `grep -rn "0\.001"` over
  `arrt/src`, `.env.example` and the two artifacts leaves only dated history.

### Chunk 13: integration, contract 1.4.0, the boundary review

- **Type:** cumulative-final
- **What:** the coordinator's.
  1. **Integration** on fix/backlog-wave-2 in the order the `partition:` line gives; after each group, the suites the
     merged code can break; the browser suite once, after 09, 10 and 11; the `image` suite once, after 04 and 08;
     the full `testament run` at the boundary.
  2. **By hand, free:** the four new plugins' `live_museum` tests, the Art Institute and Commons shape tests 07
     extended (record "live check n/n" in each findings artifact); the per-module mutation sweeps over the four new
     plugin modules and 04's new catch, each survivor explained.
  3. **The server on a scratch `ART_ROOT`**, with `TIME_ZONE` set and a wall given dark hours: its published feed has
     the gap at local time; Status shows About; Logs and Tasks fill; the startup log names plugin interface 1.10 and
     the four new plugins (two declined for want of a key).
  4. **The UX walk** (`docs/ux-walkthrough.md`) of Settings › Clients, Walls and a wall's settings, Settings ›
     General, the Work page's Edit… and mat control, System › Status, Logs and Tasks, Settings › Sources, and the
     health sentence; `.prawduct/operator-verification.md` entries for what only the operator can see.
  5. **Contract 1.4.0.** With 01, 03 and 04 merged: `contract/pyproject.toml` to 1.4.0; § Releases gains the 1.4.0
     entry (the `problem` key and its fixtures, the two corpus records and the untitled title, the schedule vector if
     added, the § Time, § Scenes and § The heartbeat sentences, the client `too_large` row's changed `means`), and
     § What a Player does at 1.4.0 (nothing must change; a Player may send `problem`, should give a reason to each new
     invalid fixture, and must survive an empty title and a newline in commentary or medium); all five suites. Then
     **ask the owner for the go-ahead to tag**, and only on their word: an annotated `contract-v1.4.0` on the commit
     that carries the release, pushed; `git fetch origin --tags`; `python3 contract/tools/freeze_release.py 1.4.0`;
     commit the frozen copy it writes; `cd contract && uv run pytest -m release_tags` by hand. The wave may merge
     before the tag, as 1.3.0 did.
  6. **Filed in Arrt Player's repository:** (a) send `problem` for a panel that would not open or has no usable area
     (#315); (b) take the corpus: the new and changed records into its `corpus.py`, a newline as a row break in its
     four measurers, a raster case, the accessibility figures re-taken on the panel's machine, no empty title row
     drawn (#141, #385); (c) on arrt-player#35, a comment that § Time at 1.4.0 says what a Player that can darken its
     screen does in a gap (#425); (d) move the pin to `contract-v1.4.0` and give each new invalid fixture its reason.
     **Filed in the private `arrt-sources` repository:** Artlogic's `list_works` (#210). **Filed here:** model-inferred
     facets, with the owner's question from the #135 triage.
  7. **Carried from wave 1's review** (two observations, neither blocking): a test pins the tile cache's age at
     seven days beside the one that holds it longer than the retry schedule, and `docs/source-plugins.md`'s sentence
     that spells the schedule out points at `queue.RETRY_AFTER` instead.
  8. **Records:** the change record, the plan's mid-build decisions, issue closes with comments (#237 on Europeana's
     coverage count), and the boundary review.
- **Deliverables:** `contract/pyproject.toml`, `contract/uv.lock` (if the version is recorded there),
  `.prawduct/artifacts/player-contract.md` (§ Releases and § What a Player does at 1.4.0), the frozen
  copy of 1.4.0 (written by `contract/tools/freeze_release.py` after the owner's tag, so not part of this wave's merge),
  `.prawduct/operator-verification.md`, `.prawduct/project-state.yaml`,
  `arrt/tests/unit/test_acquisition_dezoomify.py` (the one pin), `docs/source-plugins.md` (the one sentence),
  new `.prawduct/changes/backlog-wave-2.md`, `.github/known-blocked.json` (only if a new probe is red for an
  unestablished cause)
- **Done when:** the full `testament run` passes on the merged head; the live checks have been run by hand and
  recorded; the cumulative review has no unresolved blocking finding; and either `contract-v1.4.0` is tagged and
  frozen, or the owner's word is pending and the change record says the contract is at 1.4.0 untagged.

## Decisions made mid-build

(Appended while building, one line each.)

- **#385's decision is replaced** (2026-12-23). § Goals says an untitled work's title is the empty string; the
  builder measured that the catalogue refuses an empty or blank title where a work is made, and that no path renames
  a work, so the server cannot send one. What is built: a label's title is never empty from Arrt, a work with no
  title carries the one its source or curator gave it (often "Untitled"), and Arrt never invents one. The corpus's
  `anonymous` record carries "Untitled", and the contract says a renderer still survives `""` from another writer.
- **Commentary keeps a line break inside it** (2026-12-23). The corpus's `multi-line` record carries one in its
  commentary, so #126's write trims only the ends and normalises a break to a line feed.
- **`for_label` splits on every line break `str.splitlines` knows**, not only a line feed, and an unread part comes
  back trimmed; the corpus gains a `_verbatim` map naming which records are the label Arrt sends for a row of the
  2024 index.
- **#211 changed two tests' expected order** (Dalí before Demuth, by surname): the required behaviour, not a
  weakened assertion.
- **Europeana (#227) is measured and not built** (Chunk 06, 2026-12-23). Two of the three holders asked refuse a
  plain request for their images, the API echoes its key in every answer, and a maker search misses a holder that
  writes surname first. `europeana-api-findings.md` holds the measurement; #227 stays open for a measurement of
  which holders serve their images.
- **Two builders built on shapes nobody had asked the museum for, and the live checks refused both** (2026-12-23).
  The Art Institute names a culture it keeps as an agent ("Moche") as the record's maker, so #140's rule now
  accepts an asked artist that differs from the record's maker, or from a makerless record's printed line, only by
  a trailing "culture". Wikidata gives the Smithsonian's page on the bare host, so #231's plugin claims `si.edu`
  and `www.si.edu`. A plugin chunk's live check runs before its merge from here on.
- **Commons (#221, #282):** when the search for a work's reproduction files fails the whole answer fails, and one
  rationale sentence covers the item's image and a file marked as its reproduction (the plan's sample named P18;
  one flag cannot tell them apart).
- **The source plugins (#235, #228, #231):** a search with no maker is refused; the V&A's type filter applies to
  search only and it ships at its server's 2,500-pixel cap; Cleveland reports the size its record states; the
  Smithsonian's High-resolution JPEG, reached through a redirect that is asked for and not followed, is the original.
- **The Hearsay backfill (#454)** keeps one record a page in a table of its own in the queue file, written as asked
  before the museum is and as read, gone or failed after, because what the queue holds cannot say a page is done: a
  told fetch is filed under the museum's record address, which is not always the page's, and may be the first of
  several. A page whose record was told is done whatever its image service did; one whose reader stopped at the
  record is asked again, since that is also what an outage page looks like
  (`arrt/src/arrt/library/heresay/reads.py`), and is set aside at the third such run (2026-12-24: every page the
  museum answers ends; a run with no answer, or none kept, is not counted). It paces per plugin, two seconds by default; a dry run writes nothing
  to the queue.
- **Sightings (#214)** keep a page an installed plugin claims, and count it apart; two assertions that said such a
  page is not stored now say it is stored and never counted as unread.
- **The heartbeat (#97, #475, #315, #458):** a client's receipt is taken inside the store's transaction; a clock
  skew is said once per episode and the episode is kept in memory; the two observed answers list their timestamp
  last, their keys and values unchanged; tests that aged a report through `reported_at` age it through its receipt.
- **Dark hours (#425):** `TIME_ZONE` has no default and hours are refused while it is unset; a changed zone
  republishes each wall whose nights, or whose scene's, it moves; a wall rebuilt in the dark carries on from the
  work it was going to open on (`arrt/src/arrt/programming/schedule.py`, A wall's place in its cycle), and opens only
  on a member of its theme or on a work asked for by name, which a table of its own remembers (`asked_works`),
  since the feed does not say why it names a work; an edge at a time the clocks skip
  or repeat falls at the first moment the clock reads that time or later; a scene is cut where every publish path
  meets. The MCP surface guard now allows an argument's choices to gain a member and still refuses one taken away (`time_zone` joined `art_settings`).
- **Commentary and the mat offer (#126, #379):** offers are held in memory for thirty minutes, sixty-four at most,
  and may be picked more than once; asking again is a new paid call whose colours replace the last; the Work page's
  toolbar gains *Edit…*, which one test that said there is none now expects.
- **Discovery (#150, #210):** a runaway is named from the shape of an answer that does not parse (200 blank characters
  at the end of a cut answer, or a string left open for 1,000), and a list that parses is read whatever follows it;
  the citation filter runs in the runner; listed works are proposed after the model's. The evaluation plan's worst-case bound is $9.26 at the measured search fee, where $3.18 was
  quoted at the old one; the run of 2026-12-22 cost $1.24.
- **The image (#186, #433):** four test modules run node, not five; the image ignores `tests/live`; the backup
  schedule's settings are proven by a system test that starts the server.
- **System and the periodic loop (#320, #186):** About is a section of System › Status, not a page; "contract
  version" there is the manifest schema, since the contract package is a development dependency; the commit comes
  from a build argument and reads "Not recorded" without one; a level filter on Logs returns that level and above;
  a job is listed on Tasks once it has started. The backup's job is declared in `persistence/backup.py` and run by
  `arrt.periodic`, so #186 (d)'s "scheduling outside persistence" is met for the loop and not for the declaration.
  A job's first pass runs even if a stop arrives in the instant after its start. *Run now* is not built.
- **Contract 1.4.0 is written and not cut.** The package's suite holds its own version to a tag and a frozen copy
  (`contract/tests/test_released.py`), so Chunk 13's "version now, tag later" cannot be done: the version, the tag
  and the copy move together on the owner's word, and § Releases says so.
