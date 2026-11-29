---
schema: 1
type: perf
scope: test-advice
date: 2026-11-29
title: The suites' clock, identities and git children are read in one place each, so testament can reuse more results
---
The owner's request of 2026-11-29: work through the cache and test advice testament returns,
and make the tests better and faster. Measured with `testament run --advice always` on the
narrowest selections that held each cause, before and after.

- **Curation:** production code reads the moment, a file's age, and every new identity, staging
  name and secret through `arrt/clock.py` (the defaults of `AcquisitionQueue`, `ImageSourcePool`,
  `sweep_stale_in`, the catalogue file's migrations, the services, Programming's walls, themes,
  scenes and clients, and the rest), and the suite replaces that one owner for every test. A wall
  that is not shuffled no longer makes a random generator. The served application's two reads
  inside uvicorn and the MCP session manager are answered from the owner by the suite's
  `serving.py`. The browser suite keeps the real clock.
- **Governance:** the guards ask git once per process what the checkout tracks
  (`tests/repository.py:tracked_files`, one site instead of six); a test's own git repository is
  read through an isolating helper; two entry-point tests call the script in this process.
- **Contract:** the git children of `test_freeze_release.py` read nothing of the machine, and two
  command-line tests call `main` in this process.
- `AGENTS.md` carries testament's agent block v5.

The owner's rulings of the same day (`.prawduct/owner-rulings.md`) were built after it:

- **Shuffled walls:** the shuffle's random source is the owner's (`arrt/clock.py` `shuffler`). Production
  keeps `random.Random(seed)`, so a deployed wall plays the order it plays today; the suite pins a
  hash-ordered shuffle that draws nothing from `random`.
- **Tile-fetch tests:** 22 tests that started a stand-in dezoomify child now hold one capability each
  through the service's `fetch_tiles` seam, and three keep the real child
  (`build-plan-test-advice.md` has the inventory).
- **Declared expected in `.testament.toml`, each with its reason:** the guards' read of the checkout's
  git index (`tests/repository.py:tracked_files`) and its two ignore-rule reads; the pool driver's
  `RealPool.run`, the workflow step, the fallback subcommand and its retry test; the type gate's mypy and
  the suite collection through uv; the real entry points of the two CI scripts and of `freeze_release.py`;
  the wheel builds and the type checker over the installed wheel; the three real-child tile tests and the
  two fresh-interpreter tests of the plugin test host; Playwright's connection, transport and waiter and
  the browser suite's real clock; the image suite's docker.

Not changed: the large-corpus builder, whose seeded stream is the corpus the earlier measurements used.
Still a cause, in a library: hypothesis's own clock and random reads under the property tests of
`arrt/tests/unit/test_schedule.py`.

## Consumer note
none: no route, schema or behaviour changes; the owner reads the same machine clock and random
source the code read directly.
