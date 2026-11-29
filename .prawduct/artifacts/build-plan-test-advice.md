---
artifact: build-plan
version: 1
scope: test-advice
branch: perf/test-advice
base: develop
working-branches: []
partition: one delegate (an isolated worktree) builds every chunk, since they touch disjoint trees. The coordinator integrates, runs the heavy suites and the Critic. A second branch, feat/hearsay-tell, owns the Hearsay code (the tap, the outbox, the plugin loading) and its tests, which are not on develop yet, so this plan leaves them alone; their causes are reported, not fixed.
depends_on:
  - artifact: architecture
last_validated: null
---

# Build Plan — Work through testament's cache and test advice

## What this plan is

The owner's request, 2026-11-29: "work through any cache or other test advice testament
is returning, and improve all of it so we make tests better and faster." Testament
reports advice on every run (`report.advice[]`, `report.cache.advice`, `report.slow_tests`,
`report.slow_batches`). Six suites carry cache advice (curation, governance, contract,
browser, image, and the agent-block refresh). `testament cacheability --offline` lists the
causes, and `testament guide project` says what each means. The remedies are the patterns
P3, P4, P9, P10 and P11 of prawduct's `docs/test-determinism.md`.

## Goals

- **Measurable:** for each cause, testament's advice for the selection that holds its tests
  names the cause before the change and does not after it, cited by request id.
- **Tests never weaken.** A cause is cleared by passing the value in, by one owner the suite
  pins, or by one helper that isolates the child process. Never by dropping an assertion.
- **Production behaviour is unchanged.** The owner reads the same system clock and the same
  random source that the code read directly; only the suite replaces it.
- **Nothing is declared expected.** A cause that is the test's subject (docker in the image
  test, a wheel build, Playwright's own transport) is left and reported with its reason, for
  the owner to decide. `.testament.toml` gets no `[[uncacheable]]` entry from this plan.
  **Superseded by the owner's rulings of 2026-11-29** (`.prawduct/owner-rulings.md`, "testament's
  cache advice, four rulings" and "two more rulings"): those causes are declared expected, each
  with its reason beside it, in Chunk 07 and Chunk 08, and the plan's original goal held until
  the owner ruled.
- **Out of scope:** `testament upgrade`; the Hearsay files named in `partition`.

## Chunks

### Chunk 01: The agent block

- **Type:** code
- **What:** replace the testament block in AGENTS.md with what `testament guide agent-block`
  prints, keeping the repo's own additions around it.
- **Done when:** the next run no longer carries the `agent_block` advice.
- **Deliverables:** AGENTS.md

### Chunk 02: The curation suite's clock and identity owner

- **Type:** code
- **What:** one module, arrt/src/arrt/clock.py, owns the moment (`now`), the wall-clock
  seconds a file's age is measured against, and the random identity, staging name and secret.
  Each default that read `datetime.now`, `time.time`, `uuid.uuid4` or `secrets` directly
  calls it instead, so the suite pins one place. arrt/tests/conftest.py pins it for every
  test from `pinned_sources` in arrt/tests/fakes.py, with a clock that steps one microsecond
  a call and ids counted from a namespace of their own; arrt/tests/browser/conftest.py keeps
  the real clock for the Chromium suite, whose page ages what the server stamps by its own
  `Date.now()`. The sites, largest first:
  - `AcquisitionQueue` in arrt/src/arrt/library/acquisition/queue.py;
  - `ImageSourcePool` in arrt/src/arrt/library/discovery/pool.py;
  - `sweep_stale_in` in arrt/src/arrt/atomic.py;
  - `random_id` and `system_now` in arrt/src/arrt/persistence/migrations.py;
  - `WatchService` in arrt/src/arrt/library/services/watches.py and `SettingsService` in
    arrt/src/arrt/library/services/settings.py;
  - `observe` in arrt/src/arrt/observations.py;
  - `machine_now` and `new_id` in arrt/src/arrt/library/services/catalogue.py;
  - `FeedPublisher` in arrt/src/arrt/programming/feeds.py, and the walls, themes, scenes,
    clients, reports and access owners under arrt/src/arrt/programming/;
  - the kept answers in arrt/src/arrt/persistence/kept.py and the backup in
    arrt/src/arrt/persistence/backup.py;
  - the defaults in arrt/src/arrt/library/services/pictures.py, unattended.py, look.py,
    runner.py, spend_history.py, arrt/src/arrt/services/health.py, works_filter.py and
    arrt/src/arrt/ask/agent.py, and the manifest's stamp in arrt/src/arrt/programming/manifest/v2.py;
  - a wall that is not shuffled no longer makes a generator, in arrt/src/arrt/programming/schedule.py;
  - the served application's two reads inside uvicorn and the MCP session manager, answered
    in arrt/tests/serving.py;
  - every roster a test built was handed the owner's clock while the roster's default sat in
    arrt/src/arrt/library/sources/loading.py, which another branch was editing; Chunk 09 changed the
    two defaults and removed those arguments.
- **Deliverables:** arrt/src/arrt/clock.py, arrt/tests/conftest.py, arrt/tests/fakes.py,
  arrt/tests/serving.py, arrt/tests/browser/conftest.py, arrt/tests/unit/test_clock_owner.py,
  arrt/tests/unit/test_schedule.py
- **Done when:** the narrow selections that held each cause pass, and the advice for them
  no longer names it. Each test that read the real clock itself reads the owner instead,
  and the tests that moved a module's `datetime` move the owner through `the_moment_is`
  in arrt/tests/conftest.py, in arrt/tests/unit/test_major_2_feed.py,
  arrt/tests/unit/test_feed_publisher.py, arrt/tests/unit/test_observations.py and
  arrt/tests/unit/test_history.py.
- **Left, with the reason (the owner's call):** what the shuffle of a wall draws
  (`random.Random(seed)` in arrt/src/arrt/programming/schedule.py: a different generator
  would change the order every deployed wall plays in); the tile-fetch tests that start a
  stand-in child process (arrt/src/arrt/library/acquisition/dezoomify.py is their subject);
  the large-corpus builder `build_large_catalogue` in arrt/tests/conftest.py, whose seeded
  `random.Random` stream is the corpus the earlier measurements were taken against; the Hearsay
  code named in `partition`; arrt/src/arrt/library/sources/nga.py's clock default.

### Chunk 03: The governance suite's subprocesses

- **Type:** code
- **What:** the guards ask git once per process what this checkout tracks, through
  `tracked_files` in tests/repository.py, which the citation, deployment-value, file-organization
  and waiver guards read; a test's own git repository is read through `git_in` in the same file
  (P10). The entry-point tests in tests/test_check_drift_freshness.py and
  tests/test_judge_drift_probes.py call the script's `__main__` block or `main` in-process (P9)
  and one test of each keeps the real child process. The script .github/scripts/check_drift_freshness.py
  reads the clock only when `--now` did not say what it is.
- **Deliverables:** tests/repository.py, tests/preferences/test_citations_resolve.py,
  tests/preferences/test_deployment_values.py, tests/preferences/test_file_organization.py,
  tests/preferences/test_waivers.py, tests/test_check_drift_freshness.py,
  tests/test_judge_drift_probes.py, .github/scripts/check_drift_freshness.py
- **Left, with the reason (the owner's call):** the read of this checkout's own index
  (`tracked_files`), the type gate's mypy child, the pool-driver tests of
  .github/scripts/pool_or_fallback.py that start a stand-in client, and the guard that collects
  the suites through uv: each has the child process as its subject.

### Chunk 04: The contract suite's subprocesses

- **Type:** code
- **What:** the git children of contract/tests/test_freeze_release.py and the tool under it
  (contract/tools/freeze_release.py) start in an environment contract/tests/conftest.py isolates
  at import (P10), and two command-line tests call `main` in-process (P9); the real command line
  keeps one subprocess test. The wheel builds of contract/tests/test_package.py and
  contract/tests/test_typed.py are the subject of those tests and are left.
- **Deliverables:** contract/tests/isolated_git.py (the isolation was a process-wide `conftest.py` until the Critic's
  review of 2026-11-29; Chunk 09), contract/tests/test_freeze_release.py
- **Done when:** the advice for contract/tests/test_freeze_release.py names one cause, the test
  that proves the real command line.

### Chunk 05: Slow tests and batches

- **Type:** code
- **What:** whatever `report.slow_tests` and `report.slow_batches` name on the runs above. The
  ones met were not slow here: the same tests ran in about half a second on the other runners
  and eleven seconds on one, so the cause is that runner's, and nothing in a test is changed.
- **Done when:** each is reported with the figures that show whose it is.

### Chunk 06: The image and browser suites

- **Type:** code
- **What:** nothing was changed in the first round. The image suite's one cause is `_docker` in
  tests/the_image_test_stage.py, whose subject is building the image. The browser suite's causes
  are inside Playwright's transport and connection, driven by a real Chromium and a real server by
  design (`docs/testing.md` § The browser suite). Chunk 07 declares them.
- **Done when:** each is reported with its reason, for the owner to decline in
  .testament.toml or not.

### Chunk 07: The owner's four rulings of 2026-11-29

- **Type:** code
- **What:** built from `.prawduct/owner-rulings.md`, "2026-11-29: testament's cache advice, four rulings".
  1. **Shuffled walls.** The shuffle's random source is the owner's, in arrt/src/arrt/clock.py
     (`shuffler`): production keeps `random.Random(seed)`, so a deployed wall plays the order it
     plays today. The suite pins `pinned_shuffler` in arrt/tests/fakes.py, which orders by a hash and
     imports nothing from `random`, and arrt/tests/unit/test_schedule.py pins that order by name and
     keeps one test (`test_production_shuffles_a_wall_by_random_with_its_seed_as_it_always_has`) that
     the production order is still the seeded one. `build_large_catalogue` in arrt/tests/conftest.py was not routed in this chunk: its seeded `random.Random`
     stream is the corpus the earlier measurements were taken against, and a stream that is not Mersenne
     Twister's would change every title, artist and facet in it. Chunk 08 froze it as data instead.
  2. **The tile-fetch tests** in arrt/tests/unit/test_acquisition_service.py: the inventory below.
     The service's own seam is `fetch_tiles` (`TileFetcher`, in arrt/src/arrt/library/acquisition/dezoomify.py),
     which already existed, so no seam was added.
  3. **The guards' read of the checkout's git index** is declared in .testament.toml (site
     `tracked_files` in tests/repository.py). tests/test_repo_hygiene.py and tests/test_one_python.py
     now read the list through it, and the checkout's ignore rules are asked in two places declared
     beside it.
  4. **Causes whose subject is a process** are declared in .testament.toml, each with its reason:
     the list is in the change record, .prawduct/changes/test-advice.md. Not declared: the 3 uvicorn
     `on_tick` reads from a test that started its own server (arrt/tests/integration/test_edge_headers.py),
     which are fixed by `servers_ambient_reads` in arrt/tests/serving.py, and the browser suite's
     identities, secrets and shuffles, which are the suite's pinned ones with only the moment real
     (arrt/tests/browser/conftest.py).
- **Deliverables:** .testament.toml, arrt/tests/unit/test_acquisition_service.py,
  arrt/tests/unit/test_schedule.py, arrt/tests/fakes.py, arrt/tests/serving.py,
  arrt/tests/integration/test_edge_headers.py, arrt/tests/browser/conftest.py,
  tests/test_repo_hygiene.py, tests/test_one_python.py
- **Done when:** the advice for each narrowed selection names none of them, with request ids in the report.

#### The tile-fetch inventory: the 22 tests that started a stand-in child, and where each capability is held now

Capabilities belong either to the service alone (what it records, keeps, reclaims or refuses for
a fetch's ending) or to the wrapper and the child together (what the wrapper reads off the child's
exit, its output and the file it left, held in arrt/tests/unit/test_acquisition_dezoomify.py). A
service test now ends the fetch through the `fetch_tiles` seam with `_Tiles`; three tests keep the
real child.

| # | Old test | The one capability | Belongs to | Now |
|---|---|---|---|---|
| 1 | a complete tiled fetch records an ok status | a complete ending is held as acquired, source ok | service | `test_a_tile_fetch_is_recorded_as_it_ended_and_the_image_is_held[complete]` |
| 2 | a partial tiled fetch is recorded as partial and still held | a partial ending is held, source `partial_tiles` | service | same test, `[partial]` |
| 3 | a tile fetch onto a full disk pauses the queue | wrapper reads the disk-full lines off the child, the queue pauses and counts no failure | wrapper and service together | kept, real child: `TestTheRealChild::test_a_tile_fetch_onto_a_full_disk_pauses_the_queue_saying_the_disk_is_full` |
| 4 | a completed fetch reclaims its tile cache | a complete ending reclaims the cache | service | `test_the_tile_cache_is_reclaimed_after_a_complete_fetch_and_kept_after_a_partial_one[a complete fetch reclaims its tiles]` |
| 5 | a partial fetch keeps its tile cache | a partial ending keeps the cache | service | same test, `[a partial one keeps them so a retry is cheap]` |
| 6 | each source caches tiles under its own id | the cache passed to the fetcher is one per source | service | `test_each_source_caches_tiles_under_its_own_id` (asserts the path given to the fetcher) |
| 7 | a failed tiled retry keeps the held image and its row | a failed ending replaces nothing | service | `TestAFailedRetryCostsTheWorkNothing::test_a_failed_tiled_retry_keeps_the_held_image_and_its_row` |
| 8 | a failing promotion keeps the tiles a retry would use | unreadable bytes are a failure that keeps the cache | service | `TestAFailedRetryCostsTheWorkNothing::test_a_failing_promotion_keeps_the_tiles_a_retry_would_use` |
| 9 | a partial refetch does not replace a complete master | the guard refuses a gappy refetch of a complete master | service | `test_a_partial_refetch_does_not_replace_a_complete_master` (one scenario, assertions of 9 to 12) |
| 10 | the refused attempt is recorded on the source and not on the original | the refusal's effect on the two rows | service | same test |
| 11 | the refused bytes are discarded rather than left beside the original | the refused bytes are discarded | service | same test |
| 12 | the refused attempt keeps the tiles | the refusal keeps the cache | service | same test |
| 13 | a complete refetch does replace a held partial | the guard does not freeze a work at a partial | service | `test_what_a_refetch_does_to_the_image_a_work_holds[a complete replaces a partial]` |
| 14 | a partial replaces a held partial | a partial may replace a partial | service | same test, `[a partial replaces a partial]` |
| 15 | a first partial acquisition is still held | a partial with nothing held is kept | service | same test, `[a first partial is held]` |
| 16 | a complete refetch from a smaller scan is allowed | pixel count is not compared | service | same test, `[a smaller complete is allowed]` |
| 17 | a partial does not replace an original of unrecorded completeness | rows without `fetch_status` get the protective reading | service | kept as its own test, on the seam |
| 18 | a partial is promoted when the held row names a file that is gone | a row outliving its file protects nothing | service | kept as its own test, on the seam |
| 19 | the fetcher is given the resolved url, not the recorded one | the resolved URL is what is fetched | service | `test_the_fetcher_is_given_the_resolved_url_journalled_with_both_and_the_recorded_one_is_left_alone` |
| 20 | the resolution is journalled with both urls | the journal names both URLs | service | same test |
| 21 | a provider that needed no resolution is not journalled as resolved | pass-through is not journalled | service | `test_a_provider_that_needed_no_resolution_is_not_journalled_as_resolved` |
| 22 | the recorded url is left alone for provenance | the source's URL is not rewritten | service | same test as 19 |

Not among the 22 and rewritten onto the seam for the same reason: the three resolution tests that
asserted the stand-in was never run (a plugin not loaded, a plugin that cannot be asked, a resolved
URL refused) now assert the fetcher was never called. The wrapper's own capabilities (a complete,
partial or failed ending read off a child, the full-disk lines, the cache directory made before
the child starts, the URL fenced from the options) are held in
arrt/tests/unit/test_acquisition_dezoomify.py and were not touched. **New and kept with a real
child:** `TestTheRealChild::test_what_the_child_ended_with_is_what_the_service_records`, a complete
and a partial ending reaching the record, which checks what only the two together show: that the
wrapper's reading of a child is what the service records.

### Chunk 08: The owner's two further rulings of 2026-11-29

- **Type:** code
- **What:** built from `.prawduct/owner-rulings.md`, "2026-11-29: testament's cache advice, two more rulings".
  1. **The large corpus is frozen as data.** The generator and the tables moved out of arrt/tests/conftest.py
     into arrt/tests/large_corpus.py, which also reads and writes the files; the corpus is the five files in
     arrt/tests/fixtures/large_corpus/ (the default seed at 4,000, 2,000, 300, 200 and 24 works, 295 KB, one artist or
     work to a line, each holding the tables its numbers index so a later edit to a table shows as a file that no
     longer matches its seed). `build_large_catalogue` in arrt/tests/conftest.py reads a file and draws nothing;
     a size with no file is refused with the command that writes it. arrt/tools/search_latency.py, which asks for
     any size, says to write the file first. Before the switch the old generator's database output (artists,
     works, facets, field by field, four sizes) was compared with the new reader's: identical. Tests added in
     arrt/tests/integration/test_large_corpus.py (`TestTheFrozenFiles`) hold each file to what its seed generates
     and the seed to mattering; they draw from `random`, so `arrt/tests/large_corpus.py:generate` is declared in
     .testament.toml with that reason.
  2. **The property tests are declared expected.** Declared by marker, not by site: hypothesis reaches a
     different function of its own on each run (the sites went from three to seven and kept moving), so a
     declaration by `.venv` path never settles and breaks on a Python bump or a hypothesis release. The
     fourteen `@given` tests of arrt/tests/unit/test_schedule.py carry `property_test`, an `uncacheable` mark whose
     reason is that hypothesis reads the clock and draws itself and its search is the point. The search is
     unchanged: no profile is derandomized.
- **Deliverables:** arrt/tests/large_corpus.py, arrt/tests/fixtures/large_corpus/20260812-4000.jsonl,
  arrt/tests/conftest.py, arrt/tests/integration/test_large_corpus.py, arrt/tests/unit/test_schedule.py,
  arrt/tools/search_latency.py, .testament.toml
- **Done when:** the advice for the integration and browser selections that read the corpus, and for the
  schedule's tests, names neither cause, with request ids in the report.

### Chunk 09: The Critic's findings of 2026-11-29 (review rev-20261129T185650Z)

- **Type:** code
- **What:** one blocking finding, ten warnings and ten native-review items.
  1. **The root conftest's own import.** `from arrt import clock as ambient` moved inside the fixtures that use it
     in arrt/tests/conftest.py (not waived: it can move, and the conftest's other module-level `arrt` imports
     predate this branch and type the fixtures that build the services).
  2. **The direct-read guard reads syntax.** `arrt/tests/unit/test_clock_owner.py` walks each module's tree for the
     name of any read of the machine, called or not (a default, a `default_factory`, an imported name, `secrets`,
     the module-level `random` functions), with one seeded case per spelling and near misses it must leave alone.
     It found arrt/src/arrt/library/sources/nga.py's `clock=time.time`. That one stays: a built-in plugin may import
     nothing from arrt but the interface (`test_the_built_in_plugins_import_nothing_from_arrt_but_the_interface`,
     which failed on a first attempt to take the owner), so the exemption list holds the owner and nga.py, each
     with its reason, and a test fails when an exempted module stops reading the machine.
  3. **The roster's defaults.** The two `now` defaults in arrt/src/arrt/library/sources/loading.py take
     `ambient.now` (the owner lifted the restriction on those two lines), and 120 `now=ambient.now` arguments
     went from the tests, fakes.py, conftest.py and arrt/src/arrt/library/sources/testing.py. Call sites of
     `SourceRoster.of`, `SourceRoster.empty` and `load_sources` counted before and after, 140 and 140; 16 keep
     a clock of their own (a `MOMENT` the test chose, to pin what the plugin tally stamps).
  4. **The Player's bearer secret.** arrt/tests/unit/test_clients.py pins a distinctive secret and asserts it is what
     is issued, hashed and rotated; the production secret (43 url-safe characters from 32 random bytes, never
     repeating), identity (a random UUID) and staging name (32 hex digits) are asked of the machine's own
     sources in tests marked uncacheable for that reason, in that file and arrt/tests/unit/test_clock_owner.py.
  5. **The frozen corpus's tables.** `test_a_frozen_file_is_what_its_seed_generates` in
     arrt/tests/integration/test_large_corpus.py also holds each file's tables line and header to the module's.
  6. **The id namespace.** A fixture wider than one test counts its identities' first eight characters in the
     upper half of their range (arrt/tests/fakes.py), so two owners cannot make equal selection names; the browser
     suite's session fixture takes that owner (arrt/tests/browser/conftest.py).
  7. **`the_moment_is`** builds from what answers now, so an earlier `the_sources_are` holds.
  8. **The contract suite's git isolation** is scoped to a block (contract/tests/isolated_git.py) used for the
     repositories the freeze tests make and nothing else.
  9. **The Playwright declarations.** Testament names a site by its exact path and function, with no wildcard and no
     package form; tests/test_one_python.py holds every `python3.N` in .testament.toml to `.python-version`.
  10. **Found by the same grep:** `gzip.GzipFile` stamps its header from `time.time()`, which two NGA tests read; the
     data file is written with `mtime=0` (arrt/src/arrt/library/sources/nga.py, one argument; its test is in
     arrt/tests/unit/test_nga_source.py). No other writer of gzip, zip or tar is in arrt/src.
  11. **Two tools.** arrt/tools/search_latency.py refuses before it makes a scratch directory, and
     arrt/tools/ux_walk.py reads the suite's seed from arrt/tests/large_corpus.py.
- **Done when:** each item has a commit and a failing run against its re-break, in the report.
