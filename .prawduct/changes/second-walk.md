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
  on their works. It was two lists of rows with badges. Where nothing of yours is what the words name, it waits up to two
  and a half seconds for Wikidata, so the work you named is the one that leads.
- **Search finds the famous ones it missed.** Frescoes, woodblock prints and groups of paintings were left out, so *The
  Creation of Adam* and *The School of Athens* could not be found by name.
- **A picture that may not be of the work says so.** Wikidata's picture of a work in copyright is sometimes a street copy,
  a stamp or a portrait of the artist. Today and Discover no longer offer those works, search and the work's page say
  *This may not be a picture of the work itself*, and a Keep vouches for no scan by such a picture. While Wikimedia Commons
  cannot be asked, no picture it has not been asked about opens a page.
- **What became of a *Keep* is told truly.** The button answers at once. A copy that was found and is only too small is
  called that, with its size, and *Keep it anyway* takes it; it was called not found. A museum that could not be asked
  is named, and another try is promised only with the time of it. *None of the copies found is surely this picture* is
  said of any doubt, where it was said that a copy showed only part of it.
- **Discover remembers a *Keep***, after a reload and on a later visit, and offers *Hang…* on what became yours.
- **New arrivals shows the picture that was pressed** where no copy of it came, says that none did, and puts those last.
- **Accepting takes the scan you were shown.** Where the picture on the card is the best copy and a larger scan of
  something else is on offer, *Accept* waits until you say which you mean.
- **A busy museum is asked again by itself**, after ten minutes, an hour and six hours, for a kept work with nothing to
  show for it, never inside the time it asked to be left alone for, and not once you have cancelled. A restart asks at
  once and uses up none of the three.
- **A sculpture's true size is on its label and its page.** It was dropped wherever its photograph was another shape.
- **A kept work keeps the year its page showed**, and an item number never stands as a subject.

## Consumer note

- **Settings:** none is new, renamed or removed.
- **Network and cost:** no page or act added here calls a paid model. Wikimedia Commons is asked which categories the
  pictures of works made from 1900 on are filed under, once for each answer kept. A source that says how long to leave it
  alone is asked no sooner about that work; a search for another may ask it.
- **Catalogue:** four new nullable columns on a proposed work: which sources could not be asked, when it is searched for
  again, how often it has been, and until when a source asked to be left alone. Added to an existing file at startup; an older release ignores them. Works already kept without a year stay so until Wikidata is asked about them again.
- **API and MCP:** registry works carry `image_doubted`, null where nobody has looked into it; a registry search's works and `GET /api/search`'s carry `named`,
  and a registry search's `year`, in the order to show them, up to 40 with `wide=true` (20 before). `GET /api/walls`
  says what a wall's schedule has up now (`scheduled`). `GET /api/today/finds` gives a find's `picture` size where the
  server knows it, up to twelve works while a collection is small, and no longer answers `nothing_to_go_on`. A proposed work carries
  `not_asked_of`, `asked_again_at` and `registry_image`, and its `not_kept_because` is `below_minimum` wherever the best
  copy is only too small, whatever could not be asked. A review card carries `registry_image_doubted` and
  `another_on_offer`; where the second is true, an acceptance that names no scan is refused (400, and by `art_review`),
  since it would take one that nobody was shown.
- **Source plugins:** the interface is 1.12. `ImageSearchFailure` takes `retry_after`, and the function `retry_after`
  reads it off a response's header. Optional: a plugin written for an earlier 1.x is unchanged.
- **Player contract:** unchanged. No Player needs an update.
