---
artifact: build-plan
version: 1
scope: confirmed-by-citations
branch: feature/confirmed-by-citations
base: develop
working-branches: []
last_validated: 2026-12-28
depends_on:
  - artifact: data-model
  - artifact: openrouter-api-findings
governed_by:
  - artifact: data-model
    dispositions:
      - "no table or column changes; `source_confirmed` keeps its type and nullability and changes who writes it → conforms"
partition: serial, by one builder. The check, its caller and the two places that raise the verdict are one behaviour, and the second chunk is tested through the first.
lifecycle: completed
archived: 2026-12-29
released_in: v0.14.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: a proposed work is confirmed by what was found, never by the model's word

Closes #478.

## Goals

- **Response taken:** proceed, citing #478 and the owner's yes of 2026-12-28 (`.prawduct/owner-rulings.md`).
- **The badge says what was found.** A proposed work is confirmed when a source Arrt was given names it by its artist,
  and the model's `source_found` decides nothing. It costs nothing: every source is already in hand.
- **"Not confirmed" is worth reading.** The card says *No source the Get found names this work by this artist. It may
  not exist.* That sentence has to be true of every card it is on. The model said "no source" of 13 works in 867, so
  nobody has met the sentence often; a check that flags a fifth of them will be met on every Get.
- `[DECISION: the scorer's check is rewritten before it is moved | read off the paid runs' records of 2026-12-22, it
  never once matched a title holding a possessive: 0 of 30, "Campbell's Soup Cans" among them, 13 of which Wikidata
  holds. It took the 's off the excerpt and left it on the title. It also missed a name against a dash or a slash with
  no space, and "Warhol, Andy". Text and name are now cut into words the same way and the name looked for as a run of
  them | builder's, from measurement]`
- `[DECISION: where a page can be read either way, it names the work | the two mistakes do not cost the same. A wrong yes
  leaves the card without a mark, and phase 2 still compares the artist with each holder's record. A wrong no prints "It
  may not exist" beside a work a source does name. #478 left strict or looser open. Two rules that guessed more were
  written first and reviewed: ten faults, then eight, and some could not both be mended, since "Delaunay, Sonia." is
  written as "Monet, Poppies." is and "Raphael Soyer" as "Raphael Sanzio" is. So the guessing is gone: a surname with a
  capital names the artist, unless the first the result writes of it is beside somebody else's given name or initial and
  none is beside the artist's own. What is knowingly a wrong yes is a table in the tests
  | builder's; read against 435 real articles, `openrouter-api-findings.md`]`
- `[DECISION: a title that names nothing in particular needs the year proposed somewhere in the result, and one that is a
  number, or that names nothing in particular by nobody, has no answer | "Donald Judd, Untitled, 1968" is no source for
  his *Untitled (1974)*. A page writes 1953 for a date, so it cannot say whether Clyfford Still's *1953* is named; the
  card says Unchecked, and a holder's record settles it | builder's]`
- `[DECISION: a title or a surname of one word counts only where it is written with a capital | "Bed", "Canyon" and
  "Friendship" are titles the runs proposed and words any page uses, and "oil on wood" names no Grant Wood. A quarter of
  the titles proposed are one word | builder's]`
- `[DECISION: a gallery's list and a holder's record confirm a work too | both name it by its artist from outside the
  model, which is what the badge asks. Without them a card would say "It may not exist" over a museum's own record of
  the work. A record names it as a search result does: the artist's name in either order, a work with no artist by its
  title unless that is an *Untitled* or a number, and whether or not the record gives the image a size | builder's]`
- `[DECISION: the works the model named are stored before any gallery is asked, and a listed one is confirmed on its row
  | a gallery that hangs, or a server stopped meanwhile, would otherwise lose works already paid for. A listed work the
  gallery credits to nobody takes the artist whose page it is, so it is one work with the one the model named and not a
  second card; it is looked for with no artist too, as releases up to v0.13.0 stored it, so a rejection still holds. The
  pages the search read are stored before any work, since a work searched for later is given them | builder's]`
- `[DECISION: the model is still asked source_found; its answer is logged and scored, and is not stored or shown |
  being asked may be what keeps works named from memory out of its list, and only a paid run could tell. The log now
  says, of every Get, how many it claimed and how many were found | builder's]`
- `[DECISION: a work proposed before this keeps the verdict it has | a run's excerpts were never kept, only its
  addresses, so it cannot be checked again, and calling it unchecked would put a badge on every card of a Get already
  waiting. It is no worse than today, and each leaves as it is judged | builder's, told to the owner]`
- `[DECISION: a run given no search result with words in it leaves its works unknown | there was nothing to check them
  against, which is not the same as looking and finding none | builder's]`
- **Known and left:** an artist proposed by the whole name and written by the first ("Rembrandt" for Rembrandt van
  Rijn) is not found; a title the model wrote a remark into ("Leda and the Swan (1962, private collection)") is found
  only as written; a page about one work that mentions another artist names it for both; a capitalised word that is no
  name, before the first surname on a page that never writes the artist's given name, is read as somebody else, and so
  are initials run together that the proposal does not give ("FE Church" for Frederic Church). A holder's record settles
  all but the third where there is one.
- **Out of scope:** what a badge looks like, what Accept or *keep* does, and any paid run.

## Chunks

### Chunk 01: the check, in the product, and phase 1 reading it

- **Type:** feature
- **What:** a module that says whether a search result names a work by its artist; phase 1 sets each work's
  `source_confirmed` from it. The scorer uses the product's check and keeps each run's excerpts, so the next question
  about them needs no second paid run.
- **Deliverables:** new `arrt/src/arrt/library/discovery/cited_works.py`, new `arrt/tests/unit/test_cited_works.py`,
  arrt/src/arrt/library/discovery/phase_one.py, engine.py and dedup.py beside it, arrt/tests/eval/discovery.py,
  .prawduct/artifacts/openrouter-api-findings.md
- **Tests:** each way a source writes a title or a name, with the case beside it that must not count; phase 1 through
  a recorded completion where the model's word and the excerpts disagree, both ways round.
- **Done when:** the possessive cases fail on the scorer's old check and pass on the new one.

### Chunk 02: a gallery's list and a holder's record, and the words

- **Type:** cumulative-final
- **What:** a work the model named that a cited gallery also lists is confirmed; a search that finds a holder's record
  naming the work and its artist confirms it. What the API, the MCP tool and the card say of each verdict follows.
- **Deliverables:** arrt/src/arrt/library/services/runner.py, arrt/src/arrt/library/services/discovery.py,
  arrt/src/arrt/persistence/discovery_records.py, arrt/src/arrt/mcp/tools.py, arrt/src/arrt/http/models.py,
  arrt/src/arrt/http/static/core/reviewing.js, .prawduct/artifacts/data-model.md, .prawduct/artifacts/api-contract.md,
  .prawduct/changes/confirmed-by-citations.md
- **Tests:** through the runner, a work both named and listed, credited or not, and what is stored when the gallery is
  asked; through a finished search, a match in each of its kinds, one the curator turned down, one with no size, and the
  record that names no artist, which does not count.
- **Done when:** the six suites pass on the whole branch and the cumulative review has nothing blocking.
