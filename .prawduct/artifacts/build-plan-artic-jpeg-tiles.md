---
artifact: build-plan
version: 1
scope: artic-jpeg-tiles
branch: fix/artic-jpeg-tiles
base: develop
working-branches: []
partition: serial, by the coordinator. One path from the reader to the binary, and a drift rule of a few lines, smaller than a brief would cost.
depends_on:
  - artifact: source-plugins
  - artifact: security-model
  - artifact: observability-strategy
last_validated: null
---

# Build Plan: the Art Institute's tiles are fetched as JPEG

## What this plan is

The owner, 2026-11-30 (`.prawduct/owner-rulings.md`): "Yes please fix and correct". Every tiled fetch from the Art
Institute fails. Its IIIF host answers 200 to a `.jpg` tile and 403 to the same tile as `.png`, and dezoomify-rs, which
ranks PNG first among the formats an `info.json` and its compliance level allow, asks for PNG.

## What was measured, 2026-11-30, from the Mac

- The refusal: two works' tiles, `.jpg` 200 and `.png` 403, in either order, with the same headers; `.gif` 403 (one work).
- The other IIIF hosts the plugins use serve both formats (one tile each): the NGA, the Getty, Yale, micr.io (the
  Rijksmuseum) and SMK. So the fault is one host's, and the others keep PNG, which loses nothing.
- Upgrading is not a fix: `FORMAT_ORDER` ranks PNG first in dezoomify-rs 2.18.1 (the image's) and 2.20.0 (the latest), and
  2.20.0 fails the same way. There is no option that names a format.
- A local `info.json` at level 0, listing JPEG, fetches: 6 of 6 tiles at one level and 63 of 63 at the next but one
  (2.18.1), each tile its true size. Trimming `formats` at level 2 does not, because the level itself implies PNG.

- **The host has a second refusal, found mid-build.** A User-Agent containing `github.com` gets Cloudflare's challenge
  page (403) for JPEG and PNG alike, and the default `ACQUISITION_USER_AGENT` contains it. The same request with an
  `AIC-User-Agent` header is answered (one tile, four combinations). That header is the one the museum's API asks callers
  to identify themselves with, and the plugin already sends it to the API. The PNG refusal names itself: "Request blocked
  by IIIF allowlist policy." The first fetch that "worked" used a User-Agent no deployment sends, so it proved nothing
  about one that uses the default.

Not known: when the museum began refusing PNG, and whether the NAS has failed Gets.

## Goals

- **Response taken:** proceed, citing the ruling.
- **A Get of an Art Institute work holds its full-size image again**, proved by a real fetch through the reader and the
  wrapper, at the size a deployment asks for.
- **Nothing else changes:** every other tiled source is handed to the binary exactly as before.
- **The records stop saying what is false:** #109's cause, the known-blocked rows, the findings page.
- **The drift alarm can be green:** a probe that is red on some runs and green on others does not fail the job on the
  green ones.
- `[DECISION: the reader says which tiles there are, in a defaulted field of FetchLocator (interface 1.8, additive) | a
  fact about one museum belongs in its plugin, and its bounded client already asks that museum; a fallback in the wrapper
  would send every fetch through refused requests first | coordinator's call]`
- `[DECISION: the field holds sizes only, and the document's address is the locator's own URL | that URL is the one
  check_fetchable passed, so what the museum's info.json says of its own address cannot move the tiles to another host |
  coordinator's call]`
- `[DECISION: the tile requests carry the museum's identification header, and Arrt's User-Agent is unchanged | it is the
  way the museum asks to be told who is calling, and the owner ruled their contact details may be used; rewording the
  User-Agent would be disguising the caller to pass a bot check | owner's ruling 3, coordinator's shape]`
- `[DECISION: FetchLocator.tiles takes headers, sent with each tile request (1.8), and takes only ones that say who is
  calling | the identification is the plugin's own configuration; an allowlist leaves no credential or transport header
  for a list of refused names to have missed | coordinator's call, after the review]`
- `[DECISION: what is wrong with one image goes to the tile fetcher, what is wrong with the host is "could not be asked" |
  the second is asked again every pass and three in a row hold the museum back, so three broken images would have stopped
  every later work of its | coordinator's call, after the review]`
- `[DECISION: the header goes with the tiles though a redirect would carry it to another host | the binary has no option
  that stops it, and the museum answers no other form of identification; recorded in security-model.md and put to the
  owner, whose details they are | accepted by the owner 2026-11-30, ruling 4]`
- `[DECISION: no row for a probe that has never been red on a runner | a row excuses the first red, which is the one the
  probe is for; each fact that does not depend on the runner being answered has a probe no row lists | the review]`
- `[DECISION: the known-blocked row gains an optional "intermittent" | the museum's host refuses some GitHub runners and
  not others, so deleting the rows makes most runs red and keeping them makes the rest red; the expiry still ends the
  excuse. It amends the norm's test, not the norm (project-preferences.md): a new red still shows | owner's "correct the
  drift rules", coordinator's shape]`
- **Out of scope:** upgrading dezoomify-rs; the Met head-size probe, red once (2026-11-23) and green here 2026-11-30.

## Chunks

### Chunk 01: JPEG tiles, from the reader to the binary

- **Type:** cumulative-final
- **What:** `JpegTiles` and `FetchLocator.tiles(url, jpeg=…)`; a parser of an `info.json` into one; the Art Institute's
  reader asks for its `info.json` and answers with it; `tile_fetch` writes a level 0 document and hands the binary that.
- **Deliverables:** arrt/src/arrt/library/sources/{reading,iiif,artic,plugin,__init__}.py,
  arrt/src/arrt/library/acquisition/{dezoomify,service}.py, their unit tests, `docs/source-plugins.md`,
  `.prawduct/artifacts/{source-plugins,security-model,dezoomify-cli-findings,artic-api-findings}.md`
- **Done when:** the unit tests fail before and pass after; a real Art Institute fetch at the deployment's size, under a
  User-Agent that contains `github.com`, completes and its tiles are their true size; a real fetch from a host that serves PNG still gets PNG; the whole suite passes.

### Chunk 02: the drift probes and their rules

- **Type:** cumulative-final
- **What:** the binary's three probes read a host that serves PNG, so they witness the binary and not one museum; new
  probes witness the Art Institute's refusal and the JPEG fetch; rows may say `intermittent`; #109's rows go.
- **Deliverables:** .github/known-blocked.json, .github/scripts/{known_blocked,judge_drift_probes}.py,
  tests/test_known_blocked.py, tests/test_judge_drift_probes.py, arrt/tests/live/{test_dezoomify_contract_still_holds,
  test_artic_shapes_are_still_real}.py, docs/testing.md, observability-strategy.md, project-preferences.md
- **Done when:** every live probe touched passes here under 2.18.1; the judge's tests prove an intermittent green passes, an
  ordinary one still fails and an expired intermittent row still fails.
