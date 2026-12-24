---
schema: 1
type: feature
scope: second-walk
date: 2026-12-24
title: What the second walk found, a first minute that opens on pictures and a search that is a wall of them
closes: []
---
Somebody who had read none of the plans walked the app `art-first` built, from an empty library and from a household's.
This fixes what ended badly for them and what the app said that was not true. The plan is `build-plan-second-walk.md`.

- **An empty Today opens on pictures.** One sentence says what Arrt is, and under it well known pictures hang whole on
  the first screen of a desk and of a phone, each with *Keep*. Keeping the first takes none of the others away: they go
  on being offered until the collection leads to enough of its own.
- **A wall no Player shows yet is drawn as it would hang**, in its frame and mat, with a line beside it saying that none
  shows it and how to add one. It was an empty box.
- **No picture stands on Discover twice.** A way in with no picture left of its own is its name, set large.
- **Search is a wall of pictures.** The work the words name comes first and large; then yours, then the world's best
  known, each with its artist, its year and *Keep*. Works nobody has a picture of follow as words. An artist's name opens
  on their works. It was two lists of rows with badges.
- **Search finds the famous ones it missed.** Frescoes, woodblock prints and groups of paintings were left out, so *The
  Creation of Adam* and *The School of Athens* could not be found by name.
- **A picture that may not be of the work says so.** Wikidata's picture of a work in copyright is sometimes a street copy,
  a stamp or a portrait of the artist. Today and Discover no longer offer those works, search and the work's page say
  *This may not be a picture of the work itself*, and a Keep vouches for no scan by such a picture.
- **A kept work keeps the year its page showed**, and an item number never stands as a subject.

## Consumer note

- **Settings:** none is new, renamed or removed.
- **Network and cost:** no page or act added here calls a paid model. Wikimedia Commons is asked which categories the
  pictures of works made from 1900 on are filed under, once for each answer kept.
- **Catalogue:** nothing is added. Works already kept without a year stay so until Wikidata is asked about them again.
- **API and MCP:** registry works carry `image_doubted`; a registry search's works and `GET /api/search`'s carry `named`,
  and a registry search's `year`, in the order to show them, up to 40 with `wide=true` (20 before). `GET /api/walls`
  says what a wall's schedule has up now (`scheduled`). `GET /api/today/finds` gives a find's `picture` size where the
  server knows it, up to twelve works while a collection is small, and no longer answers `nothing_to_go_on`.
- **Player contract:** unchanged. No Player needs an update.
