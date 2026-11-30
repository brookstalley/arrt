# Release Plan — v0.12.1, Whole-Develop Promotion

**Version:** v0.12.1, a **patch**, by the owner's rulings of 2026-11-30 (`owner-rulings.md`: "Wait for the fix", then
"Yes to all"). It exists to fix the Art Institute's full-size images, which the museum's image host refuses to the
releases before it under the default settings (since when is not known). v0.12.0 was never deployed to the NAS, so this deploy carries both. The plugin interface gains an
additive minor (1.8); the contract package, MCP, the API and the Player contract are unchanged.

## Release classification

Every release-pending scope ships. `check-releasability --release v0.12.1`, run before tagging, listed 4 scopes.

**No open issue blocks the release.** brookstalley/arrt has no open issue labelled blocker.

| Scope | Disposition | Blocker |
|---|---|---|
| artic-jpeg-tiles | ships | |
| artic-probe-row | ships | |
| cache-advice-2 | ships | |
| catalogue-open-one-transaction | ships | |

**Nothing is withheld**, so this is a standard whole-develop promotion. `artic-probe-row` has no build plan: it is one
known-blocked row, a probe and a correction of two records.

**Boundary coverage:** `check-boundary-coverage` finds 5 of 5 branches merged since v0.12.0 covered.

## Release prep

- The 4 change fragments are cut into `.prawduct/change-log-archive/2026-11.md` with `release=v0.12.1`.
- The root and `arrt` `pyproject.toml` files and their lockfiles go from 0.12.0 to 0.12.1. The contract package is still
  1.3.0, released as `contract-v1.3.0`.
- `arrt/tools/old_catalogue.py` gains v0.12.1 in `RELEASES` and is run from `HEAD`, so `releases.json` gives it its row.
- The live JPEG probe's control asks with and without the identification header.
- `ux_walk.boot_synthetic` tries another port when it loses one, as the system tests' server does. Its race made this
  release's image test stage red once. The real-Player test had the same race twice, and both are closed: Docker chooses
  the built image's port, and a Player that lost its settings page's port is started again.
- `plan-backfill` refused eleven plans, which stay live: the eight `release-plan-v0.12.0.md` names, and this release's
  `cache-advice-2` and `catalogue-open-one-transaction` (the reviews named no chunk) and `artic-jpeg-tiles` (they named
  Chunk 01 alone). Chunk state is
  derived from review facts and never hand-edited.

## Before deploying

Read **`release-plan-v0.12.0.md` § Before deploying** first, every item: the NAS runs v0.11.0, so all six apply. Private source plugins written for an interface up to 1.7 load unchanged on this release. Then:

1. **`ARTIC_USER_AGENT` must be set on the NAS**, naming the deployment and a contact address. It now goes with every
   Art Institute tile, and without it an Art Institute Get is refused by name, as before. The museum's image host refuses
   the default `ACQUISITION_USER_AGENT` unless that header comes with it, so no other setting needs to change.
2. **The contact address follows a redirect**, if the museum's image host ever answers one (accepted by the owner,
   `security-model.md`).
3. **A failed Art Institute Get is fetched by retrying it.** Whether the NAS has any is not known.
4. **Nothing in the catalogue changes shape** between v0.12.0 and v0.12.1. The columns and tables an older file lacks are
   added in one transaction; the migrations' own steps commit by themselves, as before.

## Rollback

**The image already built for v0.11.0 is the way back**, the one the NAS ran before, with the plugin commit it was built
from (the runbook's step 1 writes it down). Don't rebuild it from today's plugins: v0.11.0 provides interface 1.4, and a
plugin that passes `deadlines`, `api_minor` or `tells` fails at import there and its museum is left out.

The catalogue copy the runbook takes is not needed for it. `deploy/README.md` § Which rollbacks need it says the copy is
what makes the way back to v0.11.0 safe, after a migration; between v0.11.0 and v0.12.1 none drops anything and no shape
generation rises (`release-plan-v0.12.0.md` § Rollback).

**Art Institute full-size Gets fail again after a rollback**, under the default settings, and need retrying once this
release is back. That is expected, and not a second fault.

## Evidence

- Suites, recorded at the release tree through testament (`test-evidence`).
- Critic review of the release, and CI on the pull request into `main`, including `image.yml`'s image build and
  real-Player test.

## Deploy

This merge deploys nothing by itself. The owner asked for the NAS deploy after it (2026-11-30, "Yes to all"), by the
homelab runbook (`deploying-a-new-arrt-release.md`), once `ARTIC_USER_AGENT` is confirmed there.
