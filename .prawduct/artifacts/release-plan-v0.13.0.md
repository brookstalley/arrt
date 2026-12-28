# Release Plan — v0.13.0, Whole-Develop Promotion

**Version:** v0.13.0, a **minor**. Asked for by the owner on 2026-12-28 (`owner-rulings.md`, same date). It is a minor
because the browser interface is laid out anew (`art-first`), three museums join the built-in sources, walls gain dark
hours, and the contract gained an additive minor, `arrt-contract` 1.4.0, tagged `contract-v1.4.0` the same day.
`develop` was at `6b955621` (the merge of #483) when this was cut.

## Release classification

Every release-pending scope ships. `check-releasability --release v0.13.0`, run before tagging, lists them.

**No open issue blocks the release.** brookstalley/arrt has no open issue labelled blocker.

| Scope | Disposition | Blocker |
|---|---|---|
| art-first | ships | |
| artist-identity-and-facets | ships | |
| backlog-wave-1 | ships | |
| backlog-wave-2 | ships | |
| heresay-client-0-12 | ships | |
| second-walk | ships | |
| small-backlog-2026-12 | ships | |

**Nothing is withheld**, so this is a standard whole-develop promotion. Each scope has a build plan of its own name, and
every chunk of all seven is done.

**Boundary coverage:** `check-boundary-coverage` finds 8 of 8 judgeable commits since v0.12.2 covered by their PRs.

## Release prep

- `contract-v1.4.0` is tagged on `7f994ff6`, and `contract/released/1.4.0/` is its frozen copy, compared with the tag by
  `pytest -m release_tags`. Nothing under `contract/` had changed since wave 2's boundary review read it.
- The 7 change fragments are cut into `.prawduct/change-log-archive/2026-12.md` with `release=v0.13.0`.
- The root and `arrt` `pyproject.toml` files and their lockfiles go from 0.12.2 to 0.13.0.
- `arrt/tools/old_catalogue.py` gains v0.13.0 in `RELEASES` and is run from `HEAD`. The catalogue's shape changed, so
  the release has a dump of its own, `arrt/tests/fixtures/catalogues/v0.13.0.sql`.
- `plan-backfill` archives the seven plans.

## Before deploying

The NAS runs v0.12.2, deployed on 2026-12-01 and read back on 2026-12-28, so only this release's changes apply:

1. **Set `SMITHSONIAN_API_KEY`**, or the new Smithsonian source declines to load and says so in Settings › Sources. The
   key is free from api.data.gov. The Cleveland Museum of Art and the V&A need none.
2. **Delete a `DISCOVERY_SEARCH_COST_USD=0.001` line, or raise it to 0.005**, the measured price and the new default. The
   old `.env.example` set 0.001 as a live line, and a deployment that copied it goes on quoting searches at a fifth of
   their cost.
3. **Choose the household's time zone in Settings › General if any wall is to have dark hours.** They are refused until
   it is set. `TIME_ZONE` in the environment sets it too, and locks that control.
4. **Set `WIKIDATA_USER_AGENT` if it is not set.** It covers Wikidata, Wikipedia and Wikimedia Commons, which Today and
   Discover lead on from. Without it there are no finds, no topics, and nothing beyond the collection from any work.
5. **The first start is busy, and calls no paid model for it.** It adds two tables (`asked_works`, `fact_lookups`) and
   nullable columns; the shape generation stays at 1, so no pre-migration copy is taken. In the background it re-keys
   candidate rows, sweeps the tile cache, links artists and works through Wikidata, reads each held work's palette, and
   queues a fetch for each accepted work whose original or master file is missing. It also asks museums, Wikidata and
   Wikipedia for what each work's label lacks, two seconds apart, which can take an hour or more on a large library.
6. **Pass `--build-arg ARRT_COMMIT=<commit>` when building the image** (`deploy/README.md`), or System › Status › About
   shows the commit as *Not recorded*.
7. **Private source plugins load unchanged, but the recipe that installs them changes** (found at the deploy, 2026-12-28:
   this said only the first half). Arrt's image carries no `uv` any more, so a derived image's Dockerfile brings its own:
   `deploy/README.md` § A private source plugin. The interface goes from 1.8 to 1.12, each step additive. Build on the
   plugins the NAS runs or a later commit, never older ones.
8. **An agent or script that accepts proposals:** an acceptance that names no scan is refused where another scan is on
   offer than the one shown (`another_on_offer`), and a work's facets no longer list a `facet_id`. No route is removed.

Arrt Player pins `contract-v1.3.0`, and nothing it reads, writes or requests must change (`player-contract.md` § What a
Player does at 1.4.0), so no Player moves for this deploy.

## Rollback

**v0.12.2's image alone is the way back.** Measured by hand on 2026-12-28, over a copy of
`arrt/tests/fixtures/catalogues/v0.13.0.sql` with every new column of its six widened tables filled: v0.12.2's own code
opened it, then rewrote each work, theme, wall, proposed work, proposed scan and queued fetch in it (13 rows), and every
new value was still there. The two new tables stayed, and were empty in that copy. What v0.12.2 does not do is honour
them: a wall's dark hours are not published, and notes, covers and waits are not shown, until v0.13.0 runs again. Rolling Heresay back below contract 1.9 still means moving Arrt back to client 0.8.0 first.

## Evidence

- Suites, recorded at the release tree through testament (`test-evidence`).
- Critic review of the release, and CI on the pull request into `main`, including
  `image.yml`'s image build and real-Player test.

## Deploy

This merge deploys nothing by itself. The owner's go of 2026-12-28 was for the release and said a deploy is a separate
yes, which they gave the same day, without a `SMITHSONIAN_API_KEY` (`owner-rulings.md`). The NAS moves to `main` by the
homelab runbook, whose *Last executed* line says when it did.
