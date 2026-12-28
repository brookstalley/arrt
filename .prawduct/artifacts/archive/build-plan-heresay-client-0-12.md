---
artifact: build-plan
version: 1
scope: heresay-client-0-12
branch: feature/heresay-client-0.12
base: develop
working-branches: []
partition: serial, by one delegate in an isolated worktree. One pin and the one module that calls it; the coordinator runs the whole suites and the review.
depends_on:
  - artifact: architecture
last_validated: null
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: Heresay's client 0.12.0, and what a `Retry-After` does to the sender

## What this plan is

Heresay published `heresay-client` 0.12.0 on 2026-12-24 and asked its consumers to read it. The owner asked for the
request to be addressed. Arrt follows Heresay's current client (`.prawduct/owner-rulings.md`, 2026-11-29), so the move
needs no ruling of its own. The release adds a durable queue a product may adopt in place of its own, and bounds
`Retry-After` at a day.

## Goals

- **Response taken:** proceed, citing the ruling and the request.
- **The pin is 0.12.0**, by commit, and nothing else in the lock moves. The requests Arrt makes are the same bytes.
- **A server that asks Arrt to wait is waited for where a person can see it.** Status says the sender is waiting, why,
  and when it tries again, and the task board says the pass ended. This is what `operational-spec.md` § Telling Heresay
  already promised.
- **The queue question is answered on what Arrt relies on**, and recorded with its reasons.
- `[DECISION: Arrt's own queue and sender stay in this release, and Heresay's replace them in a piece of work of their
  own | the owner asked on 2026-12-24 whether there is a good reason for two queues when both products are theirs. There
  is none that lasts: what theirs lacks can be added there. What it needs first is in architecture.md § Communication &
  Boundaries]`
- `[DECISION: the client is given no retries of its own (RetryPolicy(waits=())), and the sender makes every wait | the
  client sleeps out a Retry-After inside the call, up to three times, where neither Status nor the board can see it.
  Keeping its short retries would keep that, since the policy has no bound on the wait. The cost is that a passing 503
  ends the pass and waits five seconds where the client waited a fifth of one | builder's call]`
- **Out of scope:** the other calls 0.10.0 to 0.12.0 add (a run, parts, a formal reading, an ask), none of which Arrt
  makes.

## Chunks

### Chunk 01: the pin

- **Type:** chore
- **What:** `heresay-client` 0.9.0 to 0.12.0 in the manifest and the lock.
- **Foreign API:** heresay-client 0.12.0. Every call Arrt makes was run on 0.9.0 and on 0.12.0 in two clean
  interpreters, against a mock transport, on 2026-12-24: the requests are byte for byte the same.
- **Deliverables:** arrt/pyproject.toml, arrt/uv.lock
- **Done when:** the Heresay tests, the type check and the manifest guards pass on the new pin.

### Chunk 02: the sender makes every wait

- **Type:** cumulative-final
- **What:** the client is built with no retries of its own; a wait Heresay asks for, at most a day, is the sender's own
  wait when it is longer than the one the sender would make.
- **Deliverables:** arrt/src/arrt/library/heresay/sender.py, arrt/src/arrt/__main__.py, arrt/tests/heresay_service.py,
  arrt/tests/unit/test_heresay_sender.py, arrt/tests/unit/test_task_board.py, .prawduct/artifacts/architecture.md,
  .prawduct/artifacts/operational-spec.md, .prawduct/artifacts/observability-strategy.md,
  .prawduct/changes/heresay-client-0-12.md
- **Done when:** the tests of a wait Heresay asks for (within a day, past a day, at the handshake, and through the
  deployment's own wiring) fail on the code before and pass after.
