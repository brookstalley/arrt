---
schema: 1
type: chore
scope: heresay-client-0-13
date: 2026-12-28
title: Arrt moves to Heresay client 0.13.0, and AGENTS.md carries testament's current instructions
closes: []
---
The pin moves from `heresay-client` 0.12.0 (`dbac254c`) to 0.13.0 (`29d01a59`, tag `v0.13.0`), under the owner's ruling
of 2026-11-29 that Arrt follows Heresay's current client. Both state contract 1.9. Outside the client's own durable
queue and sender, which Arrt does not use, the two releases' source differs by one docstring (compared file by file),
so nothing Arrt sends changes.

- **Half of what Arrt asked for is in it.** The client's queue now keeps its tells while Heresay refuses the product as
  a whole (brookstalley/hearsay#628). Taking in tells already sent (#627) is still open, so Arrt keeps its own queue:
  `architecture.md` § Communication & Boundaries.
- **`AGENTS.md` holds testament's agent block v13**, from v11: a slow runner's longer silence bound, and what a run says
  when its connection to the coordinator dropped (`report.interruptions`).

## Consumer note

none: Arrt Player does not call Heresay, and no route, contract, setting or catalogue column changes.
