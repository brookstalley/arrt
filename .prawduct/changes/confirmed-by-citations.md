---
schema: 1
type: feature
scope: confirmed-by-citations
date: 2026-12-28
title: A proposed work is confirmed by what was found, not by the model's word
closes: [478]
---

The review card's *Not confirmed* came from the model's own answer about its sources, which it gave as yes for nearly
every work. It is now read off the sources: a search result that names the work by its artist, a gallery's own page that
lists it, or a holder's record sure of both. It costs nothing, and the model's answer is only counted in the log.

The check began as the paid evaluation's scorer, which could never match a title holding a possessive. The phrase tests
that were in `test_source_found_scoring.py` are now in `tests/unit/test_cited_works.py`, with one contract changed on
purpose: a surname names the artist where the page gives it to nobody else.

## Consumer note

- More works in Review say *Not confirmed*, and it now means something: nothing that was found names the work by its
  artist. The mark goes once a museum's record of the work turns up.
- Works already waiting for review keep the mark they have.
