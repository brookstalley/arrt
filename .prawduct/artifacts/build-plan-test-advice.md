---
artifact: build-plan
version: 1
scope: test-advice
branch: worktree-agent-aa508ca0863640b68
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
  - every roster a test builds is handed the owner's clock, since the roster's default sits in
    arrt/src/arrt/library/sources/loading.py, which another branch is editing.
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
- **Deliverables:** contract/tests/conftest.py, contract/tests/test_freeze_release.py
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
- **What:** nothing is changed. The image suite's one cause is `_docker` in
  tests/the_image_test_stage.py, whose subject is building the image. The browser suite's causes
  are inside Playwright's transport and connection and uvicorn's loop, driven by a real Chromium
  and a real server by design (`docs/testing.md` § The browser suite).
- **Done when:** each is reported with its reason, for the owner to decline in
  .testament.toml or not.
