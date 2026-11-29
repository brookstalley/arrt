---
artifact: build-plan
version: 1
scope: test-advice
branch: worktree-agent-aa508ca0863640b68
base: develop
working-branches: []
partition: one delegate (an isolated worktree) builds every chunk, since they touch disjoint trees. The coordinator integrates, runs the heavy suites and the Critic. A second branch, feat/hearsay-tell, owns arrt/src/arrt/library/heresay/, arrt/src/arrt/persistence/heresay_outbox.py, arrt/src/arrt/library/sources/loading.py and the Hearsay tests, so this plan leaves them alone; their causes are reported, not fixed.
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
  seconds a file's age is measured against, and the random identity. Each default that read
  `datetime.now`, `time.time` or `uuid.uuid4` directly calls it instead, so the suite pins one
  place. arrt/tests/conftest.py pins it for every test, with a clock that steps one
  microsecond a call and ids counted from a namespace of their own. The sites, largest
  first:
  - `AcquisitionQueue` in arrt/src/arrt/library/acquisition/queue.py;
  - `ImageSourcePool` in arrt/src/arrt/library/discovery/pool.py;
  - `sweep_stale_in` in arrt/src/arrt/atomic.py;
  - `random_id` and `system_now` in arrt/src/arrt/persistence/migrations.py;
  - `WatchService` in arrt/src/arrt/library/services/watches.py and `SettingsService` in
    arrt/src/arrt/library/services/settings.py;
  - `observe` in arrt/src/arrt/observations.py;
  - `machine_now` and `new_id` in arrt/src/arrt/library/services/catalogue.py;
  - `FeedPublisher` in arrt/src/arrt/programming/feeds.py, and the walls, themes, scenes,
    clients and access owners under arrt/src/arrt/programming/;
  - the kept answers in arrt/src/arrt/persistence/kept.py and the backup in
    arrt/src/arrt/persistence/backup.py;
  - the lambdas in arrt/src/arrt/library/services/pictures.py, unattended.py, look.py,
    arrt/src/arrt/services/health.py and arrt/src/arrt/services/works_filter.py.
- **Deliverables:** arrt/src/arrt/clock.py, arrt/tests/conftest.py,
  arrt/tests/unit/test_clock_owner.py
- **Done when:** the narrow selections that held each cause pass, and the advice for them
  no longer names it. Each test that read the real clock itself reads the owner instead,
  and the tests that fail under the pin are fixed by passing their own moment, never by
  loosening what they assert.

### Chunk 03: The governance suite's subprocesses

- **Type:** code
- **What:** the git children of tests/repository.py, tests/preferences/test_citations_resolve.py,
  tests/preferences/test_deployment_values.py, tests/preferences/test_file_organization.py and
  tests/preferences/test_waivers.py start through one isolating helper (P10) in
  tests/repository.py. The entry-point tests in tests/test_check_drift_freshness.py,
  tests/test_judge_drift_probes.py and tests/test_ci_fallback.py call the entry point in-process
  where the product exposes one (P9) and keep one subprocess test that proves the real command.
- **Deliverables:** tests/repository.py, tests/preferences/test_citations_resolve.py,
  tests/preferences/test_deployment_values.py, tests/preferences/test_file_organization.py,
  tests/preferences/test_waivers.py
- **Done when:** the governance advice for these files names the git causes no more, and every
  check still reads the same files.

### Chunk 04: The contract suite's subprocesses

- **Type:** code
- **What:** the git children of contract/tests/test_freeze_release.py and
  contract/tools/freeze_release.py through the same isolation (P10); the wheel build of
  contract/tests/test_package.py and contract/tests/test_typed.py is the subject of those
  tests and is left and reported.
- **Deliverables:** contract/tests/test_freeze_release.py
- **Done when:** the advice for that file names the git cause no more.

### Chunk 05: Slow tests and batches

- **Type:** code
- **What:** whatever `report.slow_tests` and `report.slow_batches` name on the runs above,
  made cheaper or given finer group keys, in .testament.toml, with no assertion dropped.
- **Done when:** the figure is lower, or the cause is reported with why it stays.
