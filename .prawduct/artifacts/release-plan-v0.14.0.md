# Release Plan — v0.14.0, Whole-Develop Promotion

**Version:** v0.14.0, a **minor**. Asked for by the owner on 2026-12-29 (`owner-rulings.md`, same date), with its deploy.
It is a minor because Ask answers four kinds of question it could not, a theme can keep itself in order, a held work can
have a bigger scan looked for and taken, and the MCP surface gains a tool. The contract with Arrt Player does not change:
`arrt-contract` stays at 1.4.0. `develop` was at `971f0fec` (the merge of #488) when this was cut.

## Release classification

Every release-pending scope ships. `check-releasability --release v0.14.0`, run before tagging, lists them.

**No open issue blocks the release.** brookstalley/arrt has no open issue labelled blocker.

| Scope | Disposition | Blocker |
|---|---|---|
| ask-arranges-and-improves | ships | |
| confirmed-by-citations | ships | |
| heresay-client-0-13 | ships | |

**Nothing is withheld**, so this is a standard whole-develop promotion. The first two scopes have a build plan each, with
every chunk done. `heresay-client-0-13` moved one pinned dependency and had none.

**Boundary coverage:** `check-boundary-coverage` finds 4 of 4 judgeable commits since v0.13.0 covered by their PRs.

## Release prep

- The 3 change fragments are cut into `.prawduct/change-log-archive/2026-12.md` with `release=v0.14.0`.
- The root and `arrt` `pyproject.toml` files and their lockfiles go from 0.13.0 to 0.14.0.
- `arrt/tools/old_catalogue.py` gains v0.14.0 in `RELEASES` and is run from `HEAD`. The catalogue's shape changed, so
  the release has a dump of its own, `arrt/tests/fixtures/catalogues/v0.14.0.sql`.
- The two plans are archived.

## Before deploying

The NAS runs v0.13.0, deployed on 2026-12-28, so only this release's changes apply. **No setting is required.**

1. **A deployment that sets `ASK_STEP_LIMIT` keeps its own.** The default goes from 8 to 12, because "like Warhol, but
   modern" was measured at 7. One set at 8 or below may stop a reply early, and says so when it does.
2. **The first start adds two tables** (`replaced_originals`, `theme_removals`) and columns to `themes`,
   `theme_memberships` and `acquisition_queue`. The shape generation stays at 1, so no pre-migration copy is taken. No rule
   for masters or palettes changed, so no work is prepared again for this release.
3. **Private source plugins load unchanged**, and the plugin interface does not move. arrt-sources pins Arrt's commit, so
   its pin moves to this release first: the homelab runbook's step 3a.
4. **Disk:** a work whose picture is replaced keeps the one before it, one file a work.

No Player moves for this deploy, and Heresay's contract stays at 1.9.

## Rollback

**v0.13.0's image alone is the way back.** Measured by hand on 2026-12-29, over a copy of
`arrt/tests/fixtures/catalogues/v0.14.0.sql` with every new column filled and a row in each new table: v0.13.0's own code
opened it, then rewrote each theme, each theme's works and each queued fetch in it (12 rows), and every new value was still
there. SQLite's integrity and foreign-key checks passed after it.

What v0.13.0 does not do is honour them, and two of those can cost a picture. Both are read from its code, not measured:

- **A bigger scan taken and not yet fetched is fetched with no check that it is whole and bigger**, and v0.13.0 keeps no
  earlier picture. Let Activity finish, or give up, before going back.
- **A work whose picture was replaced, fetched again under v0.13.0, may lose the earlier one kept for it**: v0.13.0 writes
  to the file name the earlier picture has, and the row that describes it stays. After such a fetch, do not use *go back*
  on that work.

A theme that keeps itself in order stands as last written, and a new work does not join one that holds the collection,
until v0.14.0 runs again.

## Evidence

- Suites, recorded at the release tree through testament (`test-evidence`).
- Critic review of the release, and CI on the pull request into `main`, including
  `image.yml`'s image build and real-Player test.

## Deploy

This merge deploys nothing by itself. The owner's go of 2026-12-29 was for the release and the deploy together. The NAS
moves to `main` by the homelab runbook, whose *Last executed* line says when it did.
