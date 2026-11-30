---
artifact: build-plan
version: 1
scope: catalogue-open-one-transaction
branch: perf/catalogue-open-one-transaction
base: develop
working-branches: []
partition: serial, by the coordinator. One statement and its tests, smaller than a brief would cost.
depends_on:
  - artifact: architecture
last_validated: null
---

# Build Plan: the catalogue's schema is written in one transaction

## What this plan is

The owner, 2026-11-30 (`.prawduct/owner-rulings.md`): "Yes" to wrapping the catalogue's schema in one transaction.
`SqliteDurableStore.__init__` runs the schema through `executescript`, and in SQLite each statement outside a
transaction commits, and syncs, by itself. A new catalogue's schema is 78 `CREATE` statements, so each new file waits
for 78 syncs. Over 2026-11-23 to -30 the fixture that opens one (`catalogue_file`) was 166,064 of the curation suite's
262,534 s of test time (63%) and 33,939 of the browser suite's 157,313 s (22%), measured with `testament time`.

## Goals

- **Response taken:** proceed, citing the ruling.
- **Measurable:** the mean of `catalogue_file`'s setup on the pool falls, read with `testament time --by fixture` on runs
  of this branch against the same suites' runs before it. Here, in a scratch script, an open went from 40.8 to 7.4 ms.
- **The shape of the file does not change:** the same schema objects, and every release's catalogue still migrates.
- **Better than before on a failure, never worse:** a schema that fails part way now leaves nothing of itself, where
  it left the statements before the failure. A failed open is still raised.
- `[DECISION: BEGIN IMMEDIATE, not a deferred BEGIN | a deferred one takes the write lock at the first CREATE the file
  lacks, after the reads of the ones it has, and SQLite refuses that upgrade at once when another writer holds it,
  without the five seconds' wait an immediate one gets. Every catalogue open writes anyway (begin_the_open) | coordinator's call]`
- **Out of scope:** the schema scripts of the Heresay queue and the kept answers, which run `executescript` too and are
  opened far less often (`arrt/src/arrt/persistence/heresay_outbox.py`, `arrt/src/arrt/persistence/kept.py`).

## Chunks

### Chunk 01: one transaction

- **Type:** cumulative-final
- **What:** the schema script runs inside one `BEGIN IMMEDIATE`, committed when it ends and rolled back when it fails.
- **Deliverables:** arrt/src/arrt/persistence/durable.py, arrt/tests/unit/test_durable.py
- **Done when:** the new tests fail on the code before and pass after, the whole suite passes on the pool, and the setup
  time before and after is measured there.
- **Measured 2026-11-30, one full pool run each side, nothing served from the cache:** the curation suite's test time
  fell from 3,448 s (run cf3949d5, 8,424 tests) to 1,505 s (run 9a3331d2, 8,425), and the browser suite's from 3,594 s
  (dd4a42af) to 2,807 s (9bba2ed3), both 1,730 tests. Wall clock is not claimed: it swings with the pool's load (curation
  73 to 320 s over the runs before), and the browser suite's was 185 s before and 203 s after. The other two suites
  do not open a catalogue and did not move.
