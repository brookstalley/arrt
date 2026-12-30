---
schema: 1
type: chore
scope: post-v0-14-0
date: 2026-12-29
title: The catalogue snapshot of v0.14.0 holds what that release was the first to record
closes: []
---

The dump kept for v0.14.0 was made over the seed every release shares, which held none of its new state, so a later
migration could have lost an arranged theme or a replaced picture with every test green. The seed now adds them for a
release that has the columns: a theme that keeps itself in order by school and holds the collection, the group Ask placed
a work in, a work taken out by hand, the picture held before a bigger one, and a bigger scan still to be fetched. The
chain test reads each back, and reads that nothing is made up for a release before it. No other release's dump changed.

A browser test of Discover noted a picture's doors while the ones gone through were still up, and failed once on a busy
runner. `walk_to` now waits for the next picture's doors. Checked by holding back the answer they wait for by 150, 300 and
600 ms: the test failed each time as the runner had, and passes each time with the wait.

## Consumer note

none: tests and the tool that makes their fixtures.
