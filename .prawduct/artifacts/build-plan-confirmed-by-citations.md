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
---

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
- `[DECISION: a surname names the artist, where the credit is one person's and the word is written as a name | the
  sentence on the card is false beside "Lichtenstein's Whaam!". What a surname could wrongly confirm is a work of the
  same title by another artist of the same surname, in a search made for this one. #478 left it open | builder's,
  reasoned and not measured: the records kept no excerpts]`
- `[DECISION: a title or a surname of one word counts only where it is written with a capital | "Bed", "Canyon" and
  "Friendship" are titles the runs proposed and words any page uses, and "oil on wood" names no Grant Wood. A quarter of
  the titles proposed are one word | builder's]`
- `[DECISION: a gallery's list and a holder's record confirm a work too | both name it by its artist from outside the
  model, which is what the badge asks. Without them a card would say "It may not exist" over a museum's own record of
  the work | builder's]`
- `[DECISION: the model is still asked source_found; its answer is logged and scored, and is not stored or shown |
  being asked may be what keeps works named from memory out of its list, and only a paid run could tell. The log now
  says, of every Get, how many it claimed and how many were found | builder's]`
- `[DECISION: a work proposed before this keeps the verdict it has | a run's excerpts were never kept, only its
  addresses, so it cannot be checked again, and calling it unchecked would put a badge on every card of a Get already
  waiting. It is no worse than today, and each leaves as it is judged | builder's, told to the owner]`
- `[DECISION: a run given no search results leaves its works unknown | there was nothing to check them against, which
  is not the same as looking and finding none | builder's]`
- **Known and left:** an artist known by a first name ("Rembrandt" for Rembrandt van Rijn) is found only by the whole
  name or the last one; a title the model wrote a remark into ("Leda and the Swan (1962, private collection)") is found
  only as written. A holder's record settles both where there is one.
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
- **Tests:** through the runner, a work both named and listed; through a finished search, a sure match, a doubtful one,
  and a sure one the curator turned down.
- **Done when:** the six suites pass on the whole branch and the cumulative review has nothing blocking.
