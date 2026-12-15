---
schema: 1
type: feature
scope: artist-identity-and-facets
date: 2026-12-14
title: The server links artists to Wikidata itself, and the Artworks rail's artist and palette facets fill
closes: [brookstalley/arrt#252, brookstalley/arrt#165]
---
- **Chunk 01, #252: the server links artists and works to Wikidata.** `IdentityService`'s matching runs on the
  topic sweep's thread before each topic pass, so an artist accepted after start is linked by the next pass, and
  its movements written in that same pass, with no command run. An unchanged unmatched artist or work is asked
  again only after the interval, and at once when its name or years change. Ruling 7's rules and the curator's
  word stand unchanged: a curator's QID and a curator's "none" are never touched. A pass that cannot reach Wikidata
  writes nothing and leaves the topic pass running. At the boundary review: artists decided before a part-way
  registry failure are written and remembered before the failure is raised (a registry throttling at the same point
  each pass would otherwise never link anyone); `match` takes a stop check before each name search, so shutdown
  does not wait on every remaining search; a curator's artist QID is re-checked under the store's lock. Every
  failure in the artists' half logs `identity.matched` first. `python -m arrt.identify` still prints the full report.
- **Chunk 02, #165 artist half: the artist facet, derived from the catalogue.** Every read of a work's facets
  sees one `artist` facet per attributed work (value the artist's name, `value_qid` the artist's QID, `sourced`,
  from the Library), read from `Artwork.artist_id` in `sqlite.py` `_FACETS` and never stored, so it cannot drift;
  facet writes refuse it. Library › Topics lists no artist. On the Work page an artist facet opens the Artist page,
  never a Topic page.
- **Chunk 03, #165 palette half: the palette facet, read from each work's master by a free rule.** The owner's
  ruling of 2026-12-14 chose the free offline approach first. A pure-Pillow rule (`library/acquisition/palette.py`)
  names a work's palette in a closed vocabulary of fifteen words: eleven colour names and four of character (Dark,
  Light, Muted, Vivid). A colour counts when it covers a tenth of the picture (a neutral a quarter), at most four,
  after trimming a white or flat margin. Preparation writes it whenever it makes a master or finds the work has none
  from this rule, as `inferred` rows with the rule as `source_note`, replacing only the rule's own earlier rows; a
  startup backfill (`AcquisitionQueue.owe_palettes`) queues every work with a master and no palette. A master that
  cannot be read fails nothing and is owed again next start; an unreadable new master withdraws the old picture's
  palette. On the local catalogue copy: 40 masters, 40 palettes, 14 palette values offered, `?palette=Red` returned
  the 7 works with red fields.

## Consumer note

The server now contacts Wikidata's query service by itself, before each topic pass, to link new artists and works;
set `WIKIDATA_USER_AGENT` as `.env.example` describes if you have not. On the first start after upgrading, the server
reads a palette from every work's presentation master in the background (local CPU only, no model calls). The
Artworks rail's Artist and Palette filters now offer values. No route, contract, schema or setting is added or removed.
