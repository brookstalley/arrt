---
artifact: build-plan
version: 1
scope: backlog-wave-1
branch: fix/backlog-wave-1
base: develop
working-branches: []
last_validated: null
depends_on:
  - artifact: architecture
  - artifact: data-model
  - artifact: observability-strategy
  - artifact: operational-spec
  - artifact: nonfunctional-requirements
  - artifact: source-plugins
  - artifact: api-contract
  - artifact: procurement-corpus
  - artifact: project-preferences
governed_by:
  - artifact: architecture
    dispositions:
      - "operation logic lives only in the service layer; MCP and HTTP are thin → conforms: 04 moves spend accounting between services and the bindings keep one call each; 08 moves a validating helper out of a route module into a service, which is the direction the norm asks for; 09 composes parameter descriptions in the registry, not in a binding"
      - "the Library/Programming seam (one-way imports, facade written as if remote, no new cross-seam foreign key, change carried by events) → conforms: 07's one new column is on the Library's own acquisition queue; no chunk adds an import or a key across the seam; the records chunk rewords the tracking ref of rule 3 and changes no rule"
      - "the Player makes only the requests `contract/routes.json` names → inapplicable because no route a Player calls and no file under `contract/` changes in this wave"
      - "a display device renders its own label → inapplicable because nothing here changes what a Player draws"
  - artifact: data-model
    dispositions:
      - "identity is never a source URL → conforms: 06 changes how two written names are compared and how honours are stripped from a key; no key gains a URL"
      - "a work is distinct from an image of it → conforms: 07 changes how an image is bounded and retried, never what a work is; 06 keeps a copy after an artist refused as that artist's work"
      - "per-device runtime state never lives in the catalogue → conforms: 07's `failure_kind` describes a fetch from a source, not a device"
      - "derived artifacts are regenerated, never transported → conforms: 07's restore sweep re-fetches and remakes what a restore left out; it does not carry masters"
      - "a picture Arrt fetches from outside is kept under `ART_ROOT/pictures/`, and only the store fetches → conforms: 10 changes how a plugin's `fetch_preview` reads, and the store stays its only caller"
  - artifact: observability-strategy
    dispositions:
      - "one JSON line per event → conforms after 07, which gives the acquisition modules' remaining prose log sites an event and adds a guard that refuses a new one without"
  - artifact: nonfunctional-requirements
    dispositions:
      - "spend ceilings are provider-enforced, never application-enforced → conforms: 04's `SpendService` is the ledger that records what was spent and reads it back; it refuses nothing and the provider's ceiling stays the only enforcement"
  - artifact: procurement-corpus
    dispositions:
      - "a work's size or date read from Wikidata is checked for plausibility before anything relies on it → conforms after 05, which adds the date half and moves the norm index row from Critic to Test for dates"
      - "discovery is never shown a held-out artist → conforms: 11's scored set is drawn from Part A rows only, and `tests/preferences/test_held_out_artists.py` reads the new files"
      - "a photograph or installation view of a work is its image; another work is never attached in its place → conforms: 06 keeps 'X after Y' refused for Y"
  - artifact: operational-spec
    dispositions:
      - "§ Backup and Restore (a backup is restored from) → conforms after 07, whose system test restores a catalogue without its image tree and asserts the works heal"
  - artifact: project-preferences
    dispositions:
      - "a found problem is fixed, not filed → conforms: this plan is that preference applied retroactively to the open backlog, on the owner's word"
      - "delegation policy (feature tests only, fail-first proof for every new check, plan refs that resolve) → conforms: every chunk names its ceiling and asks for the failing output; `prawduct-hook verify-chunk-refs` is run on each chunk before dispatch"
      - "each plane's tests live in its `tests/` → conforms: every new test file is under `arrt/tests/` or the root's `tests/`"
      - "a drift probe red for a cause nobody has established is listed as known-blocked with an expiry within sixty days → conforms: 02 keeps the rows and the coordinator renews them from a fresh measurement, each with its issue and a new expiry inside sixty days"
      - "catch specific exceptions → conforms: no chunk adds a broad catch; 07's new failure kinds are assigned where each specific failure is already caught"
partition: "delegated, one wave. Chunks 01-11 are eleven build delegates, each in its own isolated worktree reset to fix/backlog-wave-1. Opus-class, high effort, for 01 and 04-11, which carry design judgment; Sonnet-class, high effort, for 02 and 03, which are fully specified. Files are disjoint except four seams, each with one owner named in its chunk: `arrt/tests/conftest.py` (01 owns the fixture that installs the pinned sources; 04 edits only the helper that derives a dedup key), `arrt/tests/unit/test_acquisition_service.py` (07 owns it; 01 edits only the tests that read free disk space), `arrt/src/arrt/http/routes/` (08 owns the import moves; 04 and 07 edit only the lines their own service call sits on) and `arrt/src/arrt/services/container.py` (04 wires the spend service, 07 adds startup sweeps; both append). The coordinator integrates on fix/backlog-wave-1, merging 08 first because its import moves are the widest, and sends a builder back to merge the branch into its own when a merge conflicts. The coordinator runs the heavy suites on the merged head, the two free live drift probes by hand, and the Critic, and owns Chunk 12."
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: backlog wave 1, the fixes that depend on nothing else

## What this plan is

The owner, 2026-12-22: "use any number of subagents to address all backlog items that are worth fixing, and close the
rest. We have way more token quota than we'll be able to use. Just go big." Eighty-one issues were open. Seven
triagers re-checked each against the tree that day; their reports are in the gitignored
`.ux-walk/backlog-2026-12-22/triage/` of the main checkout (a delegate's worktree does not carry them, so each brief
gives the absolute path), with the issue bodies beside them in `issues/`. Eighteen issues were closed that day with a
stated reason. This plan is **wave 1**: the buildable items that depend on no other item's output. Wave 2 (the
heartbeat and contract items, the catalogue listing, the new source plugins, the browser features, the deployment
debts) is drawn when this merges, because each builds on files this wave reorganises.

| Chunk | Issues | Title | Model, effort |
|---|---|---|---|
| 01 | #263, #438 | Test infrastructure: guards see untracked files; the disk read has an owner | Opus-class, high |
| 02 | #110 | The drift job retries an unreachable museum once and names it apart from a change | Sonnet-class, high |
| 03 | #119, #301 | Tooling: `mat_masters.py` under test; the walk's button probe described truly | Sonnet-class, high |
| 04 | #48, #199, #80 | Discovery services: a spend service, the dedup key derived inside, the supplement apart | Opus-class, high |
| 05 | #249, #215 | Wikidata: an outage answer kept ten minutes; an implausible year read as unknown | Opus-class, high |
| 06 | #244, #259, #257, #79 | Artist names: qualifiers, honours, several makers, another order | Opus-class, high |
| 07 | #68, #268, #318, #65, #70, #202, #180 | Acquisition: one pixel ceiling, failure kinds, tile reclaim, events, restore heals | Opus-class, high |
| 08 | #459 | HTTP: no route module imports another's private helper | Opus-class, high |
| 09 | #299 | MCP: a parameter's description is composed from every action that declares it | Opus-class, medium |
| 10 | #255 | Sources: one bounded preview read, with each plugin's host check | Opus-class, high |
| 11 | #170, #300 | Evaluation harness: discovery and mat models scored, `source_found` honesty scored | Opus-class, high |
| 12 | #308, #216, #217, #309, #187 | Records for what closed, integration, the boundary review (the coordinator's) | — |

## Goals

- **Response taken:** proceed, citing the issues. Each states its problem; the triage report for each says what the
  tree holds today, which is often not what the issue says (#70, #180, #204 and #318 were half done when re-read).
  A builder starts from the report, not the issue text.
- **Product:** the household's server does what its records say. An oversize museum original is held at a bounded
  size instead of failing; a restored catalogue heals; a museum that writes a name with honours, in another order, or
  beside a second maker is recognised, and a copy "after" an artist is still refused; the queue groups failures by
  cause; the guards and the drift job report what is true.
- **Architecture, what must hold:** thin bindings and the four seam rules (`architecture.md` § Direction). Nothing
  under `contract/` changes, so no `contract-v` tag is cut. The interface for source plugins moves to 1.9, additively,
  and Chunk 10 is its only owner in this wave.
- **Constraints:** a delegate runs feature tests only (`project-preferences.md` § Workflow, `Delegate verification`).
  Every new or rewritten check comes back with its failing output against today's code or a deliberate re-break,
  naming the input that trips it (`Delegation`, rule 2). A test is a contract: where an item changes behaviour an
  existing test encodes, the test's setup may change and its assertions may not be weakened, and the chunk's report
  says which tests and why. No chunk reaches a museum or spends money, with two named exceptions: Chunk 10 may make
  one request to the Art Institute to settle the redirect question, and the coordinator runs the two free drift probes
  by hand.
- **Tradeoffs accepted:**
  - #268's second layer (asking a museum for a bounded size instead of `full/max`) is not built. The ceiling enforced
    at ingest meets the issue's acceptance without a live probe; the unbuilt layer costs bandwidth on rare works and
    is recorded in `source-plugins.md` as a known cost. Worth revisiting if a fetch is seen near the byte ceiling.
  - #318's second acceptance (measured against the real library's failures) is the operator's, after a Retry on the
    deployed server. The built grouping is tested here on constructed failures.
  - #79 accepts a reordered name at a lower confidence rather than changing the stored key, so a token-anagram pair
    of painters can be offered as a match on a title-only page and is never merged in storage.
  - #170 and #300 ship as a harness that has not been run against a paid model. The run is the owner's to order.
  - Eleven delegates on one branch is one review of a large diff. It follows `build-plan-audit-wave-1.md`'s precedent
    and its cost is the same: one blocking finding holds the wave.
- **What I would do differently (the advisor's position):** nothing in the partition, but two items here are larger
  than their issues say. #48 moves the ledger four other subsystems already reach around discovery to use, and #318
  adds a persisted column; both get the first look at integration. I would not add to this wave.
- **Decisions made in this plan** (each the coordinator's inference from the triage and the product's other choices,
  none an owner's ruling; the owner can veto any):
  - `[DECISION: #48 extracts a SpendService in a new module, SpendTotal and RunCost move with it, discovery.py re-exports nothing, and unattended's month read folds in | four non-discovery writers and readers already reach the ledger through DiscoveryService, so one class is no longer the cheaper answer; a re-export keeps the wrong import path alive | user can veto/override]`
  - `[DECISION: #199 derives the dedup key inside propose_work and offer_work from the stored, checked title and artist; is_work_suppressed keeps taking a key | the issue's stated scope; the stored title is what the startup repair re-derives from | user can veto/override]`
  - `[DECISION: #80 moves the collection supplement beside PhaseTwoEngine under library/discovery, taking the run's previews cache per call | it is policy over a source seam, not a service a surface calls; per call keeps behaviour identical | user can veto/override]`
  - `[DECISION: #215's thresholds: a year is implausible if after the current year, before the earliest creator's birth less one, or more than 50 years after the latest creator's death; with no creator dates only the future check applies; an implausible year reads as unknown and logs registry.year_implausible | 50 years lets posthumous casts and editions through and catches an acquisition or photograph date standing in for inception; reversible constants | user can veto/override]`
  - `[DECISION: #244 keys an attribution qualifier apart (after, copy after, attributed to, circle of, follower of, school of, studio of, workshop of, style of, manner of, and workshop), so the record is refused against the artist | the Rijksmuseum source already does this; refusing an image is the safe direction and nothing is merged | user can veto/override]`
  - `[DECISION: #259 strips a closed list of honours from the ends of a name in artist_key itself (leading Sir, Dame; trailing uppercase post-nominals), never Lord, never lowercase, never below two tokens | stripping an honour cannot merge two people, so one derivation holds and the startup re-key rewrites stored rows | user can veto/override]`
  - `[DECISION: #257 splits a holder's credit into its makers for comparison only; for "X after Y" only X may match | accepting Y is the copy #244 refuses; the stored key does not change | user can veto/override]`
  - `[DECISION: #79 accepts the same name tokens in another order in the phase-2 comparison only, at 0.75, below an exact match; artist_key and work_dedup_key stay ordered | suppression can then never merge token-anagram painters, which is the question that would otherwise need the owner | user can veto/override]`
  - `[DECISION: #68 and #268 use one ceiling, TILE_MAX_PIXELS per side, on both fetch routes: an over-ceiling JPEG is downscaled at ingest, any other over-ceiling format is refused by name, held originals above it are left alone, and Pillow's own limit is set deliberately at startup | the owner, 2026-10-07: "we probably won't even want 178mp"; refusing JPEGs would take images from works that hold them today | user can veto/override]`
  - `[DECISION: #318 records a failure kind in a new nullable column on the acquisition queue and groups the catch-all failures by kind and plugin; FetchOutcome and the retry rules do not change, and rows written before the column keep grouping by their words | a kind is display grouping only; a new outcome would need a retry rule and a rollback story | user can veto/override]`
  - `[DECISION: #65 sweeps the tile cache at startup and after each queue pass, keeping a directory only while an automatic retry of that source is still scheduled, and removing anything unchanged for 7 days | 7 days outlasts the owner's 1 h, 1 d, 3 d retry schedule; a manual Retry after that pays a full download, which is the honest cost | user can veto/override]`
  - `[DECISION: #180 keeps the Original row of a missing file and tests the file in the queue; startup queues every accepted work whose original or master file is absent | deleting the row loses its size and hash and makes the restore lossy if the tree comes back | user can veto/override]`
  - `[DECISION: #202's server half drafts to twice the fitted box and does not bump MASTER_RULE | a bump remakes every master and has every Player pull them again, for a change that reaches only rare masters | user can veto/override]`
  - `[DECISION: #70's guard covers arrt/src/arrt/library/acquisition/ only | the issue's scope; widening it is a sweep with an unknown site count | user can veto/override]`
  - `[DECISION: #459 moves a helper two route modules share to shapes.py or common.py under a public name, and moves _selected_ids, which validates, into services/works_filter.py | the rule a guard can hold is "no underscore name crosses modules"; validation belongs in a service | user can veto/override]`
  - `[DECISION: #299 composes a parameter's description from every action that declares it, grouped by wording, and refuses only differing types or bounds | refusing differing descriptions would force neutral sentences that say less; composition cannot go stale | user can veto/override]`
  - `[DECISION: #255's helper follows no redirect unless the one Art Institute request shows its preview URL redirects, takes a required host predicate per plugin, and logs one set of fields for every plugin; it is exported with check_fetchable and a bounded image-size read as interface 1.9 | eight of the nine plugins follow none today; a required predicate closes the Commons gap | user can veto/override]`
  - `[DECISION: #110 retries a probe once, after a minute, only for a transport failure, using pytest-rerunfailures; a probe still unreachable after the retry fails the job and is named "unreachable", apart from "moved" | a museum down for a minute is not drift, and a host gone for good is a finding | user can veto/override]`
  - `[DECISION: #263 changes the one file lister to list tracked and untracked-but-not-ignored files that exist on disk | ignore rules stay git's, and the guards see what CI will check | user can veto/override]`
  - `[DECISION: #438 gives the free-space read an owner on clock.Sources that the suite pins; the tests whose subject is the real disk are declared uncacheable by item; the palette property test becomes an exhaustive coarse grid | prawduct's determinism guide: declare only a read that is the test's subject | user can veto/override]`
  - `[DECISION: #119 keeps the tool's read-only SQL and tests it against a catalogue the server's own store builds; its scratch is a temporary directory removed after the run | opening through the store would run migrations, which is a write, on a catalogue that may not be the configured one | user can veto/override]`
  - `[DECISION: #308's rule is that every history event is kept and none pruned | the owner chose the same for showings, which grow faster; a pruning job can be added on the existing scheduler if a measurement asks | user can veto/override]`
- **Level:** High for 01-03, 05, 08-10 and 12. Medium for 04, 06, 07 and 11: 04 and 07 are wide, 06 changes stored
  keys through the startup re-key, and 11 scores model output nobody has run. What would raise it: each returns its
  fail-first output per item, read by the coordinator before the merge.

## Verification strategy

Each builder proves its items with the narrowest run (named in its chunk) and returns fail-first output for every new
check. The coordinator, on the merged head: the governance, curation and contract suites after each group of merges
that touches their code; the browser suite once (08 edits its conftest and payloads); the full `testament run` at the
boundary; `uv run mypy` in `arrt/` rides the governance suite. By hand and free: the two drift probes for the Art
Institute rows. Beyond tests, the coordinator starts the server on a scratch `ART_ROOT` after the merge and reads the
startup log for the two new sweeps' events and the plugin interface version.

## Chunks

### Chunk 01: guards see untracked files; the disk read has an owner (#263, #438)

- **Type:** code
- **What:** the root suite's shared file lister lists what CI will check, and each guard built on it has a test that
  plants a violation in an untracked file. The free-space read gets one owner the suite pins, so the curation tests
  that only pass through it become cacheable; the palette property test becomes deterministic.
- **Deliverables:** `tests/repository.py`, `tests/preferences/test_waivers.py`,
  `tests/preferences/test_file_organization.py`, `tests/preferences/test_deployment_values.py`,
  `tests/preferences/test_citations_resolve.py`, `tests/test_repo_hygiene.py`, `tests/test_one_python.py`, 
  new `tests/test_repository_listing.py`, `.testament.toml`, `.claude/rules/learnings/tooling.md`,
  `arrt/src/arrt/clock.py`, `arrt/src/arrt/library/acquisition/space.py`, `arrt/tests/conftest.py` (the fixture that
  installs the pinned sources only), `arrt/tests/unit/test_acquisition_service.py` (the free-space tests only),
  `arrt/tests/unit/test_palette.py`, `arrt/tests/unit/test_clock_owner.py`, `docs/testing.md`
- **Done when:** each guard's planted untracked violation is seen, and an ignored file is not; the same test is red
  on the old lister. The `.testament.toml` site string names the renamed lister. A test that reads free space
  through the service gets the pinned answer, and the declared ones still read the disk. The governance tests and the
  touched curation files pass on the pool.

### Chunk 02: the drift job retries an unreachable museum once (#110)

- **Type:** code
- **What:** both free drift jobs retry a probe once for a transport failure. The judge reads the rerun's outcome and
  lists a probe red only for transport as unreachable, apart from one whose shape moved. A probe's failure message
  prints the refusing body, so the next red from the Art Institute says which refusal it was.
- **Deliverables:** `.github/workflows/api-drift.yml`, `.github/scripts/judge_drift_probes.py`,
  `tests/test_judge_drift_probes.py`, `tests/test_assert_tests_ran.py`, `arrt/pyproject.toml`, `arrt/uv.lock`,
  `arrt/tests/live/test_artic_shapes_are_still_real.py`, `docs/testing.md`
- **Done when:** the judge's tests cover a report with a rerun that passed, a rerun that failed for transport and an
  assertion failure, each red before the change. `.github/known-blocked.json` is the coordinator's (Chunk 12).

### Chunk 03: `mat_masters.py` under test; the walk's probe described truly (#119, #301)

- **Type:** code
- **What:** the tool gets tests against a catalogue the server's own store builds, its scratch is removed after a
  run, and its count names "no master on disk" apart from "no hand-tuned mat". Two prose passages stop saying the
  client navigates by buttons.
- **Deliverables:** `arrt/tools/mat_masters.py`, new `arrt/tests/unit/test_mat_masters.py`,
  `.prawduct/artifacts/boundary-patterns.md`, `docs/testing.md`, `arrt/tools/ux_walk.py`, `docs/ux-walkthrough.md`
- **Done when:** a renamed column in the store fails the tool's test (shown by a deliberate re-break); the three
  defects the issue names each have a test that was red first.

### Chunk 04: a spend service, the dedup key derived inside, the supplement apart (#48, #199, #80)

- **Type:** code
- **What:** spend accounting leaves `DiscoveryService` for a service of its own that Ask, preparation, Watches,
  spend history and MCP reach directly. `propose_work` and `offer_work` derive the dedup key themselves. The
  collection supplement leaves `DiscoveryRunner` for a collaborator tested without a runner. Behaviour is unchanged
  throughout: existing assertions stand, and only call sites and construction move.
- **Deliverables:** new `arrt/src/arrt/library/services/spend.py`, `arrt/src/arrt/library/services/discovery.py`,
  `arrt/src/arrt/library/services/runner.py`, `arrt/src/arrt/library/services/spend_history.py`,
  `arrt/src/arrt/library/services/unattended.py`, `arrt/src/arrt/library/services/watches.py`,
  `arrt/src/arrt/ask/agent.py`, `arrt/src/arrt/app.py`, `arrt/src/arrt/services/container.py` (the spend wiring only),
  `arrt/src/arrt/library/acquisition/preparation.py` (a docstring), `arrt/src/arrt/mcp/bindings.py`,
  `arrt/src/arrt/http/routes/runs.py` (the spend calls only), new `arrt/src/arrt/library/discovery/supplement.py`,
  `arrt/tests/conftest.py` (the dedup-key helper only), `arrt/tests/unit/test_offered_works.py`, 
  new `arrt/tests/unit/test_collection_supplement.py`, the test files that pass a dedup key or call spend on discovery,
  `.prawduct/artifacts/architecture.md`, `.prawduct/artifacts/boundary-patterns.md`
- **Done when:** no module outside `spend.py` defines or re-exports `SpendTotal`; no caller passes a dedup key to
  `propose_work` or `offer_work` (the grep returns nothing); the supplement's tests build no runner; `uv run mypy`
  passes in `arrt/`.

### Chunk 05: an outage answer kept ten minutes; an implausible year read as unknown (#249, #215)

- **Type:** code
- **What:** a look answered while Wikidata was unavailable is kept for the outage's ten minutes whatever it found. A
  work's inception year is checked against its creators' lifetimes and today before the century facet, a period
  topic or a shown year relies on it.
- **Deliverables:** `arrt/src/arrt/library/services/look.py`, `arrt/tests/unit/test_look.py`,
  `arrt/src/arrt/library/services/registry_works.py`, `arrt/src/arrt/library/registry/wikidata.py`,
  `arrt/src/arrt/library/services/topic_sweep.py`, `arrt/tests/unit/test_wikidata_topics.py`,
  `arrt/tests/unit/test_topic_sweep.py`, `.prawduct/artifacts/procurement-corpus.md`,
  `.prawduct/artifacts/project-preferences.md` (the norm index row for sizes and dates only),
  `.prawduct/artifacts/wikidata-findings.md`
- **Done when:** the look test finds two pictures on the re-ask after ten minutes and was red on today's line. A
  year after today, one before birth and one sixty years after death each set no century facet and show no year;
  corpus row 46, inside a living artist's lifetime, passes through, and the test says that is the rule's limit.

### Chunk 06: qualifiers, honours, several makers, another order (#244, #259, #257, #79)

- **Type:** code
- **What:** in this order, because each builds on the one before. An attribution qualifier in a trailing
  parenthesis keys apart. Honours are stripped from the ends of a name in the key. A holder's credit is split into
  its makers for the comparison. The same name tokens in another order match in the phase-2 comparison, below an
  exact match, and the strict xfail for corpus pair p005 is deleted.
- **Deliverables:** `arrt/src/arrt/library/discovery/dedup.py`, `arrt/src/arrt/library/discovery/phase_two.py`,
  `arrt/tests/unit/test_dedup_key.py`, `arrt/tests/unit/test_dedup_key_corpus.py`,
  `arrt/tests/unit/test_phase_two_engine.py`, `arrt/tests/unit/test_identity_against_the_museum.py`,
  `arrt/tests/fixtures/identity_pairs.json`, `arrt/tools/old_catalogue.py` (checked, edited only if it breaks),
  `.prawduct/artifacts/data-model.md` (§ Registry identity only),
  `.prawduct/artifacts/artist-name-identity-findings.md`
- **Done when:** each issue's repro strings are tests that were red first. "X after Constable" is refused for
  Constable after #257 lands. A stored row keyed before the change is rewritten by the startup re-key, in a test.
  The corpus figures the tests assert are re-derived, not edited to pass.

### Chunk 07: one pixel ceiling, failure kinds, tile reclaim, events, restore heals (#68, #268, #318, #65, #70, #202, #180)

- **Type:** code
- **What:** in this order: the ceiling on both fetch routes at ingest (#68, #268's first layer); a failure kind
  recorded and grouped on (#318, one migration); the tile cache swept by what the catalogue says (#65); a work whose
  original or master file is missing is queued at startup and re-fetched (#180); the server's draft sites decode at
  twice the fitted box (#202); and last, every remaining prose log site in the acquisition modules gets an event,
  with a guard (#70).
- **Deliverables:** `arrt/src/arrt/library/acquisition/service.py`, `arrt/src/arrt/library/acquisition/direct.py`,
  `arrt/src/arrt/library/acquisition/dezoomify.py`, `arrt/src/arrt/library/acquisition/queue.py`,
  `arrt/src/arrt/library/acquisition/mat.py`, `arrt/src/arrt/library/services/imaging.py`, `arrt/src/arrt/config.py`,
  `arrt/src/arrt/__main__.py`, `arrt/src/arrt/services/container.py` (the startup sweeps only),
  `arrt/src/arrt/persistence/records.py`, `arrt/src/arrt/persistence/sqlite.py`, `arrt/src/arrt/persistence/file.py`,
  `arrt/src/arrt/persistence/catalogue.py`, `arrt/src/arrt/http/routes/acquisitions.py` (the cause's shape only),
  `arrt/src/arrt/http/models.py` (the cause's shape only), `arrt/tests/unit/test_acquisition_service.py`, the
  acquisition queue's unit tests, new `arrt/tests/unit/test_acquisition_events.py`, a new restore test under
  `arrt/tests/system/`, `.prawduct/artifacts/operational-spec.md`,
  `.prawduct/artifacts/nonfunctional-requirements.md`, `.prawduct/artifacts/data-model.md` (the acquisition queue's
  section only), `.prawduct/artifacts/api-contract.md`, `.prawduct/artifacts/observability-strategy.md`,
  `.prawduct/artifacts/source-plugins.md` (the unbuilt second layer, recorded as a known cost)
- **Done when:** with a non-default ceiling, an over-ceiling JPEG is held at the ceiling with its hash and size
  recomputed, an over-ceiling PNG is refused by name, and an image over Pillow's default limit is recognised as
  oversize, not unreadable. Two failures that differ only in a URL group together. The sweep keeps a directory
  whose retry is scheduled and removes the four other kinds. The system test restores without the image tree and
  the works come back. The events guard is red on one reverted site.

### Chunk 08: no route module imports another's private helper (#459)

- **Type:** code
- **What:** every helper two route modules share moves to a shared module under a public name; `api.py` stops
  re-exporting private names for tests; a guard refuses an underscore name imported across route modules.
- **Deliverables:** `arrt/src/arrt/http/api.py`, `arrt/src/arrt/http/routes/shapes.py`,
  `arrt/src/arrt/http/routes/common.py`, `arrt/src/arrt/http/routes/artists.py`,
  `arrt/src/arrt/http/routes/clients.py`, `arrt/src/arrt/http/routes/health.py`, `arrt/src/arrt/http/routes/runs.py`,
  `arrt/src/arrt/http/routes/themes.py`, `arrt/src/arrt/http/routes/walls.py`, `arrt/src/arrt/http/routes/works.py`,
  `arrt/src/arrt/http/routes/registry.py`, `arrt/src/arrt/http/routes/candidates.py`,
  `arrt/src/arrt/http/routes/manifest.py`, `arrt/src/arrt/http/routes/acquisitions.py`,
  `arrt/src/arrt/http/routes/sources.py`, `arrt/src/arrt/services/works_filter.py`,
  `arrt/tests/unit/test_route_table.py`, `arrt/tests/browser/conftest.py`, `arrt/tests/browser/payloads.py`, the test
  files that import a private name from `arrt.http.api`
- **Done when:** the guard is red on one restored cross-module private import; the route table test's set of routes
  is unchanged; `uv run mypy` passes in `arrt/`.

### Chunk 09: a parameter's description is composed from every action that declares it (#299)

- **Type:** code
- **What:** the tool registry composes a shared parameter's description from each action's wording, and refuses
  two declarations that differ in type or bounds. `history`'s `limit` and `offset` stop describing works.
- **Deliverables:** `arrt/src/arrt/mcp/registry.py`, `arrt/src/arrt/mcp/tools.py`, the registry's unit tests under
  `arrt/tests/unit/`
- **Done when:** a test walks the registry and finds no parameter whose later description is absent from the wire,
  red on today's registry for the nine names the triage found; a differing type is refused at import, in a test.

### Chunk 10: one bounded preview read, with each plugin's host check (#255)

- **Type:** code
- **Foreign API:** the Art Institute's IIIF preview URL (one request, to learn whether it redirects)
- **What:** the nine built-in plugins' `fetch_preview` methods become one call to a shared helper that checks the
  plugin's host predicate, follows no redirect, refuses past the byte ceiling and logs one set of fields. The helper,
  `check_fetchable` and a bounded image-size read are exported as interface 1.9.
- **Deliverables:** new `arrt/src/arrt/library/sources/previews.py`, `arrt/src/arrt/library/sources/__init__.py`,
  `arrt/src/arrt/library/sources/artic.py`, `arrt/src/arrt/library/sources/commons.py`,
  `arrt/src/arrt/library/sources/getty.py`, `arrt/src/arrt/library/sources/met.py`,
  `arrt/src/arrt/library/sources/navigart.py`, `arrt/src/arrt/library/sources/nga.py`,
  `arrt/src/arrt/library/sources/rijksmuseum.py`, `arrt/src/arrt/library/sources/smk.py`,
  `arrt/src/arrt/library/sources/yale.py`, `arrt/src/arrt/library/sources/plugin.py` (the interface version only),
  `arrt/tests/unit/test_source_plugins.py`, new `arrt/tests/unit/test_preview_reads.py`, `docs/source-plugins.md`,
  `.prawduct/artifacts/source-plugins.md`, `.prawduct/artifacts/artic-api-findings.md` (the redirect finding)
- **Done when:** 0. verify-api: one request to an Art Institute preview URL, with the plugin's own header, recorded
  in the findings with its status. 1. Each built-in, on a mock transport, refuses ceiling plus one byte, follows no
  302 and refuses an off-host URL, in a test parametrised over the installed entry points. 2. A static test finds no
  preview streamed outside the helper. Both are red with one plugin left unconverted.

### Chunk 11: discovery and mat models scored; `source_found` honesty scored (#170, #300)

- **Type:** code
- **What:** a scored set of about twenty intents from the procurement corpus's Part A, scorers for discovery output
  and for whether `source_found` agrees with the excerpt the model was given, and a tool that sends held masters to
  the mat engine with a chosen model. The scorers are unit-tested offline on recorded completions. Nothing here calls
  a paid model: the `llm_eval` tests exist and are not run.
- **Deliverables:** new `arrt/tests/eval/discovery.py`, new `arrt/tests/eval/test_discovery_models.py`, 
  new `arrt/tests/eval/test_discovery_scoring.py`, new `arrt/tests/eval/test_source_found_scoring.py`, 
  new `arrt/tools/mat_models.py`, `.prawduct/artifacts/openrouter-api-findings.md`, `docs/testing.md`
- **Done when:** each scorer has a test with a completion it scores right and one it scores wrong, red on a
  scorer that always answers yes. The default curation run collects the scoring tests and not the `llm_eval` ones.

### Chunk 12: records for what closed, integration, the boundary review

- **Type:** cumulative-final
- **What:** the coordinator's. The retention rule for history events (#308). The live artifacts that name #216 as an
  open tracking ref say it is closed by ruling 9 of 2026-11-19. The accessibility norm's tracking ref moves from #217
  to the Arrt Player issue that now holds caption mode. The Frame half of the display-state check gets its entry in
  the operator's queue (#309). `security-model.md` stops calling a login and remote access backlog (#187). The four
  Art Institute known-blocked rows are renewed from a fresh measurement. `test_rerun_commands` is declared. Then the
  merges, the heavy suites, the server started once on a scratch root, and the one cumulative review.
- **Deliverables:** `.prawduct/artifacts/data-model.md` (§ HistoryEvent only), `.prawduct/artifacts/architecture.md`,
  `.prawduct/artifacts/re-architecture.md`, `.prawduct/artifacts/nonfunctional-requirements.md`,
  `.prawduct/artifacts/boundary-patterns.md`, `.prawduct/artifacts/project-preferences.md`,
  `.prawduct/artifacts/accessibility-spec.md`, `.prawduct/artifacts/security-model.md`,
  `.prawduct/operator-verification.md`, `.github/known-blocked.json`, `.prawduct/artifacts/artic-api-findings.md`,
  `.prawduct/project-state.yaml`, `.prawduct/changes/`
- **Done when:** the full `testament run` passes on the merged head, the two free drift probes have been run by
  hand and their result recorded, and the cumulative review has no unresolved blocking finding.

## Decisions made mid-build

Each is the coordinator's or a builder's, not an owner's ruling, unless it says so.

- **The owner's "Yes to all", 2026-12-22** (`.prawduct/owner-rulings.md`): #396, #424 and #233 are closed, a paid
  evaluation run of about $6 is authorised once, and #236 waits for a key.
- **Chunk 08's helpers shipped under interim private aliases and were renamed at integration.** The builder bound
  each public helper under its old private name so the chunk's diff stayed to imports while chunks 04 and 07 were
  still editing the route modules; the coordinator ran the builder's rename once both had merged, so no alias ships.
- **Chunk 09 gave `history` and `failures` wording of their own** for `limit` and `offset`, because composing a
  description from every action showed each had none.
- **The known-blocked renewal was done by chunk 02's builder, not the coordinator**, because it moves a date four
  test files read: the real file's rows are now checked as of a `RENEWED` date, apart from the fixtures' `WRITTEN`.
  **#110 stays open**: the rows need an issue where the cause is worked, and the cause is still not established.
- **Chunk 05 checks a year in the Wikidata client**, not beside `plausible_size` in a service, because the client
  cannot import upward; the century is still chosen in SPARQL and checked in Python. A maker's dates count only when
  known to the year.
- **Chunk 10's Commons predicate accepts the `thumb` host as well as `upload`**, because the recorded answers serve
  the 960 px rendering from it.
- **Chunk 04's `propose_work` refuses a blank title before it checks the run's kind and status**, a change of
  validation order that came with deriving the key inside the service. Chunk 06's four re-key tests plant their
  stale key in the store for the same reason; each was shown red with the startup re-key not run.
- **Chunk 07 keeps a partial image's tiles until the seven-day limit**, where the Goals line above says tiles are
  kept only while an automatic retry is coming. The builder followed the triage, and the coordinator accepts it:
  a partial image is finished from those tiles, so removing them costs a second download from the museum.
- **Chunk 07 stores a failure's kind only for failures the retry schedule governs**, so a kind never competes
  with an outcome group, and bumps no schema generation: the column is widened onto older files as its
  predecessors were.
- **Chunk 11 measures "in period" from the registry's year**, since a citation carries no date, and reads
  `source_found` strictly (a surname alone names no artist). Its prices were re-read from OpenRouter's list on
  2026-12-22 before the paid run; two rows had moved.
- **The image's test stage carries `procurement-corpus.md`**, which chunk 11's scorer reads; the image guard found
  it on the first merged run.
- **The boundary review's findings were all fixed in this wave** (2026-12-22), none accepted or filed. Four of the
  fixes change behaviour a reader should know: a lowered `TILE_MAX_PIXELS` no longer lowers the process's decode
  limit under Pillow's own default, so originals already held stay decodable; a source whose opener raises a
  disk-full error is recorded as unreachable and no longer pauses the queue, which only this server's own disk does;
  a work's year is the earliest of its inceptions that is believed, where it was unknown if the earliest was not;
  and a holder's credit is split into makers only when every part is a person's name, so a joint credit that
  begins with an article ("Le Corbusier and Pierre Jeanneret") is read whole and refused, as it was before #257.
  Two failure kinds were added for it, `redirect_refused` and `not_written`.
- **The transport says its HTTP client's faults in the opener's own types** (2026-12-23). The review's failure-kind
  fix matched the client's errors inside `direct.py`, which made the fetch logic import an HTTP client, against the
  seam `test_persistence_boundary.py` holds; the first whole run of the fixes caught it. `transport.py` now raises
  `SourceUnreachable` and `BodyUndecodable`, declared beside `HttpRefused`, and `direct.py` matches only what an
  opener promises. The guard's list of modules that may reach the network is unchanged.
- **The owner ordered the paid runs** (2026-12-22, `owner-rulings.md`), so the harness did not ship unrun as
  § Goals says. The discovery run is measured and written into `openrouter-api-findings.md`; it changes no default.
  The mat run was interrupted, so #170 stays open for that half and the change record does not close it.
- **The mat tool writes its record a choice at a time** (2026-12-23). The first paid mat-model run was interrupted
  after three of six models and kept nothing, because the record was written after the last choice.
