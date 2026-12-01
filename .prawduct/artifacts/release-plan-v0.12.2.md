# Release Plan — v0.12.2, Whole-Develop Promotion

**Version:** v0.12.2, a **patch**. Asked for by the owner on 2026-12-01 ("please PR merge and release"); patch is my
call, because nothing shipped changes but a dependency: Arrt moves to Heresay client 0.9.0. The plugin interface,
the contract package (1.3.0, `contract-v1.3.0`), MCP, the API and the Player contract are unchanged.

## Release classification

Every release-pending scope ships. `check-releasability --release v0.12.2`, run before tagging, lists them.

**No open issue blocks the release.** brookstalley/arrt has no open issue labelled blocker.

| Scope | Disposition | Blocker |
|---|---|---|
| container-name-in-ports-test | ships | |
| heresay-client-0.9.0 | ships | |

**Nothing is withheld**, so this is a standard whole-develop promotion. Neither scope has a build plan:
`container-name-in-ports-test` is one test argument, and `heresay-client-0.9.0` is a pin and its test double.

**Boundary coverage:** `check-boundary-coverage` finds 3 of 3 judgeable commits since v0.12.1 covered by their PRs.

## Release prep

- The 2 change fragments are cut into their months' archives (`2026-11.md`, `2026-12.md`) with `release=v0.12.2`.
- The root and `arrt` `pyproject.toml` files and their lockfiles go from 0.12.1 to 0.12.2.
- `arrt/tools/old_catalogue.py` gains v0.12.2 in `RELEASES` and is run from `HEAD`, so `releases.json` gives it its
  row. The catalogue's shape is unchanged since v0.12.0.

## Before deploying

The NAS runs v0.12.1 (`arrt-sources:4eb2cc45-3b172ae`), so only this release's change applies:

1. **Heresay must serve contract 1.9 or later.** Client 0.9.0 refuses a service below 1.9 at start-up, and the sender
   then sends nothing and keeps its queue waiting. Production Heresay v0.20.0 serves 1.11 (its session, 2026-12-01).
   Arrt has no `HERESAY_*` configuration on the NAS yet, so nothing is sent either way until the owner sets it.
2. **Build on the plugins the NAS runs** (`arrt-sources` `3b172ae`, or a later commit of its `main`), not older ones.

## Rollback

**The image v0.12.1 runs today is the way back** (`arrt-sources:4eb2cc45-3b172ae`). Nothing in the catalogue changes
shape between v0.12.1 and v0.12.2, so the copy the runbook takes is not needed for it. If Heresay is ever rolled back
below contract 1.9, Arrt goes back to client 0.8.0 first (the `heresay-client-0.9.0` change record).

## Evidence

- Suites, recorded at the release tree through testament (`test-evidence`).
- CI on the pull request into `main`, including `image.yml`'s image build and real-Player test.

## Deploy

This merge deploys nothing by itself. A NAS deploy is the owner's to ask for, by the homelab runbook.
