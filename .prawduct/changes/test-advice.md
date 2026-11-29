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

Left, with the reason, in `build-plan-test-advice.md`: the shuffle of a wall (`random.Random(seed)`
orders every deployed wall), the large-corpus builder (its seed is the corpus), the tile-fetch tests
that start a stand-in child process, the read of the checkout's own index, the type gate's mypy,
the wheel builds, the image test stage's docker, and Playwright's own transport.

## Consumer note
none: no route, schema or behaviour changes; the owner reads the same machine clock and random
source the code read directly.
