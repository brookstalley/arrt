---
artifact: build-plan
version: 1
scope: cache-advice-2
branch: perf/cache-advice-2
base: develop
working-branches: []
partition: serial, by the coordinator. The fixes are a line or two each in test files that share one pattern, smaller than a brief would cost.
depends_on:
  - artifact: architecture
last_validated: null
---

# Build Plan: the causes testament's two cache advisories name

## What this plan is

The owner, 2026-11-30 (`.prawduct/owner-rulings.md`): "let's get all of the advisories, and dig deeper into browser to
actually free more tests". The advisories name 20 causes in the curation suite (88 tests) and 6 in the browser suite
(24 tests), all from the last full run of the tree `3627ba44`, which is `develop`'s.

## Goals

- **Response taken:** proceed, citing the ruling above and the 2026-11-29 rulings on testament's cache advice.
- **Measurable:** after the change, a full curation run's and a full browser run's `testament cacheability --offline`
  name none of these causes, and the curation suite's cacheable count rises by the tests fixed, not declared.
- **Tests never weaken.** No assertion is dropped. A cause is cleared by the owner the suite pins, or declared with its
  reason because it is the test's subject.
- **Production is unchanged.** Only tests, `.testament.toml` and docs change.
- **What was measured, 2026-11-30 (run 2c8c0fad, 1730 tests):** 1719 browser tests receive the `playwright` fixture,
  whose driver process testament counts and cannot vouch for; 6 of the other 11 are served already. So fixing the six
  langgraph causes takes 24 browser tests off the uncacheable list and makes none of them cacheable (they become
  declared), while the same fix makes 54 curation tests cacheable. Freeing the browser suite waits on testament
  (asked 2026-11-30); it is not this plan's to promise.
- `[DECISION: two declarations are the coordinator's inference, not a ruling: the test whose subject is a connection a
  real port refuses (test_openrouter_client.py), and the probe of reads of the machine's own clock
  (test_shared_fixture_clock.py) | their subject is the read itself | for the owner to overrule at the boundary]`
  **Ruled 2026-11-30:** shown both and recommended to keep them, the owner: "Yes, agreed" (`.prawduct/owner-rulings.md`,
  "two cache declarations stand", recorded on `perf/catalogue-open-one-transaction`).
- **Out of scope, recorded:** every new catalogue is opened with each of its `CREATE` statements committed by itself
  (`arrt/src/arrt/persistence/durable.py`, `SqliteDurableStore.__init__`), which is 63% of the curation suite's test
  time and 22% of the browser suite's over 2026-11-23 to -30. It is a change to production's open, so it is the owner's
  to order. Ordered 2026-11-30 and built on `perf/catalogue-open-one-transaction`.

## Chunks

### Chunk 01: langgraph's own reads answer from the owner

- **Type:** code
- **What:** `arrt/tests/ambient_langgraph.py` answers the reads langgraph makes of the clock and of randomness from
  `arrt.clock`, as `servers_ambient_reads` does for uvicorn, and the root conftest applies it to every test. Guard
  tests ask langgraph itself (a run's own stamps, its ids and messages), so a release that moves one of the reads fails.
- **Deliverables:** arrt/tests/ambient_langgraph.py, arrt/tests/conftest.py, arrt/tests/unit/test_clock_owner.py
- **Done when:** the ask tests' results name no langgraph cause on the pool.

### Chunk 02: the curation suite's other causes

- **Type:** cumulative-final
- **What:** tests that stamp a report read the owner (`ambient.now`), the axe test's failing download is a stub, and
  what is the test's subject is declared in `.testament.toml` or by the `uncacheable` marker, each with its reason.
- **Deliverables:** .testament.toml, docs/testing.md, the test files testament named
- **Done when:** a full curation run names none of the 20 causes, and the whole suite passes on the pool.
- **Run 2026-11-30 on tree `c25681e9`:** governance, curation, contract and browser pass on the pool; browser names no
  cause (6 cacheable, 1724 declared), curation's cacheable count rose from 8158 to 8227 and one further cause was left,
  the launcher test of `test_ux_walk_synthetic.py`, whose subject is a process; it is declared by the 2026-11-29 ruling.
