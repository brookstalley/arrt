---
schema: 1
type: fix
scope: small-backlog-2026-12
date: 2026-12-14
title: Three small backlog items, #145, #166 and #120
closes: [brookstalley/arrt#145, brookstalley/arrt#166, brookstalley/arrt#120]
---
- **#145: the default suite builds every browser stub.** `arrt/tests/unit/test_browser_payloads.py`
  calls every builder in `arrt/tests/browser/payloads.py` with no arguments. The builders are found
  by the module's own naming convention, so a new one is covered without a second edit, and every other
  public function must be a named helper, so a builder renamed out of the convention is refused. Before this,
  a response model that gained a required field failed only in the browser suite, which CI's
  fallback never runs. Every builder's arguments now default to the plainest value. Three mutations
  were caught: a required field added to `ArtistOut`, a builder losing its default, and a builder
  renamed out of the convention. `nga.py`'s not-JSON state file now has a test of its own.
- **#166: the root project admits no Python older than the server's.** The root's guards parse
  the server's source, and `ast.parse` cannot read a grammar newer than its own, so the root's
  `requires-python` is now `>=3.14`. A guard in `tests/test_one_python.py` holds the root's floor at or above the server's. The
  root's black and ruff targets stay `py312` because the root also formats `.github/scripts/`,
  which CI runs with the runner's own `python3`. The named-tuple workarounds in `kept.py` and
  `nga.py` are back to the plain `except A, B:`, as is `queue.py`'s. The comments in `loading.py` and
  `imaging.py` that justified their shape by Python 3.12 lose that clause; `imaging.py`'s `UNDECODABLE` stays,
  because every caller catches one set.
- **#120: the two mat lightness ceilings are named for their roles.** `CORPUS_MAX_LIGHTNESS`
  (50.0) is now `REQUIREMENT_MAX_LIGHTNESS`, the requirement's bar, which the engine never applies.
  `_DERIVED_LIGHTNESS_CEILING` (45.2) is now `_ENFORCED_MAX_LIGHTNESS`, the clamp. The old public
  name read as the corpus's maximum, which is the other number. Neither value changes. The operator
  tool `mat_masters.py` prints the new name.
- **A race in `test_a_fifth_call_while_four_are_still_running_is_not_made`** (found by this branch's pool
  run, 1 failure in 152 runs): `never_in_time` returns at once, so `ask` could come back before the plugin's
  thread counted itself. The test now waits, bounded, for the four calls to start. A 0.2 s delay injected
  at the plugin's entry fails the old test (`0 == 4`) and passes the new one.

## Consumer note

none: no route, contract, schema, setting or deployment changes. A developer running the root's tests needs
Python 3.14, which `.python-version` already pins. `mat_masters.py` prints `REQUIREMENT_MAX_LIGHTNESS` where it
printed `CORPUS_MAX_LIGHTNESS`.
