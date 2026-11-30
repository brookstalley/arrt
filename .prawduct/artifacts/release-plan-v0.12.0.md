# Release Plan — v0.12.0, Whole-Develop Promotion

**Version:** v0.12.0, a **minor**. The owner asked for it on 2026-11-29 ("let's get this
all PR'd and merged and develop"). It is a minor for three reasons. The contract Arrt owns
gained two additive minors, `arrt-contract` 1.2.0 and 1.3.0, tagged `contract-v1.2.0` and
`contract-v1.3.0`. Heresay telling (#451) is new behaviour, off until the owner turns it on.
And MCP breaks once, by the owner's ruling 3 of 2026-11-19 (audit wave 2b): an old call is
refused with a message that names the new one. `develop` was at `1f1417a8` (the merge of
#461) when this was cut.

## Release classification

Every release-pending scope ships. `check-releasability --release v0.12.0`, run before
tagging, listed 15 scopes and none unclassifiable.

**No open issue blocks the release.** brookstalley/arrt has no open issue labelled blocker.

| Scope | Disposition | Blocker |
|---|---|---|
| agentic-patterns | ships | |
| audit-wave-1 | ships | |
| audit-wave-2 | ships | |
| audit-wave-2b | ships | |
| audit-wave-3 | ships | |
| ci-on-testament | ships | |
| hearsay-tell-build | ships | |
| household-mixed-paces | ships | |
| prawduct-advisories-2026-11-25 | ships | |
| refresh-testament-agent-block | ships | |
| server-image | ships | |
| test-advice | ships | |
| test-cacheability | ships | |
| testament-agent-block-v4 | ships | |
| testament-evidence | ships | |

**Nothing is withheld**, so this is a standard whole-develop promotion. Five scopes have no
build plan of their own name, and that is expected. `hearsay-tell-build` is the change
record of `build-plan-hearsay-tell.md` (scope `hearsay-tell`). It was renamed in Chunk 05
because an edit to a fragment the branch did not add vouches for nothing. The other four
(`prawduct-advisories-2026-11-25`, `refresh-testament-agent-block`,
`testament-agent-block-v4`, `testament-evidence`) were governance chores, each on its own
branch, each reviewed, and each says in its change record what it changed.

**Boundary coverage:** `check-boundary-coverage` finds 15 of the 16 branches merged since
v0.11.0 covered by a boundary review at their PR. `household-mixed-paces` (#374) composes
only through inner-stage reviews. Under `boundary_review: per_pr` that does not block
the release, and this release's own review reads it (§ Evidence).

## Release prep

- The 15 change fragments are cut into `.prawduct/change-log-archive/2026-11.md` with
  `release=v0.12.0`.
- The root and `arrt` `pyproject.toml` files and their lockfiles go from 0.11.0 to 0.12.0.
  The contract package is already 1.3.0, released as `contract-v1.3.0`.
- `arrt/tools/old_catalogue.py` gains v0.12.0 in `RELEASES` and is run from `HEAD`, as the
  tool's release step says, so `releases.json` gives v0.12.0 its row.
- `plan-backfill` archived eight plans: `agentic-patterns`, `audit-wave-2`,
  `audit-wave-2b`, `audit-wave-3`, `ci-on-testament`, `household-mixed-paces`,
  `server-image` and `test-cacheability`. `build-plan-hearsay-tell.md` was archived by hand
  with `archive-plan --state completed --release v0.12.0`: its five chunks are done, and its
  scope differs from its fragment's.
- `plan-backfill` refused eight plans, which stay live. The six older ones each have one
  operator walk open, as at v0.11.0: `display-state` 05, `displays-and-label-outputs` 07,
  `ui-pass-walls` 05, `walls-work-and-trust` 13, `wave-4f-scenes` 03 and `wave-5-split` 06.
  Two are new this release, and each needs a person to settle its record:
  - `audit-wave-1` Chunk 05 (SV-8, Library consistency) has no review fact.
  - `test-advice` shows all nine chunks open, though the branch merged as #456 after its
    reviews: no review fact names a chunk of it.
  Chunk state is derived from review facts and never hand-edited, so neither is marked done
  here.

## Before deploying

Read each of these before moving the NAS to `main`. Each is in full in its change record in
the 2026-11 archive.

1. **Private source plugins need their deadlines declared** (audit wave 1, interface 1.5).
   A plugin call past its deadline (60 s for a finder or a reader, 30 s for a preview, 120 s
   for a collection browse) is "could not be asked". A plugin that reads through a browser
   must declare `SourcePlugin(deadlines=…)` before an image is built from this server.
2. **MCP callers move to the new tools** (audit wave 2b): the scene and hang actions move
   from `art_theme` to `art_display`, and the Player and client actions from `art_display`
   to the new `art_players`. `work_id` becomes `artwork_id` in `art_display` answers. An old
   call is refused by name.
3. **The restore steps changed** (audit wave 2): remove `catalogue.sqlite-journal` (and any
   `-wal` or `-shm`) before copying a backup in. Restore notes kept outside this repository
   need that step.
4. **The first start widens the catalogue and adds nothing to drop**: it adds the
   `catalogue_opened` and `source_searches` tables, nullable columns on the acquisition
   queue and the sources, `cost_status` on the spend records (`NOT NULL DEFAULT 'known'`), and
   one index on the search record. The shape generation stays at 1, so no pre-migration copy
   is taken.
5. **Heresay sends nothing until it is set up** (#451). The server writes
   `ART_ROOT/heresay/outbox.sqlite` (not backed up, capped at 512 MiB of waiting items).
   Nothing leaves the machine until `HERESAY_URL`, `HERESAY_KEY_FILE` and
   `HERESAY_ENVIRONMENT` are all set and `HERESAY_SEND` is on. Setting only some of them
   refuses the start by name. Read `python -m arrt heresay --show 5` on the NAS first.
6. **Optional: the compose example is hardened** (`deploy/README.md` § Hardening the
   container). It drops every capability and runs read-only with a `/tmp` tmpfs. If you
   adopt it, the `user:` it names must own the art root and the backup directory.

Arrt Player pins `contract-v1.3.0` already (its pull request 53), so no Player moves for
this deploy.

## Rollback

**v0.11.0's image alone is the way back.** The shape generation does not rise, and no
migration added in this release drops a column or a table: the drops in
`persistence/migrations.py` are older migrations, which this release refactored and which
a catalogue v0.11.0 left is already past. v0.11.0 does not carry the
`catalogue_opened` record and opens the file without a word (audit wave 2's change record).
Audit wave 2b measured that the previous code opens a file with its new columns and table and
ignores them, and that v0.11.0 sums an unknown-cost row as $0. A spend record v0.11.0
writes after a rollback takes `cost_status`'s default, `'known'`, which is what it was. `ART_ROOT/heresay/` is a
file v0.11.0 never reads.

## Evidence

- Suites, recorded at the release tree through testament (`test-evidence`).
- Critic review of the release, and CI on the pull request into `main`, including
  `image.yml`'s image build and real-Player test.

## Deploy

This merge deploys nothing by itself. The NAS moves to `main` by the homelab runbook
(`deploying-a-new-arrt-release.md`), when the owner asks.
