---
schema: 1
type: feature
scope: confirmed-by-citations
date: 2026-12-28
title: A proposed work is confirmed by what was found, not by the model's word
closes: ["brookstalley/arrt#478"]
---

The review card's *Not confirmed* came from the model's own answer about its sources, which it gave as yes for nearly
every work. It is now read off the sources: a search result that names the work by its artist, a gallery's own page that
lists it, or a holder's record of it. It costs nothing, and the model's answer is only counted in the log.

The check began as the paid evaluation's scorer, which could never match a title holding a possessive. The phrase tests
that were in `test_source_found_scoring.py` are now in `tests/unit/test_cited_works.py`, with one contract changed on
purpose: a surname names the artist unless the page gives it to somebody else. Where a page can be read either way it
counts, since a wrong yes only leaves a card without a mark.

A gallery's listed work that the page credits to nobody is now proposed by the artist whose page it is. It was proposed
with no artist, as a second card beside the same work named by the model.

The pages a run's search read, and its reading of the intent, are stored before its works, not when phase 1 closes. A
server stopped while a gallery was asked left works with no pages to search on.

## Consumer note

- More works in Review say *Not confirmed*, and it now means something: nothing that was found names the work by its
  artist. The mark goes once a museum's record of the work turns up.
- Works already waiting for review keep the mark they have.
