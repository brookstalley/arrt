---
artifact: build-plan
version: 1
scope: small-backlog-2026-12
branch: fix/small-backlog-145-166-120
base: develop
working-branches: []
partition: serial, by the coordinator. Three small items, each cheaper to do than to brief.
depends_on:
  - artifact: project-preferences
last_validated: null
lifecycle: completed
archived: 2026-12-28
released_in: v0.13.0
maintained: false
---

> **Archived — no longer maintained.** This plan records what was built, not what will be. Do not edit it to reflect later changes; write those where they are true.

# Build Plan: three small backlog items (#145, #166, #120)

## What this plan is

The owner, 2026-12-14: "let's get all of the small ones in one go", after `/prawduct:backlog pick` listed three items
of effort S that are ready: #145, #166 and #120. #475, also S, is left out. It changes the Player contract and needs a
`contract-v` release, so it is not small in the sense meant here.

## Goals

- **Response taken:** proceed, citing the three issues. Each one states its acceptance; what follows records where the
  tree has moved since they were written.
- **#145, re-based:** `.github/workflows/browser.yml` is gone. The browser suite runs on the pool, and CI's fallback
  never runs it, so a builder that can no longer be built is still caught only there. The acceptance stands: the
  default curation suite calls every builder in `arrt/tests/browser/payloads.py`.
  `[DECISION: a builder is a public function whose name starts "a_" or "an_" | the module's own naming convention is
  the derivation; `fields_offered` is a predicate, not a builder, and falls outside it | coordinator's call]`
  `[DECISION: a builder that needs an argument gets a default in payloads.py, rather than the test supplying values |
  a table of values in the test would be the hand-written list the issue rules out | coordinator's call]`
- **#166, re-based:** the root already runs on 3.14.6 (`.python-version`, since 2026-11-08), so the trap is armed only
  for a machine that picks an older Python inside the root's `>=3.12`.
  `[DECISION: raise the root project to >=3.14 | the root's guards parse arrt's source, so the root's floor must be at
  least arrt's; the issue's second option, and the one with no subprocess | coordinator's call]`
  `[DECISION: the root's black and ruff targets stay py312 | found mid-build: the root also formats `.github/scripts/`,
  which CI runs with the runner's own `python3`, and black's py314 target rewrote seven `except (A, B):` there into the
  3.14-only form | coordinator's call]`
  `[DECISION: revert the named-tuple workarounds in kept.py and nga.py to `except A, B:` | their stated reason is gone
  (`heresay/tap.py` already uses the plain form), and the server's own source then carries the construct the guard
  must read | coordinator's call]`
  `contract/` stays at `>=3.12`: Arrt Player installs it on the Pi.
- **#120:** `CORPUS_MAX_LIGHTNESS` (50.0) is not the corpus's maximum: that is 45.2, the private constant.
  `[DECISION: REQUIREMENT_MAX_LIGHTNESS (50.0, public) and _ENFORCED_MAX_LIGHTNESS (45.2, private) | the prefix says
  which one the engine applies; the visibility already matches the readers and is argued in the comments (the bar is
  the product's requirement, read by a tool and the tests; the clamp is the engine's, imported by its test on purpose)
  | coordinator's call]`
  Historical records (`operator-verification.md`, the change-log archive, archived plans) keep the old names.
- **Out of scope:** #475; #119 and #186 (effort M); #150 (needs triage).

## Chunks

### Chunk 01: the three items

- **Type:** cumulative-final
- **What:** #166's floor and the kept.py revert, with a planted parse test; #120's rename through every live reader;
  #145's default-suite builder test.
- **Deliverables:** pyproject.toml, uv.lock, arrt/src/arrt/persistence/kept.py, arrt/src/arrt/library/sources/nga.py, tests/test_one_python.py (the floor and a planted parse), arrt/tests/unit/test_nga_source.py,
  arrt/src/arrt/library/acquisition/mat.py, arrt/tests/unit/test_mat_corpus.py, arrt/tests/unit/test_mat_presets.py,
  arrt/tools/mat_masters.py, .prawduct/artifacts/nonfunctional-requirements.md, arrt/tests/browser/payloads.py,
  arrt/tests/unit/ (a builder test)
- **Done when:** the root-floor test fails before the fix and passes after, and the planted `except A, B:` parse
  test passes at the root (Python 3.12's `ast.parse` refuses the same source: seen). The builder
  test goes red when a required field is added to `ArtistOut` and when a builder gains a required parameter. No live
  reader names `CORPUS_MAX_LIGHTNESS` or `_DERIVED_LIGHTNESS_CEILING`. The governance, curation and contract suites
  pass on the pool, as does the browser suite (payloads.py changed).
